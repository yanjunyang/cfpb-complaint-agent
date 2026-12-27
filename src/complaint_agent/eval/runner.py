"""Evaluation runner: run questions through the agent, then grade and summarise from disk.

Two steps, kept apart on purpose:

  run     calls the agent. For each repeat it writes one directory:
              runs/<run_id>/manifest.json   what was run and on which code / test set / store
              runs/<run_id>/trace.jsonl     one line per question, written by the agent
              runs/<run_id>/timings.jsonl   end-to-end wall time per question
  report  reads those directories and nothing else: grades every trace, prices it, and writes
              runs/<group>-report/report.json and report.md
          It never calls a model, so a report can be rebuilt after a grader or a price changes.

    uv run python -m complaint_agent.eval.runner run --ids C-004 C-005 --repeats 3 --label smoke
    uv run python -m complaint_agent.eval.runner run --variant no-values --ids ... --label l1-tuning-novalues
    uv run python -m complaint_agent.eval.runner report runs/<run_id> [runs/<run_id> ...]

Rules (project design §6):
  * Success is x/n per repeat, never an average of repeats. A question listed in the manifest
    with no trace line (the process was killed) counts as a runtime error; n never shrinks.
  * Repeats: Terra only runs at temperature 1, so one run is one sample. The report shows every
    repeat and the range. Two configurations that differ by less than that range are not different.
  * Latency is the wall time of one invoke(), retries included. Questions run one at a time,
    after one warm-up question that is not in the test set. p95 is nearest-rank; with 30
    questions that is the second slowest one, so the report always prints n.
  * Cost = tokens in the trace x config/prices.json (dated, with its source). Cache reads and
    writes are priced separately when the trace has them; otherwise every input token is charged
    the list price and the report says which basis it used.
  * The default report has totals only. Per-question outcomes need --per-question: do not use
    it on the blind set (design §5, blind rule 2).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Callable

from complaint_agent.eval.grade_composite import grade_composite
from complaint_agent.eval.grade_content import grade_content
from complaint_agent.eval.grade_refusal import grade_refusal
from complaint_agent.eval.grade_statistic import GradeResult, grade_statistic
from complaint_agent.eval.taxonomy import FAILURE_CATEGORIES, category_key
from complaint_agent.eval.testset_schema import agent_view, load
from complaint_agent.eval.trace_schema import LlmStep, TraceRecord, load_traces

ROOT = Path(__file__).resolve().parents[3]
QUESTIONS = ROOT / "testset" / "candidates.jsonl"
PRICES = ROOT / "config" / "prices.json"
RUNS = ROOT / "runs"

# question type -> grader. A type without a grader cannot be run: an ungraded question would
# either vanish from n or be counted as something it is not.
GRADERS: dict[str, Callable[[Any, TraceRecord], GradeResult]] = {
    "statistic": grade_statistic,
    "refusal": grade_refusal,
    "content": grade_content,
    "composite": grade_composite,
}

# Configurations for ablations (design §7). "full" passes nothing, so the agent takes its default path.
# Up to 2026-12-20 that path was the 2026-12-12 layer-1 baseline; since the RAG tool joined the agent it
# is SQL + RAG, and tool_description_sha256 differs from the baseline manifests (accepted 2026-12-20).
# "no-values": the SQL tool description lists no values, and the system prompt no longer says it does.
VARIANTS = ("full", "no-values")
PROMPT_LISTS_VALUES = "lists the columns, the values and the date range"
PROMPT_LISTS_NO_VALUES = "lists the columns and the date range"


def no_values_system_prompt(prompt: str) -> str:
    """The system prompt without its claim that the tool description lists values. One change only."""
    if prompt.count(PROMPT_LISTS_VALUES) != 1:
        raise ValueError(f"{PROMPT_LISTS_VALUES!r} must occur exactly once in the system prompt")
    return prompt.replace(PROMPT_LISTS_VALUES, PROMPT_LISTS_NO_VALUES)


def variant_kwargs(variant: str, store: Path | None = None) -> dict[str, Any]:
    """Keyword arguments for cfpb_Agent that make one configuration. "full" passes none."""
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}; expected one of {VARIANTS}")
    if variant == "full":
        return {}
    from complaint_agent.agent.agent import STORE, SYSTEM_PROMPT       # imports ChatOpenAI; report does not need it
    from complaint_agent.tools.sql_description import build_sql_tool_description
    from complaint_agent.tools.sql_tool import MAX_ROWS, open_readonly
    con = open_readonly(store or STORE)
    return {
        "con": con,
        "sql_description": build_sql_tool_description(con, max_rows=MAX_ROWS, list_values=False),
        # read and stripped exactly as cfpb_Agent reads it when no prompt is passed
        "system_prompt": no_values_system_prompt(SYSTEM_PROMPT.read_text(encoding="utf-8").strip()),
    }


def is_gradable(q) -> bool:
    """A grader exists for this question type, and its
    labels are written: an unlabelled content question would fail every time, which is not a result."""
    return q.type in GRADERS and q.status != "unlabelled"


WARMUP_QUESTION = "How many rows does the complaints table have?"   # not a test-set question


# --------------------------------------------------------------------------- #
# Small pure helpers
# --------------------------------------------------------------------------- #

def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank percentile: the smallest value with at least p% of the data at or below it.
    No interpolation, so the result is always a latency that was actually measured."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(1, math.ceil(p / 100 * len(ordered))) - 1]


def price_for(model: str, prices: dict[str, Any]) -> dict[str, Any] | None:
    """Exact model name, else the longest configured name the model starts with
    (a dated snapshot such as 'gpt-6.1-terra-2026-10-26' uses the 'gpt-6.1-terra' entry)."""
    if model in prices:
        return prices[model]
    prefixes = [name for name in prices if model.startswith(name)]
    return prices[max(prefixes, key=len)] if prefixes else None


def trace_cost(trace: TraceRecord, prices: dict[str, Any]) -> tuple[float | None, str]:
    """(USD, basis). basis: 'cache-aware' | 'list-price' | 'mixed' | 'no-price' | 'no-llm-step'."""
    entry = price_for(trace.model, prices)
    if entry is None:
        return None, "no-price"
    rate = entry["usd_per_mtok"]
    total, bases = 0.0, set()
    for step in trace.steps:
        if not isinstance(step, LlmStep):
            continue
        if step.cached_input_tokens is None and step.cache_write_tokens is None:
            bases.add("list-price")
            total += step.input_tokens * rate["input"]
        else:
            bases.add("cache-aware")
            read, write = step.cached_input_tokens or 0, step.cache_write_tokens or 0
            total += ((step.input_tokens - read - write) * rate["input"]
                      + read * rate["cached_input"] + write * rate["cache_write"])
        total += step.output_tokens * rate["output"]
    if not bases:
        return 0.0, "no-llm-step"
    return total / 1_000_000, bases.pop() if len(bases) == 1 else "mixed"


def sha256_file(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _git(*args: str) -> str | None:
    try:
        # --no-optional-locks: reading the status must never write .git/index.lock
        out = subprocess.run(["git", "--no-optional-locks", *args], cwd=ROOT, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def _git_dirty() -> bool | None:
    """True if tracked files differ from the commit; None if git could not answer."""
    status = _git("status", "--porcelain", "--untracked-files=no")
    return None if status is None else bool(status)


def _versions() -> dict[str, str | None]:
    found: dict[str, str | None] = {}
    for package in ("langgraph", "langchain-core", "langchain-openai", "duckdb", "pydantic"):
        try:
            found[package] = version(package)
        except PackageNotFoundError:
            found[package] = None
    return found


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _append(path: Path, row: dict[str, Any]) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


# --------------------------------------------------------------------------- #
# run: call the agent, write manifest + trace + timings
# --------------------------------------------------------------------------- #

def select_questions(questions: list[Any], ids: list[str] | None) -> list[Any]:
    """The questions to run, in file order. Without ids: every gradable, non-dropped question."""
    if ids is None:
        return [q for q in questions if is_gradable(q) and q.status != "dropped"]
    by_id = {q.id: q for q in questions}
    unknown = [i for i in ids if i not in by_id]
    if unknown:
        raise ValueError(f"unknown question ids: {unknown}")
    ungradable = [f"{i} ({by_id[i].type})" for i in ids if not is_gradable(by_id[i])]
    if ungradable:
        raise ValueError(f"no grader yet for: {ungradable}. Gradable types: {sorted(GRADERS)}")
    return [q for q in questions if q.id in set(ids)]


def run_eval(
    agent: Any,
    questions: list[Any],
    *,
    repeats: int = 3,
    label: str = "eval",
    out_root: Path = RUNS,
    base_stamp: str | None = None,
    warmup: bool = True,
    questions_path: Path | None = None,
    store_path: Path | None = None,
    variant: str = "full",
) -> list[Path]:
    """Run every question `repeats` times, one question at a time. Returns the run directories.

    Each repeat gets its own stamp, so its own run_id and directory. The agent never raises on
    a failed question (it writes run_error into the trace line), so one bad question cannot
    stop the loop; Ctrl+C still does.
    """
    if not questions:
        raise ValueError("no questions selected")
    if repeats < 1:
        raise ValueError("repeats must be at least 1")
    base_stamp = base_stamp or datetime.now().strftime("%Y%m%d-%H%M%S")
    group = f"{base_stamp}-{label}"

    if warmup:   # first call pays for connection set-up and the prompt-cache write; keep it out of the numbers
        agent.invoke(question=WARMUP_QUESTION, stamp=f"{group}-warmup",
                     trace_path=out_root / f"{group}-report" / "warmup")

    # The run_id is built by the agent (stamp + model + effort). Ask the recorder for it instead
    # of rebuilding the string here, so the directory name and the trace lines cannot disagree.
    from complaint_agent.agent.agent import cfpb_agent_trace_recorder

    run_dirs: list[Path] = []
    for k in range(1, repeats + 1):
        stamp = f"{group}-r{k}"
        recorder = cfpb_agent_trace_recorder(agent.model, agent.reasoning_effort, eval_mode=True)
        recorder.set_run_id(stamp)
        run_dir = out_root / recorder.run_id
        run_dir.mkdir(parents=True, exist_ok=False)      # never append to an earlier run
        run_dirs.append(run_dir)

        manifest = {
            "run_id": recorder.run_id,
            "group": group,
            "label": label,
            "repeat": k,
            "repeats": repeats,
            "started_at": _now(),
            "finished_at": None,                          # stays null if the run is interrupted
            "qids": [q.id for q in questions],
            "requested_model": agent.model,
            "reasoning_effort": agent.reasoning_effort,
            "llm_call_cap": agent.llm_call_cap,
            "config_variant": variant,                    # the shas below are the proof; this is the readable name
            "warmup": warmup,
            "git_commit": _git("rev-parse", "HEAD"),
            "git_dirty": _git_dirty(),
            "questions_file": str(questions_path) if questions_path else None,
            "questions_sha256": sha256_file(questions_path) if questions_path else None,
            "store_sha256": sha256_file(store_path) if store_path else None,
            # the tool description is the agent's whole view of the schema and is sent on every call
            "tool_description_sha256": hashlib.sha256(
                "\n".join(t.description for t in agent.tools).encode()).hexdigest(),
            "system_prompt_sha256": hashlib.sha256(getattr(agent, "system_prompt", "").encode()).hexdigest(),
            "versions": _versions(),
        }
        (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

        for q in questions:
            view = agent_view(q)                          # question + context_turns, nothing else
            started_at, t0 = _now(), time.monotonic()
            agent.invoke(question=view["question"], stamp=stamp, qid=q.id, eval_mode=True,
                         chat_hist=view["context_turns"], trace_path=run_dir)
            wall_ms = int((time.monotonic() - t0) * 1000)
            _append(run_dir / "timings.jsonl", {"qid": q.id, "started_at": started_at, "wall_ms": wall_ms})

        manifest["finished_at"] = _now()
        (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return run_dirs


# --------------------------------------------------------------------------- #
# report: grade from disk, aggregate
# --------------------------------------------------------------------------- #

def grade_run(run_dir: Path, questions: dict[str, Any], prices: dict[str, Any]) -> dict[str, Any]:
    """Grade one run directory. Returns {"manifest": ..., "rows": [one dict per question]}."""
    manifest_path = run_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.is_file() else {}
    trace_path = run_dir / "trace.jsonl"
    traces = load_traces(trace_path) if trace_path.is_file() else []    # validates every line
    repeated = [qid for qid, n in Counter(t.qid for t in traces).items() if n > 1]
    if repeated:
        raise ValueError(f"{trace_path}: more than one line for {repeated}; one run = one line per question")
    by_qid = {t.qid: t for t in traces}

    timings: dict[str, int] = {}
    if (run_dir / "timings.jsonl").is_file():
        for line in (run_dir / "timings.jsonl").read_text().splitlines():
            if line.strip():
                timings[json.loads(line)["qid"]] = json.loads(line)["wall_ms"]

    qids = manifest.get("qids") or [t.qid for t in traces]             # the manifest fixes n
    stray = sorted(set(by_qid) - set(qids))
    if stray:
        raise ValueError(f"{trace_path}: lines for questions not in the manifest: {stray}")

    missing = [qid for qid in qids if qid not in questions]
    if missing:
        raise ValueError(f"{run_dir}: questions not in the question file: {missing}")

    rows = []
    for qid in qids:
        q = questions[qid]
        trace = by_qid.get(qid)
        if trace is None:   # in the manifest, not in the file: the process died before `finally` ran
            result = GradeResult.fail(qid, "runtime_error", {"no_trace_line": True})
            llm_steps, cost, basis = [], None, "no-trace"
        else:
            result = GRADERS[q.type](q, trace)
            llm_steps = [s for s in trace.steps if isinstance(s, LlmStep)]
            cost, basis = trace_cost(trace, prices)
        rows.append({
            "run_id": manifest.get("run_id", run_dir.name),
            "qid": qid,
            "type": q.type,
            "passed": result.passed,
            "failure_category": result.failure_category,
            "failure_subtype": result.failure_subtype,
            "diagnostics": result.diagnostics,
            "wall_ms": timings.get(qid),
            "llm_calls": len(llm_steps),
            "input_tokens": sum(s.input_tokens for s in llm_steps),
            "output_tokens": sum(s.output_tokens for s in llm_steps),
            "cost_usd": cost,
            "cost_basis": basis,
            "model": trace.model if trace else None,
        })
    return {"manifest": manifest, "rows": rows}


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Totals for one set of graded rows (one repeat, or all repeats pooled for latency / cost)."""
    by_type: dict[str, list[int]] = {}
    for r in rows:
        x_n = by_type.setdefault(r["type"], [0, 0])
        x_n[0] += r["passed"]
        x_n[1] += 1
    failed = [r for r in rows if not r["passed"]]
    walls = [r["wall_ms"] for r in rows if r["wall_ms"] is not None]
    costs = [r["cost_usd"] for r in rows if r["cost_usd"] is not None]
    had_problem = [r for r in rows
                   if r["diagnostics"].get("n_sql_error", 0) + r["diagnostics"].get("n_sql_empty", 0) > 0]
    return {
        "n": len(rows),
        "passed": sum(r["passed"] for r in rows),
        "by_type": {t: {"passed": x, "n": n} for t, (x, n) in sorted(by_type.items())},
        "failures_by_category": dict(sorted(Counter(r["failure_category"] for r in failed).items())),
        "failures_by_subtype": dict(sorted(Counter(r["failure_subtype"] for r in failed).items())),
        "failures_by_category_and_type": dict(sorted(Counter(
            f"{r['failure_category']}|{r['type']}" for r in failed).items())),
        "latency_ms": {"n": len(walls), "p50": percentile(walls, 50), "p95": percentile(walls, 95),
                       "max": max(walls) if walls else None},
        "cost_usd": {"n": len(costs), "total": sum(costs) if costs else None,
                     "mean": sum(costs) / len(costs) if costs else None,
                     "max": max(costs) if costs else None,
                     "basis": dict(Counter(r["cost_basis"] for r in rows))},
        "llm_calls_mean": sum(r["llm_calls"] for r in rows) / len(rows) if rows else None,
        # design §6: questions that recovered / questions with at least one SQL error or empty result
        "sql_self_correction": {"corrected": sum(bool(r["diagnostics"].get("self_corrected")) for r in had_problem),
                                "with_error_or_empty": len(had_problem),
                                "n_sql_error": sum(r["diagnostics"].get("n_sql_error", 0) for r in rows),
                                "n_sql_empty": sum(r["diagnostics"].get("n_sql_empty", 0) for r in rows)},
        "ungrounded_but_correct": sum(bool(r["diagnostics"].get("ungrounded_but_correct")) for r in rows),
        # content questions: passed, but also cited complaints outside the relevant set (lenient rule, §6)
        "passed_with_irrelevant_citation": sum(bool(r["passed"] and r["diagnostics"].get("irrelevant_cited"))
                                               for r in rows),
        # composite questions, both for a person to look at (§6). `is False`: None = not a rag_to_sql question
        "passed_without_surface_name": sum(r["passed"] and r["diagnostics"].get("surface_name_in_query") is False
                                           for r in rows),
        "cited_unlabelled": sum(bool(r["diagnostics"].get("cited_unlabelled")) for r in rows),
    }


def build_report(run_dirs: list[Path], questions: list[Any], prices: dict[str, Any]) -> dict[str, Any]:
    """Grade every run directory and put the repeats side by side."""
    by_id = {q.id: q for q in questions}
    runs = [grade_run(Path(d), by_id, prices) for d in run_dirs]
    qid_sets = {tuple(sorted(r["qid"] for r in run["rows"])) for run in runs}
    if len(qid_sets) > 1:
        raise ValueError("the runs cover different questions; repeats must use the same set")

    passes = Counter()                                    # qid -> repeats passed
    for run in runs:
        for r in run["rows"]:
            passes[r["qid"]] += r["passed"]
    n_runs = len(runs)
    scores = [sum(r["passed"] for r in run["rows"]) for run in runs]
    comparable = ["requested_model", "reasoning_effort", "llm_call_cap", "config_variant", "git_commit", "git_dirty",
                  "questions_sha256", "store_sha256", "tool_description_sha256", "system_prompt_sha256"]
    drift = [k for k in comparable if len({json.dumps(run["manifest"].get(k)) for run in runs}) > 1]
    models = sorted({r["model"] for run in runs for r in run["rows"] if r["model"]})
    return {
        "generated_at": _now(),
        "n_questions": len(runs[0]["rows"]),
        "repeats": n_runs,
        "runs": [{"run_id": run["rows"][0]["run_id"], "manifest": run["manifest"],
                  "summary": summarise(run["rows"]), "rows": run["rows"]} for run in runs],
        "passed_per_repeat": scores,
        "passed_range": [min(scores), max(scores)],
        # how stable the outcome of a question is across repeats (counts only, no ids)
        "stability": {"passed_every_repeat": sum(v == n_runs for v in passes.values()),
                      "failed_every_repeat": sum(v == 0 for v in passes.values()),
                      "mixed": sum(0 < v < n_runs for v in passes.values())},
        "pooled": summarise([r for run in runs for r in run["rows"]]),
        "models_in_traces": models,
        "prices": {m: price_for(m, prices) for m in models},
        "config_drift_between_repeats": drift,           # non-empty = these are not repeats of one configuration
        "incomplete_runs": [run["manifest"].get("run_id") for run in runs
                            if run["manifest"] and run["manifest"].get("finished_at") is None],
        "per_question_passes": dict(sorted(passes.items())),
    }


# What a blind-set report may contain (design §5 freeze rule 2): x/n per repeat (also by question type),
# latency and cost. No failure categories, no diagnostics, no stability counts, no per-question rows.
BLIND_SUMMARY_KEYS = ("n", "passed", "by_type", "latency_ms", "cost_usd", "llm_calls_mean")
BLIND_REPORT_KEYS = ("generated_at", "n_questions", "repeats", "passed_per_repeat", "passed_range",
                     "models_in_traces", "prices", "config_drift_between_repeats", "incomplete_runs")


def blind_view(report: dict[str, Any]) -> dict[str, Any]:
    """Drop everything but the totals, so the blind report on disk cannot show more than x/n either."""
    def keep(summary: dict[str, Any]) -> dict[str, Any]:
        return {k: summary[k] for k in BLIND_SUMMARY_KEYS}
    out = {k: report[k] for k in BLIND_REPORT_KEYS}
    out["blind"] = True
    out["runs"] = [{"run_id": run["run_id"], "manifest": run["manifest"], "summary": keep(run["summary"])}
                   for run in report["runs"]]
    out["pooled"] = keep(report["pooled"])
    return out


def _fmt_ms(v: float | None) -> str:
    return "-" if v is None else f"{v / 1000:.1f}s"


def _fmt_usd(v: float | None) -> str:
    return "-" if v is None else f"${v:.4f}"


def render_markdown(report: dict[str, Any], per_question: bool = False) -> str:
    runs, n = report["runs"], report["n_questions"]
    blind = report.get("blind", False)
    if blind and per_question:
        raise ValueError("per-question results are never shown for the blind set")
    out = [f"# Evaluation report ({report['generated_at']})", ""]
    first = runs[0]["manifest"]
    if first:
        out += [f"Configuration: model `{first.get('requested_model')}`, reasoning effort "
                f"`{first.get('reasoning_effort')}`, LLM-call cap {first.get('llm_call_cap')}, "
                f"variant `{first.get('config_variant', 'full (pre-variant)')}`, "
                f"commit `{(first.get('git_commit') or 'unknown')[:7]}`"
                f"{' (uncommitted changes)' if first.get('git_dirty') else ''}.", ""]
    for warning, text in [
        (report["config_drift_between_repeats"],
         f"**Not comparable:** these runs differ in {report['config_drift_between_repeats']}."),
        (report["incomplete_runs"],
         f"**Incomplete:** {report['incomplete_runs']} did not finish; missing questions count as runtime errors."),
    ]:
        if warning:
            out += [text, ""]

    out += ["## Task success", "",
            f"{n} questions, {report['repeats']} repeat(s). Passed per repeat: "
            + ", ".join(f"{x}/{n}" for x in report["passed_per_repeat"])
            + f" (range {report['passed_range'][0]}-{report['passed_range'][1]}).", ""]
    types = sorted({t for run in runs for t in run["summary"]["by_type"]})
    out += ["| repeat | " + " | ".join(types) + " | all |", "|---|" + "---|" * (len(types) + 1)]
    for i, run in enumerate(runs, 1):
        s = run["summary"]
        cells = [f"{s['by_type'][t]['passed']}/{s['by_type'][t]['n']}" if t in s["by_type"] else "-" for t in types]
        out.append(f"| {i} | " + " | ".join(cells) + f" | {s['passed']}/{s['n']} |")
    if blind:
        out += ["", "Blind set: only x/n is reported (failure categories, diagnostics and per-question "
                    "results are left out by design).", ""]
    else:
        st = report["stability"]
        out += ["", f"Across repeats: {st['passed_every_repeat']} question(s) passed every time, "
                    f"{st['failed_every_repeat']} failed every time, {st['mixed']} had mixed outcomes.", ""]
        out += _failure_section(report)
    out += _latency_cost_section(report, n)
    if blind:
        return "\n".join(out)
    out += _diagnostics_section(report)
    if per_question:
        out += ["## Per question (tuning set only)", "", "| question | passed |", "|---|---|"]
        out += [f"| {qid} | {v}/{report['repeats']} |" for qid, v in report["per_question_passes"].items()]
        out.append("")
    return "\n".join(out)


def _failure_section(report: dict[str, Any]) -> list[str]:
    runs = report["runs"]
    out = ["## Failures by category", "",
            "| category | " + " | ".join(f"repeat {i}" for i in range(1, len(runs) + 1)) + " |",
            "|---|" + "---|" * len(runs)]
    for number in FAILURE_CATEGORIES:
        counts = [run["summary"]["failures_by_category"].get(number, 0) for run in runs]
        if any(counts):
            out.append(f"| {number} {category_key(number)} | " + " | ".join(map(str, counts)) + " |")
    if not any(run["summary"]["failures_by_category"] for run in runs):
        out.append("| (no failures) |" + " |" * len(runs))
    subtypes = Counter()
    for run in runs:
        subtypes.update(run["summary"]["failures_by_subtype"])
    if subtypes:
        out += ["", "Subtypes, all repeats: " + ", ".join(f"{k} {v}" for k, v in sorted(subtypes.items())) + "."]
    cross = report["pooled"]["failures_by_category_and_type"]
    if cross:
        out += ["Category x question type, all repeats: "
                + ", ".join(f"{category_key(int(k.split('|')[0]))} / {k.split('|')[1]} {v}" for k, v in cross.items()) + "."]
    out.append("")
    return out


def _latency_cost_section(report: dict[str, Any], n: int) -> list[str]:
    runs = report["runs"]
    out = ["## Latency and cost", "",
            "| repeat | n | p50 | p95 | max | cost / question | cost total | LLM calls / question |",
            "|---|---|---|---|---|---|---|---|"]
    for label, s in [(str(i), run["summary"]) for i, run in enumerate(runs, 1)] + [("pooled", report["pooled"])]:
        lat, cost = s["latency_ms"], s["cost_usd"]
        calls = "-" if s["llm_calls_mean"] is None else f"{s['llm_calls_mean']:.1f}"
        out.append(f"| {label} | {lat['n']} | {_fmt_ms(lat['p50'])} | {_fmt_ms(lat['p95'])} | {_fmt_ms(lat['max'])} "
                   f"| {_fmt_usd(cost['mean'])} | {_fmt_usd(cost['total'])} | {calls} |")
    out += ["", "- Latency: wall time of one question end to end, retries included, questions run one at a time. "
                f"p95 is nearest-rank: with n = {n} per repeat it is the "
                f"{_rank_from_slowest(n - max(1, math.ceil(0.95 * n)) + 1)} question.",
            f"- Cost basis: {report['pooled']['cost_usd']['basis']}. 'list-price' charges every input token the "
            "uncached rate (no cache data in the trace); 'cache-aware' prices cache reads and writes separately. "
            "Agent cost only: no grading cost (graders are code) and no embedding cost."]
    for model, entry in report["prices"].items():
        out.append(f"- Price for `{model}`: " + (f"{entry['usd_per_mtok']} USD per 1M tokens, {entry['tier']} tier, "
                   f"as of {entry['as_of']} ({entry['source']})." if entry else "**not in config/prices.json**; no cost computed."))
    out.append("")
    return out


def _diagnostics_section(report: dict[str, Any]) -> list[str]:
    sc = report["pooled"]["sql_self_correction"]
    return ["## Diagnostics (do not affect pass / fail)", "",
            f"- SQL self-correction, all repeats: {sc['corrected']}/{sc['with_error_or_empty']} question-runs "
            f"recovered after an error or an empty result ({sc['n_sql_error']} errors, {sc['n_sql_empty']} empty results).",
            f"- Correct number that was not a SQL cell (failed as ungrounded): {report['pooled']['ungrounded_but_correct']}.",
            f"- Content questions passed while also citing complaints outside the relevant set: "
            f"{report['pooled'].get('passed_with_irrelevant_citation', 0)}.",
            f"- Composite rag_to_sql question-runs passed although no search that returned the company used the "
            f"name in the question: {report['pooled'].get('passed_without_surface_name', 0)}.",
            f"- Composite question-runs, passed or failed, citing a complaint nobody has labelled: "
            f"{report['pooled'].get('cited_unlabelled', 0)}.", ""]


def _rank_from_slowest(k: int) -> str:
    return {1: "slowest", 2: "second slowest", 3: "third slowest"}.get(k, f"{k}th slowest")


def write_report(run_dirs: list[Path], questions: list[Any], prices: dict[str, Any], *,
                 out_dir: Path, per_question: bool = False, blind: bool = False) -> tuple[dict[str, Any], str]:
    report = build_report(run_dirs, questions, prices)
    if blind:
        report = blind_view(report)
    markdown = render_markdown(report, per_question)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (out_dir / "report.md").write_text(markdown + "\n")
    return report, markdown


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "report"):
        p = sub.add_parser(name)
        p.add_argument("--questions", type=Path, default=QUESTIONS)
        p.add_argument("--prices", type=Path, default=PRICES)
        p.add_argument("--per-question", action="store_true", help="tuning set only, never the blind set")
        p.add_argument("--blind", action="store_true",
                       help="blind set: report and report.json hold only x/n, latency and cost")
    run_p, report_p = sub.choices["run"], sub.choices["report"]
    run_p.add_argument("--ids", nargs="+", help="question ids; default: every gradable question")
    run_p.add_argument("--repeats", type=int, default=3)
    run_p.add_argument("--label", default="eval", help="short name for this configuration")
    run_p.add_argument("--no-warmup", action="store_true")
    run_p.add_argument("--variant", choices=VARIANTS, default="full",
                       help="configuration (design §7 ablation); default: the layer-1 baseline")
    report_p.add_argument("run_dirs", nargs="+", type=Path)
    report_p.add_argument("--out", type=Path, help="default: <first run dir>-report")
    args = parser.parse_args(argv)
    if args.blind and args.per_question:
        parser.error("--per-question is never used with --blind")

    questions = load(args.questions)
    prices = json.loads(args.prices.read_text())
    if args.command == "run":
        from complaint_agent.agent.agent import STORE, cfpb_Agent      # imports ChatOpenAI; report does not need it
        selected = select_questions(questions, args.ids)
        run_dirs = run_eval(cfpb_Agent(**variant_kwargs(args.variant)), selected, repeats=args.repeats,
                            label=args.label, warmup=not args.no_warmup, questions_path=args.questions,
                            store_path=STORE, variant=args.variant)
        group = json.loads((run_dirs[0] / "manifest.json").read_text())["group"]
        out_dir = RUNS / f"{group}-report"
    else:
        run_dirs = args.run_dirs
        out_dir = args.out or run_dirs[0].with_name(run_dirs[0].name + "-report")
    _, markdown = write_report(run_dirs, questions, prices, out_dir=out_dir,
                                per_question=args.per_question, blind=args.blind)
    print(markdown)
    print(f"Written: {out_dir / 'report.md'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

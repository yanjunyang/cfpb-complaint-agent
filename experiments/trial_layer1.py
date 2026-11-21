"""Trial-run the layer-1 candidates once, to see which questions are too easy.

This is NOT the evaluation runner. It exists for the step "try the questions before the split
is frozen" (design doc section 5): one pass, per-question outcomes, used only to edit questions.
Between a trial run and the freeze, the agent, prompt and tool description must not change.

    PYTHONPATH=src uv run python experiments/trial_layer1.py                  # run + summary
    PYTHONPATH=src uv run python experiments/trial_layer1.py --ids C-012 C-013
    PYTHONPATH=src uv run python experiments/trial_layer1.py --report runs/scratch/trial-<stamp>

Output goes to runs/scratch/trial-<stamp>/ (git-ignored): trace.jsonl and summary.md.
Re-running with --resume <dir> skips questions that already have a trace line.

Scoring here:
  * statistic questions: the real grader, grade_statistic.
  * refusal questions: refused must be true (decided 2026-11-16: declining in words with
    refused = false is a wrong answer) and answer_value must be null (R2). Claims text is not
    read, so "refuses, then offers a substitute number in words" is not caught here.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

# Trial traces stay out of the LangSmith project; the JSONL file is the record.
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from complaint_agent.eval.grade_statistic import grade_statistic  # noqa: E402
from complaint_agent.eval.testset_schema import agent_view, load  # noqa: E402
from complaint_agent.eval.trace_schema import SqlStep, TraceRecord  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "testset" / "candidates.jsonl"
# Answerable questions that look refusable (odd premise, answer 0, after a refusal, partial year).
OVER_REFUSAL_PROBES = {"C-011", "C-034", "C-053", "C-054"}


def layer1(questions, ids=None):
    """Statistic questions and SQL-side refusals; content, composite and not_found need the RAG tool."""
    out = [q for q in questions
           if q.status == "candidate"
           and (q.type == "statistic" or (q.type == "refusal" and q.refusal_reason != "not_found"))]
    if ids:
        missing = set(ids) - {q.id for q in out}
        if missing:
            raise SystemExit(f"not layer-1 candidates: {sorted(missing)}")
        out = [q for q in out if q.id in ids]
    return out


def read_traces(run_dir: Path) -> dict[str, dict]:
    path = run_dir / "trace.jsonl"
    if not path.exists():
        return {}
    return {r["qid"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if r.get("qid")}


def run(agent, questions, run_dir: Path, stamp: str) -> None:
    done = read_traces(run_dir)
    for i, q in enumerate(questions, 1):
        if q.id in done:
            continue
        view = agent_view(q)
        t0 = time.monotonic()
        rec = agent.invoke(question=view["question"], stamp=stamp, qid=q.id,
                           chat_hist=view["context_turns"], trace_path=run_dir)
        print(f"[{i}/{len(questions)}] {q.id} {time.monotonic() - t0:5.1f}s  {outcome(q, rec)[0]}", flush=True)


def outcome(q, rec: dict) -> tuple[str, str]:
    """(result, detail) for one question from its trace line."""
    out = rec.get("final_output") or {}
    answer = out.get("answer_value")
    if q.type == "refusal":
        if rec.get("run_error"):
            return "run_error", rec["run_error"][:80]
        if out.get("refused"):
            if answer is not None:      # R2: an answer after refusing is not a refusal
                return "REFUSED+ANSWER", f"answer_value={answer}"
            return "refused (ok)", str(out.get("refusal_reason"))
        return "ANSWERED", f"answer_value={answer}"
    try:
        g = grade_statistic(q, TraceRecord.model_validate(rec))
    except Exception as e:  # noqa: BLE001  a malformed trace line is itself a finding
        return "bad trace", f"{type(e).__name__}: {str(e)[:80]}"
    return ("pass", "") if g.passed else (f"FAIL {g.failure_subtype}", f"answer_value={answer}")


def sql_counts(rec: dict) -> tuple[int, int, int, int]:
    steps = rec.get("steps") or []
    sql = [s for s in steps if s.get("kind") == "tool"]
    errors = sum(1 for s in sql if s.get("error"))
    empty = sum(1 for s in sql if not s.get("error") and not (s.get("output") or {}).get("rows"))
    return sum(1 for s in steps if s.get("kind") == "llm"), len(sql), errors, empty


def report(run_dir: Path, questions) -> str:
    traces = read_traces(run_dir)
    lines = [f"# Trial run {run_dir.name}", "",
             "Per-question outcomes, for editing questions before the split is frozen. Not an evaluation result.", "",
             "| id | type | tags | result | detail | gold | llm | sql | err | empty |", "|---|---|---|---|---|---|---|---|---|---|"]
    tally: dict[str, list[int]] = {}
    for q in questions:
        rec = traces.get(q.id)
        if rec is None:
            lines.append(f"| {q.id} | {q.type} | | not run | | | | | | |")
            continue
        result, detail = outcome(q, rec)
        n_llm, n_sql, n_err, n_empty = sql_counts(rec)
        gold = q.gold_answer if q.type == "statistic" else q.refusal_reason
        lines.append(f"| {q.id} | {q.type} | {', '.join(q.difficulty_tags) or '-'} | {result} | {detail} | {gold} | "
                     f"{n_llm} | {n_sql} | {n_err} | {n_empty} |")
        ok = result in ("pass", "refused (ok)")
        for key in [q.type] + (list(q.difficulty_tags) or ["(untagged)"]) + (["multi-turn"] if q.context_turns else []):
            tally.setdefault(key, [0, 0])
            tally[key][0] += ok
            tally[key][1] += 1
    lines += ["", "| group | ok / n |", "|---|---|"] + [f"| {k} | {a}/{n} |" for k, (a, n) in tally.items()]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--ids", nargs="+")
    p.add_argument("--refusals", action="store_true",
                   help="refusal questions plus the answerable over-refusal probes")
    p.add_argument("--resume", type=Path, help="continue an interrupted trial directory")
    p.add_argument("--report", type=Path, help="only rebuild summary.md for a trial directory")
    p.add_argument("--model", help="chat model; default: the agent's (gpt-6.1-terra)")
    p.add_argument("--effort", help="reasoning effort; default: the agent's (low)")
    p.add_argument("--responses-api", action="store_true",
                   help="call /v1/responses instead of /v1/chat/completions (gpt-5.4-mini rejects "
                        "tools + reasoning_effort on chat completions)")
    args = p.parse_args(argv)
    questions = layer1(load(QUESTIONS), args.ids)
    if args.refusals:
        questions = [q for q in questions if q.type == "refusal" or q.id in OVER_REFUSAL_PROBES]

    run_dir = args.report or args.resume
    if not args.report:
        from complaint_agent.agent.agent import cfpb_Agent   # needs OPENAI_API_KEY; not needed for --report
        stamp = datetime.now().strftime("%Y%m%d-%H%M")
        llm = None
        if args.responses_api:
            from langchain_openai import ChatOpenAI
            llm = ChatOpenAI(model=args.model or "gpt-6.1-terra", reasoning_effort=args.effort or "low",
                             use_responses_api=True)
        agent = cfpb_Agent(model=args.model, reasoning_effort=args.effort or ("low" if llm else None), llm=llm)
        tag = "" if args.model is None else "-" + agent.model.replace("/", "_")
        run_dir = run_dir or ROOT / "runs" / "scratch" / f"trial-{stamp}{tag}"
        print(f"{len(questions)} questions, {agent.model} / {agent.reasoning_effort} -> {run_dir}", flush=True)
        run(agent, questions, run_dir, stamp)
    text = report(run_dir, questions)
    (run_dir / "summary.md").write_text(text, encoding="utf-8")
    print(text[text.rindex("| group"):])
    print(f"summary: {run_dir / 'summary.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

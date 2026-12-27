"""Tests for the evaluation runner (eval/runner.py).

`run` is tested end to end with the scripted fake model (no API key). `report` is tested on run
directories assembled from the hand-written fake traces, where every expected number is known.
"""
import json
import math
from pathlib import Path

import pytest
from fake_model import fake_agent, sql_call, submit

from complaint_agent.eval import runner
from complaint_agent.eval.testset_schema import load
from complaint_agent.eval.trace_schema import LlmStep, TraceRecord, load_traces

ROOT = Path(__file__).resolve().parents[1]
ALL_QUESTIONS = load(ROOT / "testset" / "candidates.jsonl")
QUESTIONS = [q for q in ALL_QUESTIONS if q.id in {"C-004", "C-005"}]       # gold 15.6 and 24.6
FIXTURE_LINES = {json.loads(line)["run_id"]: json.loads(line) for line in
                 (ROOT / "tests" / "fixtures" / "fake_traces_statistic.jsonl").read_text().splitlines() if line.strip()}
PRICES = {"fake-model": {"as_of": "2026-11-16", "source": "test", "tier": "standard",
                         "usd_per_mtok": {"input": 1.0, "cached_input": 0.05, "cache_write": 1.25, "output": 5.0}}}


# --------------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------------- #

def test_percentile_is_nearest_rank():
    assert runner.percentile([], 95) is None
    assert runner.percentile([7], 95) == 7
    thirty = list(range(1, 31))                                    # 30 questions: p95 = second slowest
    assert runner.percentile(thirty, 95) == 29
    assert runner.percentile(thirty, 50) == 15
    assert runner.percentile([3, 1, 2], 100) == 3                  # order of the input does not matter
    assert runner.percentile(list(range(1, 14)), 95) == 13         # 13 questions: p95 IS the maximum


def trace_with(steps, model="fake-model") -> TraceRecord:
    return TraceRecord(run_id="r", qid="C-004", model=model, steps=steps)


def test_cost_list_price_when_the_trace_has_no_cache_data():
    trace = trace_with([LlmStep(kind="llm", input_tokens=2_000, output_tokens=100, latency_ms=1)] * 2)
    cost, basis = runner.trace_cost(trace, PRICES)
    assert basis == "list-price"
    assert cost == pytest.approx((4_000 * 1.0 + 200 * 5.0) / 1e6)


def test_cost_prices_cache_reads_and_writes_separately():
    step = LlmStep(kind="llm", input_tokens=2_000, output_tokens=100, latency_ms=1,
                   cached_input_tokens=1_500, cache_write_tokens=300)
    cost, basis = runner.trace_cost(trace_with([step]), PRICES)
    assert basis == "cache-aware"
    assert cost == pytest.approx((200 * 1.0 + 1_500 * 0.05 + 300 * 1.25 + 100 * 5.0) / 1e6)


def test_cost_model_lookup():
    step = LlmStep(kind="llm", input_tokens=1_000_000, output_tokens=0, latency_ms=1)
    assert runner.trace_cost(trace_with([step], "fake-model-2026-10-26"), PRICES)[0] == pytest.approx(1.0)  # dated snapshot
    assert runner.trace_cost(trace_with([step], "other-model"), PRICES) == (None, "no-price")              # never a guess
    assert runner.trace_cost(trace_with([]), PRICES) == (0.0, "no-llm-step")


def test_shipped_price_file_covers_the_agent_model():
    prices = json.loads((ROOT / "config" / "prices.json").read_text())
    entry = runner.price_for("gpt-6.1-terra", prices)
    assert set(entry["usd_per_mtok"]) == {"input", "cached_input", "cache_write", "output"}
    assert entry["as_of"] and entry["source"].startswith("https://")


def test_select_questions():
    assert [q.id for q in runner.select_questions(ALL_QUESTIONS, ["C-005", "C-004"])] == ["C-004", "C-005"]  # file order
    assert all(runner.is_gradable(q) for q in runner.select_questions(ALL_QUESTIONS, None))
    with pytest.raises(ValueError, match="no grader yet"):
        unlabelled = [q.model_copy(update={"status": "unlabelled"}) for q in ALL_QUESTIONS if q.id == "C-078"]
        runner.select_questions(unlabelled, ["C-078"])             # its labels are not written yet
    with pytest.raises(ValueError, match="unknown"):
        runner.select_questions(ALL_QUESTIONS, ["C-999"])


# --------------------------------------------------------------------------- #
# report: run directories built from the fake traces
# --------------------------------------------------------------------------- #

def make_run(root: Path, run_id: str, fixtures: list[str], *, qids=("C-004", "C-005"), walls=(1000, 3000),
             finished=True, **manifest_extra) -> Path:
    run_dir = root / run_id
    run_dir.mkdir()
    with open(run_dir / "trace.jsonl", "w") as f:
        for name in fixtures:
            f.write(json.dumps({**FIXTURE_LINES[name], "run_id": run_id, "model": "fake-model"}) + "\n")
    with open(run_dir / "timings.jsonl", "w") as f:
        for qid, wall in zip(qids, walls):
            f.write(json.dumps({"qid": qid, "wall_ms": wall}) + "\n")
    manifest = {"run_id": run_id, "qids": list(qids), "requested_model": "fake-model", "reasoning_effort": None,
                "llm_call_cap": 8, "finished_at": "2026-11-16T00:00:00+00:00" if finished else None, **manifest_extra}
    (run_dir / "manifest.json").write_text(json.dumps(manifest))
    return run_dir


def test_report_puts_repeats_side_by_side(tmp_path):
    a = make_run(tmp_path, "a", ["fake-01-correct", "fake-08-wrong-row"])            # C-004 pass, C-005 transcription
    b = make_run(tmp_path, "b", ["fake-07-ilike-trap", "fake-08-wrong-row"])         # C-004 sql_semantic, C-005 transcription
    report = runner.build_report([a, b], QUESTIONS, PRICES)

    assert report["passed_per_repeat"] == [1, 0] and report["passed_range"] == [0, 1]
    assert report["stability"] == {"passed_every_repeat": 0, "failed_every_repeat": 1, "mixed": 1}
    assert report["runs"][0]["summary"]["by_type"] == {"statistic": {"passed": 1, "n": 2}}
    assert report["runs"][0]["summary"]["failures_by_category"] == {8: 1}            # synthesis_error
    assert report["runs"][1]["summary"]["failures_by_category"] == {6: 1, 8: 1}      # tool_error + synthesis_error
    assert report["runs"][1]["summary"]["failures_by_subtype"] == {"sql_semantic": 1, "transcription": 1}
    assert report["pooled"]["failures_by_category_and_type"] == {"6|statistic": 1, "8|statistic": 2}
    assert report["runs"][0]["summary"]["latency_ms"] == {"n": 2, "p50": 1000, "p95": 3000, "max": 3000}
    assert report["pooled"]["cost_usd"]["basis"] == {"list-price": 4}
    assert report["config_drift_between_repeats"] == [] and report["incomplete_runs"] == []

    markdown = runner.render_markdown(report)
    assert "Passed per repeat: 1/2, 0/2 (range 0-1)" in markdown
    assert "| 6 tool_error | 0 | 1 |" in markdown and "| 8 synthesis_error | 1 | 1 |" in markdown
    assert "C-004" not in markdown                                                   # totals only by default
    assert "| C-004 | 1/2 |" in runner.render_markdown(report, per_question=True)


def test_blind_report_holds_only_totals_on_screen_and_on_disk(tmp_path):
    a = make_run(tmp_path, "a", ["fake-01-correct", "fake-08-wrong-row"])
    b = make_run(tmp_path, "b", ["fake-07-ilike-trap", "fake-08-wrong-row"])
    report, markdown = runner.write_report([a, b], QUESTIONS, PRICES, out_dir=tmp_path / "out", blind=True)

    assert "Passed per repeat: 1/2, 0/2 (range 0-1)" in markdown and "## Latency and cost" in markdown
    for hidden in ("Failures by category", "synthesis_error", "Across repeats", "Diagnostics", "C-004"):
        assert hidden not in markdown, hidden
    on_disk = (tmp_path / "out" / "report.json").read_text()
    # the manifest still lists which questions were run (that is the set, not a result)
    for hidden in ("failure", "stability", "per_question", '"rows"', "sql_self_correction", "ungrounded"):
        assert hidden not in on_disk, hidden
    assert report["runs"][0]["summary"]["by_type"] == {"statistic": {"passed": 1, "n": 2}}
    with pytest.raises(ValueError):
        runner.render_markdown(report, per_question=True)
    with pytest.raises(SystemExit):
        runner.main(["report", str(a), "--blind", "--per-question"])


def test_a_question_without_a_trace_line_is_a_runtime_error_not_a_smaller_n(tmp_path):
    run = make_run(tmp_path, "killed", ["fake-01-correct"], finished=False)          # C-005 never written
    report = runner.build_report([run], QUESTIONS, PRICES)
    summary = report["runs"][0]["summary"]
    assert (summary["passed"], summary["n"]) == (1, 2)
    assert summary["failures_by_subtype"] == {"runtime_error": 1}
    assert report["incomplete_runs"] == ["killed"]
    assert "**Incomplete:**" in runner.render_markdown(report)


def test_self_correction_rate_counts_only_questions_that_had_a_problem(tmp_path):
    run = make_run(tmp_path, "a", ["fake-10-self-corrected", "fake-08-wrong-row"])
    sc = runner.build_report([run], QUESTIONS, PRICES)["pooled"]["sql_self_correction"]
    assert sc == {"corrected": 1, "with_error_or_empty": 1, "n_sql_error": 1, "n_sql_empty": 1}


def test_composite_diagnostics_are_counted():
    def row(passed, **diagnostics):
        return {"type": "composite", "passed": passed, "failure_category": None if passed else 4,
                "failure_subtype": None if passed else "tool_selection", "diagnostics": diagnostics,
                "wall_ms": 1, "llm_calls": 1, "cost_usd": 0.0, "cost_basis": "list-price"}
    s = runner.summarise([row(True, surface_name_in_query=False),                          # counted
                          row(True, surface_name_in_query=True),
                          row(False, surface_name_in_query=False),                         # failed: not counted
                          row(True, surface_name_in_query=None, cited_unlabelled=["1", "2"]),   # one run, not two
                          row(False, surface_name_in_query=None, cited_unlabelled=["3"]),       # failed: counted too
                          row(True, surface_name_in_query=None, cited_unlabelled=[])])
    assert (s["passed_without_surface_name"], s["cited_unlabelled"]) == (1, 2)


def test_report_refuses_what_would_make_the_numbers_wrong(tmp_path):
    twice = make_run(tmp_path, "twice", ["fake-01-correct", "fake-07-ilike-trap"])   # two lines for C-004
    with pytest.raises(ValueError, match="more than one line"):
        runner.build_report([twice], QUESTIONS, PRICES)
    a = make_run(tmp_path, "a", ["fake-01-correct", "fake-08-wrong-row"])
    one = make_run(tmp_path, "one", ["fake-01-correct"], qids=("C-004",), walls=(1000,))
    with pytest.raises(ValueError, match="different questions"):
        runner.build_report([a, one], QUESTIONS, PRICES)


def test_report_flags_repeats_that_are_not_the_same_configuration(tmp_path):
    a = make_run(tmp_path, "a", ["fake-01-correct", "fake-08-wrong-row"], git_commit="aaa")
    b = make_run(tmp_path, "b", ["fake-01-correct", "fake-08-wrong-row"], git_commit="bbb")
    report = runner.build_report([a, b], QUESTIONS, PRICES)
    assert report["config_drift_between_repeats"] == ["git_commit"]
    assert "**Not comparable:**" in runner.render_markdown(report)


def test_report_flags_repeats_of_different_variants_and_names_old_runs(tmp_path):
    a = make_run(tmp_path, "a", ["fake-01-correct", "fake-08-wrong-row"])                       # pre-variant manifest
    b = make_run(tmp_path, "b", ["fake-01-correct", "fake-08-wrong-row"], config_variant="no-values")
    report = runner.build_report([a, b], QUESTIONS, PRICES)
    assert report["config_drift_between_repeats"] == ["config_variant"]
    assert "variant `full (pre-variant)`" in runner.render_markdown(report)


# --------------------------------------------------------------------------- #
# Ablation variants (design §7)
# --------------------------------------------------------------------------- #

def test_full_variant_passes_nothing_to_the_agent():
    assert runner.variant_kwargs("full") == {}            # same default path as the baseline runs


def test_unknown_variant_fails():
    with pytest.raises(ValueError, match="unknown variant"):
        runner.variant_kwargs("no_values")


def test_no_values_prompt_changes_only_the_values_claim():
    prompt = (ROOT / "config" / "prompts" / "system.md").read_text(encoding="utf-8").strip()
    out = runner.no_values_system_prompt(prompt)
    before, after = prompt.splitlines(), out.splitlines()
    assert len(before) == len(after)
    assert [i for i, (x, y) in enumerate(zip(before, after)) if x != y] == [0]   # first line only
    assert len(prompt) - len(out) == len(", the values")


@pytest.mark.parametrize("prompt", ["The description lists the columns.",
                                    "lists the columns, the values and the date range; " * 2])
def test_no_values_prompt_refuses_unless_the_claim_occurs_once(prompt):
    with pytest.raises(ValueError, match="exactly once"):
        runner.no_values_system_prompt(prompt)


@pytest.mark.skipif(not (ROOT / "stores" / "complaints.duckdb").exists(), reason="stores/complaints.duckdb not built")
def test_no_values_variant_on_the_real_store():
    from test_baseline_sha import BASELINE_SYSTEM_PROMPT_SHA256, BASELINE_TOOL_DESCRIPTION_SHA256, _sha

    from complaint_agent.tools.sql_description import build_sql_tool_description
    from complaint_agent.tools.sql_tool import MAX_ROWS
    kw = runner.variant_kwargs("no-values")
    try:
        assert kw["sql_description"] == build_sql_tool_description(kw["con"], max_rows=MAX_ROWS, list_values=False)
        assert _sha(kw["sql_description"]) != BASELINE_TOOL_DESCRIPTION_SHA256
        assert _sha(kw["system_prompt"]) != BASELINE_SYSTEM_PROMPT_SHA256
        assert "the values" not in kw["system_prompt"]
    finally:
        kw["con"].close()


# --------------------------------------------------------------------------- #
# run: the real loop on the scripted model
# --------------------------------------------------------------------------- #

def test_run_eval_end_to_end_with_the_fake_model(tmp_path):
    script = [sql_call("w1"), submit("w2", 1.0)]                                     # warm-up, not counted
    for k in (1, 2):
        script += [sql_call(f"a{k}", "SELECT 15.6 AS pct"), submit(f"b{k}", 15.6),    # C-004: correct
                   sql_call(f"c{k}", "SELECT 24.6 AS pct"), submit(f"d{k}", 15.6 if k == 2 else 24.6)]  # C-005: wrong in repeat 2
    questions_path = ROOT / "testset" / "candidates.jsonl"

    run_dirs = runner.run_eval(fake_agent(script), QUESTIONS, repeats=2, label="t", out_root=tmp_path,
                               base_stamp="20261116-000000", questions_path=questions_path)

    assert [d.name for d in run_dirs] == ["20261116-000000-t-r1-fake-model-default",
                                          "20261116-000000-t-r2-fake-model-default"]
    for d in run_dirs:
        traces = load_traces(d / "trace.jsonl")
        assert [t.qid for t in traces] == ["C-004", "C-005"] and {t.run_id for t in traces} == {d.name}
        manifest = json.loads((d / "manifest.json").read_text())
        assert manifest["qids"] == ["C-004", "C-005"] and manifest["finished_at"]
        assert manifest["config_variant"] == "full"          # the default
        assert manifest["questions_sha256"] == runner.sha256_file(questions_path)
        assert len((d / "timings.jsonl").read_text().splitlines()) == 2
    warmup = (tmp_path / "20261116-000000-t-report" / "warmup" / "trace.jsonl").read_text().splitlines()
    assert len(warmup) == 1 and json.loads(warmup[0])["qid"] is None                 # kept apart from the runs

    report, markdown = runner.write_report(run_dirs, QUESTIONS, PRICES, out_dir=tmp_path / "out")
    assert report["passed_per_repeat"] == [2, 1]
    assert report["runs"][1]["summary"]["failures_by_subtype"] == {"ungrounded": 1}   # 15.6 copied from the earlier turn; the only cell was 24.6
    assert report["stability"]["mixed"] == 1
    assert json.loads((tmp_path / "out" / "report.json").read_text())["passed_per_repeat"] == [2, 1]
    assert (tmp_path / "out" / "report.md").read_text().strip() == markdown.strip()

    with pytest.raises(FileExistsError):                                             # a run directory is never reused
        runner.run_eval(fake_agent([]), QUESTIONS, repeats=1, label="t", out_root=tmp_path,
                        base_stamp="20261116-000000", warmup=False)


def test_the_multi_turn_question_reaches_the_agent_with_its_context(tmp_path):
    seen = []
    agent = fake_agent([sql_call("a"), submit("b", 24.6)])
    original = agent.invoke
    agent.invoke = lambda **kw: (seen.append(kw), original(**kw))[1]
    runner.run_eval(agent, [q for q in QUESTIONS if q.id == "C-005"], repeats=1, out_root=tmp_path, warmup=False)
    assert [turn["role"] for turn in seen[0]["chat_hist"]] == ["user", "assistant"]
    assert set(seen[0]) == {"question", "stamp", "qid", "eval_mode", "chat_hist", "trace_path"}   # no gold fields

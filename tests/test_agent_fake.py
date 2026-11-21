"""Fake-model integration tests for the agent (project design §3).

They cover the branches a real model cannot be made to take on demand. The crash test is the
evidence for "a crashed question still writes its trace line", which the failure table relies on.
"""
import itertools
import json
import os
from pathlib import Path

from fake_model import fake_agent, sql_call, submit

from complaint_agent.eval.grade_statistic import grade_statistic
from complaint_agent.eval.testset_schema import load
from complaint_agent.eval.trace_schema import load_traces

ROOT = Path(__file__).resolve().parents[1]
C004 = next(q for q in load(ROOT / "testset" / "candidates.jsonl") if q.id == "C-004")   # gold 15.6


def run(script, tmp_path):
    """One question through invoke(); returns (returned record, the validated line on disk)."""
    record = fake_agent(script).invoke(question=C004.question, stamp="t1", qid="C-004", trace_path=tmp_path)
    lines = (tmp_path / "trace.jsonl").read_text().splitlines()
    assert len(lines) == 1, "exactly one trace line per question"
    assert json.loads(lines[0]) == record, "invoke() returns what it wrote"
    [trace] = load_traces(tmp_path / "trace.jsonl")
    return record, trace


def test_tracing_is_off_for_tests():
    assert os.environ["LANGSMITH_TRACING"] == "false"     # conftest.py; load_dotenv() must not undo it


def test_normal_run_writes_a_gradable_trace(tmp_path):
    record, trace = run([sql_call("c1"), submit("s1", 15.6)], tmp_path)

    assert record["run_id"] == "t1-fake-model-default"
    assert (trace.model, trace.reasoning_effort, trace.run_error) == ("fake-model", None, None)
    assert [s.kind for s in trace.steps] == ["llm", "tool", "llm"]
    assert trace.sql_steps()[0].args.query == "SELECT 15.6 AS pct"
    assert trace.sql_steps()[0].output.rows == [[15.6]]          # a JSON number, not a string
    assert trace.final_output.answer_value == 15.6
    assert grade_statistic(C004, trace).passed                   # agent -> trace file -> grader


def test_crash_still_writes_the_line_with_the_steps_so_far(tmp_path):
    def script():
        yield sql_call("c1")
        raise RuntimeError("model down")

    record, trace = run(script(), tmp_path)                      # invoke() must not raise

    assert record["run_error"] == "RuntimeError: model down"
    assert trace.final_output is None
    assert [s.kind for s in trace.steps] == ["llm", "tool"]      # what finished before the crash
    assert grade_statistic(C004, trace).failure_subtype == "runtime_error"


def test_iteration_cap_stops_a_model_that_never_submits(tmp_path):
    agent = fake_agent(sql_call(f"c{i}") for i in itertools.count())
    record = agent.invoke(question=C004.question, stamp="t1", qid="C-004", trace_path=tmp_path)
    [trace] = load_traces(tmp_path / "trace.jsonl")

    cap = agent.llm_call_cap
    assert record["run_error"] == f"max_iterations reached ({cap})"
    assert trace.final_output is None
    assert sum(s.kind == "llm" for s in trace.steps) == cap
    assert len(trace.sql_steps()) == cap - 1                     # the last requested call is not executed

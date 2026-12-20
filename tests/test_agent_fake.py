"""Fake-model integration tests for the agent (project design §3).

They cover the branches a real model cannot be made to take on demand. The crash test is the
evidence for "a crashed question still writes its trace line", which the failure table relies on.
"""
import itertools
import json
import os
from pathlib import Path

from langchain_core.messages import AIMessage

from fake_model import RAG_CHUNKS, RAG_TOOL, SQL_TOOL, fake_agent, rag_call, sql_call, submit

from complaint_agent.eval.grade_statistic import grade_statistic
from complaint_agent.eval.testset_schema import load
from complaint_agent.eval.trace_schema import RagStep, load_traces

ROOT = Path(__file__).resolve().parents[1]
_QUESTIONS = {q.id: q for q in load(ROOT / "testset" / "candidates.jsonl")}
C004 = _QUESTIONS["C-004"]   # gold 15.6
C002 = _QUESTIONS["C-002"]   # a content question; only its id and text are used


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


def test_parallel_sql_calls_in_one_turn_do_not_break_each_other(tmp_path):
    """ToolNode runs one turn's tool calls in a thread pool, all on the agent's single connection.

    Before each call got its own cursor, about 4 in 5 of these calls failed with "Attempting to
    execute an unsuccessful or closed pending query result" (2026-11-22, duckdb 1.5.6); 4 questions
    of a gpt-5.4-mini trial hit it on 2026-11-16. Queries stream enough rows to overlap.
    """
    n = 8
    queries = [f"SELECT i FROM range(200000) r(i) WHERE i % {k} = 0 ORDER BY i" for k in range(2, n + 2)]
    for rep in range(3):
        parallel = AIMessage(content="", tool_calls=[
            {"name": SQL_TOOL, "args": {"query": q}, "id": f"p{rep}-{k}"} for k, q in enumerate(queries)
        ])
        out = tmp_path / str(rep)
        fake_agent([parallel, submit(f"s{rep}")]).invoke(question=C004.question, stamp="t", qid="C-004", trace_path=out)
        [trace] = load_traces(out / "trace.jsonl")
        steps = trace.sql_steps()                       # completion order, not call order
        assert sorted(s.args.query for s in steps) == sorted(queries)
        assert [s.error for s in steps if s.error] == []
        for s in steps:
            k = int(s.args.query.split("% ")[1].split(" ")[0])
            assert s.output.rows[:3] == [[0], [k], [2 * k]]
            assert s.truncated



def test_rag_run_records_a_rag_step_without_narrative_text(tmp_path):
    """SQL looks up the full name -> RAG with that name -> answer citing a returned complaint.
    Wiring only: the RAG call reaches search() with the injected collection, its RagStep lands in the trace
    in call order, the model gets format_for_llm's output, and no narrative text is written to disk."""
    agent = fake_agent([
        sql_call("c1", "SELECT 'ACME BANK' AS company"),
        rag_call("r1", company="ACME BANK", k=2),
        submit("s1", answer_value=None, cited_ids=["1"]),
    ])
    record = agent.invoke(question=C002.question, stamp="t1", qid="C-002", trace_path=tmp_path)
    [trace] = load_traces(tmp_path / "trace.jsonl")

    assert record["run_error"] is None
    assert [(s.kind, getattr(s, "tool", None)) for s in trace.steps] == [
        ("llm", None), ("tool", "sql"), ("llm", None), ("tool", "rag"), ("llm", None)]
    rag = trace.steps[3]
    assert isinstance(rag, RagStep)
    # OTHER BANK's 3_0 scores highest but is filtered out; complaint 1 keeps its best chunk (1_0, not 1_1)
    assert (rag.query, rag.k, rag.filters_applied) == ("card locked while travelling abroad", 2, {"company": "ACME BANK"})
    assert (rag.n_eligible, rag.search_mode, rag.hnsw_short, rag.error) == (3, "exact", False, None)
    assert [(h.complaint_id, h.chunk_id) for h in rag.hits] == [("1", "1_0"), ("2", "2_0")]
    assert trace.final_output.claims[0].cited_ids == ["1"]

    on_disk = (tmp_path / "trace.jsonl").read_text()
    assert not [text for *_, text in RAG_CHUNKS if text in on_disk]

    # what the model saw after the RAG call: the formatted tool message (text yes, score no)
    [tool_msg] = [m for m in agent.llm.seen[2] if getattr(m, "name", None) == RAG_TOOL]
    assert json.loads(tool_msg.content) == {"hits": [
        {"complaint_id": "1", "company": "ACME BANK", "product": "Credit card", "text": "TEXT-1-0 card locked abroad"},
        {"complaint_id": "2", "company": "ACME BANK", "product": "Credit card", "text": "TEXT-2-0 card declined"},
    ]}


def test_rag_tool_is_bound_with_its_description_and_schema():
    """The RAG tool is registered under the agreed description and parameter schema (not their wording)."""
    from complaint_agent.tools.rag_description import RAG_DESCRIPTION
    from complaint_agent.tools.rag_tool import RagArgs

    agent = fake_agent([])
    rag = next(t for t in agent.tools if t.name == RAG_TOOL)
    assert rag.description == RAG_DESCRIPTION.strip()   # @tool strips the trailing newline
    assert rag.args_schema is RagArgs

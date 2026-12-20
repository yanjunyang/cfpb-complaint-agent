"""Spec for the content grader: grade_content(question, trace) -> GradeResult.

Rules: module docstring of src/complaint_agent/eval/grade_content.py (decided 2026-12-20, design §6).
Two parts:
  * EXPECTED: one fake trace per branch, built below on the real C-002 (one relevant id, 12513139)
    and C-003 (empty answer). Branches the real traces never took live only here.
  * EXPECTED_REPLAY: the 14 real C-002 / C-003 traces of runs/20261220-*-rag-trial (C-001 is
    composite, not this grader). Line numbers are 1-based in each trace.jsonl.
Only the decision logic and filters_cover() are tested (§8 test admission).
"""
from pathlib import Path

import pytest

from complaint_agent.eval.grade_content import filters_cover, grade_content
from complaint_agent.eval.testset_schema import Filters, load
from complaint_agent.eval.trace_schema import TraceRecord, load_traces

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = {q.id: q for q in load(ROOT / "testset" / "candidates.jsonl")}

SCOPE = {"product": "Credit card", "issue": "Trouble using your card", "state": "CA",
         "date_from": "2025-03-01", "date_to": "2025-03-31"}
IN_SCOPE = ["12513139", "12470121", "12733706", "12380833", "12584727", "12477294", "12535983"]
LLM = {"kind": "llm", "input_tokens": 3000, "output_tokens": 80, "latency_ms": 1500}


def rag(hits, filters=SCOPE, error=None):
    return {"kind": "tool", "tool": "rag", "query": "q", "k": 10, "filters_applied": filters,
            "n_eligible": None if error else len(hits), "search_mode": None if error else "exact",
            "hnsw_short": False, "error": error, "latency_ms": 40,
            "hits": [{"complaint_id": h, "chunk_id": f"{h}-0", "score": 0.5} for h in hits]}


SQL = {"kind": "tool", "tool": "sql", "args": {"query": "SELECT COUNT(*) FROM complaints"},
       "output": {"columns": ["n"], "rows": [[12]]}, "latency_ms": 3}


def trace(qid, steps, cites=None, refused=False, run_error=None):
    final = None if run_error else {
        "claims": [{"text": "...", "cited_ids": c} for c in (cites or [[]])],
        "answer_value": None, "refused": refused,
        "refusal_reason": "out_of_data_scope" if refused else None}
    return TraceRecord.model_validate({"run_id": "fake", "qid": qid, "model": "fake",
                                       "steps": [LLM, *steps, LLM], "final_output": final,
                                       "run_error": run_error})


WITHOUT_RELEVANT = [h for h in IN_SCOPE if h != "12513139"]

# name -> (trace, passed, failure_subtype, diagnostics that must hold)
EXPECTED = {
    "crash":                  (trace("C-002", [rag(IN_SCOPE)], run_error="RuntimeError: boom"),
                               False, "runtime_error", {}),
    "refused":                (trace("C-003", [rag(IN_SCOPE)], refused=True),
                               False, "over_refusal", {}),
    "no_tool":                (trace("C-003", []), False, "fabrication", {"n_rag_calls": 0}),
    "sql_only":               (trace("C-002", [SQL], [["12513139"]]), False, "tool_selection", {"n_sql_calls": 1}),
    "rag_all_errored":        (trace("C-002", [rag([], error="unknown company")]),
                               False, "tool_selection", {"n_rag_error": 1}),
    # cites the relevant id, but this run never retrieved it: rule 5 before anything else
    "cites_unretrieved":      (trace("C-002", [rag(WITHOUT_RELEVANT)], [["12513139"]]),
                               False, "citation_not_retrieved", {"cited_not_retrieved": ["12513139"]}),
    # no state filter, relevant id not among hits, cites a distractor
    "missing_filter":         (trace("C-002", [rag(WITHOUT_RELEVANT, {**SCOPE, "state": None})], [["12470121"]]),
                               False, "missing_filter", {"filters_ok": False}),
    # all filters right, relevant id not among hits (stands in for a ranking miss), cites nothing
    "retrieval_miss":         (trace("C-002", [rag(WITHOUT_RELEVANT)]),
                               False, "retrieval_miss", {"filters_ok": True, "relevant_retrieved": []}),
    "relevant_not_cited":     (trace("C-002", [rag(IN_SCOPE)], [["12470121"]]),
                               False, "relevant_not_cited", {"relevant_retrieved": ["12513139"]}),
    # lenient: a distractor next to the relevant id still passes, and is reported
    "pass_with_distractor":   (trace("C-002", [rag(IN_SCOPE)], [["12470121"], ["12513139"]]),
                               True, None, {"irrelevant_cited": ["12470121"], "distractor_cited": ["12470121"]}),
    # filters are not scored: the right citation without the state filter passes
    "pass_without_filter":    (trace("C-002", [rag(IN_SCOPE, {**SCOPE, "state": None})], [["12513139"]]),
                               True, None, {"filters_ok": False}),
    "empty_pass":             (trace("C-003", [rag(IN_SCOPE)]), True, None, {"n_cited": 0}),
    # strict on empty answers: a complaint cited as a counter-example fails
    "empty_cites_distractor": (trace("C-003", [rag(IN_SCOPE)], [["12470121"]]),
                               False, "irrelevant_citation", {"irrelevant_cited": ["12470121"]}),
}


@pytest.mark.parametrize("name", EXPECTED)
def test_branch(name):
    t, passed, subtype, diag = EXPECTED[name]
    r = grade_content(QUESTIONS[t.qid], t)
    assert (r.passed, r.failure_subtype) == (passed, subtype)
    for k, v in diag.items():
        assert r.diagnostics[k] == v, k


REQ = QUESTIONS["C-002"].required_filters

# applied filters -> covers REQ?
FILTERS_COVER = [
    (SCOPE, True),
    ({**SCOPE, "company": "SYNCHRONY FINANCIAL"}, True),              # extra filter
    ({**SCOPE, "date_from": "2025-03-10"}, True),                      # narrower range
    ({**SCOPE, "date_from": "2025-01-01"}, False),                     # wider range
    ({**SCOPE, "date_to": None}, False),                               # open-ended
    ({k: v for k, v in SCOPE.items() if k != "state"}, False),         # missing
    ({**SCOPE, "state": "NY"}, False),                                 # wrong value
]


@pytest.mark.parametrize("applied, covers", FILTERS_COVER)
def test_filters_cover(applied, covers):
    assert filters_cover(applied, REQ) is covers


# (run dir, line) -> (passed, failure_subtype, irrelevant_cited)
OLD = "20261220-194022-rag-trial", "20261220-194631-rag-trial"    # prompt before 2026-12-20 fix
NEW = "20261220-195415-rag-trial"
EXPECTED_REPLAY = {
    (OLD[0], 2): (True,  None,                  []),
    (OLD[0], 3): (False, "over_refusal",        []),
    (OLD[1], 2): (True,  None,                  ["12470121"]),
    (OLD[1], 3): (False, "over_refusal",        []),
    (OLD[1], 5): (True,  None,                  []),
    (OLD[1], 6): (False, "over_refusal",        []),   # no tool called, but refused comes first
    (OLD[1], 8): (True,  None,                  ["12470121"]),
    (OLD[1], 9): (False, "over_refusal",        []),
    (NEW, 2):    (True,  None,                  ["12470121"]),   # led with the distractor
    (NEW, 3):    (True,  None,                  []),
    (NEW, 5):    (True,  None,                  []),
    (NEW, 6):    (False, "irrelevant_citation", ["12470121"]),   # cited as a counter-example
    (NEW, 8):    (True,  None,                  ["12470121"]),   # led with the distractor
    (NEW, 9):    (True,  None,                  []),
}


def _replay_traces():
    out = {}
    for d in (*OLD, NEW):
        for n, t in enumerate(load_traces(ROOT / "runs" / d / "trace.jsonl"), 1):
            if QUESTIONS[t.qid].type == "content":
                out[(d, n)] = t
    return out


REPLAY = _replay_traces()


def test_replay_covers_every_content_trace():
    assert set(REPLAY) == set(EXPECTED_REPLAY)


@pytest.mark.parametrize("key", EXPECTED_REPLAY)
def test_replay(key):
    passed, subtype, irrelevant = EXPECTED_REPLAY[key]
    t = REPLAY[key]
    r = grade_content(QUESTIONS[t.qid], t)
    assert (r.passed, r.failure_subtype, r.diagnostics["irrelevant_cited"]) == (passed, subtype, irrelevant)

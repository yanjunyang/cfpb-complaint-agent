"""Spec for the content grader: grade_content(question, trace) -> GradeResult.

Rules: module docstring of src/complaint_agent/eval/grade_content.py (decided 2026-12-20, revised 2026-12-26, design §6).
Two parts:
  * EXPECTED: fake traces covering every branch, built below on three real questions: C-002 (needs 1
    citation, one relevant id 12513139), C-003 (empty answer) and C-078 (needs 2 citations, two relevant
    ids: checks that one is not enough). Branches the real traces never took live only here.
  * EXPECTED_REPLAY: the 14 real C-002 / C-003 traces of runs/20261220-*-rag-trial (C-001 is
    composite, not this grader), and the six empty-answer questions of the 20261226 layer-2 trial.
    Line numbers are 1-based in each trace.jsonl.
  * SAYS_NONE_FOUND: wordings that are in no committed trace, among them two real wrong "Yes" answers.
Only the decision logic, filters_cover() and says_none_found() are tested (§8 test admission).
"""
from itertools import zip_longest
from pathlib import Path

import pytest

from complaint_agent.eval.grade_content import filters_cover, grade_content, says_none_found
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

SQL_IDS = {**SQL, "output": {"columns": ["complaint_id"], "rows": [["12513139"]]}}


NONE = "I found no narrative saying this."
YES = "Yes. One consumer said this."


def trace(qid, steps, cites=None, refused=False, run_error=None, texts=("...",)):
    final = None if run_error else {
        "claims": [{"text": t, "cited_ids": c} for t, c in zip_longest(texts, cites or [[]], fillvalue="...")],
        "answer_value": None, "refused": refused,
        "refusal_reason": "out_of_data_scope" if refused else None}
    return TraceRecord.model_validate({"run_id": "fake", "qid": qid, "model": "fake",
                                       "steps": [LLM, *steps, LLM], "final_output": final,
                                       "run_error": run_error})


_F078 = QUESTIONS["C-078"].required_filters.model_dump(mode="json", exclude_none=True)
_D078 = _F078.pop("date_received")
SCOPE_078 = {**_F078, "date_from": _D078[0], "date_to": _D078[1]}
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
                               False, "rag_execution", {"n_rag_calls": 1, "n_rag_error": 1}),
    # empty answer after RAG only errored: must not reach "cites nothing -> pass"
    "empty_rag_all_errored":  (trace("C-003", [rag([], error="unknown company")]),
                               False, "rag_execution", {"n_cited": 0}),
    # one error, then a good call: the error does not matter
    "rag_error_then_ok":      (trace("C-002", [rag([], error="unknown company"), rag(IN_SCOPE)], [["12513139"]]),
                               True, None, {"n_rag_error": 1}),
    # cites the relevant id, but no RAG call of this run returned it (rule 6)
    "cites_unretrieved":      (trace("C-002", [rag(WITHOUT_RELEVANT)], [["12513139"]]),
                               False, "ungrounded_citation", {"cited_not_retrieved": ["12513139"], "cited_from_sql": []}),
    # same, but the id was copied from a SQL result: the agent never read the narrative
    "cites_id_from_sql":      (trace("C-002", [SQL_IDS, rag(WITHOUT_RELEVANT)], [["12513139"]]),
                               False, "ungrounded_citation", {"cited_from_sql": ["12513139"]}),
    # same as retrieval_miss below, except that the RAG call has no state filter
    "missing_filter":         (trace("C-002", [rag(WITHOUT_RELEVANT, {**SCOPE, "state": None})]),
                               False, "missing_filter", {"filters_ok": False, "relevant_retrieved": []}),
    # all filters right, relevant id not among hits (stands in for a ranking miss), cites nothing
    "retrieval_miss":         (trace("C-002", [rag(WITHOUT_RELEVANT)]),
                               False, "retrieval_miss", {"filters_ok": True, "relevant_retrieved": []}),
    "relevant_not_cited":     (trace("C-002", [rag(IN_SCOPE)], [["12470121"]]),
                               False, "relevant_not_cited", {"relevant_retrieved": ["12513139"]}),
    # no state filter, but RAG returned the relevant id anyway: the filter is not the cause (8a before 8b)
    "not_cited_no_filter":    (trace("C-002", [rag(IN_SCOPE, {**SCOPE, "state": None})], [["12470121"]]),
                               False, "relevant_not_cited", {"filters_ok": False}),
    # lenient: a distractor next to the relevant id still passes, and is reported
    "pass_with_distractor":   (trace("C-002", [rag(IN_SCOPE)], [["12470121"], ["12513139"]]),
                               True, None, {"irrelevant_cited": ["12470121"], "distractor_cited": ["12470121"]}),
    # filters are not scored: the right citation without the state filter passes
    "pass_without_filter":    (trace("C-002", [rag(IN_SCOPE, {**SCOPE, "state": None})], [["12513139"]]),
                               True, None, {"filters_ok": False}),
    # C-078 needs 2 citations and has 2 relevant ids: one is not enough
    "one_of_two_cited":       (trace("C-078", [rag(["14478843", "14712668"], SCOPE_078)], [["14478843"]]),
                               False, "relevant_not_cited", {"relevant_cited": ["14478843"]}),
    "one_of_two_returned":    (trace("C-078", [rag(["14478843"], SCOPE_078)], [["14478843"]]),
                               False, "retrieval_miss", {"filters_ok": True}),
    "empty_pass":             (trace("C-003", [rag(IN_SCOPE)], texts=[NONE]), True, None, {"n_cited": 0}),
    # says none found and cites the near miss it ruled out: right, the citation is a diagnostic
    "empty_none_with_cite":   (trace("C-003", [rag(IN_SCOPE)], [["12470121"]], texts=[NONE]),
                               True, None, {"distractor_cited": ["12470121"]}),
    # takes a near miss for a match
    "empty_yes":              (trace("C-003", [rag(IN_SCOPE)], [["12470121"]], texts=[YES]),
                               False, "false_yes", {"says_none_found": False}),
    # cites nothing, but does not say that none was found either
    "empty_not_stated":       (trace("C-003", [rag(IN_SCOPE)]), False, "false_yes", {"n_cited": 0}),
    # rule 6 comes first, also for an answer that says none found
    "empty_cites_unretrieved": (trace("C-003", [rag(IN_SCOPE)], [["999"]], texts=[NONE]),
                               False, "ungrounded_citation", {}),
}


@pytest.mark.parametrize("name", EXPECTED)
def test_branch(name):
    t, passed, subtype, diag = EXPECTED[name]
    r = grade_content(QUESTIONS[t.qid], t)
    assert (r.passed, r.failure_subtype) == (passed, subtype)
    for k, v in diag.items():
        assert r.diagnostics[k] == v, k


REQ = QUESTIONS["C-002"].required_filters                                # March 2025
REQ_2025 = Filters(date_received=("2025-01-01", "2025-12-31"))           # starts where the data starts

# applied filters, required filters -> covered?
FILTERS_COVER = [
    (SCOPE, REQ, True),
    ({**SCOPE, "company": "SYNCHRONY FINANCIAL"}, REQ, True),              # extra filter
    ({**SCOPE, "date_from": "2025-03-10"}, REQ, True),                      # narrower range
    ({**SCOPE, "date_from": "2025-01-01"}, REQ, False),                     # wider range
    ({**SCOPE, "date_to": None}, REQ, False),                          # no upper bound: lets in later months
    ({"date_to": "2025-12-31"}, REQ_2025, True),                       # no lower bound, but the data starts there
    ({"date_from": "2025-01-01"}, REQ_2025, False),                    # no upper bound: lets in 2026
    ({k: v for k, v in SCOPE.items() if k != "state"}, REQ, False),         # missing
    ({**SCOPE, "state": "NY"}, REQ, False),                                 # wrong value
]


@pytest.mark.parametrize("applied, required, covers", FILTERS_COVER)
def test_filters_cover(applied, required, covers):
    assert filters_cover(applied, required) is covers


# claims -> says none found? The first two are the wrong answers of the 2026-11-17 gpt-5.4-mini trial, shortened.
SAYS_NONE_FOUND = [
    (["Yes. At least one consumer said an ATM kept their card; the ATM said it couldn't read the card."], False),   # C-075
    (["There were complaints on this sub-issue.", "Yes. At least one consumer said Citi lowered their credit "
      "limit after a payment; others said they had not missed payments."], False),                                  # C-079
    (["There were 6 complaints to review.", "Among the reviewed narratives, I found no consumer saying this."], True),
    (["Yes. One consumer said this.", "I did not find a second example."], False),
    (["The available narratives did not say this."], True),
    ([], False),
]


@pytest.mark.parametrize("texts, expected", SAYS_NONE_FOUND)
def test_says_none_found(texts, expected):
    t = trace("C-003", [rag(IN_SCOPE)], cites=[[] for _ in texts], texts=texts)
    t.final_output.claims = t.final_output.claims[:len(texts)]
    assert says_none_found(t) is expected


# (run dir, line) -> (passed, failure_subtype, irrelevant_cited)
OLD = "20261220-194022-rag-trial", "20261220-194631-rag-trial"    # prompt before 2026-12-20 fix
NEW = "20261220-195415-rag-trial"
L2 = "20261226-014218-l2-trial-content-r1-gpt-6.1-terra-low"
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
    (NEW, 6):    (True,  None,                  ["12470121"]),   # says none found, cites a counter-example
    (NEW, 8):    (True,  None,                  ["12470121"]),   # led with the distractor
    (NEW, 9):    (True,  None,                  []),
    # empty-answer questions of the layer-2 trial: C-003, C-075, C-077, C-079, C-083, C-085
    (L2, 2):     (True,  None,                  []),
    (L2, 4):     (True,  None,                  ["18748535"]),
    (L2, 6):     (True,  None,                  ["11380852", "11558325", "11930343", "12549688", "16786745", "18254628"]),
    (L2, 8):     (True,  None,                  []),
    (L2, 12):    (True,  None,                  ["21910103", "22376292"]),
    (L2, 14):    (True,  None,                  ["22118093", "22238687", "22372834"]),
}


def _replay_traces():
    out = {}
    for d in (*OLD, NEW, L2):
        for n, t in enumerate(load_traces(ROOT / "runs" / d / "trace.jsonl"), 1):
            if QUESTIONS[t.qid].type == "content":
                out[(d, n)] = t
    return out


REPLAY = _replay_traces()


@pytest.mark.parametrize("key", EXPECTED_REPLAY)
def test_replay(key):
    passed, subtype, irrelevant = EXPECTED_REPLAY[key]
    t = REPLAY[key]
    r = grade_content(QUESTIONS[t.qid], t)
    assert (r.passed, r.failure_subtype, r.diagnostics["irrelevant_cited"]) == (passed, subtype, irrelevant)

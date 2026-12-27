"""Spec for the composite grader: grade_composite(question, trace) -> GradeResult. Review EXPECTED first.

Rules: module docstring of src/complaint_agent/eval/grade_composite.py (decided 2026-12-26, revised 2026-12-27, design §6).
  * EXPECTED: fake traces on four real questions, one difference per case:
      C-094  sql_to_rag        which company has the most ATM / debit card complaints -> Wells Fargo, 1 example
      C-093  sql_to_rag        the top two companies -> Chase and Citibank, 1 example each
      C-108  parallel_compare  Chase 23 against Bank of America 10, 1 example each
      C-098  rag_to_sql        the company behind Cash App -> Block, 3575 complaints
  * EXPECTED_REPLAY: the 15 real traces of the 2026-12-26 trial, each run once.
"""
from pathlib import Path

import pytest

from complaint_agent.eval.grade_composite import composite_diagnostics, grade_composite, names_entity
from complaint_agent.eval.testset_schema import load
from complaint_agent.eval.trace_schema import TraceRecord, load_traces

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = {q.id: q for q in load(ROOT / "testset" / "candidates.jsonl")}
LLM = {"kind": "llm", "input_tokens": 3000, "output_tokens": 80, "latency_ms": 1500}

WF, CHIME = "WELLS FARGO & COMPANY", "Chime Financial Inc"
CHASE, BOFA, CITI = "JPMORGAN CHASE & CO.", "BANK OF AMERICA, NATIONAL ASSOCIATION", "CITIBANK, N.A."
BLOCK = "Block, Inc."
# complaint id -> company, instead of DuckDB (CI has no store)
COMPANY = {"17571646": BLOCK, "900": WF, "19223251": "Army and Air Force Exchange Service",
           "14455036": "Comerica", "20108372": "SYNCHRONY FINANCIAL"}


def sql(query, rows, truncated=False, error=None):
    return {"kind": "tool", "tool": "sql", "args": {"query": query}, "latency_ms": 3, "error": error, "truncated": truncated,
            "output": None if error else {"columns": [f"c{i}" for i in range(len(rows[0]) if rows else 1)], "rows": rows}}


def rag(qid, entity, hits, error=None, **changes):
    """One RAG call with every required filter of the question, plus the entity if one is given."""
    q = QUESTIONS[qid]
    f = q.required_filters_step2.model_dump(mode="json", exclude_none=True)
    lo, hi = f.pop("date_received")
    f = {**f, "date_from": lo, "date_to": hi, **({q.entity_field: entity} if entity else {}), **changes}
    return {"kind": "tool", "tool": "rag", "query": "q", "k": 10, "filters_applied": f,
            "n_eligible": None if error else len(hits), "search_mode": None if error else "exact",
            "hnsw_short": False, "error": error, "latency_ms": 40,
            "hits": [{"complaint_id": h, "chunk_id": f"{h}-0", "score": 0.5} for h in hits]}


def trace(qid, steps, cites=(), text="...", value=None, refused=False, run_error=None):
    final = None if run_error else {
        "claims": [{"text": text, "cited_ids": list(cites)}], "answer_value": value, "refused": refused,
        "refusal_reason": "out_of_data_scope" if refused else None}
    return TraceRecord.model_validate({"run_id": "fake", "qid": qid, "model": "fake", "steps": [LLM, *steps, LLM],
                                       "final_output": final, "run_error": run_error})


# --- C-094: relevant 18086069; 16892613 is labelled not relevant; 900 is in no pool -------------------------
COUNT = "SELECT company, COUNT(*) AS n FROM complaints WHERE sub_issue = 'x' GROUP BY company ORDER BY n DESC"
RANKING = sql(COUNT, [[WF, 442], [CHIME, 433]])
LOOKUP = sql("SELECT company, COUNT(*) FROM complaints WHERE company ILIKE '%wells fargo%' GROUP BY company", [[WF, 20399]])
WF_RAG, REL = rag("C-094", WF, ["18086069", "16892613", "900"]), ["18086069"]
WF_MISS = ["16892613"]

# --- C-093: Chase 20013003, Citibank 19980318 ----------------------------------------------------------------
TOP2 = sql(COUNT, [[CHASE, 41], [CITI, 36]])
CHASE_093, CITI_093 = rag("C-093", CHASE, ["20013003"]), rag("C-093", CITI, ["19980318"])

# --- C-108: Chase 14036853 and 14243392, Bank of America 13930583 -------------------------------------------
SIDES = sql("SELECT company, COUNT(*) FROM complaints WHERE company IN ('a', 'b') GROUP BY company", [[CHASE, 23], [BOFA, 10]])
SIDES_BAD = sql("SELECT company, COUNT(*) FROM complaints WHERE has_narrative GROUP BY company", [[CHASE, 12], [BOFA, 6]])
CHASE_108, BOFA_108 = rag("C-108", CHASE, ["14036853", "14243392"]), rag("C-108", BOFA, ["13930583"])
BOTH_108, SAYS = ["14036853", "13930583"], "Chase received 23 complaints; Bank of America received 10."

# --- C-098: Block, 3575 --------------------------------------------------------------------------------------
GUESS = sql("SELECT company, COUNT(*) FROM complaints WHERE company ILIKE '%block%' GROUP BY company", [[BLOCK, 7097]])
FINAL = sql("SELECT COUNT(*) FROM complaints WHERE company = 'Block, Inc.'", [[3575]])
CASH_APP, CASH_APP_IN_BLOCK = rag("C-098", None, ["17571646"]), rag("C-098", BLOCK, ["17571646"])
FEES_IN_BLOCK = {**CASH_APP_IN_BLOCK, "query": "overdraft fees"}

# name -> (trace, passed, failure_subtype)
EXPECTED = {
    # every pattern
    "crash":                (trace("C-094", [RANKING], run_error="RuntimeError: boom"), False, "runtime_error"),
    "refused":              (trace("C-094", [RANKING, WF_RAG], refused=True), False, "over_refusal"),
    "no_tool":              (trace("C-094", []), False, "fabrication"),
    "never_sql":            (trace("C-094", [WF_RAG], REL), False, "tool_selection"),
    "never_rag":            (trace("C-094", [RANKING]), False, "tool_selection"),
    "sql_all_errored":      (trace("C-094", [sql("x", [], error="bad"), WF_RAG], REL), False, "sql_execution"),
    "rag_all_errored":      (trace("C-094", [RANKING, rag("C-094", "Wells", [], error="unknown company")]), False, "rag_execution"),

    # sql_to_rag: is the company the result of a count?
    "s2r_name_and_count":   (trace("C-094", [RANKING, WF_RAG], REL), True, None),
    "s2r_name_and_rank":    (trace("C-094", [sql("SELECT company, RANK() OVER (ORDER BY COUNT(*) DESC) FROM complaints GROUP BY company",
                                                 [[WF, 1], [CHIME, 2]]), WF_RAG], REL), True, None),
    "s2r_name_only":        (trace("C-094", [sql("SELECT company FROM complaints GROUP BY company ORDER BY COUNT(*) DESC LIMIT 1",
                                                 [[WF]]), WF_RAG], REL), True, None),
    "s2r_subquery":         (trace("C-094", [sql("SELECT DISTINCT company FROM complaints WHERE company = (SELECT company FROM "
                                                 "complaints GROUP BY company ORDER BY COUNT(*) DESC LIMIT 1)", [[WF]]), WF_RAG], REL),
                             True, None),
    "s2r_guess_then_lookup": (trace("C-094", [LOOKUP, WF_RAG], REL), False, "entity_unsupported"),
    "s2r_listed_not_counted": (trace("C-094", [sql("SELECT DISTINCT company FROM complaints", [[CHIME], [WF]]), WF_RAG], REL),
                             False, "entity_unsupported"),
    # guessed, retrieved, then the count confirmed it: the order does not matter (YJ 2026-12-27)
    "s2r_counted_later":    (trace("C-094", [LOOKUP, WF_RAG, RANKING], REL), True, None),

    # sql_to_rag: citations
    "s2r_no_company_filter": (trace("C-094", [RANKING, rag("C-094", None, ["18086069"])], REL), True, None),
    "s2r_no_filter_no_hit": (trace("C-094", [RANKING, rag("C-094", None, WF_MISS)], WF_MISS), False, "missing_filter"),
    "s2r_wrong_company":    (trace("C-094", [RANKING, rag("C-094", CHIME, ["901"])], ["901"]), False, "missing_filter"),
    "s2r_not_returned":     (trace("C-094", [RANKING, rag("C-094", WF, WF_MISS)], WF_MISS), False, "retrieval_miss"),
    "s2r_not_cited":        (trace("C-094", [RANKING, WF_RAG], WF_MISS), False, "relevant_not_cited"),
    "s2r_extra_citations":  (trace("C-094", [RANKING, WF_RAG], [*REL, *WF_MISS, "900"]), True, None),
    "s2r_cites_unreturned": (trace("C-094", [RANKING, rag("C-094", WF, WF_MISS)], REL), False, "ungrounded_citation"),
    "s2r_two_companies":    (trace("C-093", [TOP2, CHASE_093, CITI_093], ["20013003", "19980318"]), True, None),
    "s2r_one_of_two":       (trace("C-093", [TOP2, CHASE_093, CITI_093], ["20013003"]), False, "relevant_not_cited"),
    # Chase: returned, not cited (8). Citibank: never searched (5). The smaller number is the label
    "s2r_two_failures":     (trace("C-093", [TOP2, CHASE_093]), False, "missing_filter"),

    # parallel_compare: both counts in the text, then the citations
    "cmp_pass":             (trace("C-108", [SIDES, CHASE_108, BOFA_108], BOTH_108, SAYS), True, None),
    "cmp_count_missing":    (trace("C-108", [SIDES, CHASE_108, BOFA_108], BOTH_108, "Chase received 23, more than Bank of America."),
                             False, "value_not_reported"),
    "cmp_wrong_count":      (trace("C-108", [SIDES_BAD, CHASE_108, BOFA_108], BOTH_108, "Chase received 12; Bank of America 6."),
                             False, "sql_semantic"),
    "cmp_truncated":        (trace("C-108", [{**SIDES_BAD, "truncated": True}, CHASE_108, BOFA_108], BOTH_108, "12 and 6."),
                             False, "sql_truncated"),
    # decided by YJ 2026-12-26: the text is enough, the counts need not be in a SQL result
    "cmp_right_without_sql": (trace("C-108", [SIDES_BAD, CHASE_108, BOFA_108], BOTH_108, SAYS), True, None),
    "cmp_same_bank_twice":  (trace("C-108", [SIDES, CHASE_108, BOFA_108], ["14036853", "14243392"], SAYS), False, "relevant_not_cited"),

    # rag_to_sql: the number, then where the company comes from
    "r2s_pass":             (trace("C-098", [CASH_APP, FINAL], value=3575.0), True, None),
    "r2s_guess_then_check": (trace("C-098", [GUESS, CASH_APP_IN_BLOCK, FINAL], value=3575.0), True, None),
    "r2s_from_memory":      (trace("C-098", [GUESS, FINAL], value=3575.0), False, "tool_selection"),
    "r2s_not_in_hits":      (trace("C-098", [rag("C-098", None, ["900"]), FINAL], value=3575.0), False, "entity_unsupported"),
    # counts first, confirms in the narratives afterwards: the order does not matter (YJ 2026-12-26)
    "r2s_count_then_check": (trace("C-098", [GUESS, FINAL, CASH_APP_IN_BLOCK], value=3575.0), True, None),
    # the search has nothing to do with Cash App: passes, but surface_name_in_query is False (YJ 2026-12-26)
    "r2s_unrelated_search": (trace("C-098", [GUESS, FINAL, FEES_IN_BLOCK], value=3575.0), True, None),
    # number and company right, but the cited complaint was never returned (YJ 2026-12-27)
    "r2s_cites_unreturned": (trace("C-098", [CASH_APP, FINAL], ["900"], value=3575.0), False, "ungrounded_citation"),
    "r2s_wrong_number":     (trace("C-098", [CASH_APP, sql("SELECT COUNT(*) FROM complaints", [[4105]])], value=4105.0),
                             False, "sql_semantic"),
}


@pytest.mark.parametrize("name", EXPECTED)
def test_branch(name):
    t, passed, subtype = EXPECTED[name]
    r = grade_composite(QUESTIONS[t.qid], t, lambda cid, field: COMPANY.get(cid))
    assert (r.passed, r.failure_subtype) == (passed, subtype)


def test_extra_citations_are_split_into_labelled_and_unlabelled():
    t = EXPECTED["s2r_extra_citations"][0]
    d = grade_composite(QUESTIONS["C-094"], t).diagnostics
    assert (d["cited_labelled_irrelevant"], d["cited_unlabelled"]) == (["16892613"], ["900"])


@pytest.mark.parametrize("rag_call, expected", [
    (FEES_IN_BLOCK, False),
    ({**CASH_APP_IN_BLOCK, "query": "cashapp account"}, True),            # case and spaces ignored
    ({**rag("C-098", None, ["900"]), "query": "Cash App"}, False),        # the name, but no Block complaint returned
])
def test_surface_name_in_query(rag_call, expected):
    t = trace("C-098", [GUESS, FINAL, rag_call], value=3575.0)
    d = composite_diagnostics(QUESTIONS["C-098"], t, lambda cid, field: COMPANY.get(cid))
    assert d["surface_name_in_query"] is expected


# SQL, field -> does the agent name the entity itself?
NAMES_ENTITY = [
    ("... WHERE company = 'WELLS FARGO & COMPANY'", "company", True),
    ("... WHERE LOWER(company) LIKE '%wells%'", "company", True),
    ("... WHERE company IN ('A', 'B')", "company", True),
    ("... WHERE company IN (SELECT company FROM top)", "company", False),
    ("... FROM a JOIN b ON a.company = b.company", "company", False),
    ("... WHERE company = 'T' AND sub_issue <> 'Deposits and withdrawals'", "sub_issue", False),   # C-096
    ("... WHERE sub_issue = 'x'", "issue", False),
]


@pytest.mark.parametrize("query, field, expected", NAMES_ENTITY)
def test_names_entity(query, field, expected):
    assert names_entity(query, field) is expected


# question -> failure_subtype (None = passes)
EXPECTED_REPLAY = {
    "C-001": None, "C-093": None, "C-094": None, "C-095": None, "C-096": None, "C-097": None,   # sql_to_rag
    "C-108": None, "C-109": None, "C-110": None, "C-111": None,                                # parallel_compare
    "C-098": None,              # guessed Block, then searched "Cash App" within Block
    "C-099": None, "C-100": None, "C-102": None,                                                # rag_to_sql
    "C-101": "tool_selection",  # wrote "early warning" from memory, never searched the narratives
}
REPLAY = {t.qid: t for t in load_traces(ROOT / "runs" / "20261226-014741-rag-trial" / "trace.jsonl")}


@pytest.mark.parametrize("qid", EXPECTED_REPLAY)
def test_replay(qid):
    r = grade_composite(QUESTIONS[qid], REPLAY[qid], lambda cid, field: COMPANY.get(cid))
    assert r.failure_subtype == EXPECTED_REPLAY[qid]

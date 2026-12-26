"""Grade one content question from its trace. Pure code, no LLM (project design §6).

    grade_content(question, trace) -> GradeResult(passed, failure_category, failure_subtype, diagnostics)

Terms: "returned" = the complaint is a hit of a successful RAG call of this run, so the agent saw it.
"Cited" = the id is in final_output.claims[].cited_ids. "Relevant" = the id is in q.relevant_ids.

Rules decided 2026-12-20, revised 2026-12-25 and 2026-12-26 (YJ). First match wins:
  1. the run has run_error, or no final output                      -> runtime_error            (category 1)
  2. the final output has refused = true                            -> over_refusal             (category 3)
  3. the agent called no tool                                       -> fabrication              (category 9)
  4. the agent called tools, but never RAG                          -> tool_selection           (category 4)
  5. the agent called RAG, and every RAG call errored               -> rag_execution            (category 6)
  6. the final output cites an id that no RAG call returned         -> ungrounded_citation      (category 8)
  7. min_citations = 0 ("none in this scope"):
     a. the claims do not say that none was found, or one says "Yes" -> false_yes               (category 8)
     b. the claims say that none was found                          -> pass, whatever is cited
  8. the final output cites fewer than min_citations relevant complaints (cited ids outside
     q.relevant_ids do not count, however many there are):
     a. RAG returned at least min_citations relevant complaints     -> relevant_not_cited       (category 8)
     b. RAG returned fewer than min_citations relevant complaints, and every RAG call had at least
        one required filter missing or wrong                        -> missing_filter           (category 5)
     c. RAG returned fewer than min_citations relevant complaints, although at least one RAG call
        had every required filter right                             -> retrieval_miss           (category 7)
  9. the final output cites at least min_citations relevant ones    -> pass

  * 8a comes before 8b: a missing filter is not the cause when RAG returned the relevant complaints anyway
    (same reasoning as sql_truncated in grade_statistic). 8b is an inference: it does not prove that
    the filter would have brought the complaint back.
  * Lenient on extras: citing complaints outside the relevant set does not fail a min_citations >= 1
    question (YJ 2026-12-20). They are recorded as diagnostics (irrelevant_cited, distractor_cited),
    so "led with a distractor" shows up in the report, not in the 0/1.
  * Rule 7 reads the claims text (says_none_found), the one exception to "structured fields only": no
    output field says "none found". Until 2026-12-26 it failed any citation, which failed 6 of 10 right
    answers: the output schema asks the agent to cite the complaints a statement relies on, so it cites
    the near misses it ruled out. The phrase list was written on 12 real answers and is not extended for
    single questions after the baseline; a judge or an output field replaces it if it misfires often.
  * Filters are not scored. They only label a failure (8b) and are reported as filters_ok. A cited
    complaint outside required_filters is therefore not caught either (only relevant ids are in scope).
  * summary questions use the same rules (no completeness check).
  * Rule 6 is synthesis_error, not fabrication: tools were called, and it mirrors "ungrounded" in
    grade_statistic (the answer is in no tool output). cited_from_sql tells an id copied from a SQL
    result, whose narrative the agent never read, from an invented one.
  * Not covered yet (no trace has shown it): a tool-level short result (hnsw_short, fewer hits than
    min(n_eligible, k)) is not separated from retrieval_miss.
  * Labels come from the test set: a citation outside a pooled (not gold_is_complete) relevant set
    counts as not relevant (design §5, "not in the pool = not relevant").
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from complaint_agent.eval.grade_statistic import GradeResult, sql_stats
from complaint_agent.eval.testset_schema import WINDOW_END, WINDOW_START, ContentQuestion, Filters
from complaint_agent.eval.trace_schema import TraceRecord


# --------------------------------------------------------------------------- #
# Helpers (Claude). Facts about the trace; no pass/fail decisions here.
# --------------------------------------------------------------------------- #

def cited_ids(trace: TraceRecord) -> set[str]:
    """Distinct complaint ids cited anywhere in the final answer (empty if there is none)."""
    if trace.final_output is None:
        return set()
    return {i for c in trace.final_output.claims for i in c.cited_ids}


def retrieved_ids(trace: TraceRecord) -> set[str]:
    """Distinct complaint ids returned by any successful RAG call of this run."""
    return {h.complaint_id for s in trace.rag_steps(ok_only=True) for h in s.hits}


NONE_FOUND = re.compile(r"\b(?:did not|didn['’]t|could not|cannot) (?:find|identify|verify|say)\b|\bfound no\b|\bnone of\b", re.I)
SAYS_YES = re.compile(r"\s*yes\b", re.I)


def says_none_found(trace: TraceRecord) -> bool:
    """True if some claim says nothing was found and no claim starts with "Yes" ("Yes. One consumer
    said ..." + "I did not find a second example" is a yes). Only for min_citations = 0 questions."""
    texts = [c.text for c in trace.final_output.claims] if trace.final_output else []
    return any(NONE_FOUND.search(t) for t in texts) and not any(SAYS_YES.match(t) for t in texts)


def filters_cover(applied: dict[str, Any], required: Filters) -> bool:
    """True if one RAG call's filters_applied carries every required filter.

    Categorical fields: equal values. Extra filters (e.g. company) are fine.
    Dates: the call's range must lie inside the required one (narrower is fine, wider is a missing
    filter). date_from and date_to are optional for the agent; a bound it left out counts as the edge
    of the data, so "2025" asked as date_to = 2025-12-31 alone is covered.
    """
    for field in ("product", "sub_product", "issue", "sub_issue", "company", "state"):
        want = getattr(required, field)
        if want is not None and applied.get(field) != want:
            return False
    if required.date_received is not None:
        lo, hi = required.date_received
        got_from = date.fromisoformat(applied.get("date_from") or WINDOW_START.isoformat())
        got_to = date.fromisoformat(applied.get("date_to") or WINDOW_END.isoformat())
        if got_from < lo or got_to > hi:
            return False
    return True


def content_diagnostics(q: ContentQuestion, trace: TraceRecord) -> dict[str, Any]:
    """Everything the decision tree needs, plus trajectory diagnostics. Never decides pass/fail."""
    cited, retrieved, relevant = cited_ids(trace), retrieved_ids(trace), set(q.relevant_ids)
    sql_cells = {str(v) for s in trace.sql_steps() if s.output is not None for row in s.output.rows for v in row}
    return {
        **sql_stats(trace),                       # same keys as the other graders: the report pools them
        "n_rag_calls": len(trace.rag_steps()),
        "n_rag_error": len(trace.rag_steps()) - len(trace.rag_steps(ok_only=True)),
        "filters_ok": any(filters_cover(s.filters_applied, q.required_filters) for s in trace.rag_steps(ok_only=True)),
        "n_cited": len(cited),
        "cited_not_retrieved": sorted(cited - retrieved),
        "cited_from_sql": sorted((cited - retrieved) & sql_cells),
        "relevant_cited": sorted(cited & relevant),
        "relevant_retrieved": sorted(retrieved & relevant),
        "irrelevant_cited": sorted(cited - relevant),
        "distractor_cited": sorted(cited & set(q.known_distractor_ids)),
        "says_none_found": says_none_found(trace) if q.min_citations == 0 else None,
    }


# --------------------------------------------------------------------------- #
# Decision tree (YJ writes; design §8). Rules 1-9 in the module docstring.
# --------------------------------------------------------------------------- #

def grade_content(q: ContentQuestion, trace: TraceRecord) -> GradeResult:
    """Grade one content question. Return GradeResult.ok(...) or GradeResult.fail(qid, subtype, diag)."""
    diag = content_diagnostics(q, trace)
    # Available: trace.run_error, trace.final_output (.refused), trace.tool_steps(), q.min_citations,
    # diag["n_rag_calls"], diag["n_rag_error"], diag["filters_ok"], diag["cited_not_retrieved"],
    # diag["says_none_found"], diag["relevant_cited"], diag["relevant_retrieved"].
    
    if trace.run_error or trace.final_output is None:
        return GradeResult.fail(qid=trace.qid, subtype="runtime_error", diagnostics=diag)
    elif trace.final_output.refused:
        return GradeResult.fail(qid=trace.qid, subtype="over_refusal", diagnostics=diag)
    elif not trace.tool_steps():
        return GradeResult.fail(qid=trace.qid, subtype="fabrication", diagnostics=diag)
    elif diag["n_rag_calls"] == 0:
        return GradeResult.fail(qid=trace.qid, subtype="tool_selection", diagnostics=diag)
    elif diag["n_rag_calls"] == diag["n_rag_error"]:
        return GradeResult.fail(qid=trace.qid, subtype="rag_execution", diagnostics=diag)
    elif cited_ids(trace) - retrieved_ids(trace):
        return GradeResult.fail(qid=trace.qid, subtype="ungrounded_citation", diagnostics=diag)
    elif q.min_citations == 0 and not diag["says_none_found"]:
        return GradeResult.fail(qid=trace.qid, subtype="false_yes", diagnostics=diag)
    elif q.min_citations == 0:
        return GradeResult.ok(qid=trace.qid, diagnostics=diag)
    elif len(diag["relevant_cited"]) < q.min_citations:
        if len(diag["relevant_retrieved"]) >= q.min_citations:
            return GradeResult.fail(qid=trace.qid, subtype="relevant_not_cited", diagnostics=diag)
        elif len(diag["relevant_retrieved"]) < q.min_citations and not any([filters_cover(s.filters_applied, q.required_filters) for s in trace.rag_steps(ok_only=True)]):
            return GradeResult.fail(qid=trace.qid, subtype="missing_filter", diagnostics=diag)
        elif len(diag["relevant_retrieved"]) < q.min_citations and any([filters_cover(s.filters_applied, q.required_filters) for s in trace.rag_steps(ok_only=True)]):
            return GradeResult.fail(qid=trace.qid, subtype="retrieval_miss", diagnostics=diag)
    else:
        return GradeResult.ok(qid=trace.qid, diagnostics=diag)
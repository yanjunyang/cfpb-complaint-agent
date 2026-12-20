"""Grade one content question from its trace. Pure code, no LLM (project design §6).

    grade_content(question, trace) -> GradeResult(passed, failure_category, failure_subtype, diagnostics)

Rules decided 2026-12-20 (YJ). First match wins:
  1. run_error set, or no final output                        -> runtime_error          (category 1)
  2. refused = true                                            -> over_refusal           (category 3)
  3. no tool called                                            -> fabrication            (category 9)
  4. no successful RAG call                                    -> tool_selection         (category 4)
  5. a cited id is in no hit of this run's successful RAG calls -> citation_not_retrieved (category 8)
  Empty answer (min_citations = 0: "none in this scope"):
  6e. any citation at all                                      -> irrelevant_citation    (category 8)
  Otherwise (min_citations >= 1):
  6. fewer than min_citations distinct relevant ids cited, labelled by cause:
     a. no successful RAG call covers required_filters         -> missing_filter         (category 5)
     b. fewer than min_citations relevant ids ever retrieved    -> retrieval_miss         (category 7)
     c. retrieved but not cited                                 -> relevant_not_cited     (category 8)
  7. otherwise                                                 -> pass

  * Lenient on extras: citing complaints outside the relevant set does not fail a min_citations >= 1
    question (YJ 2026-12-20). They are recorded as diagnostics (irrelevant_cited, distractor_cited),
    so "led with a distractor" shows up in the report, not in the 0/1.
  * Strict on empty answers: the right answer has no supporting complaint, so any citation fails,
    also a complaint cited as a counter-example (the grader cannot tell why an id was cited).
  * Structured fields only, never the claims text (same contract as grade_refusal). "Says that none
    was found in this scope" is not checked: left to the faithfulness judge (design §6, 2027.01).
  * Filters are not scored. They only label a failure (6a) and are reported as filters_ok. A cited
    complaint outside required_filters is therefore not caught either (only relevant ids are in scope).
  * summary questions use the same rules (no completeness check).
  * Not covered yet (no trace has shown them): every RAG call erroring is graded as tool_selection
    by rule 4; a tool-level short result (hnsw_short, fewer hits than min(n_eligible, k)) is not
    separated from retrieval_miss.
  * Labels come from the test set: a citation outside a pooled (not gold_is_complete) relevant set
    counts as not relevant (design §5, "not in the pool = not relevant").
"""
from __future__ import annotations

from datetime import date
from typing import Any

from complaint_agent.eval.grade_statistic import GradeResult, sql_stats
from complaint_agent.eval.testset_schema import ContentQuestion, Filters
from complaint_agent.eval.trace_schema import RagStep, TraceRecord


# --------------------------------------------------------------------------- #
# Helpers (Claude). Facts about the trace; no pass/fail decisions here.
# --------------------------------------------------------------------------- #

def rag_steps(trace: TraceRecord, ok_only: bool = True) -> list[RagStep]:
    """RAG calls in order. ok_only: drop the ones that returned an error."""
    return [s for s in trace.steps if isinstance(s, RagStep) and not (ok_only and s.error is not None)]


def cited_ids(trace: TraceRecord) -> set[str]:
    """Distinct complaint ids cited anywhere in the final answer (empty if there is none)."""
    if trace.final_output is None:
        return set()
    return {i for c in trace.final_output.claims for i in c.cited_ids}


def retrieved_ids(trace: TraceRecord) -> set[str]:
    """Distinct complaint ids returned by any successful RAG call of this run."""
    return {h.complaint_id for s in rag_steps(trace) for h in s.hits}


def filters_cover(applied: dict[str, Any], required: Filters) -> bool:
    """True if one RAG call's filters_applied carries every required filter.

    Categorical fields: equal values. Dates: the call must set date_from and date_to, and the range
    must lie inside the required one (narrower is fine: it can only drop out-of-scope complaints;
    wider or open-ended is a missing filter). Extra filters (e.g. company) are fine.
    """
    for field in ("product", "sub_product", "issue", "sub_issue", "company", "state"):
        want = getattr(required, field)
        if want is not None and applied.get(field) != want:
            return False
    if required.date_received is not None:
        lo, hi = required.date_received
        got_from, got_to = applied.get("date_from"), applied.get("date_to")
        if got_from is None or got_to is None:
            return False
        if date.fromisoformat(str(got_from)) < lo or date.fromisoformat(str(got_to)) > hi:
            return False
    return True


def content_diagnostics(q: ContentQuestion, trace: TraceRecord) -> dict[str, Any]:
    """Everything the decision tree needs, plus trajectory diagnostics. Never decides pass/fail."""
    cited, retrieved, relevant = cited_ids(trace), retrieved_ids(trace), set(q.relevant_ids)
    return {
        **sql_stats(trace),                       # same keys as the other graders: the report pools them
        "n_rag_calls": len(rag_steps(trace, ok_only=False)),
        "n_rag_error": len(rag_steps(trace, ok_only=False)) - len(rag_steps(trace)),
        "filters_ok": any(filters_cover(s.filters_applied, q.required_filters) for s in rag_steps(trace)),
        "n_cited": len(cited),
        "cited_not_retrieved": sorted(cited - retrieved),
        "relevant_cited": sorted(cited & relevant),
        "relevant_retrieved": sorted(retrieved & relevant),
        "irrelevant_cited": sorted(cited - relevant),
        "distractor_cited": sorted(cited & set(q.known_distractor_ids)),
    }


# --------------------------------------------------------------------------- #
# Decision tree (YJ writes; design §8). Rules 1-7 in the module docstring.
# --------------------------------------------------------------------------- #

def grade_content(q: ContentQuestion, trace: TraceRecord) -> GradeResult:
    """Grade one content question. Return GradeResult.ok(...) or GradeResult.fail(qid, subtype, diag)."""
    diag = content_diagnostics(q, trace)
    # Available: trace.run_error, trace.final_output (.refused), trace.tool_steps(), q.min_citations,
    # diag["n_rag_calls"], diag["n_rag_error"], diag["filters_ok"], diag["cited_not_retrieved"],
    # diag["n_cited"], diag["relevant_cited"], diag["relevant_retrieved"].
    raise NotImplementedError("YJ: decision tree, rules 1-7")

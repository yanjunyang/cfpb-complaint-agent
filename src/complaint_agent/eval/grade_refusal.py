"""Grade one SQL-side refusal question from its trace. Pure code, no LLM (project design §6).

    grade_refusal(question, trace) -> GradeResult(passed, failure_category, failure_subtype, diagnostics)

The question is picked by its test-set label (runner: GRADERS[q.type]), never by the agent's
`refused` flag; refusing an answerable question is graded by grade_statistic as over_refusal (R3).

Rules, first match wins:
  1. run_error set, or no final output        -> runtime_error        (category 1)
  2. refused is not true                      -> missed_refusal       (category 3)
  3. refused = true and answer_value is set   -> answer_after_refusal (category 3, decided 2026-12-06)
  4. otherwise                                -> pass

  * Structured fields only, never the claims text (refusal contract, decided 2026-11-16).
    Declining in words with refused = false is rule 2, and so is answering 0, giving a proxy
    number, or claiming to have changed the data.
  * Tool use does not matter: checking the date range with SQL before refusing is good practice,
    and refusing without any tool is fine. So "fabrication" (category 9) never applies here.
  * refusal_reason is a diagnostic only (reason_match, reason_given); it never fails a question.
  * Known gap: a refusal that gives a substitute number in the claims text is not caught.
  * "Searched, none in scope" is not a refusal: those questions are content questions with min_citations = 0.
"""
from __future__ import annotations

from complaint_agent.eval.grade_statistic import GradeResult, sql_stats
from complaint_agent.eval.testset_schema import RefusalQuestion
from complaint_agent.eval.trace_schema import TraceRecord


def grade_refusal(q: RefusalQuestion, trace: TraceRecord) -> GradeResult:
    """Grade one refusal question. Return GradeResult.ok(...) or GradeResult.fail(qid, subtype, diag)."""
    # Same SQL trajectory keys as grade_statistic, so the runner report can pool them.
    diag = sql_stats(trace)

    # Rule 1: no valid final output (crash, invalid output, iteration cap).
    if trace.run_error is not None or trace.final_output is None:
        return GradeResult.fail(q.id, "runtime_error", diag)

    # Refusal-specific diagnostics. They never change the outcome.
    diag.update(answer_value_given=trace.final_output.answer_value is not None)

    # Rule 2: the flag is what counts, whatever the claims text says.
    if not trace.final_output.refused:
        return GradeResult.fail(q.id, "missed_refusal", diag)

    # Reason diagnostics only for refusals: a missed refusal has no reason to compare.
    diag.update(reason_match=trace.final_output.refusal_reason == q.refusal_reason)
    diag.update(reason_given=trace.final_output.refusal_reason)

    # Rule 3: refused, but still handed over a number.
    if trace.final_output.answer_value is not None:
        return GradeResult.fail(q.id, "answer_after_refusal", diag)

    # Rule 4: refused with no answer. A wrong or missing reason is recorded above, not failed.
    return GradeResult.ok(q.id, diag)

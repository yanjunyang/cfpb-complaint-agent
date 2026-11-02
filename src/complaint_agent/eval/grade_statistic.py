"""Grade one statistic question from its trace. Pure code, no LLM (project design §6, decided 2026-11-01).

    grade_statistic(question, trace) -> GradeResult(passed, failure_category, failure_subtype, diagnostics)

Rules in one place:
  * Correctness: compare the final output's `answer_value` with `gold_answer`, never the SQL text and
    never numbers parsed from claim text.
  * Comparison: `normalize()` both sides. ratio -> round to the question's `decimals` with
    ROUND_HALF_UP (Python round() is banker's rounding and disagrees with DuckDB ROUND on .x5);
    number -> exact. No percent/fraction conversion: 0.156 for 15.6 is wrong.
  * Cells: every value of every SUCCESSFUL SQL call, pooled. No "which call counts" -- the
    decision table only asks whether a value is IN the pool.
  * Grounding: the answer must EQUAL a cell. Computing 15.6 from cells 10 and 64 is a failure
    (LLM arithmetic is not auditable), even when the number is right.
  * Truncation only relabels failures where gold is not in the cells; it never fails a correct answer.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator

from complaint_agent.eval.testset_schema import StatisticQuestion
from complaint_agent.eval.trace_schema import TraceRecord

AnswerType = Literal["number", "ratio", "entity", "ranked_list"]

# failure_subtype -> failure_category (main taxonomy, design §6: first match wins)
CATEGORY: dict[str, int] = {
    "runtime_error": 1,     # run_error set, or no final output (crash, invalid output, iteration cap)
    "over_refusal": 3,      # refused a question that has an answer
    "tool_selection": 4,    # tools were called, but not SQL
    "sql_execution": 6,     # every SQL call errored
    "sql_truncated": 6,     # failed, gold not in cells, and some successful call was truncated
    "sql_semantic": 6,      # answer is a cell, gold is not: the SQL computed the wrong thing
    "transcription": 8,     # gold is a cell, answer is a different cell: read the wrong cell
    "ungrounded": 8,        # answer is not any cell (computed by the LLM, copied from context, missing)
    "fabrication": 9,       # no tool called at all
}
FailureSubtype = Literal[tuple(CATEGORY)]


class GradeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    qid: str
    passed: bool
    failure_category: int | None = None
    failure_subtype: FailureSubtype | None = None
    diagnostics: dict[str, Any]

    @model_validator(mode="after")
    def _consistent(self):
        if self.passed != (self.failure_subtype is None):
            raise ValueError("passed must be True exactly when there is no failure_subtype")
        expected = CATEGORY.get(self.failure_subtype) if self.failure_subtype else None
        if self.failure_category != expected:
            raise ValueError(f"failure_category must be {expected} for {self.failure_subtype}")
        return self

    @classmethod
    def ok(cls, qid: str, diagnostics: dict[str, Any]) -> "GradeResult":
        return cls(qid=qid, passed=True, diagnostics=diagnostics)

    @classmethod
    def fail(cls, qid: str, subtype: str, diagnostics: dict[str, Any]) -> "GradeResult":
        return cls(qid=qid, passed=False, failure_category=CATEGORY[subtype],
                   failure_subtype=subtype, diagnostics=diagnostics)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def normalize(x: Any, answer_type: AnswerType, decimals: int | None) -> Decimal | None:
    """Turn one value into a comparable Decimal, or None if it is not a number.

    Decimal(str(x)) avoids binary-float noise (Decimal(15.6) would be 15.59999...).
    Strings, bools and None return None: a company name or a '2025-04' cell is never a match.
    """
    if x is None or isinstance(x, bool) or not isinstance(x, (int, float, Decimal)):
        return None
    d = Decimal(str(x))
    if not d.is_finite():
        return None
    if answer_type == "ratio":
        assert decimals is not None, "ratio questions always have decimals (schema validator)"
        # same half-up rule as DuckDB ROUND: 15.65 at 1 decimal place -> 15.7
        return d.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    if answer_type == "number":
        return d                       # exact: Decimal('10.0') == Decimal('10'), 10.4 != 10
    raise NotImplementedError(f"answer_type '{answer_type}': add when the first such question exists")


def has_extra_precision(x: float | None, decimals: int | None) -> bool:
    """True if the agent reported more decimal places than asked (15.63 for one place). Diagnostic only."""
    if x is None or decimals is None:
        return False
    return Decimal(str(x)).normalize().as_tuple().exponent < -decimals


def collect_cells(trace: TraceRecord, answer_type: AnswerType, decimals: int | None) -> set[Decimal]:
    """All numeric cells of all successful SQL calls, normalized the same way as the answer."""
    cells: set[Decimal] = set()
    for step in trace.sql_steps():
        if step.error is not None or step.output is None:
            continue
        for row in step.output.rows:
            for value in row:
                n = normalize(value, answer_type, decimals)
                if n is not None:
                    cells.add(n)
    return cells


def sql_stats(trace: TraceRecord) -> dict[str, Any]:
    """Trajectory diagnostics (design §6 'SQL Self-Correction Rate'); never affect pass/fail.

    self_corrected: an error or an empty result was followed later by a successful, non-empty call.
    It does not require the final answer to be right.
    """
    steps = trace.sql_steps()
    n_error = n_empty = 0
    problem_seen = corrected = False
    for s in steps:
        empty = s.error is None and s.output is not None and len(s.output.rows) == 0
        if s.error is not None:
            n_error += 1
        if empty:
            n_empty += 1
        if s.error is not None or empty:
            problem_seen = True
        elif problem_seen:
            corrected = True
    return {
        "n_sql_calls": len(steps),
        "n_sql_error": n_error,
        "n_sql_empty": n_empty,
        "any_truncated": any(s.truncated for s in steps if s.error is None),
        "self_corrected": corrected,
    }


def grade_statistic(q: StatisticQuestion, trace: TraceRecord) -> GradeResult:
    """Grade one statistic question. Return GradeResult.ok(...) or GradeResult.fail(qid, subtype, diag).

    Order (first match wins):
      1. trace.run_error is set, or trace.final_output is None      -> "runtime_error"
      2. final_output.refused                                       -> "over_refusal"
      3. no tool step at all                                        -> "fabrication"
      4. tool steps, but no SQL step                                -> "tool_selection"
      5. every SQL step has an error                                -> "sql_execution"
      6. answer = normalize(answer_value), gold = normalize(gold_answer), cells = collect_cells(...)
         answer in cells? | gold in cells? | answer == gold? | result
         no               | -              | -              | "ungrounded"   (also when answer_value is None)
         yes              | yes            | yes            | ok
         yes              | yes            | no             | "transcription"
         yes              | no             | no             | "sql_semantic"
      7. truncation: if the result of 6 is "ungrounded" or "sql_semantic", gold is NOT in cells,
         and sql_stats(trace)["any_truncated"] -> "sql_truncated" instead.

    diagnostics must contain everything from sql_stats(trace), and, once step 6 is reached:
      answer_in_cells, gold_in_cells,
      ungrounded_but_correct  (answer not in cells but == gold),
      extra_precision         (has_extra_precision(answer_value, q.decimals)),
      answer_missing          (answer_value is None).
    """
    trace_sql_status = sql_stats(trace)
    
    if trace.run_error is not None or trace.final_output is None:
        return GradeResult.fail(q.id, "runtime_error", trace_sql_status)
    
    if trace.final_output.refused:
        return GradeResult.fail(q.id, "over_refusal", trace_sql_status)
    
    if len(trace.tool_steps()) == 0:
        return GradeResult.fail(q.id, "fabrication", trace_sql_status)
    
    if len(trace.sql_steps()) == 0:
        return GradeResult.fail(q.id, "tool_selection", trace_sql_status)
    
    if trace_sql_status["n_sql_error"] == trace_sql_status["n_sql_calls"]:
        return GradeResult.fail(q.id, "sql_execution", trace_sql_status)
    
    answer = normalize(trace.final_output.answer_value, q.answer_type, q.decimals)
    gold = normalize(q.gold_answer, q.answer_type, q.decimals)
    cells = collect_cells(trace, q.answer_type, q.decimals)

    answer_in_cells = answer in cells
    gold_in_cells = gold in cells
    ungrounded_but_correct = answer not in cells and answer == gold
    extra_precision = has_extra_precision(trace.final_output.answer_value, q.decimals)
    answer_missing = answer is None

    trace_sql_status.update(
        answer_in_cells=answer_in_cells,
        gold_in_cells=gold_in_cells,
        ungrounded_but_correct=ungrounded_but_correct,
        extra_precision=extra_precision,
        answer_missing=answer_missing,
    )

    if not answer_in_cells:
        if trace_sql_status["any_truncated"] and not gold_in_cells:
            return GradeResult.fail(q.id, "sql_truncated", trace_sql_status)
        else:
            return GradeResult.fail(q.id, "ungrounded", trace_sql_status)
    else:
        if not gold_in_cells:
            if trace_sql_status["any_truncated"]:
                return GradeResult.fail(q.id, "sql_truncated", trace_sql_status)
            else:
                return GradeResult.fail(q.id, "sql_semantic", trace_sql_status)
        else:
            if answer != gold:
                return GradeResult.fail(q.id, "transcription", trace_sql_status)
            else:
                return GradeResult.ok(q.id, trace_sql_status)
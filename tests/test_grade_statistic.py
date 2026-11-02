"""Tests for grade_statistic.py.

Fake traces: tests/fixtures/fake_traces_statistic.jsonl, one per branch of the decision tree
(run_id says which). Questions are the real C-004 (gold 15.6) and C-005 (gold 24.6) from
testset/candidates.jsonl, so the tests break if a gold changes without the fixtures being reviewed.

EXPECTED is the spec: YJ reviews each row, then implements grade_statistic() until all pass.
"""
from decimal import Decimal
from pathlib import Path

import pytest

from complaint_agent.eval.grade_statistic import (
    GradeResult, collect_cells, grade_statistic, has_extra_precision, normalize, sql_stats,
)
from complaint_agent.eval.testset_schema import load
from complaint_agent.eval.trace_schema import load_traces

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = {q.id: q for q in load(ROOT / "testset" / "candidates.jsonl")}
TRACES = {t.run_id: t for t in load_traces(ROOT / "tests" / "fixtures" / "fake_traces_statistic.jsonl")}

# run_id -> (passed, failure_subtype, diagnostics that must hold)
EXPECTED = {
    "fake-01-correct":           (True,  None,             {"answer_in_cells": True, "gold_in_cells": True}),
    "fake-02-extra-precision":   (True,  None,             {"extra_precision": True}),
    "fake-03-no-tool":           (False, "fabrication",    {}),
    "fake-04-rag-only":          (False, "tool_selection", {}),
    "fake-05-all-sql-errors":    (False, "sql_execution",  {"n_sql_error": 2}),
    "fake-06-llm-arithmetic":    (False, "ungrounded",     {"answer_in_cells": False, "ungrounded_but_correct": True}),
    "fake-07-ilike-trap":        (False, "sql_semantic",   {"answer_in_cells": True, "gold_in_cells": False}),
    "fake-08-wrong-row":         (False, "transcription",  {"answer_in_cells": True, "gold_in_cells": True}),
    "fake-09-truncated-listing": (False, "sql_truncated",  {"any_truncated": True, "gold_in_cells": False}),
    "fake-10-self-corrected":    (True,  None,             {"n_sql_error": 1, "n_sql_empty": 1, "self_corrected": True}),
    "fake-11-crash":             (False, "runtime_error",  {}),
    "fake-12-over-refusal":      (False, "over_refusal",   {}),
    "fake-13-value-missing":     (False, "ungrounded",     {"answer_missing": True, "gold_in_cells": True,
                                                            "ungrounded_but_correct": False}),
    # an exploratory listing was truncated, but a later query DID return gold: truncation is not the cause
    "fake-14-truncated-but-gold-found": (False, "ungrounded", {"any_truncated": True, "gold_in_cells": True}),
}


def test_every_fixture_has_an_expectation():
    assert set(TRACES) == set(EXPECTED)


# "run_id" is the argument name below. sorted(EXPECTED) runs once at import (collection)
# and yields the 13 run_id keys in order; pytest then calls test_grade once per key.
@pytest.mark.parametrize("run_id", sorted(EXPECTED))
def test_grade(run_id):
    trace = TRACES[run_id]
    result = grade_statistic(QUESTIONS[trace.qid], trace)
    passed, subtype, diag = EXPECTED[run_id]
    assert isinstance(result, GradeResult)
    assert result.qid == trace.qid
    assert (result.passed, result.failure_subtype) == (passed, subtype)
    for key, value in diag.items():
        assert result.diagnostics.get(key) == value, f"diagnostics[{key!r}]"
    for key in ("n_sql_calls", "n_sql_error", "n_sql_empty", "any_truncated", "self_corrected"):
        assert key in result.diagnostics, f"sql_stats key {key!r} missing"


# --------------------------------------------------------------------------- #
# Helpers (already implemented; these pass now)
# --------------------------------------------------------------------------- #

def test_normalize_ratio_rounds_half_up():
    # Python's round() is banker's rounding: round(0.125, 2) == 0.12. DuckDB ROUND gives 0.13.
    assert round(0.125, 2) == 0.12
    assert normalize(0.125, "ratio", 2) == Decimal("0.13")
    assert normalize(15.625, "ratio", 1) == Decimal("15.6")
    assert normalize(15.65, "ratio", 1) == Decimal("15.7")
    assert normalize(16, "ratio", 1) == Decimal("16.0")


def test_normalize_number_is_exact():
    assert normalize(10.0, "number", None) == normalize(10, "number", None)
    assert normalize(10.4, "number", None) != normalize(10, "number", None)


@pytest.mark.parametrize("value", ["15.6", "2025-04", None, True, float("nan")])
def test_normalize_non_numbers_never_match(value):
    assert normalize(value, "ratio", 1) is None


def test_normalize_unimplemented_types_raise():
    with pytest.raises(NotImplementedError):
        normalize(1, "entity", None)


def test_extra_precision():
    assert has_extra_precision(15.63, 1)
    assert not has_extra_precision(15.6, 1)
    assert not has_extra_precision(16.0, 1)
    assert not has_extra_precision(None, 1)


def test_collect_cells_skips_errors_and_strings():
    cells = collect_cells(TRACES["fake-10-self-corrected"], "ratio", 1)
    assert cells == {Decimal("15.6")}            # company names ignored, errored call ignored
    assert collect_cells(TRACES["fake-08-wrong-row"], "ratio", 1) == {Decimal("24.6"), Decimal("15.6")}


def test_sql_stats():
    assert sql_stats(TRACES["fake-10-self-corrected"]) == {
        "n_sql_calls": 4, "n_sql_error": 1, "n_sql_empty": 1, "any_truncated": False, "self_corrected": True}
    s = sql_stats(TRACES["fake-05-all-sql-errors"])
    assert (s["n_sql_error"], s["self_corrected"]) == (2, False)


def test_grade_result_rejects_inconsistent_labels():
    with pytest.raises(ValueError):
        GradeResult(qid="C-004", passed=True, failure_subtype="ungrounded", failure_category=8, diagnostics={})
    with pytest.raises(ValueError):
        GradeResult(qid="C-004", passed=False, failure_subtype="ungrounded", failure_category=6, diagnostics={})
    assert GradeResult.fail("C-004", "sql_truncated", {}).failure_category == 6

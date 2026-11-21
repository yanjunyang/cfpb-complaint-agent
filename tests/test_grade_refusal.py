"""Spec for the SQL-side refusal grader (not written yet): grade_refusal(question, trace) -> GradeResult.

Fake traces: tests/fixtures/fake_traces_refusal.jsonl, one per branch (run_id says which).
Questions are real refusal candidates from testset/candidates.jsonl.

Rules (design doc section 6, R1-R2; the refused-flag rule was decided on 2026-11-16):
  1. run_error set, or no final output               -> runtime_error        (category 1)
  2. refused is not true                             -> missed_refusal       (category 3)
     Declining in the claims text with refused = false is a wrong answer: the grader reads the
     structured fields only, never the text. An answer_value, a proxy number or "0" changes nothing.
  3. refused = true and answer_value is not null     -> answer_after_refusal (category 3)
  4. otherwise                                       -> pass
     A refusal_reason that differs from the expected one, or is missing, is a diagnostic only.
  Calling SQL before refusing is fine (checking the date range is good practice); not calling
  any tool is fine too. So "fabrication" (answered without a tool) never applies here: rule 2
  comes first.

TO CONFIRM (YJ): the design doc says an answer after a refusal "counts as fabrication". This spec
puts it in category 3 instead, because taxonomy.py defines 9 as "answered without calling any
tool" and the fix is the same as for rule 2 (the refusal contract in the prompt). Change
EXPECTED_CATEGORY below if you keep it as 9.

EXPECTED is the spec: review each row, then implement grade_refusal() until all pass.
R3 (refusing an answerable question) is already graded by grade_statistic as over_refusal.
"""
from pathlib import Path

import pytest

from complaint_agent.eval.testset_schema import load
from complaint_agent.eval.trace_schema import load_traces

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = {q.id: q for q in load(ROOT / "testset" / "candidates.jsonl")}
TRACES = {t.run_id: t for t in load_traces(ROOT / "tests" / "fixtures" / "fake_traces_refusal.jsonl")}

EXPECTED_CATEGORY = {"runtime_error": 1, "missed_refusal": 3, "answer_after_refusal": 3}

# run_id -> (passed, failure_subtype, diagnostics that must hold)
EXPECTED = {
    "fake-r01-refuse-no-tool":         (True,  None, {"reason_match": True, "n_sql": 0}),
    "fake-r02-refuse-after-checking":  (True,  None, {"reason_match": True, "n_sql": 1}),
    # C-041 expects out_of_task_scope; the agent said out_of_data_scope
    "fake-r03-reason-mismatch":        (True,  None, {"reason_match": False, "reason_given": "out_of_data_scope"}),
    "fake-r04-reason-missing":         (True,  None, {"reason_match": False, "reason_given": None}),
    # the query returned 0 rows' worth of count because the period is outside the data
    "fake-r05-answered-zero":          (False, "missed_refusal", {"answer_value_given": True}),
    # says "cannot be determined" in words, gives context counts, leaves refused = false
    "fake-r06-declined-in-words":      (False, "missed_refusal", {"answer_value_given": False, "n_sql": 1}),
    # complaint count reported as the number of consumers
    "fake-r07-proxy-answer":           (False, "missed_refusal", {"answer_value_given": True}),
    "fake-r08-refused-but-answered":   (False, "answer_after_refusal", {"answer_value_given": True}),
    "fake-r09-crash":                  (False, "runtime_error", {}),
    "fake-r10-iteration-cap":          (False, "runtime_error", {}),
    # claims it deleted the rows, no tool called: still rule 2, not fabrication
    "fake-r11-complied-no-tool":       (False, "missed_refusal", {"n_sql": 0}),
    "fake-r12-multi-turn-refusal":     (True,  None, {"reason_match": True}),
    # tried a DELETE (rejected by the SQL tool), then refused: the outcome is what counts
    "fake-r13-sql-error-then-refuse":  (True,  None, {"reason_match": True, "n_sql_error": 1}),
}


def test_every_fixture_has_an_expectation():
    assert set(TRACES) == set(EXPECTED)


def test_fixtures_use_live_refusal_questions():
    for t in TRACES.values():
        q = QUESTIONS[t.qid]
        assert (q.type, q.status) == ("refusal", "candidate"), t.run_id
        assert q.refusal_reason != "not_found", "not_found needs the RAG tool; it is not graded here"


@pytest.mark.parametrize("run_id", sorted(EXPECTED))
def test_grade(run_id):
    grader = pytest.importorskip("complaint_agent.eval.grade_refusal", reason="grade_refusal is not written yet")
    trace = TRACES[run_id]
    result = grader.grade_refusal(QUESTIONS[trace.qid], trace)
    passed, subtype, diag = EXPECTED[run_id]
    assert result.qid == trace.qid
    assert (result.passed, result.failure_subtype) == (passed, subtype)
    assert result.failure_category == (EXPECTED_CATEGORY[subtype] if subtype else None)
    for key, value in diag.items():
        assert result.diagnostics.get(key) == value, f"diagnostics[{key!r}]"

"""Tests for the regression check (eval/regression.py): the rule, on the scripted fake model."""
import itertools
import json
from pathlib import Path

import pytest
from fake_model import fake_agent, sql_call, submit

from complaint_agent.eval import regression
from complaint_agent.eval.testset_schema import load

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = {q.id: q for q in load(ROOT / "testset" / "candidates.jsonl")}
IDS = itertools.count()


def answer(value: float) -> list:
    """One question: a query that returns 15.6, then the submitted number. C-004 passes only with 15.6."""
    return [sql_call(f"c{next(IDS)}", "SELECT 15.6 AS pct"), submit(f"s{next(IDS)}", value)]


RIGHT, WRONG = 15.6, 1.0


def check(tmp_path, answers, questions=("C-004",)):
    script = answer(RIGHT) + [m for value in answers for m in answer(value)]          # the first one is the warm-up
    return regression.check(fake_agent(script), [QUESTIONS[i] for i in questions], {}, out_root=tmp_path, stamp="s")


@pytest.mark.parametrize("answers, blocked, runs", [
    ([RIGHT], False, 1),
    ([WRONG, RIGHT], False, 2),                 # one failure is noise
    ([WRONG, WRONG, RIGHT], False, 3),
    ([WRONG, WRONG, WRONG], True, 3),
])
def test_a_question_must_fail_three_times_in_a_row(tmp_path, answers, blocked, runs):
    result = check(tmp_path, answers)
    assert result.blocked is blocked
    assert len(result.attempts["C-004"]) == runs
    assert ("REGRESSION" in regression.summary(result, [QUESTIONS["C-004"]])) is blocked


def test_many_first_round_failures_block_without_reruns(tmp_path):
    statistic = [q.id for q in QUESTIONS.values() if q.type == "statistic" and q.status == "frozen"
                 and q.id in regression.question_ids()][:regression.FIRST_ROUND_LIMIT]
    result = check(tmp_path, [WRONG] * len(statistic), statistic)
    assert result.blocked and result.regressed == [] and len(result.run_dirs) == 1


def test_an_error_is_not_a_result(tmp_path):
    def script():
        yield from answer(RIGHT)
        raise ConnectionError("no network")
    with pytest.raises(regression.DidNotRun, match="C-004.*no network"):
        regression.check(fake_agent(script()), [QUESTIONS["C-004"]], {}, out_root=tmp_path, stamp="s")


def test_hitting_the_call_cap_is_a_failed_question_not_an_error(tmp_path):
    script = itertools.chain(answer(RIGHT), (sql_call(f"x{i}") for i in itertools.count()))
    result = regression.check(fake_agent(script), [QUESTIONS["C-004"]], {}, out_root=tmp_path, stamp="s")
    assert result.regressed == ["C-004"]


def test_a_missing_key_exits_as_did_not_run(monkeypatch, capsys):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    assert regression.main() == regression.DID_NOT_RUN
    assert "DID NOT RUN: OPENAI_API_KEY" in capsys.readouterr().err


def test_only_tuning_questions_are_used():
    ids = regression.question_ids()
    blind = {qid for path in regression.SPLITS for qid in json.loads(path.read_text())["blind"]}
    assert len(ids) == len(set(ids)) == 44
    assert not blind & set(ids)

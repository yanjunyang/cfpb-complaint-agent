"""The frozen layer-2 split: families follow the rule, whole families stay together, and the committed
file is what the seeded draw gives."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("split_layer2", ROOT / "experiments" / "split_layer2.py")
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)

QUESTIONS = s.load_layer2()


def test_family_table_is_what_the_rule_gives():
    assert s.families_by_rule(QUESTIONS) == sorted(tuple(ids) for ids in s.FAMILIES.values())


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_any_draw_keeps_families_whole_and_meets_the_limits(seed):
    res = s.split(QUESTIONS, seed)
    tuning, blind = set(res["tuning"]), set(res["blind"])
    assert not tuning & blind and len(tuning | blind) == s.N_QUESTIONS
    for ids in res["families"].values():
        assert set(ids) <= tuning or set(ids) <= blind
    assert {"C-001", "C-002", "C-003", "C-081", "C-108", "C-101"} <= tuning
    assert all(lo <= res["counts"]["blind"][k] <= hi for k, (lo, hi) in s.LIMITS.items())


@pytest.mark.skipif(not s.OUT.exists(), reason="layer 2 not split yet")
def test_committed_split_is_the_seeded_draw_and_every_question_is_frozen():
    assert json.loads(s.OUT.read_text(encoding="utf-8")) == s.split(QUESTIONS)
    assert {q["status"] for q in QUESTIONS} == {"frozen"}

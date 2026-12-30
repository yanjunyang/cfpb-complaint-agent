"""Split the 46 layer-2 questions 23 : 23 into a tuning set and a blind set, by question family.

Rules (decided by YJ, 2026-12-30):
- Two questions are one family when their relevance criterion is word for word the same, or when they
  search the same complaints (identical filters). Testing the same skill (refuse when there is no
  narrative, retrieve before counting) does not make a family. A family goes to one side.
- Pinned to the tuning set: C-001 - C-003 (the system prompt was changed after reading their traces);
  C-101 and C-081 (stable failures in the trial runs, kept readable for failure analysis; C-108 follows
  C-081). C-090 failed 1 trial run in 3 and is drawn like any other question.
- Every other family is placed by a fair coin. The whole draw is repeated until the blind set meets
  LIMITS. This replaces the greedy draw of layer 1, which here left 0 to 4 refusals and 1 to 12
  composite questions on the blind side.

    python experiments/split_layer2.py            # print the split
    python experiments/split_layer2.py --write    # also write testset/split_layer2.json and set status = frozen
"""
from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "testset" / "candidates.jsonl"
OUT = ROOT / "testset" / "split_layer2.json"
SEED = 20261230
N_QUESTIONS = 46
MAX_TRIES = 100_000

# Families with more than one question; every other layer-2 question is its own family.
FAMILIES: dict[str, list[str]] = {
    "G01": ["C-001", "C-002", "C-003"],                    # payment held, card restricted; C-003 has C-002's scope
    "G02": ["C-074", "C-075", "C-088", "C-094", "C-096"],  # ATM took the money, no cash; C-075 has C-074's scope
    "G03": ["C-076", "C-077"],                             # Bank of America, NJ, closed account
    "G04": ["C-078", "C-079"],                             # Citi, July 2025, credit limit
    "G05": ["C-080", "C-095", "C-097", "C-111"],           # balance transfer never arrived
    "G06": ["C-081", "C-108"],                             # Treasury or IRS check held
    "G07": ["C-082", "C-083"],                             # Army and Air Force Exchange Service, May 2026
    "G08": ["C-084", "C-085"],                             # Wells Fargo account bonus
}
PINNED_TUNING = ["C-001", "C-081", "C-101"]                # with their whole families

# More than 20 narratives in scope, and 20 random ones would usually not contain enough examples
# (design doc section 5, "第二层加题"): the only questions on which retrieval quality can show.
RETRIEVAL_SENSITIVE = ["C-001", "C-088", "C-089", "C-090", "C-094", "C-112", "C-113", "C-114", "C-115", "C-116"]

# Blind set, inclusive bounds.
LIMITS = {"questions": (23, 23), "composite": (7, 8), "refusal": (2, 2), "empty_answer": (2, 3),
          "retrieval_sensitive": (4, 6), "rag_to_sql": (2, 2), "multi_turn": (1, 2)}


def load_layer2() -> list[dict]:
    rows = [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines() if line.strip()]
    layer1 = json.loads((ROOT / "testset" / "split_layer1.json").read_text(encoding="utf-8"))
    seen = set(layer1["tuning"]) | set(layer1["blind"])
    return [r for r in rows if r["status"] in ("candidate", "frozen") and r["id"] not in seen]


def families_by_rule(questions: list[dict]) -> list[list[str]]:
    """Multi-question families as the rule gives them; a test checks FAMILIES against this."""
    group = {q["id"]: {q["id"]} for q in questions}
    for i, a in enumerate(questions):
        for b in questions[i + 1:]:
            if any(a.get(k) and a.get(k) == b.get(k) for k in ("relevance_criterion", "required_filters")):
                merged = group[a["id"]] | group[b["id"]]
                for qid in merged:
                    group[qid] = merged
    return sorted({tuple(sorted(g)) for g in group.values() if len(g) > 1})


def counts(ids: list[str], by_id: dict[str, dict]) -> dict[str, int]:
    types = Counter(by_id[q]["type"] for q in ids)
    return {"questions": len(ids), "content": types["content"], "composite": types["composite"],
            "refusal": types["refusal"],
            "empty_answer": sum(by_id[q]["type"] == "content" and by_id[q]["min_citations"] == 0 for q in ids),
            "retrieval_sensitive": len(set(ids) & set(RETRIEVAL_SENSITIVE)),
            "rag_to_sql": sum(by_id[q].get("composite_pattern") == "rag_to_sql" for q in ids),
            "multi_turn": sum(bool(by_id[q].get("context_turns")) for q in ids)}


def split(questions: list[dict], seed: int = SEED) -> dict:
    by_id = {q["id"]: q for q in questions}
    in_family = {q for ids in FAMILIES.values() for q in ids}
    unknown = (in_family | set(PINNED_TUNING) | set(RETRIEVAL_SENSITIVE)) - set(by_id)
    if unknown:
        raise SystemExit(f"not layer-2 questions: {sorted(unknown)}")
    families = {f: list(ids) for f, ids in FAMILIES.items()}
    families |= {f"S-{q}": [q] for q in sorted(by_id) if q not in in_family}
    pinned = [f for f, ids in families.items() if set(ids) & set(PINNED_TUNING)]
    drawn = [f for f in families if f not in pinned]

    rng = random.Random(seed)
    for tries in range(1, MAX_TRIES + 1):
        blind_families = {f for f in drawn if rng.random() < 0.5}
        blind = sorted(q for f in blind_families for q in families[f])
        c = counts(blind, by_id)
        if all(lo <= c[k] <= hi for k, (lo, hi) in LIMITS.items()):
            break
    else:
        raise SystemExit(f"no draw met the limits in {MAX_TRIES} tries")

    tuning = sorted(set(by_id) - set(blind))
    return {"seed": seed, "draws_tried": tries, "blind_limits": {k: list(v) for k, v in LIMITS.items()},
            "pinned_tuning": PINNED_TUNING, "retrieval_sensitive": RETRIEVAL_SENSITIVE, "families": families,
            "family_side": {f: "blind" if f in blind_families else "tuning" for f in families},
            "counts": {"tuning": counts(tuning, by_id), "blind": c}, "tuning": tuning, "blind": blind}


def freeze(ids: set[str]) -> int:
    """Set status = frozen on these questions; every other byte of the file stays as it is."""
    old, new = '"status": "candidate"', '"status": "frozen"'
    lines, changed = [], 0
    for line in QUESTIONS.read_text(encoding="utf-8").splitlines(keepends=True):
        if line.strip() and json.loads(line)["id"] in ids and json.loads(line)["status"] == "candidate":
            if line.count(old) != 1:
                raise SystemExit(f"status not found exactly once: {line[:40]}")
            line, changed = line.replace(old, new), changed + 1
        lines.append(line)
    QUESTIONS.write_text("".join(lines), encoding="utf-8")
    return changed


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--write", action="store_true")
    args = p.parse_args(argv)
    questions = load_layer2()
    if len(questions) != N_QUESTIONS:
        raise SystemExit(f"expected {N_QUESTIONS} layer-2 questions, found {len(questions)}")
    if args.write and OUT.exists():
        raise SystemExit("layer 2 is already split (testset/split_layer2.json)")
    res = split(questions)
    for side in ("tuning", "blind"):
        print(f"{side}: " + "  ".join(f"{k} {v}" for k, v in res["counts"][side].items()))
        print("  " + " ".join(res[side]))
    print(f"draws tried: {res['draws_tried']}")
    if args.write:
        OUT.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {OUT.relative_to(ROOT)}; {freeze(set(res['tuning'] + res['blind']))} questions -> frozen")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Split the 45 layer-1 questions 1 : 1 into a tuning set and a blind set, by question family.

Rules (项目设计 §5, decided 2026-11-21 and 2026-12-12):
- A family is a group sharing a context, a distinctive reference-SQL skeleton, or an entity trap;
  a whole family goes to one side. A plain COUNT/share with WHERE filters is not a distinctive
  skeleton (otherwise every question would be one family).
- The family holding C-004 / C-005 is pinned to the tuning set (SQL tool rule 2 was written
  while looking at C-004). No other question is placed by hand, C-026 included.
- Every other family is placed by a seeded draw, balanced on question kind (count / ratio /
  refusal) and multi-turn, with the blind set at 22 questions.

    python experiments/split_layer1.py            # print the split
    python experiments/split_layer1.py --write    # also write testset/split_layer1.json
"""
from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "testset" / "candidates.jsonl"
OUT = ROOT / "testset" / "split_layer1.json"
SEED = 20261212
BLIND_SIZE = 22
PINNED_TUNING = "F01"

# qid -> family, for questions that share a family; every other layer-1 question is its own family.
FAMILIES: dict[str, list[str]] = {
    # C-005's context is C-004 verbatim; C-054, C-071 carry the same ILIKE '%citi%' trap;
    # C-073 is C-004's skeleton (sub-issue share of its parent issue);
    # C-027 is C-054's skeleton (signed % change between two periods, base-period trap).
    # C-050 (same overdraft sub-issue as C-073, whole-scope denominator) is NOT in this family:
    # it shares a denominator decision, not SQL (YJ, 2026-12-12).
    "F01": ["C-004", "C-005", "C-054", "C-071", "C-073", "C-027"],
    # both wording variants of one sub-issue / issue must be counted
    "F02": ["C-018", "C-019"],
    # share closed with monetary relief; trap = relief of any kind
    "F03": ["C-047", "C-069"],
    # ROW_NUMBER rank of companies by credit card complaints, 2025
    "F04": ["C-064", "C-065"],
    # count of state-field values passing a strict comparison (ties excluded)
    "F05": ["C-033", "C-066"],
    # C-032 / C-063 are separate families: C-063 adds a two-period comparison (YJ, 2026-12-12).
}


def load_layer1() -> list[dict]:
    rows = [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [r for r in rows if r["status"] == "candidate"
            and (r["type"] == "statistic"
                 or (r["type"] == "refusal" and r.get("refusal_reason") != "not_found"))]


def kind(q: dict) -> str:
    if q["type"] == "refusal":
        return "refusal"
    return "ratio" if "100.0" in (q.get("reference_sql") or "") else "count"


def strata(q: dict) -> tuple[str, bool]:
    return kind(q), bool(q.get("context_turns"))


def split(questions: list[dict]) -> dict:
    by_id = {q["id"]: q for q in questions}
    fam_of = {qid: f for f, ids in FAMILIES.items() for qid in ids}
    unknown = set(fam_of) - set(by_id)
    if unknown:
        raise SystemExit(f"family table names non-layer-1 questions: {sorted(unknown)}")
    families: dict[str, list[str]] = {f: list(ids) for f, ids in FAMILIES.items()}
    for qid in sorted(by_id):
        if qid not in fam_of:
            families[f"S-{qid}"] = [qid]

    total = Counter(kind(q) for q in questions)
    total_multi = sum(strata(q)[1] for q in questions)
    share = BLIND_SIZE / len(questions)
    target = {k: total[k] * share for k in total}
    target_multi = total_multi * share

    side = {PINNED_TUNING: "tuning"}
    blind_k: Counter = Counter()
    blind_multi = 0
    blind_n = 0

    rng = random.Random(SEED)
    rest = [f for f in families if f != PINNED_TUNING]
    rng.shuffle(rest)

    def cost(bk: Counter, bm: int, bn: int) -> float:
        return (sum(abs(bk[k] - target[k]) for k in total) + abs(bm - target_multi)
                + 2 * abs(bn - BLIND_SIZE))

    for f in rest:
        ks = Counter(kind(by_id[q]) for q in families[f])
        m = sum(strata(by_id[q])[1] for q in families[f])
        n = len(families[f])
        c_blind = cost(blind_k + ks, blind_multi + m, blind_n + n)
        c_tune = cost(blind_k, blind_multi, blind_n)
        go_blind = c_blind < c_tune or (c_blind == c_tune and rng.random() < 0.5)
        if go_blind:
            side[f] = "blind"
            blind_k += ks
            blind_multi += m
            blind_n += n
        else:
            side[f] = "tuning"

    out = {"seed": SEED, "blind_size_target": BLIND_SIZE, "pinned_tuning_family": PINNED_TUNING,
           "families": families, "family_side": side}
    for s in ("tuning", "blind"):
        out[s] = sorted(q for f, ids in families.items() if side[f] == s for q in ids)
    return out


def summary(res: dict, questions: list[dict]) -> str:
    by_id = {q["id"]: q for q in questions}
    lines = []
    for s in ("tuning", "blind"):
        ids = res[s]
        k = Counter(kind(by_id[q]) for q in ids)
        m = sum(strata(by_id[q])[1] for q in ids)
        lines.append(f"{s}: {len(ids)}  count {k['count']}  ratio {k['ratio']}  refusal {k['refusal']}"
                     f"  multi-turn {m}")
        lines.append("  " + " ".join(ids))
    lines.append("multi-question families: " + "; ".join(
        f"{f}->{res['family_side'][f]}" for f in FAMILIES))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--write", action="store_true")
    args = p.parse_args(argv)
    questions = load_layer1()
    if len(questions) != 45:
        raise SystemExit(f"expected 45 layer-1 questions, found {len(questions)}")
    res = split(questions)
    print(summary(res, questions))
    if args.write:
        OUT.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

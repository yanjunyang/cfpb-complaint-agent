"""Retrieval ablation: exact vector search, BM25 and RRF on the 10 retrieval-sensitive layer-2 questions.

No agent and no LLM. Rules, fixed before the run:
- the primary comparison is hybrid (RRF) against vector at recall@10; the others are listed, not concluded from;
- questions are paired; a difference needs at least 6 wins and 0 losses, or at least 8 wins and 1 loss.

    PYTHONPATH=src uv run python experiments/retrieval_ablation.py --pool-c001   # C-001 pool only, for labelling
    PYTHONPATH=src uv run python experiments/retrieval_ablation.py               # the comparison

All three retrievers rank the same chunks after the same filter, with the pooling query of the question.
BM25 is recomputed for every question with the stop list of add_layer2_questions.py; ranks stored in testset/pools are used
only to check the vector side. Blind questions: win / loss / tie counts and one unlabelled total are the only
things printed or written, never a recall or a question id with a result.
"""
from __future__ import annotations

import datetime
import json
import math
import subprocess
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

import numpy as np

from add_layer2_questions import B, K1, POOL_K, RRF_C, RRF_DEPTH, best_per_complaint, in_scope, tokens
from complaint_agent.embedding import BgeEmbedder
from complaint_agent.pipeline.build_index import load_rows, make_chunks

ROOT = Path(__file__).resolve().parents[1]
TESTSET = ROOT / "testset"
C001_DIR = TESTSET / "retrieval_ablation"          # not in the test set: C-001 itself stays unchanged
C001_POOL, C001_LABELS = C001_DIR / "C-001_pool.jsonl", C001_DIR / "C-001_labels.jsonl"
C001_QUERY = "I paid on time but the bank held or did not credit my payment and my card was restricted"
KS = (10, 20)
PAIRS = (("rrf", "vector"), ("bm25", "vector"), ("rrf", "bm25"))
PRIMARY = ("rrf", "vector", 10)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open()]


def c001_scopes(q: dict) -> list[dict]:
    return [{"qid": "C-001", "query": C001_QUERY, "filters": {**q["required_filters_step2"], "company": e["company"]}}
            for e in q["gold_step1"]]


def build_corpus(embedder, scopes: list[dict]):
    """BM25 statistics over the whole corpus; chunks are kept only for the scopes."""
    rows = load_rows()
    by_id = {r["complaint_id"]: r for r in rows}
    kept, tfs, df, n, words = [], [], Counter(), 0, 0
    for a in range(0, len(rows), 2000):
        for c in make_chunks(rows[a:a + 2000], embedder.tokenizer):
            tf = Counter(tokens(c["text"]))
            df.update(tf.keys())
            n, words = n + 1, words + sum(tf.values())
            if any(in_scope(by_id[c["metadata"]["complaint_id"]], s["filters"]) for s in scopes):
                kept.append(c)
                tfs.append(tf)
    print(f"{n:,} chunks, {len(df):,} BM25 terms, {len(kept):,} chunks in scope", flush=True)
    return by_id, kept, tfs, df, n, words / n


def rank(embedder, corpus, query: str, filters: dict) -> dict[str, list[str]]:
    """{"vector" | "bm25" | "rrf": complaint ids, best first}. Same formulas as add_layer2_questions.pool()."""
    by_id, kept, tfs, df, n, avg = corpus
    idx = [i for i, c in enumerate(kept) if in_scope(by_id[c["metadata"]["complaint_id"]], filters)]
    scope = [kept[i] for i in idx]
    order = sorted(range(len(scope)), key=lambda j: len(scope[j]["token_ids"]))
    vec = np.zeros((len(scope), 384), dtype=np.float32)
    for a in range(0, len(order), 16):
        part = order[a:a + 16]
        vec[part] = embedder.embed_windows([scope[j]["token_ids"] for j in part])

    def bm25(tf: Counter) -> float:
        size = sum(tf.values())
        return sum(math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) * tf[t] * (K1 + 1)
                   / (tf[t] + K1 * (1 - B + B * size / avg)) for t in set(tokens(query)) if tf[t])

    v = [c for c, _ in best_per_complaint(scope, vec @ embedder.embed_query(query))]
    b = [c for c, _ in best_per_complaint(scope, [bm25(tfs[i]) for i in idx])]
    fused: dict[str, float] = defaultdict(float)
    for ranked in (v, b):
        for r, cid in enumerate(ranked[:RRF_DEPTH], 1):
            fused[cid] += 1 / (RRF_C + r)
    return {"vector": v, "bm25": b, "rrf": sorted(fused, key=lambda c: (-fused[c], c))}


def pool_c001(q: dict) -> int:
    if C001_POOL.exists():
        sys.exit(f"{C001_POOL} exists")
    embedder, scopes = BgeEmbedder(), c001_scopes(q)
    corpus = build_corpus(embedder, scopes)
    out = []
    for s in scopes:
        ranks = rank(embedder, corpus, s["query"], s["filters"])
        ids = sorted({c for r in ranks.values() for c in r[:POOL_K]}, key=int)
        print(f"{s['filters']['company']}: {len(ids)} in pool")
        # Ranks are left out on purpose: the labellers must not see which retriever found a complaint.
        out += [{**s, "complaint_id": c, "narrative": corpus[0][c]["narrative"]} for c in ids]
    C001_DIR.mkdir(exist_ok=True)
    C001_POOL.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out))
    return 0


def load_scopes(questions: dict, sensitive: list[str]) -> list[dict]:
    """One entry per question and company: query, filters, labelled ids, relevant ids."""
    out = []
    for qid in sensitive:
        q = questions[qid]
        if qid == "C-001":
            labels = read_jsonl(C001_LABELS)
            pool = {r["complaint_id"]: r for r in read_jsonl(C001_POOL)}
            if {r["complaint_id"] for r in labels} != set(pool):
                sys.exit("C-001: labels and pool do not cover the same complaints")
            for s in c001_scopes(q):
                ids = {r["complaint_id"] for r in labels
                       if pool[r["complaint_id"]]["filters"]["company"] == s["filters"]["company"]}
                # Complaints a human confirmed earlier count as relevant even if no retriever put them in the pool.
                known = set(q["relevant_ids_by_entity"][s["filters"]["company"]])
                out.append({**s, "labelled": ids | known, "stored": None,
                            "relevant": {r["complaint_id"] for r in labels if r["label"] == "R"} & ids | known})
            continue
        pool = read_jsonl(TESTSET / "pools" / f"{qid}.jsonl")
        relevant = set(q.get("relevant_ids") or []) | {c for v in (q.get("relevant_ids_by_entity") or {}).values() for c in v}
        out.append({"qid": qid, "query": pool[0]["query"], "filters": pool[0]["filters"], "relevant": relevant,
                    "labelled": {r["complaint_id"] for r in pool} | relevant,
                    "stored": {r["complaint_id"]: r["ranks"]["vector"] for r in pool if r["ranks"]["vector"]}})
    if empty := [s["qid"] for s in out if not s["relevant"]]:
        sys.exit(f"no relevant complaint: {empty}")
    return out


def main() -> int:
    questions = {q["id"]: q for q in read_jsonl(TESTSET / "candidates.jsonl")}
    if "--pool-c001" in sys.argv:
        return pool_c001(questions["C-001"])
    split = json.loads((TESTSET / "split_layer2.json").read_text())
    sensitive = split["retrieval_sensitive"]
    scopes = load_scopes(questions, sensitive)
    embedder = BgeEmbedder()
    corpus = build_corpus(embedder, scopes)

    parts = defaultdict(lambda: defaultdict(list))      # qid -> (retriever, k) -> [recall per company]
    unlabelled = {"tuning": Counter(), "blind": 0}
    bad = 0
    for i, s in enumerate(scopes, 1):
        print(f"scope {i} of {len(scopes)}", flush=True)
        ranks = rank(embedder, corpus, s["query"], s["filters"])
        if s["stored"] is not None:
            bad += {c: r for r, c in enumerate(ranks["vector"][:POOL_K], 1)} != s["stored"]
        extra = {name: len(set(r[:POOL_K]) - s["labelled"]) for name, r in ranks.items()}
        if s["qid"] in split["blind"]:
            unlabelled["blind"] += len({c for r in ranks.values() for c in r[:POOL_K]} - s["labelled"])
        else:
            unlabelled["tuning"].update(extra)
        for name, r in ranks.items():
            for k in KS:
                parts[s["qid"]][name, k].append(Fraction(len(set(r[:k]) & s["relevant"]), len(s["relevant"])))
    print(f"vector ranks against the stored pools: {'all match' if not bad else f'{bad} pool(s) differ'}")
    if bad:
        return 1
    # C-001 asks about two companies: its recall is the mean of the two.
    recall = {qid: {key: sum(v) / len(v) for key, v in d.items()} for qid, d in parts.items()}

    def wlt(qids, a, b, k):
        diffs = [recall[q][a, k] - recall[q][b, k] for q in qids]
        return [sum(d > 0 for d in diffs), sum(d < 0 for d in diffs), sum(d == 0 for d in diffs)]

    tuning = [q for q in sensitive if q in split["tuning"]]
    blind = [q for q in sensitive if q in split["blind"]]
    names = {"vector": "vector", "bm25": "BM25", "rrf": "hybrid (RRF)"}
    out = ["# Retrieval ablation", "", "Wins / losses / ties by question, first retriever against second.", "",
           "| pair | k | tuning | blind | all | verdict |", "|---|---|---|---|---|---|"]
    result = {"comparisons": []}
    for a, b in PAIRS:
        for k in KS:
            t, bl, al = (wlt(qs, a, b, k) for qs in (tuning, blind, sensitive))
            hi, lo = max(al[:2]), min(al[:2])
            passed = (hi >= 6 and lo == 0) or (hi >= 8 and lo <= 1)
            primary = (a, b, k) == PRIMARY
            verdict = ("DIFFERENT" if passed else "cannot tell") if primary else "listed only"
            out.append(f"| {names[a]} vs {names[b]}{' (primary)' if primary else ''} | {k} | "
                       + " | ".join("/".join(map(str, x)) for x in (t, bl, al)) + f" | {verdict} |")
            result["comparisons"].append({"a": a, "b": b, "k": k, "primary": primary, "tuning": t, "blind": bl, "all": al})
    out += ["", "Tuning questions, pooled recall:", "",
            "| question | relevant | " + " | ".join(f"{names[n]} @{k}" for k in KS for n in names) + " |",
            "|---" * (2 + len(KS) * len(names)) + "|"]
    for qid in tuning:
        rel = sum(len(s["relevant"]) for s in scopes if s["qid"] == qid)
        out.append(f"| {qid} | {rel} | " + " | ".join(f"{float(recall[qid][n, k]):.0%}" for k in KS for n in names) + " |")
    result["tuning_recall"] = {q: {f"{n}@{k}": float(recall[q][n, k]) for n in names for k in KS} for q in tuning}
    result["unlabelled_in_top20"] = {"tuning_by_retriever": {n: unlabelled["tuning"][n] for n in names},
                                     "blind_total": unlabelled["blind"]}
    out += ["", f"Unlabelled complaints in the top {POOL_K}, counted as not relevant: tuning "
            + ", ".join(f"{names[n]} {unlabelled['tuning'][n]}" for n in names) + f"; blind {unlabelled['blind']} in total."]
    text = "\n".join(out) + "\n"
    print(text)
    if "--write" in sys.argv:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        d = ROOT / "runs" / f"{datetime.datetime.now():%Y%m%d-%H%M%S}-retrieval-ablation"
        d.mkdir(parents=True)
        (d / "report.md").write_text(text)
        (d / "result.json").write_text(json.dumps({"commit": commit, "c001_query": C001_QUERY, **result}, indent=1))
        print(f"written to {d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

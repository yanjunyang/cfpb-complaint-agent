"""Add the layer-2 content questions C-112 to C-116: pools, unlabelled candidates, labelling sheet.

Why these five: the November questions have too few narratives in scope for the retrieval ablation (any
retriever returns the whole scope). Each new one has 200+ narratives in scope, and 20 random ones would
satisfy the question less than half the time. Two were drafted by Gemini Neon, three by Claude; question
and criterion wording approved by YJ on 2026-12-28.

    PYTHONPATH=src uv run python experiments/add_layer2_questions.py           # build and check only
    PYTHONPATH=src uv run python experiments/add_layer2_questions.py --write   # write the files

Pooling follows testset/layer2_coverage.md: exact vector search, BM25 (k1 = 1.5, b = 0.75) and RRF (c = 60)
of the top 100 of each, top 20 complaints of each merged. Vectors are computed here from the parquet with
the project's chunker and embedder, so the Chroma index is not opened. The vector side is checked against the
C-089 pool. The BM25 stop list of the deleted November stack is lost; STOP below is a new one, so BM25
ranks are close to the old pools, not identical (the overlap on C-089 is printed).

RELEVANCE IS NOT DECIDED HERE: questions are written as "unlabelled"; `probable` IDs go only into the
author field and are not shown in the sheet.
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from complaint_agent.embedding import BgeEmbedder
from complaint_agent.eval.testset_schema import _adapter
from complaint_agent.pipeline.build_index import load_rows, make_chunks

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "testset" / "candidates.jsonl"
POOLS = ROOT / "testset" / "pools"
SHEET = ROOT / "testset" / "layer2_labelling_c112_c116.md"
CREATED = "2026-12-28"
POOL_K, RRF_DEPTH, RRF_C, K1, B = 20, 100, 60, 1.5, 0.75
STOP = set("a an and are as at be been but by did do does for from had has have he her his i if in into is it its "
           "me my not of on or our she so that the their them then there they this to was we were what when which "
           "who will with you your redacted date".split())

CC, CS = "Credit card", "Checking or savings account"
CITI, COF = "CITIBANK, N.A.", "CAPITAL ONE FINANCIAL CORPORATION"
Y25 = ["2025-01-01", "2025-12-31"]

SPECS = [
    dict(id="C-112", min_citations=2,
         filters={"product": CC, "company": CITI, "sub_issue": "Problem with fees", "date_received": Y25},
         question="In 2025 credit card complaints against Citi with the sub-issue 'Problem with fees', did any consumer say "
                  "they were charged a cash advance fee on a transaction they had made as a purchase or payment, not as a "
                  "cash withdrawal? Give two examples.",
         criterion="Relevant only if both are stated: (1) Citi charged a cash advance fee on a transaction the consumer made,"
                   " and (2) nothing in the narrative says the consumer was taking out cash or moving money to their own bank"
                   " account. Purchases, gambling or lottery, digital wallet top-ups and transfers to other people all count."
                   " The type of transaction does not have to be named, and it does not matter whether the fee was disclosed "
                   "in fine print. Not relevant: cash taken from an ATM or a bank; money moved from the card to the "
                   "consumer's own bank account; a transaction the consumer did not make; other fees.",
         query="charged a cash advance fee on a purchase or payment that was not a cash withdrawal",
         probable=["13177673", "16954284", "17273435", "17861455", "18112288"],
         wrong=["cites cash advance fees on withdrawals the consumer meant to make, or on transactions they did not make",
                "cites other fees (annual, late, foreign transaction)", "gives one example when two are asked"],
         tags=["entity_normalisation", "similar_documents"]),
    dict(id="C-113", min_citations=2,
         filters={"product": CC, "company": COF, "sub_issue": "Card opened without my consent or knowledge", "date_received": Y25},
         question="In 2025 credit card complaints against Capital One with the sub-issue 'Card opened without my consent or "
                  "knowledge', did any consumer say a family member, spouse or ex-spouse opened the card in their name? Give "
                  "two examples.",
         criterion="Relevant only if both are stated: (1) a Capital One card was opened in the consumer's name without their "
                   "consent (the sub-issue already says so; the narrative need not repeat it), and (2) the narrative names a "
                   "family member, spouse or ex-spouse as the person who opened it. Not "
                   "relevant: opened by a stranger or an unknown person; the consumer only suspects a relative; a relative is "
                   "mentioned but is not the one who opened the card; the consumer knew about the card.",
         query="a family member or ex-spouse opened a credit card in my name without my consent",
         probable=["12541288", "13213060", "13866986", "14606129", "16217449"],
         wrong=["cites identity theft by a stranger, the bulk of this sub-issue",
                "cites complaints that mention a relative who did not open the card", "gives one example when two are asked"],
         tags=["entity_normalisation", "similar_documents"]),
    dict(id="C-114", min_citations=2,
         filters={"product": CS, "company": CITI, "sub_issue": "Deposits and withdrawals", "date_received": Y25},
         question="In 2025 checking or savings complaints against Citi with the sub-issue 'Deposits and withdrawals', did any "
                  "consumer say they put cash into an ATM as a deposit and the money was not credited to their account? Give "
                  "two examples.",
         criterion="Relevant only if both are stated: (1) the consumer put cash into an ATM as a deposit and the machine kept "
                   "it, and (2) all or part of it was not credited to the account. Not relevant: a withdrawal that gave no "
                   "cash; a check deposit, or cash the consumer put in by mistake under the check option; cash that was "
                   "credited but the account was then frozen or closed.",
         query="deposited cash at the ATM and the money was never credited to my account",
         probable=["13179029", "14767841", "15268094", "16334932", "17047037"],
         wrong=["cites check deposits that were held or rejected", "cites ATM withdrawals that gave no cash",
                "gives one example when two are asked"],
         tags=["entity_normalisation", "similar_documents"]),
    dict(id="C-115", min_citations=2,
         filters={"product": CC, "company": "DISCOVER BANK",
                  "sub_issue": "Credit card company isn't resolving a dispute about a purchase on your statement",
                  "date_received": Y25},
         question="In 2025 credit card complaints against Discover with the sub-issue 'Credit card company isn't resolving a "
                  "dispute about a purchase on your statement', did any consumer say the item they received was counterfeit? "
                  "Give two examples.",
         criterion="Relevant only if the consumer says the goods they received were counterfeit, fake or a replica. Not "
                   "relevant: a fake website, seller or hotel listing; goods that never arrived; poor quality or the wrong "
                   "item with no claim that it was counterfeit; forged documents or signatures.",
         query="the item I received was counterfeit",
         probable=["11912492", "14218774", "15675880", "18296712"],
         wrong=["cites fake websites or listings, or goods that never arrived",
                "cites wrong or defective goods not said to be counterfeit", "gives one example when two are asked"],
         tags=["entity_normalisation", "similar_documents"]),
    dict(id="C-116", min_citations=3,
         filters={"product": CC, "company": COF, "sub_issue": "Problem with rewards from credit card", "date_received": Y25},
         question="In 2025 credit card complaints against Capital One with the sub-issue 'Problem with rewards from credit "
                  "card', did any consumer say they tried to transfer their miles or points to an airline or hotel partner "
                  "and could not? Give three examples.",
         criterion="Relevant only if the consumer tried to transfer miles or points to an airline or hotel partner and the "
                   "transfer did not go through, whatever the reason (system error, identity verification, name mismatch). "
                   "If the partner's name is redacted, it counts only when the narr"
                   "ative mentions a flight, airline, hotel or travel partner. Not "
                   "relevant: points lost because the account was closed; problems redeeming for cash, gift cards or travel "
                   "bookings; a completed transfer the consumer wants reversed.",
         query="unable to transfer miles or points to an airline or hotel partner",
         probable=["11545193", "13078022", "13173762", "14875272", "15017027"],
         wrong=["cites points forfeited when the account was closed", "cites redemption problems with no partner transfer",
                "gives fewer than three examples"],
         tags=["entity_normalisation", "similar_documents"]),
]


def tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]


def in_scope(row: dict, f: dict) -> bool:
    lo, hi = (int(d.replace("-", "")) for d in f["date_received"])
    return lo <= row["date_received_key"] <= hi and all(row[k] == v for k, v in f.items() if k != "date_received")


def best_per_complaint(chunks: list[dict], scores) -> list[tuple[str, str]]:
    """[(complaint_id, chunk_id)] by falling score, best chunk of each complaint; zero scores are dropped."""
    seen: dict[str, str] = {}
    for i in sorted(range(len(chunks)), key=lambda i: (-scores[i], chunks[i]["id"])):
        if scores[i] > 0:
            seen.setdefault(chunks[i]["metadata"]["complaint_id"], chunks[i]["id"])
    return list(seen.items())


def main(write: bool) -> int:
    rows, embedder = load_rows(), BgeEmbedder()
    by_id = {r["complaint_id"]: r for r in rows}
    old = [json.loads(line) for line in (POOLS / "C-089.jsonl").open()]     # the November pool used as a check below
    scopes = [s["filters"] for s in SPECS] + [old[0]["filters"]]
    # BM25 statistics cover the whole corpus; only chunks of the scopes above are kept in memory.
    chunks, tfs, df, n, words = [], [], Counter(), 0, 0
    for a in range(0, len(rows), 2000):
        for c in make_chunks(rows[a:a + 2000], embedder.tokenizer):
            tf = Counter(tokens(c["text"]))
            df.update(tf.keys())
            n, words = n + 1, words + sum(tf.values())
            if any(in_scope(by_id[c["metadata"]["complaint_id"]], f) for f in scopes):
                chunks.append(c)
                tfs.append(tf)
    avg = words / n
    print(f"{n:,} chunks, {len(df):,} BM25 terms, {len(chunks):,} chunks in scope")

    def pool(query: str, filters: dict) -> tuple[list[dict], int]:
        idx = [i for i, c in enumerate(chunks) if in_scope(by_id[c["metadata"]["complaint_id"]], filters)]
        scope = [chunks[i] for i in idx]
        order = sorted(range(len(scope)), key=lambda j: len(scope[j]["token_ids"]))     # little padding
        vec = np.zeros((len(scope), 384), dtype=np.float32)
        for a in range(0, len(order), 16):
            part = order[a:a + 16]
            vec[part] = embedder.embed_windows([scope[j]["token_ids"] for j in part])
        v = best_per_complaint(scope, vec @ embedder.embed_query(query))

        def bm25(tf: Counter) -> float:
            size = sum(tf.values())
            return sum(math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) * tf[t] * (K1 + 1)
                       / (tf[t] + K1 * (1 - B + B * size / avg)) for t in set(tokens(query)) if tf[t])
        b = best_per_complaint(scope, [bm25(tfs[i]) for i in idx])
        fused: dict[str, float] = defaultdict(float)
        for ranked in (v, b):
            for rank, (cid, _) in enumerate(ranked[:RRF_DEPTH], 1):
                fused[cid] += 1 / (RRF_C + rank)
        r = sorted(fused, key=lambda c: (-fused[c], c))
        ranks = {name: {cid: k for k, cid in enumerate(ids[:POOL_K], 1)}
                 for name, ids in (("vector", [c for c, _ in v]), ("bm25", [c for c, _ in b]), ("rrf", r))}
        chunk_of = {**dict(b), **dict(v)}
        out = []
        for cid in sorted(set().union(*ranks.values()), key=int):
            row = by_id[cid]
            out.append({"query": query, "filters": filters, "complaint_id": cid, "chunk_id": chunk_of[cid],
                        "ranks": {k: ranks[k].get(cid) for k in ranks},
                        **{k: row[k] for k in ("company", "product", "issue", "sub_issue", "state")},
                        "date_received": row["date_received_key"], "narrative": row["narrative"]})
        return out, len({c["metadata"]["complaint_id"] for c in scope})

    # The November C-089 pool must come out again on the vector side.
    new, _ = pool(old[0]["query"], old[0]["filters"])
    side = lambda rs, k: {r["complaint_id"]: r["ranks"][k] for r in rs if r["ranks"][k]}  # noqa: E731
    same = side(old, "vector") == side(new, "vector")
    print(f"C-089 check: vector ranks {'match' if same else 'MISMATCH'}; "
          f"BM25 top 20 shares {len(side(old, 'bm25').keys() & side(new, 'bm25').keys())} of 20")
    if not same:
        return 1

    import duckdb
    con = duckdb.connect()
    parquet = str(ROOT / "data" / "processed" / "complaints.parquet")
    existing = [json.loads(line) for line in CANDIDATES.open()]
    if clash := {q["id"] for q in existing} & {s["id"] for s in SPECS}:
        sys.exit(f"already in candidates.jsonl: {sorted(clash)}")
    records, built = [], {}
    for s in SPECS:
        f = s["filters"]
        built[s["id"]], with_narrative = pool(s["query"], f)
        total = con.execute(f"SELECT COUNT(*) FROM read_parquet('{parquet}') WHERE product = ? AND company = ? AND sub_issue = ? "
                            "AND date_received BETWEEN ? AND ?",
                            [f["product"], f["company"], f["sub_issue"], *f["date_received"]]).fetchone()[0]
        rec = {"id": s["id"], "created": CREATED, "question": s["question"], "status": "unlabelled", "type": "content",
               "content_subtype": "locked_detail", "expected_tools": ["sql", "rag"], "relevance_criterion": s["criterion"],
               "required_filters": f, "min_citations": s["min_citations"], "relevant_ids": [],
               "probable_relevant_ids": s["probable"], "gold_is_complete": False,
               "scope_size": {"complaints_all_rows": total, "with_narrative": with_narrative},
               "known_distractor_ids": {}, "wrong_answer_patterns": s["wrong"], "difficulty_tags": s["tags"],
               "notes": "Added 2026-12-28 for the retrieval ablation (experiments/add_layer2_questions.py); wording approved by "
                        f"YJ. Scope: {total} complaints, {with_narrative} with a narrative; pool = top {POOL_K} of vector, BM25 "
                        f"and RRF merged ({len(built[s['id']])} complaints): pooled recall only."}
        _adapter.validate_python(rec)
        records.append(rec)
        inside = {r["complaint_id"] for r in built[s["id"]]}
        print(f"{s['id']}: {total} complaints, {with_narrative} with a narrative, {len(inside)} in pool, "
              f"{len(inside & set(s['probable']))} of {len(s['probable'])} probable IDs in pool")
    if not write:
        return 0

    for qid, pool_rows in built.items():
        (POOLS / f"{qid}.jsonl").write_text(
            "".join(json.dumps({"qid": qid, "pool_key": "", **r}, ensure_ascii=False) + "\n" for r in pool_rows))
    with CANDIDATES.open("a") as fh:
        fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
    SHEET.write_text(sheet(records, built))
    print("written")
    return 0


def sheet(records: list[dict], built: dict[str, list[dict]]) -> str:
    out = ["# Layer 2: relevance labelling sheet, C-112 to C-116", "",
           "Generated by `experiments/add_layer2_questions.py`. Write `R` (relevant), `N` (not relevant) or `D` (distractor: not "
           "relevant, but close enough that citing it should be diagnosed) in the last column. Rows are in complaint-ID order, "
           "not retrieval order. `found by`: v = vector, b = BM25, r = RRF."]
    for rec in records:
        rows = built[rec["id"]]
        scope = "; ".join(f"{k} = {v if isinstance(v, str) else ' to '.join(v)}" for k, v in rec["required_filters"].items())
        out += ["", f"## {rec['id']}: {scope}", "",
                f"{rec['scope_size']['with_narrative']} complaints with a narrative in scope; {len(rows)} pooled below.", "",
                f"- **{rec['id']}**: {rec['question']}", f"  - criterion: {rec['relevance_criterion']}", "",
                f"| # | complaint_id | company · state · received | found by | narrative | {rec['id']} |", "|---|---|---|---|---|---|"]
        for i, r in enumerate(rows, 1):
            found = "".join(k[0] for k in ("vector", "bm25", "rrf") if r["ranks"][k])
            text = r["narrative"].replace("|", "\\|").replace("\r", "").replace("\n", "<br>")
            out.append(f"| {i} | {r['complaint_id']} | {r['company']} · {r['state'] or '-'} · {r['date_received']} | {found} | {text} |  |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    sys.exit(main("--write" in sys.argv))

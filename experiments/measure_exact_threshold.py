"""Measure the exact-search threshold for the RAG tool (design §3 "RAG 工具与 build_index.py", 检索).

The RAG tool counts the eligible chunks for a filter (n_eligible). At or below a threshold it fetches
their vectors and ranks them exactly with numpy; above it, it asks HNSW. Exact is always correct, HNSW
can silently miss under narrow filters, so the threshold is "the largest scope whose exact path is
still cheap next to the rest of an agent step".

For scopes of real filters (company / product / month combinations) sized from ~10 to ~130k chunks,
this times, median of REPEATS after one warm-up:
  count  - col.get(where, include=[])                                 (every query pays this)
  exact  - col.get(where, include=[embeddings, metadatas]) in pages of 5,000 + dot + best chunk per complaint
  hnsw   - col.query(query vector, n_results=3k, where)               (the alternative)
Scopes come from complaint counts in the parquet; the chunk count reported is Chroma's own n_eligible.

Run from the repo root on the machine that holds stores/chroma (reads only):
    uv run python experiments/measure_exact_threshold.py
Writes a table to stdout and the raw numbers to runs/adhoc/exact_threshold_<timestamp>.json.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import time
from datetime import datetime
from pathlib import Path

import duckdb
import numpy as np

from complaint_agent.embedding import BgeEmbedder
from complaint_agent.pipeline.build_index import CHROMA_PATH, PROCESSED_PARQUET, get_paged, open_collection, pool_where

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "runs" / "adhoc"
TARGETS = (10, 30, 100, 300, 1_000, 3_000, 10_000, 20_000, 40_000, 80_000)   # complaints with a narrative
REPEATS = 5
K = 10
QUERY = "the ATM kept my card and did not return it"

GROUPS = {          # candidate filter shapes; month = a calendar month of date_received
    "company": ["company"],
    "product": ["product"],
    "company+product": ["company", "product"],
    "product+month": ["product", "month"],
    "company+month": ["company", "month"],
    "company+product+month": ["company", "product", "month"],
}


def candidate_scopes() -> list[dict]:
    """[{filters, complaints}] for every group value, from the parquet (narratives only)."""
    con = duckdb.connect()
    con.execute(f"""CREATE TEMP VIEW n AS
        SELECT company, product, strftime(strptime(CAST(date_received_key AS VARCHAR), '%Y%m%d'), '%Y-%m') AS month
        FROM read_parquet('{PROCESSED_PARQUET}') WHERE consumer_complaint_narrative IS NOT NULL""")
    out = []
    for cols in GROUPS.values():
        sel = ", ".join(cols)
        for row in con.execute(f"SELECT {sel}, count(*) FROM n GROUP BY {sel}").fetchall():
            *vals, cnt = row
            if any(v is None for v in vals):
                continue
            f = {}
            for c, v in zip(cols, vals):
                if c == "month":
                    y, m = map(int, v.split("-"))
                    last = (datetime(y + (m == 12), m % 12 + 1, 1) - datetime(y, m, 1)).days
                    f["date_received"] = [f"{v}-01", f"{v}-{last:02d}"]
                else:
                    f[c] = v
            out.append({"filters": f, "complaints": cnt})
    return out


def pick_scopes(cands: list[dict]) -> list[dict]:
    """For each target size, the candidate whose complaint count is closest (ties: fewer filter fields)."""
    picked, seen = [], set()
    for t in TARGETS:
        best = min(cands, key=lambda c: (abs(np.log(c["complaints"] / t)), len(c["filters"])))
        key = json.dumps(best["filters"], sort_keys=True)
        if key not in seen:
            seen.add(key)
            picked.append(best)
    return picked


def timed(fn, repeats: int = REPEATS):
    fn()                                            # warm-up (first call loads segments / caches)
    ms, out = [], None
    for _ in range(repeats):
        t0 = time.perf_counter()
        out = fn()
        ms.append((time.perf_counter() - t0) * 1000)
    return statistics.median(ms), max(ms), out


def exact_path(col, where, qvec, k=K):
    got = get_paged(col, where, ["embeddings", "metadatas"])   # paged: one big get fails past ~32k records
    if not got["ids"]:
        return []
    sims = got["embeddings"] @ qvec
    best: dict[str, float] = {}
    for meta, s in zip(got["metadatas"], sims):
        c = meta["complaint_id"]
        if s > best.get(c, -2.0):
            best[c] = float(s)
    return sorted(best, key=lambda c: -best[c])[:k]


def hnsw_path(col, where, qvec, n_eligible, k=K):
    n = min(3 * k, n_eligible)
    if n == 0:
        return []
    res = col.query(query_embeddings=[qvec], n_results=n, where=where, include=["metadatas", "distances"])
    best: dict[str, float] = {}
    for meta, d in zip(res["metadatas"][0], res["distances"][0]):
        c = meta["complaint_id"]
        if -d > best.get(c, -9.0):
            best[c] = -d
    return sorted(best, key=lambda c: -best[c])[:k]


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--store", type=Path, default=CHROMA_PATH)
    ap.add_argument("--no-full", action="store_true", help="skip the no-filter (whole collection) row")
    args = ap.parse_args(argv)

    col = open_collection(args.store)
    qvec = BgeEmbedder().embed_query(QUERY)
    scopes = pick_scopes(candidate_scopes())
    if not args.no_full:
        scopes.append({"filters": {}, "complaints": None})

    rows = []
    print(f"{'chunks':>8} {'complaints':>10} {'count ms':>9} {'exact ms':>9} {'(max)':>7} {'hnsw ms':>8} {'top10 same':>10}  filter")
    for s in scopes:
        where = pool_where(s["filters"]) if s["filters"] else None
        count_ms, _, ids = timed(lambda: col.get(where=where, include=[])["ids"])
        n_eligible = len(ids)
        exact_ms, exact_max, exact_top = timed(lambda: exact_path(col, where, qvec))
        hnsw_ms, _, hnsw_top = timed(lambda: hnsw_path(col, where, qvec, n_eligible))
        same = exact_top == hnsw_top
        label = ", ".join(f"{k}={v}" for k, v in s["filters"].items()) or "(no filter)"
        print(f"{n_eligible:>8,} {s['complaints'] or '':>10} {count_ms:>9.0f} {exact_ms:>9.0f} {exact_max:>7.0f} "
              f"{hnsw_ms:>8.0f} {str(same):>10}  {label[:90]}")
        rows.append({"filters": s["filters"], "complaints": s["complaints"], "n_eligible": n_eligible,
                     "count_ms_median": round(count_ms, 1), "exact_ms_median": round(exact_ms, 1),
                     "exact_ms_max": round(exact_max, 1), "hnsw_ms_median": round(hnsw_ms, 1),
                     "exact_top10_equals_hnsw_top10": same})

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"exact_threshold_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps({
        "measured_at": datetime.now().isoformat(timespec="seconds"),
        "machine": f"{platform.platform()} / {platform.processor() or platform.machine()}",
        "collection_count": col.count(), "query": QUERY, "k": K, "repeats": REPEATS, "rows": rows,
    }, indent=2, ensure_ascii=False))
    print(f"\nraw numbers: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

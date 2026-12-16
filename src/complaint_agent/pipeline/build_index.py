"""Build the Chroma index the RAG tool searches (design §3 "RAG 工具与 build_index.py", §4).

    data/processed/complaints.parquet  ->  stores/chroma/   (collection `complaint_chunks`)

One record per chunk: id `<complaint_id>_<n>`, the cleaned chunk text, its bge-small vector and the
metadata the RAG tool filters on. Same source parquet as stores/complaints.duckdb ("two stores, one
source"); the narrative text lives only here.

Resumable: ids already in the collection are skipped, so an interrupted build continues where it
stopped. Ends with checks (counts, metadata against DuckDB, and the pooling-consistency check: exact
vector search on five layer-2 pools must reproduce the vector ranks stored in testset/pools/).

Run from the repo root (downloads the model on first run, about 130 MB):
    uv run python -m complaint_agent.pipeline.build_index              # build + checks
    uv run python -m complaint_agent.pipeline.build_index --check-only # checks on an existing index
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path

import duckdb
import numpy as np

from complaint_agent.embedding import MODEL_DIR, BgeEmbedder, ensure_model
from complaint_agent.pipeline.chunking import chunk_id, chunk_narrative

ROOT = Path(__file__).resolve().parents[3]
PROCESSED_PARQUET = ROOT / "data" / "processed" / "complaints.parquet"
DUCKDB_PATH = ROOT / "stores" / "complaints.duckdb"
CHROMA_PATH = ROOT / "stores" / "chroma"
POOLS = ROOT / "testset" / "pools"
COLLECTION = "complaint_chunks"

# Frozen data -> expected values are constants (the pooling stack's numbers, reproduced 2026-12-16).
EXPECTED_COMPLAINTS = 134_734
EXPECTED_CHUNKS = 156_205

# Chroma metadata accepts str / int / float / bool, not None: a NULL field is left out of the record,
# so a filter on it simply does not match (the same as SQL `=` on NULL).
META_FIELDS = ("complaint_id", "company", "product", "issue", "sub_issue", "state")
EMBED_BATCH = 32
GET_BATCH = 5_000      # ids per col.get(ids=...); 156k ids in one call exceeds SQLite's variable limit
CHECK_POOLS = ("C-074", "C-075", "C-088", "C-089", "C-090")   # whole-scope and pooled; 12 to 726 narratives

SOURCE_SQL = f"""
    SELECT complaint_id, consumer_complaint_narrative AS narrative, company, product, issue, sub_issue,
           state, date_received_key
    FROM read_parquet('{PROCESSED_PARQUET}')
    WHERE consumer_complaint_narrative IS NOT NULL
    ORDER BY complaint_id
"""


def metadata_of(row: dict) -> dict:
    meta = {k: row[k] for k in META_FIELDS if row[k] is not None}
    meta["date_received"] = int(row["date_received_key"])
    return meta


def load_rows(limit: int | None = None) -> list[dict]:
    con = duckdb.connect()
    sql = SOURCE_SQL + (f" LIMIT {int(limit)}" if limit else "")
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def make_chunks(rows: list[dict], tokenizer) -> list[dict]:
    """[{id, token_ids, text, metadata}] in complaint order."""
    out = []
    for row in rows:
        meta = metadata_of(row)
        for n, w in enumerate(chunk_narrative(row["narrative"], tokenizer)):
            out.append({"id": chunk_id(row["complaint_id"], n), "token_ids": w.token_ids,
                        "text": w.text, "metadata": meta})
    return out


def open_collection(path: Path = CHROMA_PATH, client=None):
    import chromadb
    client = client or chromadb.PersistentClient(path=str(path))
    # embedding_function=None: vectors always come from BgeEmbedder. Left unset, Chroma would embed
    # with its own default model (all-MiniLM-L6-v2) whenever it was handed text without vectors.
    col = client.get_or_create_collection(COLLECTION, embedding_function=None,
                                          configuration={"hnsw": {"space": "cosine"}})
    space = (col.configuration.get("hnsw") or {}).get("space")
    if space != "cosine":
        raise RuntimeError(f"collection {COLLECTION} exists with space={space!r}; delete stores/chroma and rebuild")
    return col


def existing_ids(col) -> set[str]:
    return set(col.get(include=[])["ids"])


def write_chunks(col, chunks: list[dict], embedder, batch: int = EMBED_BATCH, log_every: int = 200) -> dict:
    """Embed and add the chunks not yet in the collection. Returns timing stats."""
    done = existing_ids(col)
    todo = [c for c in chunks if c["id"] not in done]
    todo.sort(key=lambda c: len(c["token_ids"]))     # similar lengths per batch -> little padding
    n_tokens = sum(len(c["token_ids"]) for c in todo)
    print(f"{len(done):,} chunks already indexed, {len(todo):,} to embed ({n_tokens:,} tokens)")
    t0, written = time.time(), 0
    for i in range(0, len(todo), batch):
        part = todo[i:i + batch]
        vecs = embedder.embed_windows([c["token_ids"] for c in part])
        col.add(ids=[c["id"] for c in part], embeddings=vecs, documents=[c["text"] for c in part],
                metadatas=[c["metadata"] for c in part])
        written += len(part)
        if (i // batch) % log_every == 0 or written == len(todo):
            el = time.time() - t0
            eta = el / written * (len(todo) - written) if written else 0
            print(f"  {written:,}/{len(todo):,} chunks, {el / 60:.1f} min elapsed, ~{eta / 60:.0f} min left", flush=True)
    return {"embedded_chunks": len(todo), "embedded_tokens": n_tokens, "seconds": round(time.time() - t0, 1)}


# --------------------------------------------------------------------------- checks
def pool_where(filters: dict) -> dict:
    """Pool spec filters (testset/pools/*.jsonl) -> Chroma `where`. For this check only; the RAG tool
    translates its own parameters."""
    conds = []
    for k, v in filters.items():
        if k == "date_received":
            lo, hi = (int(d.replace("-", "")) for d in v)
            conds += [{"date_received": {"$gte": lo}}, {"date_received": {"$lte": hi}}]
        else:
            conds.append({k: {"$eq": v}})
    return conds[0] if len(conds) == 1 else {"$and": conds}


def get_paged(col, where: dict | None, include: list[str], page: int = GET_BATCH) -> dict:
    """col.get in pages of `page` records. One get that returns embeddings or metadatas for more than
    roughly 32k records fails inside Chroma with "too many SQL variables" (SQLite's limit); ids-only
    gets are fine. Returns {"ids", "embeddings" (np.ndarray or None), "metadatas"} like col.get."""
    ids, embs, metas, offset = [], [], [], 0
    while True:
        got = col.get(where=where, include=include, limit=page, offset=offset)
        if not got["ids"]:
            break
        ids += got["ids"]
        if "embeddings" in include:
            embs.append(np.asarray(got["embeddings"], dtype=np.float32))
        if "metadatas" in include:
            metas += got["metadatas"]
        if len(got["ids"]) < page:
            break
        offset += page
    return {"ids": ids, "embeddings": np.vstack(embs) if embs else None, "metadatas": metas}


def exact_top_complaints(col, where: dict, qvec: np.ndarray, k: int = 20) -> tuple[dict[str, int], int, float]:
    """Exact cosine over every eligible chunk, best chunk per complaint. -> ({complaint_id: rank}, n_eligible, ms)."""
    t0 = time.time()
    got = get_paged(col, where, ["embeddings", "metadatas"])
    ms = (time.time() - t0) * 1000
    if not got["ids"]:
        return {}, 0, ms
    sims = got["embeddings"] @ qvec
    best: dict[str, float] = {}
    for meta, s in zip(got["metadatas"], sims):
        c = meta["complaint_id"]
        if s > best.get(c, -2.0):
            best[c] = float(s)
    order = sorted(best, key=lambda c: -best[c])[:k]
    return {c: i + 1 for i, c in enumerate(order)}, len(got["ids"]), ms


def check_pools(col, embedder, qids=CHECK_POOLS) -> list[str]:
    failures = []
    for qid in qids:
        rows = [json.loads(line) for line in (POOLS / f"{qid}.jsonl").open()]
        spec = rows[0]
        mine, n_eligible, ms = exact_top_complaints(col, pool_where(spec["filters"]), embedder.embed_query(spec["query"]))
        theirs = {r["complaint_id"]: r["ranks"]["vector"] for r in rows if r["ranks"].get("vector")}
        status = "match" if mine == theirs else "MISMATCH"
        print(f"  pool {qid}: {n_eligible:,} eligible chunks, get {ms:.0f} ms, vector top {len(theirs)}: {status}")
        if mine != theirs:
            failures.append(f"pool {qid}: exact vector ranks differ from testset/pools "
                            f"(only here {sorted(set(mine) - set(theirs))}, only in pool {sorted(set(theirs) - set(mine))})")
    return failures


def check_metadata_against_duckdb(rows: list[dict]) -> list[str]:
    """Every complaint's metadata equals its row in stores/complaints.duckdb (two stores, one source)."""
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    db = {r[0]: r[1:] for r in con.execute(
        "SELECT complaint_id, company, product, issue, sub_issue, state, date_received_key FROM complaints").fetchall()}
    bad = sum(1 for r in rows if db.get(r["complaint_id"]) != tuple(
        r[k] for k in ("company", "product", "issue", "sub_issue", "state", "date_received_key")))
    return [f"{bad} complaints whose metadata differs from DuckDB"] if bad else []


def run_checks(col, rows: list[dict], chunks: list[dict], embedder, full: bool = True) -> list[str]:
    failures = []
    if full and len(rows) != EXPECTED_COMPLAINTS:
        failures.append(f"{len(rows):,} complaints with a narrative, expected {EXPECTED_COMPLAINTS:,}")
    if full and len(chunks) != EXPECTED_CHUNKS:
        failures.append(f"{len(chunks):,} chunks, expected {EXPECTED_CHUNKS:,}")
    longest = max((len(c["token_ids"]) for c in chunks), default=0)
    if longest > 510:
        failures.append(f"a chunk has {longest} tokens (> 510)")
    if col.count() != len(chunks):
        failures.append(f"collection holds {col.count():,} records, expected {len(chunks):,}")
    want = {c["id"]: c["metadata"] for c in chunks}
    bad = 0
    ids = list(want)
    for i in range(0, len(ids), GET_BATCH):      # one get per batch: SQLite caps variables per query
        stored = col.get(ids=ids[i:i + GET_BATCH], include=["metadatas"])
        bad += sum(1 for cid, m in zip(stored["ids"], stored["metadatas"]) if m != want[cid])
    if bad:
        failures.append(f"{bad} records whose stored metadata differs from the parquet")
    failures += check_metadata_against_duckdb(rows)
    if full:
        failures += check_pools(col, embedder)
    return failures


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check-only", action="store_true", help="skip embedding; run the checks on the existing index")
    ap.add_argument("--limit", type=int, help="first N complaints only (smoke run; skips count and pool checks)")
    ap.add_argument("--store", type=Path, default=CHROMA_PATH, help="Chroma directory (default stores/chroma)")
    args = ap.parse_args(argv)

    ensure_model(MODEL_DIR)
    embedder = BgeEmbedder(MODEL_DIR)
    t0 = time.time()
    rows = load_rows(args.limit)
    chunks = make_chunks(rows, embedder.tokenizer)
    print(f"{len(rows):,} narratives -> {len(chunks):,} chunks ({time.time() - t0:.0f} s)")
    col = open_collection(args.store)
    if not args.check_only:
        stats = write_chunks(col, chunks, embedder)
        stats["machine"] = f"{platform.platform()} / {platform.processor() or platform.machine()}"
        print("embedding cost (one-off, $0, record it):", json.dumps(stats))
    failures = run_checks(col, rows, chunks, embedder, full=args.limit is None)
    for f in failures:
        print("FAIL:", f)
    print("all checks passed" if not failures else f"{len(failures)} check(s) failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

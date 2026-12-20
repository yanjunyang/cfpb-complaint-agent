"""RAG tool: semantic search over complaint narratives in Chroma (project design §3 "RAG tool and build_index.py").

Division of work (design §8, 2026-12-16): parameter schema, `where` translation, value checks and tests are
drafted by Claude and reviewed by YJ; the core `search()` (filter -> n_eligible -> exact / HNSW -> dedupe)
is written by YJ.

Flow of one call:
  1. RagArgs (Pydantic) validates shapes: non-empty query, ISO dates, 1 <= k <= 20.
  2. check_filters(): every filter value must be an exact value that exists in DuckDB; otherwise an error
     text telling the agent to look the full name up with SQL ILIKE. An unknown value is an entity error,
     not `not_found`, and the two must stay apart (five questions, Q4).
  3. to_where(): parameters -> Chroma `where`. The LLM never writes Chroma syntax.
  4. search(): count eligible chunks; <= EXACT_MAX_CHUNKS -> exact cosine over all of them, else HNSW;
     keep the best chunk per complaint; top k complaints.

Two stores, one source: Chroma metadata equals DuckDB's columns (checked by build_index.py), so the
values accepted here are exactly the values the SQL tool sees.
"""

from __future__ import annotations

import datetime as dt
import json
import time
from dataclasses import dataclass, field
from typing import Any, Literal, NamedTuple

import duckdb
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from complaint_agent.eval.trace_schema import RagHitRef, RagStep
from complaint_agent.pipeline.build_index import get_paged

K_DEFAULT = 10
K_MAX = 20                  # placeholder until the baseline run (design §3)
EXACT_MAX_CHUNKS = 10_000   # measured 2026-12-17 (experiments/measure_exact_threshold.py)
HNSW_OVERFETCH = 3          # HNSW asks for HNSW_OVERFETCH * k chunks before deduping by complaint

FILTER_FIELDS = ("company", "product", "issue", "sub_issue", "state")   # string equality filters


# --------------------------------------------------------------------------- #
# Arguments
# --------------------------------------------------------------------------- #

class RagArgs(BaseModel):
    """What the LLM passes. Field descriptions are what the model sees in the tool schema."""
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, description=(
        "What to look for in the consumers' own words, as a short description of the situation "
        "(e.g. 'card restricted although payment was made on time')."))
    company: str | None = Field(None, description="Exact company name as stored in the database.")
    product: str | None = Field(None, description="Exact product value as stored in the database.")
    issue: str | None = Field(None, description="Exact issue value as stored in the database.")
    sub_issue: str | None = Field(None, description="Exact sub-issue value as stored in the database.")
    state: str | None = Field(None, description="Two-letter state code, e.g. 'CA'.")
    date_from: dt.date | None = Field(None, description="Earliest date received, inclusive (YYYY-MM-DD).")
    date_to: dt.date | None = Field(None, description="Latest date received, inclusive (YYYY-MM-DD).")
    k: int = Field(K_DEFAULT, ge=1, le=K_MAX, description=f"Number of complaints to return (max {K_MAX}).")

    @model_validator(mode="after")
    def _date_order(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError(f"date_from {self.date_from} is after date_to {self.date_to}")
        return self

    def filters(self) -> dict[str, Any]:
        """The filters that were set, in a stable order (also what the trace records as filters_applied)."""
        out: dict[str, Any] = {f: getattr(self, f) for f in FILTER_FIELDS if getattr(self, f) is not None}
        if self.date_from:
            out["date_from"] = self.date_from.isoformat()
        if self.date_to:
            out["date_to"] = self.date_to.isoformat()
        return out


# --------------------------------------------------------------------------- #
# Filter values
# --------------------------------------------------------------------------- #

def load_vocab(con: duckdb.DuckDBPyConnection) -> dict[str, frozenset[str]]:
    """Distinct non-NULL values of each filter column in DuckDB. Load once per agent and reuse.

    All complaints, not only those with narratives: a valid company with no narratives in scope is a
    real n_eligible = 0 ("no narratives here"), not an unknown name.
    """
    return {
        f: frozenset(r[0] for r in con.execute(
            f"SELECT DISTINCT {f} FROM complaints WHERE {f} IS NOT NULL").fetchall())
        for f in FILTER_FIELDS
    }


UNKNOWN_VALUE = (
    "Unknown {field} {value!r}: filter values must match the database exactly (full name, same case). "
    "Look it up first with SQL, e.g. SELECT DISTINCT {field} FROM complaints WHERE {field} ILIKE '%...%'."
)


def check_filters(args: RagArgs, vocab: dict[str, frozenset[str]]) -> str | None:
    """None if every set filter value exists in DuckDB, else one error text naming every bad value."""
    errors = [UNKNOWN_VALUE.format(field=f, value=v)
              for f, v in args.filters().items() if f in vocab and v not in vocab[f]]
    return " ".join(errors) if errors else None


def date_key(d: dt.date) -> int:
    """2025-01-15 -> 20250115, the integer stored as `date_received` in Chroma."""
    return d.year * 10_000 + d.month * 100 + d.day


def to_where(args: RagArgs) -> dict | None:
    """Filters -> Chroma `where`. None when no filter is set (Chroma rejects an empty dict)."""
    conds: list[dict] = [{f: {"$eq": getattr(args, f)}} for f in FILTER_FIELDS if getattr(args, f) is not None]
    if args.date_from:
        conds.append({"date_received": {"$gte": date_key(args.date_from)}})
    if args.date_to:
        conds.append({"date_received": {"$lte": date_key(args.date_to)}})
    if not conds:
        return None
    return conds[0] if len(conds) == 1 else {"$and": conds}


# --------------------------------------------------------------------------- #
# Result
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Hit:
    complaint_id: str
    chunk_id: str        # the complaint's best-scoring chunk
    score: float         # cosine similarity (vectors are L2-normalised: dot product = cosine)
    metadata: dict       # company, product, issue, sub_issue, state, date_received (int); NULLs absent
    text: str            # cleaned chunk text


@dataclass(frozen=True)
class RagResult:
    """One RAG call. `error` set -> nothing was searched (hits empty, n_eligible None)."""
    filters_applied: dict[str, Any]
    n_eligible: int | None                          # eligible chunks, not complaints
    search_mode: Literal["exact", "hnsw"] | None    # None when n_eligible == 0 or on error
    hits: list[Hit] = field(default_factory=list)
    hnsw_short: bool = False    # HNSW returned fewer chunks than min(n_eligible, requested): tool-level miss
    error: str | None = None
    latency_ms: int = 0

    def __post_init__(self):
        """Same idea as SqlResult: an error result carries nothing that looks like a search."""
        if self.error is not None and (self.n_eligible is not None or self.hits):
            raise ValueError("an error result has no n_eligible and no hits")

    def to_step(self, args: RagArgs) -> "RagStep":
        """The trace record of this call (trace_schema.RagStep). Takes args because RagResult holds no
        query or k (same reason as SqlResult.to_step(query)). Ids and scores only, no text.
        Written by YJ; spec: tests/test_rag_step.py."""
        hits_ref = [RagHitRef(complaint_id=h.complaint_id, chunk_id=h.chunk_id, score=h.score) for h in self.hits]

        return RagStep(
            kind="tool",
            tool="rag",
            query=args.query,
            k=args.k,
            filters_applied=self.filters_applied,
            n_eligible=self.n_eligible,
            search_mode=self.search_mode,
            hnsw_short=self.hnsw_short,
            hits=hits_ref,
            error=self.error,
            latency_ms=self.latency_ms,
        )


# --------------------------------------------------------------------------- #
# Search
# --------------------------------------------------------------------------- #

class Row(NamedTuple):
    """One scored chunk. Both retrieval paths produce these, so dedupe is written once."""
    chunk_id: str
    score: float         # cosine similarity
    metadata: dict       # as stored in Chroma, complaint_id included


def exact_rows(col, where: dict | None, qvec: np.ndarray) -> list[Row]:
    """Every eligible chunk, scored exactly. Vectors are L2-normalised, so dot product = cosine.
    Texts are not fetched here: up to EXACT_MAX_CHUNKS chunks, of which only k are shown."""
    got = get_paged(col, where, ["embeddings", "metadatas"])
    if not got["ids"]:
        return []
    sims = got["embeddings"] @ qvec
    return [Row(cid, float(s), m) for cid, s, m in zip(got["ids"], sims, got["metadatas"])]


def hnsw_rows(col, where: dict | None, qvec: np.ndarray, n: int, n_eligible: int) -> tuple[list[Row], bool]:
    """Approximate search for n chunks. -> (rows, short); short = HNSW returned fewer chunks than it
    could have (compared before dedupe, in chunks, like n and n_eligible)."""
    res = col.query(query_embeddings=[qvec.tolist()], n_results=n, where=where,
                    include=["metadatas", "distances"])
    ids, metas, dists = res["ids"][0], res["metadatas"][0], res["distances"][0]   # [0]: one query
    rows = [Row(cid, 1.0 - d, m) for cid, d, m in zip(ids, dists, metas)]       # cosine distance = 1 - sim
    return rows, len(rows) < min(n_eligible, n)


def top_complaints(rows: list[Row], k: int) -> list[Row]:
    """Best chunk per complaint (the pools' rule), highest score first, first k complaints."""
    best: dict[str, Row] = {}
    for row in rows:
        c = row.metadata["complaint_id"]
        if c not in best or row.score > best[c].score:
            best[c] = row
    return sorted(best.values(), key=lambda row: -row.score)[:k]


def search(col, embedder, args: RagArgs, vocab: dict[str, frozenset[str]],
           exact_max: int = EXACT_MAX_CHUNKS) -> RagResult:
    """One RAG call: check filters -> count eligible chunks -> score (exact or HNSW) -> best chunk per
    complaint -> top k -> fetch their texts. Only bad filter values become RagResult(error=...);
    anything else that fails is a bug and raises."""
    start = time.monotonic()
    ms = lambda: int((time.monotonic() - start) * 1000)
    filters = args.filters()

    err = check_filters(args, vocab)
    if err:
        return RagResult(filters, n_eligible=None, search_mode=None, error=err, latency_ms=ms())

    where = to_where(args)
    n_eligible = len(col.get(where=where, include=[])["ids"])    # ids-only get: fine at any size
    if n_eligible == 0:                                         # valid filters, no narratives in scope
        return RagResult(filters, n_eligible=0, search_mode=None, latency_ms=ms())

    qvec = embedder.embed_query(args.query)
    if n_eligible <= exact_max:
        mode, rows, short = "exact", exact_rows(col, where, qvec), False
    else:
        mode = "hnsw"
        rows, short = hnsw_rows(col, where, qvec, HNSW_OVERFETCH * args.k, n_eligible)

    top = top_complaints(rows, args.k)
    got = col.get(ids=[row.chunk_id for row in top], include=["documents"])
    texts = dict(zip(got["ids"], got["documents"]))     # col.get does not keep the order of `ids`
    hits = [Hit(complaint_id=row.metadata["complaint_id"], chunk_id=row.chunk_id, score=row.score,
                metadata={k: v for k, v in row.metadata.items() if k != "complaint_id"},
                text=texts[row.chunk_id])
            for row in top]
    return RagResult(filters, n_eligible=n_eligible, search_mode=mode, hits=hits,
                     hnsw_short=short, latency_ms=ms())


# --------------------------------------------------------------------------- #
# What the LLM sees
# --------------------------------------------------------------------------- #

NO_NARRATIVES = "No narratives match these filters."
LLM_HIT_FIELDS = ("company", "product")   # metadata the model sees (decided 2026-12-20)


def format_for_llm(result: RagResult) -> str:
    """Compact JSON for the tool message (decided by YJ, 2026-12-20).

    The model sees only what it acts on: complaint_id (to cite), company / product (exact values to reuse
    in SQL, e.g. rag_to_sql), and the text. Not shown, but kept in the trace: score (the order already
    ranks; raw cosine invites made-up thresholds), n_eligible (a chunk count the model could report as
    complaints; hits == [] already means 0), filters_applied (the model passed them itself).
    """
    if result.error is not None:
        return json.dumps({"error": result.error}, ensure_ascii=False)
    if not result.hits:
        return json.dumps({"hits": [], "note": NO_NARRATIVES}, ensure_ascii=False)
    return json.dumps({
        "hits": [{"complaint_id": h.complaint_id,
                  **{f: h.metadata[f] for f in LLM_HIT_FIELDS if f in h.metadata},
                  "text": h.text}
                 for h in result.hits],
    }, ensure_ascii=False)

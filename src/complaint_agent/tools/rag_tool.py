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
from importlib import metadata
import json
import time
from dataclasses import dataclass, field
from typing import Any, Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field, model_validator
from complaint_agent.pipeline import build_index as b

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
        """Same idea as SqlResult: shapes that cannot happen are rejected when the result is built."""
        if self.error is not None:
            if self.n_eligible is not None or self.search_mode is not None or self.hits or self.hnsw_short:
                raise ValueError("an error result has no n_eligible, search_mode, hits or hnsw_short")
            return
        if self.n_eligible is None or self.n_eligible < 0:
            raise ValueError("a successful result has n_eligible >= 0")
        if self.n_eligible == 0:
            if self.search_mode is not None or self.hits:
                raise ValueError("n_eligible == 0 means nothing was searched: no search_mode, no hits")
        elif self.search_mode not in ("exact", "hnsw"):
            raise ValueError("n_eligible > 0 needs search_mode 'exact' or 'hnsw'")
        if self.hnsw_short and self.search_mode != "hnsw":
            raise ValueError("hnsw_short only applies to the HNSW path")
        if not isinstance(self.latency_ms, int):
            raise ValueError("latency_ms is int milliseconds")


# --------------------------------------------------------------------------- #
# Search
# --------------------------------------------------------------------------- #

def search(col, embedder, args: RagArgs, vocab: dict[str, frozenset[str]],
           exact_max: int = EXACT_MAX_CHUNKS) -> RagResult:
    """One RAG call. Never raises for bad filter values: those become RagResult(error=...).

    Steps:
      1. err = check_filters(args, vocab); if set, return RagResult(filters_applied=args.filters(),
         n_eligible=None, search_mode=None, error=err) without embedding anything.
      2. where = to_where(args). n_eligible = number of ids from col.get(where=where, include=[])
         (ids-only gets are fine at any size; see get_paged's docstring). 0 -> return with
         search_mode=None, hits=[].
      3. qvec = embedder.embed_query(args.query)   # (384,), float32, L2-normalised
      4. n_eligible <= exact_max -> "exact":
           get_paged(col, where, ["embeddings", "metadatas", "documents"]) — get_paged currently
           collects only embeddings and metadatas; add documents there (or fetch the k winners' texts
           afterwards with col.get(ids=...)). sims = embeddings @ qvec.
         else -> "hnsw":
           n = HNSW_OVERFETCH * args.k; col.query(query_embeddings=[qvec], n_results=n, where=where,
           include=["metadatas", "documents", "distances"]). Chroma's cosine distance = 1 - similarity.
           hnsw_short = (chunks returned) < min(n_eligible, n).
      5. Dedupe: per complaint_id keep the highest-scoring chunk (same rule as the pools); sort by score
         descending; keep the first args.k. Ties: any order is fine (tests avoid ties).
      6. latency_ms covers steps 1-5 (int milliseconds).
    """
    start_time = time.monotonic()
    err = check_filters(args, vocab)
    if err:
        return RagResult(filters_applied=args.filters(), n_eligible=None, search_mode=None, error=err,
                         latency_ms=int((time.monotonic() - start_time) * 1000))
    
    where = to_where(args)
    eligible_col = col.get(where=where, include=[])
    n_eligible = len(eligible_col["ids"])

    if n_eligible == 0:
        return RagResult(filters_applied=args.filters(), n_eligible=0, search_mode=None,
                         latency_ms=int((time.monotonic() - start_time) * 1000))
    
    qvec = embedder.embed_query(args.query)
    hits_list = []
    search_mode = None
    hnsw_short = False

    if n_eligible <= exact_max:
        search_mode = "exact"
        eligible_candidates = b.get_paged(col, where, ["embeddings", "metadatas"])
        sims = eligible_candidates["embeddings"] @ qvec
        best: dict[str, dict] = {}

        for chunk_id, meta, s in zip(
            eligible_candidates["ids"],
            eligible_candidates["metadatas"],
            sims,
        ):
            c = meta["complaint_id"]
            if c not in best or s > best[c]["sim"]:
                best[c] = {"sim": float(s), "chunk_id": chunk_id, "metadata": meta}
        order = sorted(best, key=lambda c: -best[c]["sim"])[:args.k]
        # texts of the k winners in one call; col.get does not promise the order of `ids`, so map by id
        got = col.get(ids=[best[c]["chunk_id"] for c in order], include=["documents"])
        texts = dict(zip(got["ids"], got["documents"]))
        for c in order:
            metadata = best[c]["metadata"]
            metadata_dict = {}
            for k, v in metadata.items():
                if k != "complaint_id":
                    metadata_dict[k] = v
            hits_list.append(Hit(complaint_id=c, chunk_id=best[c]["chunk_id"], score=best[c]["sim"], metadata=metadata_dict, text=texts[best[c]["chunk_id"]]))
        latency_ms = int((time.monotonic() - start_time) * 1000)
        return RagResult(filters_applied=args.filters(), n_eligible=n_eligible, search_mode=search_mode, hits=hits_list, latency_ms=latency_ms)
    else:
        search_mode = "hnsw"
        n = HNSW_OVERFETCH * args.k
        res_hnsw = col.query(query_embeddings=[qvec], n_results=n, where=where, include=["metadatas", "documents", "distances"])
        
        if len(res_hnsw["ids"][0]) < min(n_eligible, n):
            hnsw_short = True

        ids = res_hnsw["ids"][0]
        metadatas = res_hnsw["metadatas"][0]
        documents = res_hnsw["documents"][0]
        sims = [1 - d for d in res_hnsw["distances"][0]]

        best: dict[str, dict] = {}
        for chunk_id, sim, metadata, document in zip(ids, sims, metadatas, documents):
            c = metadata["complaint_id"]
            if c not in best or sim > best[c]["sim"]:
                best[c] = {"sim": float(sim), "chunk_id": chunk_id, "metadata": metadata, "document": document}
        order = sorted(best, key=lambda c: -best[c]["sim"])[:args.k]
        
        for o in order:
            rec = best[o]
            metadata = rec["metadata"]
            metadata_dict = {}
            for k, v in metadata.items():
                if k != "complaint_id":
                    metadata_dict[k] = v
            hits_list.append(Hit(complaint_id=o, chunk_id=rec["chunk_id"], score=rec["sim"], metadata=metadata_dict, text=rec["document"]))
        latency_ms = int((time.monotonic() - start_time) * 1000)
        return RagResult(filters_applied=args.filters(), n_eligible=n_eligible, search_mode=search_mode, hits=hits_list, hnsw_short=hnsw_short, latency_ms=latency_ms)


# --------------------------------------------------------------------------- #
# What the LLM sees
# --------------------------------------------------------------------------- #

def format_for_llm(result: RagResult) -> str:
    """Compact JSON for the tool message. Draft; the tool description step may change it."""
    if result.error is not None:
        return json.dumps({"error": result.error}, ensure_ascii=False)
    return json.dumps({
        "filters_applied": result.filters_applied,
        "n_eligible_chunks": result.n_eligible,
        "hits": [{"complaint_id": h.complaint_id, "score": round(h.score, 4), **h.metadata, "text": h.text}
                 for h in result.hits],
    }, ensure_ascii=False)

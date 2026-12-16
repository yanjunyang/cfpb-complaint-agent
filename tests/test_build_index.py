"""Tests for pipeline/build_index.py and embedding.py (design §3 "RAG 工具与 build_index.py").

Unit tests use a temporary Chroma directory and a deterministic fake embedder, never the real store or
model. The last tests use the real model / real index and are skipped when those have not been built.
"""
from pathlib import Path

import chromadb
import numpy as np
import pytest
from tokenizers import Tokenizer, models, pre_tokenizers

from complaint_agent.embedding import MODEL_DIR, model_problems
from complaint_agent.pipeline import build_index as b

ROOT = Path(__file__).resolve().parents[1]


class FakeEmbedder:
    """Word-level tokenizer; a window's vector is a fixed function of its token ids; counts calls."""

    def __init__(self):
        vocab = {"[UNK]": 0, **{w: i + 1 for i, w in enumerate("atm card kept fee late refund the my".split())}}
        self.tokenizer = Tokenizer(models.WordLevel(vocab, unk_token="[UNK]"))
        self.tokenizer.pre_tokenizer = pre_tokenizers.WhitespaceSplit()
        self.calls = 0

    def _vec(self, ids):
        v = np.bincount(np.asarray(ids, dtype=int), minlength=16)[:16].astype(np.float32) + 0.01
        return v / np.linalg.norm(v)

    def embed_windows(self, windows):
        self.calls += 1
        return np.vstack([self._vec(w) for w in windows]).astype(np.float32)

    def embed_query(self, text):
        return self._vec(self.tokenizer.encode(text).ids)


def row(cid, text, **kw):
    base = dict(complaint_id=cid, narrative=text, company="ACME BANK", product="Credit card",
                issue="Fees or interest", sub_issue=None, state="CA", date_received_key=20250115)
    return {**base, **kw}


@pytest.fixture
def col(tmp_path):
    return b.open_collection(client=chromadb.PersistentClient(path=str(tmp_path / "chroma")))


def test_metadata_leaves_out_nulls_and_stores_date_as_int():
    m = b.metadata_of(row("1", "x", state=None))
    assert "state" not in m and "sub_issue" not in m
    assert m["date_received"] == 20250115 and m["complaint_id"] == "1"


def test_collection_is_cosine_without_default_embedding(col):
    assert col.configuration["hnsw"]["space"] == "cosine"
    assert col.configuration.get("embedding_function") is None


def test_existing_l2_collection_is_refused(tmp_path):
    client = chromadb.PersistentClient(path=str(tmp_path / "c"))
    client.create_collection(b.COLLECTION, embedding_function=None)      # Chroma's default space is l2
    with pytest.raises(RuntimeError, match="space"):
        b.open_collection(client=client)


def test_write_then_resume_skips_existing_ids(col):
    emb = FakeEmbedder()
    chunks = b.make_chunks([row("1", "atm kept my card"), row("2", "late fee")], emb.tokenizer)
    assert [c["id"] for c in chunks] == ["1_0", "2_0"]
    b.write_chunks(col, chunks, emb)
    assert col.count() == 2 and emb.calls == 1
    stats = b.write_chunks(col, chunks, emb)                              # rerun: nothing to embed
    assert stats["embedded_chunks"] == 0 and emb.calls == 1
    got = col.get(ids=["1_0"], include=["documents", "metadatas"])
    assert got["documents"] == ["atm kept my card"] and got["metadatas"][0]["company"] == "ACME BANK"


def test_pool_where():
    assert b.pool_where({"company": "X"}) == {"company": {"$eq": "X"}}
    w = b.pool_where({"company": "X", "date_received": ["2025-01-01", "2025-01-31"]})
    assert w == {"$and": [{"company": {"$eq": "X"}}, {"date_received": {"$gte": 20250101}},
                          {"date_received": {"$lte": 20250131}}]}


def test_exact_search_filters_and_keeps_best_chunk_per_complaint(col):
    emb = FakeEmbedder()
    rows = [row("1", "atm card kept"), row("2", "late fee refund"), row("3", "atm card", company="OTHER")]
    chunks = b.make_chunks(rows, emb.tokenizer)
    chunks.append({**chunks[1], "id": "2_1", "text": "atm card kept",          # a second chunk of complaint 2
                   "token_ids": emb.tokenizer.encode("atm card kept").ids})
    b.write_chunks(col, chunks, emb)
    ranks, n_eligible, _ = b.exact_top_complaints(col, b.pool_where({"company": "ACME BANK"}),
                                                  emb.embed_query("atm kept my card"))
    assert n_eligible == 3                       # chunks 1_0, 2_0, 2_1; complaint 3 filtered out
    assert set(ranks) == {"1", "2"} and sorted(ranks.values()) == [1, 2]   # complaint 2 counted once
    assert b.exact_top_complaints(col, b.pool_where({"company": "NONE"}), emb.embed_query("atm"))[:2] == ({}, 0)


@pytest.mark.skipif(bool(model_problems(MODEL_DIR)), reason="embedding model not downloaded")
def test_real_embedder_shapes_and_query_prefix():
    from complaint_agent.embedding import BgeEmbedder
    emb = BgeEmbedder()
    ids = emb.tokenizer.encode("The ATM kept my card.", add_special_tokens=False).ids
    doc = emb.embed_windows([ids])[0]
    q = emb.embed_query("The ATM kept my card.")
    assert doc.shape == q.shape == (384,)
    assert abs(float(np.linalg.norm(q)) - 1) < 1e-5
    assert float(doc @ q) < 0.9999               # the query side carries the retrieval prefix


@pytest.mark.skipif(not (ROOT / "stores" / "chroma").exists(), reason="stores/chroma not built")
def test_real_index_counts():
    col = b.open_collection()
    assert col.count() == b.EXPECTED_CHUNKS


def test_get_paged_returns_everything_past_sqlite_limit():
    """One col.get with embeddings for > ~32k records fails in Chroma ("too many SQL variables")."""
    col = b.open_collection(client=chromadb.EphemeralClient())
    n = 40_000
    for s in range(0, n, 5_000):
        col.add(ids=[f"{i}_0" for i in range(s, s + 5_000)], embeddings=[[1.0, 0.0]] * 5_000,
                metadatas=[{"complaint_id": str(i), "product": "A" if i % 2 else "B"} for i in range(s, s + 5_000)])
    got = b.get_paged(col, {"product": {"$eq": "A"}}, ["embeddings", "metadatas"])
    assert len(got["ids"]) == len(set(got["ids"])) == 20_000
    assert got["embeddings"].shape == (20_000, 2) and len(got["metadatas"]) == 20_000
    assert b.get_paged(col, {"product": {"$eq": "C"}}, ["embeddings"])["ids"] == []

"""Tests for tools/rag_tool.py (design §3 "RAG 工具与 build_index.py").

A temporary Chroma collection with hand-picked 4-d vectors and an in-memory DuckDB for the vocabulary;
never the real store or model. Scores are chosen so every ranking is tie-free.

The `search()` tests describe the behaviour YJ implements; they fail with NotImplementedError until then.
"""
import datetime as dt

import chromadb
import duckdb
import numpy as np
import pytest
from pydantic import ValidationError

from complaint_agent.pipeline import build_index as b
from complaint_agent.tools import rag_tool as r


def unit(*xs):
    v = np.asarray(xs, dtype=np.float32)
    return (v / np.linalg.norm(v)).tolist()


Q = unit(1, 0, 0, 0)

# (chunk_id, vector, metadata, text); cosine with Q in the comment
CHUNKS = [
    ("1_0", unit(0, 1, 0, 0),     dict(complaint_id="1", company="ACME BANK", product="Credit card",
                                       issue="Fees or interest", state="CA", date_received=20250115), "fee text"),       # 0.00
    ("1_1", unit(0.9, 0.1, 0, 0), dict(complaint_id="1", company="ACME BANK", product="Credit card",
                                       issue="Fees or interest", state="CA", date_received=20250115), "card kept"),      # 0.99
    ("2_0", unit(0.6, 0.8, 0, 0), dict(complaint_id="2", company="ACME BANK", product="Credit card",
                                       issue="Fees or interest", state="CA", date_received=20250301), "late fee"),       # 0.60
    ("3_0", unit(1, 0, 0, 0),     dict(complaint_id="3", company="OTHER BANK", product="Mortgage",
                                       issue="Closing", state="NY", date_received=20240610), "other"),                  # 1.00
    ("4_0", unit(0.3, 0, 0.95, 0), dict(complaint_id="4", company="ACME BANK", product="Credit card",
                                        issue="Fees or interest", sub_issue="Late fee", state="TX",
                                        date_received=20250520), "tx"),                                                  # 0.30
]


class QueryEmbedder:
    def __init__(self):
        self.calls = 0

    def embed_query(self, text):
        self.calls += 1
        return np.asarray(Q, dtype=np.float32)


@pytest.fixture
def col(tmp_path):
    c = b.open_collection(client=chromadb.PersistentClient(path=str(tmp_path / "chroma")))
    c.add(ids=[x[0] for x in CHUNKS], embeddings=[x[1] for x in CHUNKS],
          metadatas=[x[2] for x in CHUNKS], documents=[x[3] for x in CHUNKS])
    return c


@pytest.fixture(scope="module")
def vocab():
    con = duckdb.connect()
    con.execute("CREATE TABLE complaints (company VARCHAR, product VARCHAR, issue VARCHAR, "
                "sub_issue VARCHAR, state VARCHAR)")
    con.execute("""INSERT INTO complaints VALUES
        ('ACME BANK', 'Credit card', 'Fees or interest', NULL, 'CA'),
        ('ACME BANK', 'Credit card', 'Fees or interest', 'Late fee', 'TX'),
        ('OTHER BANK', 'Mortgage', 'Closing', NULL, 'NY'),
        ('BIG CU', 'Checking or savings account', 'Closing', NULL, 'WA')""")   # BIG CU: no narratives
    return r.load_vocab(con)


def args(**kw):
    return r.RagArgs(query="card restricted", **kw)


# --------------------------------------------------------------------------- #
# Arguments, vocabulary, where
# --------------------------------------------------------------------------- #

def test_args_defaults_and_bounds():
    assert args().k == r.K_DEFAULT
    for bad in (dict(k=0), dict(k=r.K_MAX + 1), dict(unknown_field="x")):
        with pytest.raises(ValidationError):
            args(**bad)
    with pytest.raises(ValidationError):
        r.RagArgs(query="")


def test_args_dates_parse_and_must_be_ordered():
    a = args(date_from="2025-01-01", date_to="2025-12-31")
    assert a.date_from == dt.date(2025, 1, 1)
    with pytest.raises(ValidationError, match="after"):
        args(date_from="2025-12-31", date_to="2025-01-01")
    with pytest.raises(ValidationError):
        args(date_from="31/12/2025")


def test_filters_lists_only_set_fields_with_iso_dates():
    assert args().filters() == {}
    assert args(company="ACME BANK", date_to="2025-06-30").filters() == {
        "company": "ACME BANK", "date_to": "2025-06-30"}


def test_vocab_has_distinct_non_null_values(vocab):
    assert vocab["company"] == {"ACME BANK", "OTHER BANK", "BIG CU"}
    assert vocab["sub_issue"] == {"Late fee"}


def test_check_filters_accepts_exact_values(vocab):
    assert r.check_filters(args(company="ACME BANK", state="CA"), vocab) is None


def test_check_filters_rejects_near_misses_and_names_every_bad_value(vocab):
    err = r.check_filters(args(company="Acme Bank", product="Credit Card"), vocab)
    assert "'Acme Bank'" in err and "'Credit Card'" in err and "ILIKE" in err


def test_where_none_single_and_combined():
    assert r.to_where(args()) is None
    assert r.to_where(args(state="CA")) == {"state": {"$eq": "CA"}}
    assert r.to_where(args(company="ACME BANK", date_from="2025-01-01", date_to="2025-03-31")) == {"$and": [
        {"company": {"$eq": "ACME BANK"}},
        {"date_received": {"$gte": 20250101}},
        {"date_received": {"$lte": 20250331}},
    ]}


def test_where_matches_the_stored_records(col):
    got = col.get(where=r.to_where(args(company="ACME BANK", date_from="2025-02-01")), include=[])
    assert sorted(got["ids"]) == ["2_0", "4_0"]


# --------------------------------------------------------------------------- #
# search() — YJ implements; these fix the expected behaviour
# --------------------------------------------------------------------------- #

def test_search_rejects_unknown_value_without_embedding(col, vocab):
    emb = QueryEmbedder()
    res = r.search(col, emb, args(company="Acme"), vocab)
    assert res.error and res.hits == [] and res.n_eligible is None and res.search_mode is None
    assert emb.calls == 0


def test_search_valid_value_with_no_narratives_is_zero_not_error(col, vocab):
    emb = QueryEmbedder()
    res = r.search(col, emb, args(company="BIG CU"), vocab)
    assert res.error is None and res.n_eligible == 0 and res.hits == [] and res.search_mode is None
    assert emb.calls == 0


def test_search_exact_ranks_dedupes_and_keeps_best_chunk(col, vocab):
    res = r.search(col, QueryEmbedder(), args(), vocab)
    assert res.search_mode == "exact" and res.n_eligible == 5
    assert [h.complaint_id for h in res.hits] == ["3", "1", "2", "4"]      # complaint 1 appears once
    h1 = res.hits[1]
    assert h1.chunk_id == "1_1" and h1.text == "card kept"
    assert h1.score == pytest.approx(0.9 / np.hypot(0.9, 0.1), abs=1e-5)
    assert h1.metadata["company"] == "ACME BANK" and h1.metadata["date_received"] == 20250115


def test_search_applies_filters_and_k(col, vocab):
    res = r.search(col, QueryEmbedder(), args(company="ACME BANK", k=2), vocab)
    assert res.filters_applied == {"company": "ACME BANK"}
    assert res.n_eligible == 4                       # chunks, not complaints
    assert [h.complaint_id for h in res.hits] == ["1", "2"]


def test_search_hnsw_path_gives_the_same_top_k(col, vocab):
    exact = r.search(col, QueryEmbedder(), args(k=3), vocab)
    hnsw = r.search(col, QueryEmbedder(), args(k=3), vocab, exact_max=0)
    assert hnsw.search_mode == "hnsw"
    assert [(h.complaint_id, h.chunk_id) for h in hnsw.hits] == [(h.complaint_id, h.chunk_id) for h in exact.hits]
    assert [h.score for h in hnsw.hits] == pytest.approx([h.score for h in exact.hits], abs=1e-5)
    assert hnsw.hnsw_short is False


def test_search_records_latency(col, vocab):
    res = r.search(col, QueryEmbedder(), args(), vocab)
    assert isinstance(res.latency_ms, int) and res.latency_ms >= 0


def test_format_for_llm_error_and_hits():
    import json
    assert json.loads(r.format_for_llm(r.RagResult({}, None, None, error="bad"))) == {"error": "bad"}
    res = r.RagResult({"state": "CA"}, 1, "exact",
                      [r.Hit("1", "1_1", 0.987654, {"company": "ACME BANK"}, "card kept")])
    body = json.loads(r.format_for_llm(res))
    assert body["hits"][0] == {"complaint_id": "1", "score": 0.9877, "company": "ACME BANK", "text": "card kept"}


def test_rag_result_rejects_impossible_shapes():
    hit = r.Hit("1", "1_1", 0.9, {}, "x")
    for bad in (
        dict(filters_applied={}, n_eligible=3, search_mode=None, error="bad"),       # error + n_eligible
        dict(filters_applied={}, n_eligible=None, search_mode=None),                 # success without count
        dict(filters_applied={}, n_eligible=0, search_mode="exact"),                 # nothing to search
        dict(filters_applied={}, n_eligible=0, search_mode=None, hits=[hit]),
        dict(filters_applied={}, n_eligible=5, search_mode=None),                    # searched but no mode
        dict(filters_applied={}, n_eligible=5, search_mode="exact", hnsw_short=True),
        dict(filters_applied={}, n_eligible=5, search_mode="exact", latency_ms=1.5),
    ):
        with pytest.raises(ValueError):
            r.RagResult(**bad)

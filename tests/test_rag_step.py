"""Tests for trace_schema.RagStep and RagResult.to_step(). EXPECTED_STEPS is the spec YJ implements against.
Ids and scores only, no narrative text; hnsw_short must reach the trace (not recomputable from hits)."""
import pytest

from complaint_agent.eval.trace_schema import RagStep
from complaint_agent.tools import rag_tool as r

ARGS = r.RagArgs(query="card restricted", company="ACME BANK", date_from="2025-01-01", k=5)
FILTERS = {"company": "ACME BANK", "date_from": "2025-01-01"}

HITS = [r.Hit("1", "1_1", 0.987654, {"company": "ACME BANK", "date_received": 20250115}, "card kept"),
        r.Hit("2", "2_0", 0.6, {"company": "ACME BANK", "date_received": 20250301}, "late fee")]

# RagResult -> the step it must become (model_dump of the RagStep)
EXPECTED_STEPS = {
    "hits": (
        r.RagResult(FILTERS, n_eligible=3, search_mode="exact", hits=HITS, latency_ms=12),
        dict(kind="tool", tool="rag", query="card restricted", k=5, filters_applied=FILTERS,
             n_eligible=3, search_mode="exact", hnsw_short=False, error=None, latency_ms=12,
             hits=[dict(complaint_id="1", chunk_id="1_1", score=0.987654),     # score not rounded
                   dict(complaint_id="2", chunk_id="2_0", score=0.6)]),
    ),
    "hnsw_short": (
        r.RagResult(FILTERS, n_eligible=40_000, search_mode="hnsw", hits=HITS[:1], hnsw_short=True,
                    latency_ms=80),
        dict(kind="tool", tool="rag", query="card restricted", k=5, filters_applied=FILTERS,
             n_eligible=40_000, search_mode="hnsw", hnsw_short=True, error=None, latency_ms=80,
             hits=[dict(complaint_id="1", chunk_id="1_1", score=0.987654)]),
    ),
    "no_narratives": (     # valid filters, nothing in scope: a real 0, not an error
        r.RagResult(FILTERS, n_eligible=0, search_mode=None, latency_ms=3),
        dict(kind="tool", tool="rag", query="card restricted", k=5, filters_applied=FILTERS,
             n_eligible=0, search_mode=None, hnsw_short=False, error=None, latency_ms=3, hits=[]),
    ),
    "bad_value": (         # unknown filter value: nothing searched
        r.RagResult(FILTERS, n_eligible=None, search_mode=None, error="Unknown company 'ACME'", latency_ms=1),
        dict(kind="tool", tool="rag", query="card restricted", k=5, filters_applied=FILTERS,
             n_eligible=None, search_mode=None, hnsw_short=False, error="Unknown company 'ACME'",
             latency_ms=1, hits=[]),
    ),
}


@pytest.mark.parametrize("name", EXPECTED_STEPS)
def test_to_step(name):
    result, expected = EXPECTED_STEPS[name]
    step = result.to_step(ARGS)
    assert isinstance(step, RagStep)
    assert step.model_dump() == expected


def test_step_holds_no_narrative_text():
    step = EXPECTED_STEPS["hits"][0].to_step(ARGS)
    dumped = step.model_dump_json()
    assert "card kept" not in dumped and "late fee" not in dumped

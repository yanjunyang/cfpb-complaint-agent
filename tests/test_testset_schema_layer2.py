"""Schema rules added on 2026-11-16 with the first layer-2 drafts (status 'unlabelled' and the three
composite patterns besides sql_to_rag). The table below is the specification: review it first.

Each case starts from a valid record and changes one thing; `error` is a fragment of the expected
message, or None when the record must validate.
"""
import copy

import pytest
from pydantic import ValidationError

from complaint_agent.eval.testset_schema import _adapter

BASE = {"id": "C-900", "created": "2026-11-16", "question": "q?", "wrong_answer_patterns": ["w"]}
F = {"product": "Credit card", "date_received": ["2025-01-01", "2025-01-31"]}
CONTENT = {**BASE, "status": "unlabelled", "type": "content", "content_subtype": "locked_detail",
           "expected_tools": ["rag"], "relevance_criterion": "c", "required_filters": F, "min_citations": 2,
           "relevant_ids": [], "probable_relevant_ids": ["1", "2"], "gold_is_complete": False}
EMPTY = {**CONTENT, "status": "candidate", "min_citations": 0, "probable_relevant_ids": [], "gold_is_complete": True}
COMPOSITE = {**BASE, "status": "unlabelled", "type": "composite", "expected_tools": ["sql", "rag"],
             "reference_sql": "SELECT 1", "required_filters_step2": F}
SQL_TO_RAG = {**COMPOSITE, "composite_pattern": "sql_to_rag", "entity_field": "company", "relevance_criterion": "c",
              "gold_step1": [{"company": "A", "n": 2}], "min_citations_per_entity": 1, "gold_is_complete": False}
RAG_TO_SQL = {**COMPOSITE, "composite_pattern": "rag_to_sql", "entity_field": "company", "surface_name": "Cash App",
              "resolved_entity": "Block, Inc.", "gold_answer": 3575, "gold_is_complete": False}
GATE = {**COMPOSITE, "status": "candidate", "composite_pattern": "sql_gates_rag", "expected_tools": ["sql"],
        "gold_step1": [{"n_complaints": 62, "n_with_narrative": 0}], "refusal_reason": "out_of_data_scope",
        "required_filters_step2": {"product": "Credit card", "date_received": ["2026-08-01", "2026-08-31"]}}
COMPARE = {**COMPOSITE, "composite_pattern": "parallel_compare", "entity_field": "state", "relevance_criterion": "c",
           "gold_step1": [{"state": "CA", "n": 92}, {"state": "FL", "n": 48}], "value_field": "n",
           "min_citations_per_entity": 1, "gold_is_complete": False}

EXPECTED = [
    # (name, base record, changes, error fragment or None)
    ("unlabelled content with empty labels validates", CONTENT, {}, None),
    ("unlabelled content must not carry relevant ids", CONTENT, {"relevant_ids": ["1", "2"]}, "relevance labels are filled in"),
    ("unlabelled content must not claim a complete gold", CONTENT, {"gold_is_complete": True}, "relevance labels are filled in"),
    ("candidate content without labels is rejected", CONTENT, {"status": "candidate"}, "fewer labelled relevant IDs"),
    ("candidate content with labels validates", CONTENT, {"status": "candidate", "relevant_ids": ["1", "2"]}, None),
    ("empty answer: min_citations 0, no relevant ids, whole scope read", EMPTY, {}, None),
    ("empty answer still needs the whole scope read", EMPTY, {"gold_is_complete": False}, "gold_is_complete True"),
    ("empty answer cannot carry relevant ids", EMPTY, {"relevant_ids": ["1"]}, "relevant_ids must be empty"),
    ("not_found is no longer a refusal reason",
     {**BASE, "status": "candidate", "type": "refusal", "refusal_reason": "not_found"}, {}, "refusal_reason"),
    ("unlabelled is not a state for statistic questions",
     {**BASE, "status": "unlabelled", "type": "statistic", "expected_tools": ["sql"], "reference_sql": "SELECT 1",
      "answer_type": "number", "gold_answer": 1}, {}, "gold needs relevance labels"),
    ("unlabelled sql_to_rag validates", SQL_TO_RAG, {}, None),
    ("candidate sql_to_rag needs confirmed ids per entity", SQL_TO_RAG, {"status": "candidate"}, "fewer confirmed IDs"),
    ("sql_to_rag rejects a field of another pattern", SQL_TO_RAG, {"value_field": "n"}, "not a field of pattern"),
    ("rag_to_sql validates", RAG_TO_SQL, {}, None),
    ("rag_to_sql needs the resolved entity", RAG_TO_SQL, {"resolved_entity": None}, "needs surface_name"),
    ("rag_to_sql keeps gold_step1 empty", RAG_TO_SQL, {"gold_step1": [{"company": "Block, Inc."}]}, "gold_step1 stays empty"),
    ("rag_to_sql retrieval obeys the narrative date bound", RAG_TO_SQL,
     {"required_filters_step2": {"date_received": ["2026-07-01", "2026-07-31"]}}, "narrative step must lie within"),
    ("sql_gates_rag validates with a scope in August 2026", GATE, {}, None),
    ("sql_gates_rag may require no tool, like a refusal", GATE, {"expected_tools": []}, None),
    ("other composites still need expected_tools", SQL_TO_RAG, {"expected_tools": []}, "expected_tools is empty"),
    ("sql_gates_rag needs the expected refusal", GATE, {"refusal_reason": None}, "needs refusal_reason"),
    ("sql_gates_rag does not expect retrieval", GATE, {"expected_tools": ["sql", "rag"]}, "retrieval is not required"),
    ("sql_gates_rag labels no relevance", GATE, {"gold_is_complete": True}, "labels no relevance"),
    ("parallel_compare validates", COMPARE, {}, None),
    ("parallel_compare needs the value column", COMPARE, {"value_field": None}, "needs value_field"),
    ("parallel_compare needs two sides", COMPARE, {"gold_step1": [{"state": "CA", "n": 92}]}, "at least two sides"),
    ("the entity filter is still derived, not written", COMPARE,
     {"required_filters_step2": {**F, "state": "CA"}}, "must not set the entity field"),
]


@pytest.mark.parametrize("name, base, changes, error", EXPECTED, ids=[e[0] for e in EXPECTED])
def test_layer2_schema_rules(name, base, changes, error):
    rec = {**copy.deepcopy(base), **changes}
    if error is None:
        _adapter.validate_python(rec)
    else:
        with pytest.raises(ValidationError, match=error):
            _adapter.validate_python(rec)

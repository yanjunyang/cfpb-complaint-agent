"""Grade one composite question from its trace. Pure code, no LLM (rules and reasons: project design §6).

    grade_composite(question, trace) -> GradeResult(passed, failure_category, failure_subtype, diagnostics)

"Entity" = a value of q.entity_field (a company, state, product or sub-issue). Words "returned", "cited",
"relevant" as in grade_content.py. Decided 2026-12-26, revised 2026-12-27 (YJ). First match wins.

Every pattern:
  1. run_error, or no final output                                  -> runtime_error        (1)
  2. refused = true                                                 -> over_refusal         (3)
  3. no tool called                                                 -> fabrication          (9)
  4. SQL never called, or RAG never called                          -> tool_selection       (4)
  5. every SQL call errored / every RAG call errored                -> sql_execution / rag_execution (6)
  6. cites an id that no RAG call returned                          -> ungrounded_citation  (8)

sql_to_rag:
  7. a gold entity the agent used was not found by counting,
     before or after the retrieval                                  -> entity_unsupported   (8)
  8. the citation rule below, per gold entity

parallel_compare:
  7. a gold count is missing from the claims text: every gold count is a SQL cell -> value_not_reported (8);
     else some SQL result was truncated -> sql_truncated (6), or not              -> sql_semantic       (6)
  8. the citation rule below, per gold entity

  Citation rule, for each gold entity (rule 8 of grade_content, with the entity as one more required filter):
     cites >= min_citations_per_entity relevant complaints          -> this entity is fine
     RAG returned enough of them                                    -> relevant_not_cited   (8)
     no RAG call had every required filter right                    -> missing_filter       (5)
     otherwise                                                      -> retrieval_miss       (7)
     Two entities that fail differently: the smaller category number is the label.

rag_to_sql:
  7. the number, graded like a statistic question (number_result)   -> its subtype
  8. the resolved entity is in no RAG hit, before or after the count -> entity_unsupported  (8)

  * Extra irrelevant citations never fail (as in grade_content); two diagnostics tell a complaint labelled
    not relevant from one nobody has labelled (cited_unlabelled: a person has to look).
  * Retrieving without the entity filter does not fail by itself, only through the citation rule.
  * rag_to_sql: surface_name_in_query is a diagnostic only. A pass with False needs a person to read the trace
    (the agent guessed Block, then searched "overdraft fees" within Block: that confirms nothing).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from complaint_agent.eval.grade_content import cited_ids, filters_cover, retrieved_ids
from complaint_agent.eval.grade_statistic import GradeResult, collect_cells, grade_statistic, normalize, sql_stats
from complaint_agent.eval.taxonomy import SUBTYPE_TO_CATEGORY
from complaint_agent.eval.testset_schema import CompositeQuestion
from complaint_agent.eval.trace_schema import TraceRecord

ROOT = Path(__file__).resolve().parents[3]
STORE = ROOT / "stores" / "complaints.duckdb"
POOLS = ROOT / "testset" / "pools"

EntityOf = Callable[[str, str], str | None]     # (complaint_id, entity_field) -> the complaint's value


# --------------------------------------------------------------------------- #
# Helpers (Claude). Facts about the trace; no pass/fail decisions here.
# --------------------------------------------------------------------------- #

@lru_cache(maxsize=1)
def _store():
    from complaint_agent.tools.sql_tool import open_readonly
    return open_readonly(STORE)


def entity_from_store(complaint_id: str, field: str) -> str | None:
    """The trace keeps complaint ids only, so the company of a hit is looked up in DuckDB."""
    row = _store().execute(f"SELECT {field} FROM complaints WHERE complaint_id = ?", [complaint_id]).fetchone()
    return row[0] if row else None


@lru_cache(maxsize=None)
def pool_ids(qid: str) -> frozenset[str]:
    """Complaints a person has labelled for this question. Empty if it was never pooled (C-001)."""
    path = POOLS / f"{qid}.jsonl"
    if not path.is_file():
        return frozenset()
    return frozenset(json.loads(ln)["complaint_id"] for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip())


def names_entity(sql: str, field: str) -> bool:
    """True if a condition compares `field` with a literal: = '...', IN ('...'), [I]LIKE '...'.
    A subquery, a join and an exclusion (<> '...', NOT IN) are not: the agent did not name the answer."""
    pattern = rf"(?<!\w){field}[\s)]*(=|IN\s*\(|I?LIKE)\s*'"
    return re.search(pattern, sql, re.IGNORECASE) is not None


def found_by_counting(q: CompositeQuestion, trace: TraceRecord, entity: str) -> bool:
    """True if some SQL call counted, did not name the entity itself, and returned `entity`. Before or
    after the retrieval are both fine (YJ 2026-12-27)."""
    for step in trace.sql_steps():
        if step.error is not None:
            continue
        query = step.args.query
        counted = re.search(r"\bCOUNT\s*\(", query, re.IGNORECASE) is not None
        if counted and not names_entity(query, q.entity_field):
            if any(entity in row for row in step.output.rows):
                return True
    return False


def entity_facts(q: CompositeQuestion, trace: TraceRecord) -> dict[str, dict[str, Any]]:
    """gold entity -> what the run did with it."""
    cited, retrieved, ok_rag = cited_ids(trace), retrieved_ids(trace), trace.rag_steps(ok_only=True)
    out = {}
    for entity in q._entities():
        relevant = set(q.relevant_ids_by_entity.get(entity, []))
        required = q.required_filters_step2.model_copy(update={q.entity_field: entity})
        out[entity] = {
            "used": bool(cited & relevant) or any(s.filters_applied.get(q.entity_field) == entity for s in ok_rag),
            "found_by_counting": found_by_counting(q, trace, entity),
            "relevant_cited": sorted(cited & relevant),
            "relevant_retrieved": sorted(retrieved & relevant),
            "filters_ok": any(filters_cover(s.filters_applied, required) for s in ok_rag),
        }
    return out


def gold_counts(q: CompositeQuestion) -> list[int]:
    """parallel_compare: the number the answer must state for each side. Empty for the other patterns."""
    return [r[q.value_field] for r in q.gold_step1] if q.value_field else []


def numbers_in_claims(trace: TraceRecord) -> set[float]:
    """Every number written in the claims ("1,234" -> 1234). Which side it belongs to is not checked."""
    text = " ".join(c.text for c in trace.final_output.claims) if trace.final_output else ""
    return {float(n.replace(",", "")) for n in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", text)}


def number_result(q: CompositeQuestion, trace: TraceRecord) -> GradeResult:
    """rag_to_sql: the answer graded by the statistic rules, as a plain number."""
    return grade_statistic(SimpleNamespace(id=q.id, answer_type="number", decimals=None, gold_answer=q.gold_answer), trace)


def entity_in_hits(q: CompositeQuestion, trace: TraceRecord, entity_of: EntityOf) -> bool:
    """rag_to_sql: some RAG hit of this run belongs to the resolved entity, before or after the count."""
    return any(entity_of(i, q.entity_field) == q.resolved_entity for i in retrieved_ids(trace))


def surface_name_in_query(q: CompositeQuestion, trace: TraceRecord, entity_of: EntityOf) -> bool:
    """rag_to_sql: some RAG call that returned the resolved entity searched for the name the user gave
    ("Cash App"; case and spaces ignored)."""
    def squash(text: str) -> str:
        return "".join(text.split()).casefold()

    return any(squash(q.surface_name) in squash(s.query)
               and any(entity_of(h.complaint_id, q.entity_field) == q.resolved_entity for h in s.hits)
               for s in trace.rag_steps(ok_only=True))


def composite_diagnostics(q: CompositeQuestion, trace: TraceRecord, entity_of: EntityOf) -> dict[str, Any]:
    """Everything the decision tree needs, plus trajectory diagnostics. Never decides pass/fail."""
    cited, relevant = cited_ids(trace), q._relevant_ids()
    labelled = pool_ids(q.id) | set(q.known_distractor_ids)
    cells = collect_cells(trace, "number", None)
    in_claims = numbers_in_claims(trace)
    return {
        **sql_stats(trace),                       # same keys as the other graders: the report pools them
        "pattern": q.composite_pattern,
        "n_rag_calls": len(trace.rag_steps()),
        "n_rag_error": len(trace.rag_steps()) - len(trace.rag_steps(ok_only=True)),
        "cited_not_retrieved": sorted(cited - retrieved_ids(trace)),
        "entities": entity_facts(q, trace) if q.composite_pattern != "rag_to_sql" else {},
        "counts_in_claims": all(n in in_claims for n in gold_counts(q)),
        "counts_in_sql": all(normalize(n, "number", None) in cells for n in gold_counts(q)),
        "entity_in_hits": entity_in_hits(q, trace, entity_of) if q.composite_pattern == "rag_to_sql" else None,
        "surface_name_in_query": surface_name_in_query(q, trace, entity_of) if q.composite_pattern == "rag_to_sql" else None,
        # rag_to_sql labels no relevance, so its citations are neither
        "cited_labelled_irrelevant": sorted((cited - relevant) & labelled) if q.min_citations_per_entity else [],
        "cited_unlabelled": sorted(cited - relevant - labelled) if q.min_citations_per_entity else [],
    }


# --------------------------------------------------------------------------- #
# Decision tree (Claude writes, YJ reviews: agreed 2026-12-26). Rules in the module docstring.
# --------------------------------------------------------------------------- #

def _citation_failure(q: CompositeQuestion, facts: dict[str, Any]) -> str | None:
    """The citation rule for one gold entity: its failure subtype, or None if it is fine."""
    if len(facts["relevant_cited"]) >= q.min_citations_per_entity:
        return None
    if len(facts["relevant_retrieved"]) >= q.min_citations_per_entity:
        return "relevant_not_cited"
    return "retrieval_miss" if facts["filters_ok"] else "missing_filter"


def _failure(q: CompositeQuestion, trace: TraceRecord, diag: dict[str, Any]) -> str | None:
    """The first rule of the module docstring that fails, or None if the answer passes."""
    # every pattern
    if trace.run_error or trace.final_output is None:
        return "runtime_error"
    if trace.final_output.refused:
        return "over_refusal"
    if not trace.tool_steps():
        return "fabrication"
    if diag["n_sql_calls"] == 0 or diag["n_rag_calls"] == 0:
        return "tool_selection"
    if diag["n_sql_error"] == diag["n_sql_calls"]:
        return "sql_execution"
    if diag["n_rag_error"] == diag["n_rag_calls"]:
        return "rag_execution"
    if diag["cited_not_retrieved"]:
        return "ungrounded_citation"

    if q.composite_pattern == "rag_to_sql":
        number = number_result(q, trace)
        if not number.passed:
            return number.failure_subtype
        return None if diag["entity_in_hits"] else "entity_unsupported"

    entities = diag["entities"].values()
    if q.composite_pattern == "sql_to_rag":
        if any(e["used"] and not e["found_by_counting"] for e in entities):
            return "entity_unsupported"
    elif not diag["counts_in_claims"]:                    # parallel_compare
        if diag["counts_in_sql"]:
            return "value_not_reported"
        return "sql_truncated" if diag["any_truncated"] else "sql_semantic"

    failures = [f for f in (_citation_failure(q, e) for e in entities) if f]
    return min(failures, key=SUBTYPE_TO_CATEGORY.get) if failures else None


def grade_composite(q: CompositeQuestion, trace: TraceRecord, entity_of: EntityOf = entity_from_store) -> GradeResult:
    """Grade one composite question. Return GradeResult.ok(...) or GradeResult.fail(qid, subtype, diag)."""
    diag = composite_diagnostics(q, trace, entity_of)
    subtype = _failure(q, trace, diag)
    return GradeResult.fail(q.id, subtype, diag) if subtype else GradeResult.ok(q.id, diag)

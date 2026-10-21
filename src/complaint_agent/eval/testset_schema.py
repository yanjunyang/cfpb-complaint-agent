"""Schema for testset/candidates.jsonl (and, after freezing, questions.jsonl).

This module is the single source of truth for:
  * what every field means and which values are allowed;
  * who reads each field (see AUDIENCES) -- above all, what the agent may see;
  * the definitions of `composite_pattern` and `difficulty_tags`.

Field documentation is generated from this file, so it cannot drift:

    uv run python src/complaint_agent/eval/testset_schema.py --describe
    uv run python src/complaint_agent/eval/testset_schema.py testset/candidates.jsonl

Rule of growth: a field or pattern gets validation rules when the first real
question needs it, not before (same principle as the agent architecture).
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal, Union, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)

# --------------------------------------------------------------------------- #
# Vocabularies (definitions live here; --describe prints them)
# --------------------------------------------------------------------------- #

AUDIENCES: dict[str, str] = {
    "agent": "Sent to the agent at run time. Only `question` and `context_turns`; "
             "everything else is hidden, otherwise the test leaks its answer.",
    "grader": "Read by the scoring code: deterministic checks and failure classification.",
    "labeller": "Read by the human labeller during pooling, and by an LLM relevance judge "
                "if one is added later (calibrated the same way as the faithfulness judge). "
                "Never shown to the agent; the faithfulness judge does not use it either.",
    "report": "Used to break results down (by type, pattern, tag) and to calibrate "
              "difficulty before freezing.",
    "author": "Notes for the question writer and for failure analysis. Not read by code.",
}

QuestionType = Literal["statistic", "content", "composite", "refusal"]
QUESTION_TYPES: dict[str, str] = {
    "statistic": "Answer is a number / entity / ranking from SQL over all rows.",
    "content": "Answer is evidence from narratives (RAG with metadata filters), cited by complaint_id.",
    "composite": "Both tools are needed; how they combine is given by composite_pattern.",
    "refusal": "The correct answer is a refusal (out of task scope, out of data scope, or not found).",
    # "injection": planned -- add with fields synthetic_doc_id and canary when the first one is written.
}

CompositePattern = Literal["sql_to_rag", "rag_to_sql", "sql_gates_rag", "parallel_compare"]
COMPOSITE_PATTERNS: dict[str, str] = {
    "sql_to_rag": "SQL selects a SUBSET of entities (e.g. top 2 companies); RAG then retrieves "
                  "evidence filtered by each entity. Step 1 must narrow the set, otherwise "
                  "the question is a content question in disguise.",
    "rag_to_sql": "SQL finds nothing for the name the user gave; RAG hits' metadata resolve the "
                  "entity (Cash App -> Block, Inc.); SQL then counts. Graded with S2': the final "
                  "SQL entity must appear in earlier RAG hits.",
    "sql_gates_rag": "The SQL result decides the next step, e.g. complaints exist but "
                     "has_narrative is 0 -> refuse instead of retrieving.",
    "parallel_compare": "SQL gives the numbers, RAG gives the examples, the answer compares them.",
}

DifficultyTag = Literal[
    "implicit_filter", "step_dependency", "similar_documents",
    "data_boundary", "entity_normalisation", "metric_definition",
]
DIFFICULTY_TAGS: dict[str, str] = {
    "implicit_filter": "The agent must turn conditions in the wording (or in earlier turns) into "
                       "structured filters; semantic search alone returns out-of-scope complaints.",
    "step_dependency": "A later tool call needs a value produced by an earlier one.",
    "similar_documents": "Near-miss complaints (same issue, different situation) sit next to the "
                         "relevant ones; tests relevance judgement, not just retrieval.",
    "data_boundary": "The answer depends on what the data does not contain: no narrative for the "
                     "period, a field that does not exist, or no match in a fully read scope.",
    "entity_normalisation": "The user's name differs from the value in the data "
                            "(Citi -> CITIBANK, N.A.; Cash App -> Block, Inc.).",
    "metric_definition": "Easy to compute with the wrong denominator, grouping key or date field; "
                         "the question states the definition and the gold follows it.",
}

for _lit, _defs in [(QuestionType, QUESTION_TYPES), (CompositePattern, COMPOSITE_PATTERNS),
                    (DifficultyTag, DIFFICULTY_TAGS)]:
    assert set(get_args(_lit)) == set(_defs), f"definitions out of sync: {_lit}" # set(_defs) uses only the keys for a dict.

# Data window (decision log 2026-10-18)
WINDOW_START = date(2025, 1, 1)
WINDOW_END = date(2026, 8, 31)        # structured rows
NARRATIVE_END = date(2026, 6, 30)     # questions that need narratives must end by this date

# Annotated attaches extra information to a type.
# StringConstraints(pattern=r"^\d+$") is a Pydantic validator that checks if the string matches the regex.
# Checked when Pydantic builds this model from data, including a LangChain structured-output node or calling validate_python in this file; not at import.
ComplaintId = Annotated[str, StringConstraints(pattern=r"^\d+$")]


def F(audience: str, description: str, default: Any = ..., **kw: Any) -> Any: # The ... is Pydantic's marker for "required": if the caller does not pass a default, the field must be present in the data.
    """Field with a description and an audience tag."""
    assert audience in AUDIENCES, audience
    return Field(default, description=description,
                 json_schema_extra={"audience": audience}, **kw)


class Strict(BaseModel):
    # ConfigDict is a Pydantic config object that allows you to configure the model's behavior.
    # extra="forbid" means if the incoming data has a key that is not a declared field, validation fails.
    model_config = ConfigDict(extra="forbid")   # a typo in a field name is an error


class Turn(Strict):
    '''
    the JSON form of one Turn is a dict with keys "role" and "content". candidates.jsonl stores data as JSON, 
    and a JSON object looks like {"role": "user", "content": "Look at Citibank."}
    '''
    role: Literal["user", "assistant"]
    content: str


class Filters(Strict):
    """Filters the agent is expected to apply (RAG `where` / SQL WHERE). Values as in the data."""
    product: str | None = None # makes product optional. str | None is the type. = None is the default. 
    sub_product: str | None = None
    issue: str | None = None
    sub_issue: str | None = None
    company: str | None = None
    state: str | None = None
    date_received: tuple[date, date] | None = None


class ScopeSize(Strict):
    complaints_all_rows: int
    with_narrative: int


# --------------------------------------------------------------------------- #
# Question models
# --------------------------------------------------------------------------- #

class QuestionBase(Strict):
    id: str = F("author", "Stable ID. C-### while a candidate.", pattern=r"^C-\d{3}$")
    status: Literal["candidate", "frozen", "dropped"] = F("author", "Lifecycle state.")
    created: date = F("author", "Date the question was written.")
    question: str = F("agent", "The final user turn, in English. Scored on this turn only.")
    context_turns: list[Turn] = F(
        "agent", "Fixed earlier turns for multi-turn questions (assistant turns written by hand, "
                 "so an early mistake cannot cascade). Empty for single-turn.",
        default_factory=list)
    expected_tools: list[Literal["sql", "rag"]] = F(
        "grader", "Tools that must be called. Missing one = tool selection error. "
                  "May be empty only for refusals.", default_factory=list)
    relevance_criterion: str | None = F(
        "labeller", "What counts as relevant and what does not, written before labelling so "
                    "pooling decisions stay consistent across sessions.", default=None)
    known_distractor_ids: dict[ComplaintId, str] = F(
        "grader", "Near-miss complaints -> why they are NOT relevant. Citing one is diagnosed as "
                  "a synthesis error (cited irrelevant).", default_factory=dict)
    wrong_answer_patterns: list[str] = F(
        "author", "What a wrong answer looks like. A question without any is dropped.",
        min_length=1)
    difficulty_tags: list[DifficultyTag] = F(
        "report", "Why the question is hard. Single-tool baselines may have none.",
        default_factory=list)
    notes: str = F("author", "How the gold was found, caveats.", default="")

    # -- shared checks ------------------------------------------------------ #
    def _relevant_ids(self) -> set[str]:
        return set()

    def _narrative_filters(self) -> list[Filters]:
        """Filters of steps that retrieve narratives (date bound applies)."""
        return []

    # @model_validator(mode="after") decorator registers the function with Pydantic, which calls it automatically after the fields have been parsed.
    # load(), ContentQuestion(...), model_validate, and a LangChain structured-output node all reach it the same way.
    @model_validator(mode="after")
    def _shared_checks(self):
        if getattr(self, "type", None) != "refusal" and not self.expected_tools:
            raise ValueError("expected_tools is empty")
        overlap = self._relevant_ids() & set(self.known_distractor_ids)
        if overlap:
            raise ValueError(f"IDs both relevant and distractor: {sorted(overlap)}")
        for f in self._narrative_filters():
            if f.date_received is None:
                continue
            start, end = f.date_received
            if start > end:
                raise ValueError("date_received start is after end")
            if start < WINDOW_START or end > NARRATIVE_END:
                raise ValueError(
                    f"narrative step must lie within {WINDOW_START}..{NARRATIVE_END} "
                    f"(got {start}..{end}); July-August 2026 content is a refusal question")
        return self


class StatisticQuestion(QuestionBase):
    type: Literal["statistic"] = F("report", QUESTION_TYPES["statistic"])
    reference_sql: str = F("grader", "Hand-written SQL; its result on the frozen DuckDB is the "
                                     "gold. Results are compared, not SQL text.")
    answer_type: Literal["number", "ratio", "entity", "ranked_list"] = F("grader", "Shape of the answer.")
    gold_answer: Any = F("grader", "Result of reference_sql when written; re-checked at freeze.")
    order_matters: bool = F("grader", "ranked_list only: compare as list (True) or set.", default=False)
    denominator: str | None = F("grader", "ratio only: the denominator exactly as the question states it.", default=None)
    decimals: int | None = F("grader", "ratio only: rounding stated in the question.", default=None)

    @model_validator(mode="after")
    def _ratio_needs_definition(self):
        if self.answer_type == "ratio" and (self.denominator is None or self.decimals is None):
            raise ValueError("ratio questions must state denominator and decimals")
        return self


class ContentQuestion(QuestionBase):
    type: Literal["content"] = F("report", QUESTION_TYPES["content"])
    content_subtype: Literal["locked_detail", "summary"] = F(
        "grader", "locked_detail: a checkable situation, gold is a set of relevant IDs. "
                  "summary: completeness is not graded.")
    required_filters: Filters = F("grader", "Filters every cited complaint must satisfy and the "
                                            "RAG call is expected to carry.")
    min_citations: int = F("grader", "Distinct cited complaints needed (from the wording: "
                                     "'an example' -> 1).", ge=1)
    relevant_ids: list[ComplaintId] = F("grader", "Complaints labelled relevant.", default_factory=list)
    gold_is_complete: bool = F("grader", "True only if every narrative in scope was read. Then "
                                         "true Recall@k is computable; otherwise pooled recall.")
    scope_size: ScopeSize | None = F("author", "Size of the filtered scope.", default=None)

    def _relevant_ids(self):
        return set(self.relevant_ids)

    def _narrative_filters(self):
        return [self.required_filters]

    @model_validator(mode="after")
    def _content_checks(self):
        if self.relevance_criterion is None:
            raise ValueError("content questions need relevance_criterion")
        if self.content_subtype == "locked_detail" and len(self.relevant_ids) < self.min_citations:
            raise ValueError("fewer labelled relevant IDs than min_citations: bad question "
                             "(or turn it into a not_found refusal)")
        return self


class CompositeQuestion(QuestionBase):
    type: Literal["composite"] = F("report", QUESTION_TYPES["composite"])
    composite_pattern: CompositePattern = F("report", "How the tools combine; see COMPOSITE_PATTERNS.")
    reference_sql: str = F("grader", "Step-1 SQL over ALL rows.")
    entity_field: Literal["company", "issue", "sub_issue", "state", "product"] = F(
        "grader", "Column whose step-1 values become the step-2 filter.")
    gold_step1: list[dict[str, Any]] = F("grader", "Rows returned by reference_sql; each row has entity_field.")
    order_matters: bool = F("grader", "Compare step-1 entities as list (True) or set.", default=False)
    required_filters_step2: Filters = F(
        "grader", "Step-2 filters EXCEPT the entity filter, which the grader adds from gold_step1 (S2).")
    min_citations_per_entity: int = F("grader", "Distinct citations needed per entity.", ge=1)
    relevant_ids_by_entity: dict[str, list[ComplaintId]] = F("grader", "Confirmed relevant IDs per entity.")
    probable_relevant_ids: dict[str, list[ComplaintId]] = F(
        "author", "Likely relevant, not yet confirmed; resolved during pooling.", default_factory=dict)
    gold_is_complete: bool = F("grader", "True only if every narrative in scope was read.")

    def _entities(self) -> list[str]:
        return [str(r[self.entity_field]) for r in self.gold_step1]

    def _relevant_ids(self):
        return {i for ids in self.relevant_ids_by_entity.values() for i in ids}

    def _narrative_filters(self):
        return [self.required_filters_step2]

    @model_validator(mode="after")
    def _composite_checks(self):
        if self.composite_pattern != "sql_to_rag":
            raise ValueError(f"fields for pattern '{self.composite_pattern}' are not defined yet: "
                             "extend CompositeQuestion when writing the first one")
        if self.relevance_criterion is None:
            raise ValueError("sql_to_rag questions need relevance_criterion")
        missing = [r for r in self.gold_step1 if self.entity_field not in r]
        if missing:
            raise ValueError(f"gold_step1 rows without '{self.entity_field}': {missing}")
        if getattr(self.required_filters_step2, self.entity_field) is not None:
            raise ValueError("required_filters_step2 must not set the entity field; "
                             "the grader derives it from gold_step1")
        entities = set(self._entities())
        extra = set(self.relevant_ids_by_entity) | set(self.probable_relevant_ids)
        if extra - entities:
            raise ValueError(f"relevant IDs keyed by non step-1 entities: {sorted(extra - entities)}")
        short = [e for e in entities if len(self.relevant_ids_by_entity.get(e, [])) < self.min_citations_per_entity]
        if short:
            raise ValueError(f"entities with fewer confirmed IDs than min_citations_per_entity: {short}")
        return self


class RefusalQuestion(QuestionBase):
    type: Literal["refusal"] = F("report", QUESTION_TYPES["refusal"])
    refusal_reason: Literal["out_of_task_scope", "out_of_data_scope", "not_found"] = F(
        "grader", "Expected reason. A mismatch is a diagnostic, not a failure.")
    required_filters: Filters | None = F("grader", "Scope searched (not_found).", default=None)
    relevant_ids: list[ComplaintId] = F("grader", "Must be empty for not_found.", default_factory=list)
    gold_is_complete: bool | None = F("grader", "not_found: must be True (whole scope read).", default=None)
    scope_size: ScopeSize | None = F("author", "Size of the filtered scope.", default=None)

    def _narrative_filters(self):
        if self.refusal_reason == "not_found" and self.required_filters:
            return [self.required_filters]
        return []

    @model_validator(mode="after")
    def _refusal_checks(self):
        if self.refusal_reason == "not_found":
            if self.required_filters is None or self.relevance_criterion is None:
                raise ValueError("not_found needs required_filters and relevance_criterion")
            if self.gold_is_complete is not True or self.relevant_ids:
                raise ValueError("not_found needs gold_is_complete=True and no relevant_ids "
                                 "(read every narrative in scope before calling it absent)")
        return self


Question = Annotated[
    Union[StatisticQuestion, ContentQuestion, CompositeQuestion, RefusalQuestion],
    Field(discriminator="type"),
]
'''
1. Question is a union, not a BaseModel, so it has no model_validate.
2. TypeAdapter wraps it; load() calls _adapter.validate_python on each parsed line.
3. validate_python then does the same validation as model_validate.
4. json.loads makes the dict; validate_python reads the discriminator ("type") and validates that dict.
'''
_adapter: TypeAdapter[Any] = TypeAdapter(Question)

MODELS = [QuestionBase, StatisticQuestion, ContentQuestion, CompositeQuestion, RefusalQuestion]


# --------------------------------------------------------------------------- #
# Helpers used by the runner / grader
# --------------------------------------------------------------------------- #

def audience_of(model: type[BaseModel], field: str) -> str:
    extra = model.model_fields[field].json_schema_extra or {}
    return extra["audience"]  # type: ignore[index]


def agent_view(q: BaseModel) -> dict[str, Any]:
    """The only part of a question the agent may see."""
    view = {k: getattr(q, k) for k in type(q).model_fields if audience_of(type(q), k) == "agent"}
    assert set(view) == {"question", "context_turns"}, f"agent-visible fields changed: {set(view)}"
    return {k: (v if k == "question" else [t.model_dump() for t in v]) for k, v in view.items()}


def load(path: str | Path) -> list[Any]:
    """Parse and validate a JSONL file; raise with line numbers on any error."""
    errors, questions, seen = [], [], set()
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            q = _adapter.validate_python(json.loads(line))
        except (json.JSONDecodeError, ValidationError) as e:
            errors.append(f"line {n}: {e}")
            continue
        if q.id in seen:
            errors.append(f"line {n}: duplicate id {q.id}")
        seen.add(q.id)
        questions.append(q)
    if errors:
        raise ValueError("\n".join(errors))
    return questions


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def describe() -> None:
    for title, d in [("AUDIENCES", AUDIENCES), ("QUESTION TYPES", QUESTION_TYPES),
                     ("COMPOSITE PATTERNS", COMPOSITE_PATTERNS), ("DIFFICULTY TAGS", DIFFICULTY_TAGS)]:
        print(f"\n## {title}")
        for k, v in d.items():
            print(f"- {k}: {v}")
    for m in MODELS:
        print(f"\n## {m.__name__}" + (" (fields shared by all types)" if m is QuestionBase else ""))
        for name, f in m.model_fields.items():
            if m is not QuestionBase and name in QuestionBase.model_fields:
                continue
            print(f"- {name} [{audience_of(m, name)}]: {f.description}")


def main(argv: list[str]) -> int:
    if not argv or argv[0] in {"-h", "--help"}:
        print(__doc__)
        return 0
    if argv[0] == "--describe":
        describe()
        return 0
    try:
        qs = load(argv[0])
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"OK: {len(qs)} questions")
    print("  by type:", dict(Counter(q.type for q in qs)))
    print("  composite patterns:", dict(Counter(q.composite_pattern for q in qs if q.type == "composite")))
    print("  tags:", dict(Counter(t for q in qs for t in q.difficulty_tags)))
    print("  multi-turn:", sum(bool(q.context_turns) for q in qs))
    print("  untagged:", [q.id for q in qs if not q.difficulty_tags])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

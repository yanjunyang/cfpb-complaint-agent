"""Schema for one line of runs/<run_id>/trace.jsonl (one line per question).

Single source of truth for both sides:
  * the runner / agent WRITES these records (one per question, also when the run crashes);
  * the graders READ them (grade_statistic.py, later the content / refusal graders).

Rule of growth (same as testset_schema.py): fields are added when the first grader needs them.
Today this is enough to grade statistic questions (decided 2026-11-01, project design §3 / §6).

Writer contract (the agent side must follow it, or grading is wrong without an error):
  * numbers in SQL output are written as JSON numbers, not strings (DuckDB DECIMAL -> float);
  * a step that raised has `error` set and `output` None; a step that succeeded has `output`;
  * if the run crashes, still write the line: `run_error` = the exception, `steps` = the steps
    completed so far, `final_output` = None (use try/finally in the runner).
  * hitting the iteration cap without a final answer is written the same way:
    `run_error` = "max_iterations reached (<n>)", `final_output` = None (graded as runtime error).
  * `reasoning_effort` is the value passed to `ChatOpenAI(reasoning_effort=...)` when the
    caller set one. Omit it, or write null, when the request left the provider default.

Check a file:
    uv run python src/complaint_agent/eval/trace_schema.py runs/<run_id>/trace.jsonl
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")   # a typo in a field name is an error


# --------------------------------------------------------------------------- #
# Steps
# --------------------------------------------------------------------------- #

class LlmStep(Strict):
    kind: Literal["llm"]
    input_tokens: int
    output_tokens: int
    latency_ms: int
    # Both are subsets of input_tokens and are billed at their own rates (config/prices.json).
    # None = the provider did not report it, or the trace predates the field (2026-11-16);
    # the cost report then falls back to the list price for all input tokens and says so.
    cached_input_tokens: int | None = None
    cache_write_tokens: int | None = None


class SqlArgs(Strict):
    query: str


class SqlOutput(Strict):
    """The result table. Every value in `rows` is one cell."""
    columns: list[str]
    rows: list[list[Any]]


class SqlStep(Strict):
    kind: Literal["tool"]
    tool: Literal["sql"]
    args: SqlArgs
    output: SqlOutput | None = None
    truncated: bool = False          # True if the row cap cut the result (fetchmany(n+1) saw an extra row)
    error: str | None = None         # error text returned to the agent
    latency_ms: int

    @model_validator(mode="after")
    def _error_xor_output(self):
        if (self.error is None) == (self.output is None):
            raise ValueError("a SQL step has exactly one of `error` and `output`")
        return self


class RagHitRef(Strict):
    """One RAG hit as recorded in the trace: ids and score only. Narrative text and metadata stay
    on rag_tool.Hit; the trace must not keep them (tests/test_rag_step.py)."""
    complaint_id: str
    chunk_id: str
    score: float         # cosine similarity, unrounded


class RagStep(Strict):
    """One RAG tool call. Ids and scores only; narrative text stays on rag_tool.Hit.
    Spec: tests/test_rag_step.py."""
    kind: Literal["tool"]
    tool: Literal["rag"]
    query: str
    k: int
    filters_applied: dict[str, Any]
    n_eligible: int | None                          # None on error; 0 = valid filters, no narratives
    search_mode: Literal["exact", "hnsw"] | None    # None when n_eligible == 0 or on error
    hnsw_short: bool
    hits: list[RagHitRef]
    error: str | None = None
    latency_ms: int


Step = Union[LlmStep, SqlStep, RagStep]   # unambiguous: `kind` and `tool` are Literals

# Values ChatOpenAI accepts for reasoning_effort. A trace records the one this run used.
ReasoningEffort = Literal["none", "minimal", "low", "medium", "high", "xhigh"]


# --------------------------------------------------------------------------- #
# Final output (what the agent returns; the agent's structured-output schema)
# --------------------------------------------------------------------------- #

class Claim(Strict):
    text: str
    cited_ids: list[str] = Field(default_factory=list)


class FinalOutput(Strict):
    claims: list[Claim] = Field(default_factory=list,
    description="The answer as short factual statements, one claim each. cited_ids lists the complaint IDs a "
                "statement relies on; leave it empty when the statement comes from SQL counts.")
    answer_value: float | None = Field(
        default=None, strict=True,
        description="If the question asks for a single number, that number; otherwise None. "
                    "Strict: '15.6' or '15.6%' as a string is a validation error, not coerced.")
    refused: bool = False
    refusal_reason: Literal["out_of_task_scope", "out_of_data_scope", "not_found"] | None = None


# --------------------------------------------------------------------------- #
# One trace line
# --------------------------------------------------------------------------- #

class TraceRecord(Strict):
    run_id: str
    qid: str = Field(pattern=r"^C-\d{3}$")
    model: str
    reasoning_effort: ReasoningEffort | None = None
    steps: list[Step] = Field(default_factory=list)
    final_output: FinalOutput | None = None
    run_error: str | None = None

    def sql_steps(self) -> list[SqlStep]:
        return [s for s in self.steps if isinstance(s, SqlStep)]

    def rag_steps(self, ok_only: bool = False) -> list[RagStep]:
        """RAG calls in order, failed ones included (like sql_steps). ok_only: drop those that returned an error."""
        return [s for s in self.steps if isinstance(s, RagStep) and not (ok_only and s.error is not None)]

    def tool_steps(self) -> list[SqlStep | RagStep]:
        return [s for s in self.steps if isinstance(s, (SqlStep, RagStep))]


def load_traces(path: str | Path) -> list[TraceRecord]:
    """Parse and validate a trace JSONL file; raise with line numbers on any error.
    Returns a list (not a dict by qid) because test fixtures hold several traces per question."""
    errors, records = [], []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            records.append(TraceRecord.model_validate(json.loads(line)))
        except (json.JSONDecodeError, ValidationError) as e:
            errors.append(f"line {n}: {e}")
    if errors:
        raise ValueError("\n".join(errors))
    return records


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(0)
    try:
        recs = load_traces(sys.argv[1])
    except ValueError as e:
        print(e, file=sys.stderr)
        sys.exit(1)
    print(f"OK: {len(recs)} trace records")

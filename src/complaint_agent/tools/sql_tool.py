"""Thin SQL tool: the agent's only way into DuckDB (project design §3, decided 2026-11-03).

Query boundary layer, items 2-4 (item 1, the sqlglot table/column whitelist, is a draft for 2027.01):
  2. read-only connection: read_only=True + enable_external_access=false + lock_configuration=true
     (verified on duckdb 1.5.6 and 2.0.0: INSERT, read_csv, COPY TO and SET-ing the option back all
     fail; CREATE TEMP TABLE still works, which is why item 4 is needed as well);
  3. timeout (threading.Timer -> con.interrupt(); DuckDB has no statement timeout of its own) and a
     row cap (fetchmany(max_rows + 1): one extra row tells "exactly n rows" apart from "truncated";
     results stream, so fetching 101 rows of a huge result is cheap);
  4. exactly one statement, and it must be a SELECT (con.extract_statements).

Two readers of one result:
  * the trace records the structure (SqlResult -> trace_schema.SqlStep), for the graders;
  * the LLM reads text (format_for_llm), including the truncation note.

Writer contract with trace_schema.py: numbers stay JSON numbers (Decimal -> float), dates become ISO
strings, NULL stays None. grade_statistic.normalize() ignores strings on purpose, so a number written
as a string would never be found in the cells.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any
import threading
import time

import duckdb

from complaint_agent.eval.trace_schema import SqlArgs, SqlOutput, SqlStep

MAX_ROWS = 100      # row cap; > 100 rows is almost always "listing rows instead of aggregating"
TIMEOUT_S = 10.0    # placeholder until the baseline run

TRUNCATION_NOTE = (
    "Showing first {n} rows only; the result has more. "
    "Aggregate in SQL (COUNT / GROUP BY / ROUND) instead of listing rows."
)


# --------------------------------------------------------------------------- #
# Result
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class SqlResult:
    """One SQL call. Exactly one of `output` and `error` is set (same rule as SqlStep)."""
    output: SqlOutput | None
    error: str | None
    truncated: bool
    latency_ms: int

    def __post_init__(self):
        if (self.output is None) == (self.error is None):
            raise ValueError("SqlResult has exactly one of `output` and `error`")

    def to_step(self, query: str) -> SqlStep:
        """The trace record of this call (validated by trace_schema)."""
        return SqlStep(
            kind="tool", tool="sql", args=SqlArgs(query=query),
            output=self.output, error=self.error,
            truncated=self.truncated, latency_ms=self.latency_ms,
        )


# --------------------------------------------------------------------------- #
# Connection and value conversion
# --------------------------------------------------------------------------- #

def open_readonly(db_path: str | Path) -> duckdb.DuckDBPyConnection:
    """The agent's connection: read-only, no file / network access, settings locked.

    The build connection (build_tables.py) is a different one: it has to read CSV files.
    """
    return duckdb.connect(
        str(db_path),
        read_only=True,
        config={"enable_external_access": False, "lock_configuration": True},
    )


def to_json_value(x: Any) -> Any:
    """One cell -> a JSON-safe value, keeping numbers as numbers.

    int / float / bool / str / None stay as they are; Decimal -> float;
    date / datetime / time -> ISO string; anything else -> str (e.g. UUID, interval).
    """
    if x is None or isinstance(x, (bool, int, float, str)):
        return x
    if isinstance(x, Decimal):
        return float(x)
    if isinstance(x, (dt.date, dt.datetime, dt.time)):
        return x.isoformat()
    return str(x)


def format_for_llm(result: SqlResult) -> str:
    """What the LLM sees as the tool message: compact JSON.

    Error -> {"error": "<DuckDB's own message>"} so the agent can correct itself.
    Success -> columns, rows, row_count, truncated, plus a note telling it how to fix a truncation.
    """
    if result.error is not None:
        return json.dumps({"error": result.error}, ensure_ascii=False)
    body: dict[str, Any] = {
        "columns": result.output.columns,
        "rows": result.output.rows,
        "row_count": len(result.output.rows),
        "truncated": result.truncated,
    }
    if result.truncated:
        body["note"] = TRUNCATION_NOTE.format(n=len(result.output.rows))
    return json.dumps(body, ensure_ascii=False)


# --------------------------------------------------------------------------- #
# Checks and execution
# --------------------------------------------------------------------------- #

def check_single_select(con: duckdb.DuckDBPyConnection, sql: str) -> str | None:
    """Boundary item 4. Return None if `sql` is exactly one SELECT, else an error text for the agent.

    Use con.extract_statements(sql) (each statement has `.type`, compare with
    duckdb.StatementType.SELECT). A trailing semicolon still counts as one statement.
    Error texts must say what was wrong, e.g. "Only one statement per call (got 2)." /
    "Only SELECT statements are allowed (got INSERT)."
    If extract_statements itself raises (syntax error), return the parser's message as the error.
    """
    try:
        sql_statements = con.extract_statements(sql)
    except duckdb.ParserException as e:
        return str(e)
    except duckdb.Error as e:
        return str(e)
    if len(sql_statements) != 1:
        return f"Only one statement per call (got {len(sql_statements)})."
    if sql_statements[0].type != duckdb.StatementType.SELECT:
        return f"Only SELECT statements are allowed (got {sql_statements[0].type.name})."
    return None
    

def run_sql(
    con: duckdb.DuckDBPyConnection,
    sql: str,
    max_rows: int = MAX_ROWS,
    timeout_s: float = TIMEOUT_S,
) -> SqlResult:
    """Run one agent query. Never raises: every failure becomes SqlResult(error=...).

    Steps:
      1. check_single_select; on failure return the error (truncated=False).
      2. start threading.Timer(timeout_s, con.interrupt), execute, fetchmany(max_rows + 1).
         Cancel the timer in `finally`, otherwise a late timer interrupts the NEXT query.
         A timeout raises duckdb.InterruptException -> error "Query timed out after <timeout_s>s."
      3. truncated = more than max_rows rows came back; keep only the first max_rows.
      4. columns from cursor.description; every cell through to_json_value.
      5. latency_ms covers steps 1-4 (int milliseconds), also on errors.
    Other exceptions: error = f"{type(e).__name__}: {e}" (DuckDB's message is what the agent needs).
    """
    start_time = time.monotonic()

    error = check_single_select(con, sql)
    if error is not None:
        latency_ms = int((time.monotonic() - start_time) * 1000)
        return SqlResult(output=None, error=error, truncated=False, latency_ms=latency_ms)
    
    timer = threading.Timer(timeout_s, con.interrupt)
    timer.start()
    
    try:
        cursor = con.sql(sql)
        rows = cursor.fetchmany(max_rows + 1)
        if len(rows) > max_rows:
            truncated = True
            rows = rows[:max_rows]
        else:
            truncated = False
        columns = [column[0] for column in cursor.description]
        rows = [list(to_json_value(cell) for cell in row) for row in rows]
        latency_ms = int((time.monotonic() - start_time) * 1000)
        return SqlResult(output=SqlOutput(columns=columns, rows=rows), error=None, truncated=truncated, latency_ms=latency_ms)
    except duckdb.InterruptException:
        return SqlResult(
            output=None,
            error=f"Query timed out after {timeout_s}s.",
            truncated=False,
            latency_ms=int((time.monotonic() - start_time) * 1000),
        )
    except Exception as e:
        return SqlResult(
            output=None,
            error=f"{type(e).__name__}: {e}",
            truncated=False,
            latency_ms=int((time.monotonic() - start_time) * 1000),
        )
    finally:
        timer.cancel()
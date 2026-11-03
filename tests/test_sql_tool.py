"""Tests for tools/sql_tool.py (project design §3, query boundary layer items 2-4).

Unit tests use a small temporary DuckDB file, never the real store. The last test runs C-004's
reference SQL on stores/complaints.duckdb and is skipped if the store has not been built.
"""
import datetime as dt
import json
import time
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

from complaint_agent.eval.trace_schema import SqlOutput, SqlStep
from complaint_agent.tools.sql_tool import (
    MAX_ROWS, SqlResult, check_single_select, format_for_llm, open_readonly, run_sql, to_json_value,
)

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "stores" / "complaints.duckdb"


@pytest.fixture
def con(tmp_path):
    """Read-only connection to a 300-row table with the value types the real store has."""
    # tmp_path is a pytest fixture. Pytest injects it because this
    # parameter is named tmp_path: a fresh temp directory (a pathlib.Path), removed after the test.
    path = tmp_path / "t.duckdb"
    w = duckdb.connect(str(path))
    w.execute("""
        CREATE TABLE t AS
        SELECT i,
               CAST(i / 4 AS DECIMAL(6, 2))           AS d,
               DATE '2026-04-01' + CAST(i % 30 AS INT) AS day,
               'row ' || i                              AS s,
               CASE WHEN i % 2 = 0 THEN NULL ELSE i END AS maybe
        FROM range(300) r(i)
    """)
    w.close()
    c = open_readonly(path)
    yield c
    c.close()


# --------------------------------------------------------------------------- #
# open_readonly: the connection itself, independent of run_sql's checks
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("sql", [
    "INSERT INTO t (i) VALUES (1)",                        # read_only
    "SELECT * FROM read_csv('/etc/passwd')",               # external access
    "COPY t TO 'leak.csv'",                                # external access (write)
    "SET enable_external_access = true",                   # lock_configuration
])
def test_connection_blocks(con, sql):
    with pytest.raises(duckdb.Error):
        con.execute(sql)


# --------------------------------------------------------------------------- #
# to_json_value / format_for_llm
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("x, expected", [
    (10, 10), (15.6, 15.6), (True, True), ("CITIBANK, N.A.", "CITIBANK, N.A."), (None, None),
    (Decimal("15.60"), 15.6),
    (dt.date(2026, 4, 1), "2026-04-01"),
    (dt.datetime(2026, 4, 1, 9, 30), "2026-04-01T09:30:00"),
])
def test_to_json_value(x, expected):
    v = to_json_value(x)
    assert v == expected and type(v) is type(expected)


def test_format_truncated_has_note():
    r = SqlResult(output=SqlOutput(columns=["i"], rows=[[1], [2]]), error=None, truncated=True, latency_ms=1)
    body = json.loads(format_for_llm(r))
    assert body["truncated"] is True and body["row_count"] == 2
    assert "Aggregate in SQL" in body["note"]


def test_format_not_truncated_has_no_note():
    r = SqlResult(output=SqlOutput(columns=["i"], rows=[[1]]), error=None, truncated=False, latency_ms=1)
    assert "note" not in json.loads(format_for_llm(r))


def test_format_error():
    r = SqlResult(output=None, error="Binder Error: column x not found", truncated=False, latency_ms=1)
    assert json.loads(format_for_llm(r)) == {"error": "Binder Error: column x not found"}


def test_result_needs_exactly_one_of_output_and_error():
    with pytest.raises(ValueError):
        SqlResult(output=None, error=None, truncated=False, latency_ms=1)


# --------------------------------------------------------------------------- #
# check_single_select
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM t",
    "SELECT COUNT(*) FROM t;",                              # trailing semicolon
    "WITH x AS (SELECT i FROM t) SELECT COUNT(*) FROM x",   # CTE is still a SELECT
])
def test_check_accepts_single_select(con, sql):
    assert check_single_select(con, sql) is None


@pytest.mark.parametrize("sql, must_mention", [
    ("SELECT 1; SELECT 2", "2"),                            # two statements
    ("", "got 0"),                                          # zero statements (review 11-03)
    ("  ;  ", "got 0"),
    ("-- only a comment", "got 0"),
    ("INSERT INTO t (i) VALUES (1)", "INSERT"),
    ("SET threads = 1", "SET"),
    ("PRAGMA threads = 1", "SET"),                          # setting PRAGMAs parse as SET
    ("CALL pragma_version()", "CALL"),
    ("CREATE TEMP TABLE z AS SELECT 1", "CREATE"),          # read_only alone lets this through
])
def test_check_rejects(con, sql, must_mention):
    err = check_single_select(con, sql)
    assert err is not None and must_mention in err


@pytest.mark.parametrize("sql", [
    "PRAGMA version", "DESCRIBE t", "SHOW TABLES", "SELECT * FROM duckdb_settings()",
])
def test_check_known_gap_metadata_queries_pass(con, sql):
    """Known and accepted: DuckDB rewrites read-only PRAGMAs, DESCRIBE and SHOW into SELECTs, and
    system table functions are plain SELECTs. They cannot change anything; blocking system tables
    is boundary item 1 (sqlglot whitelist, 2027.01). If this test starts failing after a DuckDB
    upgrade, the statement types changed: re-check the boundary."""
    assert check_single_select(con, sql) is None


# --------------------------------------------------------------------------- #
# run_sql
# --------------------------------------------------------------------------- #

def test_run_ok_and_types(con):
    r = run_sql(con, "SELECT i, d, day, s, maybe FROM t WHERE i IN (2, 3) ORDER BY i")
    assert r.error is None and r.truncated is False
    assert r.output.columns == ["i", "d", "day", "s", "maybe"]
    assert r.output.rows == [[2, 0.5, "2026-04-03", "row 2", None], [3, 0.75, "2026-04-04", "row 3", 3]]


def test_run_ratio_is_a_number(con):
    """The grader only matches numeric cells: a ratio must come back as a JSON number."""
    r = run_sql(con, "SELECT ROUND(100.0 * 10 / 64, 1) AS pct")
    assert r.output.rows == [[15.6]] and isinstance(r.output.rows[0][0], float)


def test_run_exactly_max_rows_is_not_truncated(con):
    r = run_sql(con, f"SELECT i FROM t WHERE i < {MAX_ROWS}")
    assert len(r.output.rows) == MAX_ROWS and r.truncated is False


def test_run_one_more_row_is_truncated(con):
    r = run_sql(con, f"SELECT i FROM t WHERE i < {MAX_ROWS + 1} ORDER BY i")
    assert len(r.output.rows) == MAX_ROWS and r.truncated is True
    assert r.output.rows[-1] == [MAX_ROWS - 1]               # first n rows, order kept


def test_run_empty_result(con):
    r = run_sql(con, "SELECT i FROM t WHERE i < 0")
    assert r.error is None and r.output.rows == [] and r.truncated is False


@pytest.mark.parametrize("sql", [
    "SELECT nope FROM t",                                   # binder error
    "SELEC 1",                                              # parser error
    "SELECT * FROM read_csv('/etc/passwd')",                # blocked by the connection
    "INSERT INTO t (i) VALUES (1)",                         # blocked by the check
])
def test_run_errors_are_returned_not_raised(con, sql):
    r = run_sql(con, sql)
    assert r.output is None and r.error and r.truncated is False


def test_run_binder_error_keeps_duckdb_message(con):
    """The agent self-corrects from DuckDB's own message, so it must not be replaced."""
    r = run_sql(con, "SELECT nope FROM t")
    assert "nope" in r.error


def test_run_timeout_and_connection_still_usable(con):
    start = time.monotonic()
    r = run_sql(con, "SELECT COUNT(*) FROM range(10000000000)", timeout_s=0.3)
    assert r.error and "timed out" in r.error.lower()
    assert time.monotonic() - start < 5
    # the timer must have been cancelled / fired already: a later query is not interrupted
    r2 = run_sql(con, "SELECT COUNT(*) FROM t", timeout_s=0.3)
    assert r2.output.rows == [[300]]


def test_timer_does_not_leak_into_next_query(con):
    """A fast query must cancel its timer, or it fires during the next (slower) query."""
    run_sql(con, "SELECT 1", timeout_s=0.2)
    time.sleep(0.3)                                         # old timer would have fired by now
    r = run_sql(con, "SELECT COUNT(*) FROM range(50000000)", timeout_s=5)
    assert r.error is None


def test_run_latency_recorded(con):
    assert run_sql(con, "SELECT 1").latency_ms >= 0
    assert run_sql(con, "SELECT nope").latency_ms >= 0


def test_result_becomes_valid_trace_step(con):
    for sql in ["SELECT COUNT(*) FROM t", "SELECT nope FROM t"]:
        step = run_sql(con, sql).to_step(sql)
        assert isinstance(step, SqlStep) and step.args.query == sql
        SqlStep.model_validate_json(step.model_dump_json())  # survives a JSONL round trip


# --------------------------------------------------------------------------- #
# Real store: C-004's reference SQL through the tool gives the gold
# --------------------------------------------------------------------------- #

@pytest.mark.skipif(not STORE.exists(), reason="stores/complaints.duckdb not built")
def test_c004_reference_sql_on_real_store():
    from complaint_agent.eval.testset_schema import load
    q = {q.id: q for q in load(ROOT / "testset" / "candidates.jsonl")}["C-004"]
    c = open_readonly(STORE)
    try:
        r = run_sql(c, q.reference_sql)
    finally:
        c.close()
    assert r.error is None, r.error
    cells = [v for row in r.output.rows for v in row]
    assert q.gold_answer in cells

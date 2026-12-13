"""Tests for tools/sql_description.py (the SQL tool's description).

Unit tests use a small temporary DuckDB file. The last tests build the description from
stores/complaints.duckdb and are skipped if the store has not been built.
"""
from pathlib import Path

import duckdb
import pytest

from complaint_agent.tools import sql_description as sd
from complaint_agent.tools.sql_description import (
    COLUMN_DOCS, LIST_MAX, build_sql_tool_description, hierarchy_lines, listed_columns,
    schema_lines, value_lines,
)
from complaint_agent.tools.sql_tool import MAX_ROWS, open_readonly

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "stores" / "complaints.duckdb"


def make_store(path: Path, extra_sql: str = "") -> duckdb.DuckDBPyConnection:
    """A tiny `complaints` table with exactly the columns of COLUMN_DOCS, then a read-only connection."""
    con = duckdb.connect(str(path))
    con.execute("""
        CREATE TABLE complaints AS SELECT * FROM (VALUES
          ('1', DATE '2025-01-01', 'Credit card', 'Store credit card', 'Getting a credit card', 'Application denied',
           NULL, 'CITIBANK, N.A.', 'CA', '90001', NULL, 'Web', DATE '2025-01-02', 'Closed with explanation', 'Yes', TRUE, 20250101),
          ('2', DATE '2025-02-01', 'Credit card', 'Store credit card', 'Closing your account', 'Can''t close your account',
           NULL, 'CITIBANK, N.A.', 'NY', NULL, 'Servicemember', 'Phone', DATE '2025-02-02', 'In progress', 'No', FALSE, 20250201),
          ('3', DATE '2026-08-31', 'Checking or savings account', 'Checking account', 'Closing an account', NULL,
           NULL, 'BANK X', NULL, NULL, NULL, 'Web', DATE '2026-09-01', 'Closed with explanation', 'Yes', FALSE, 20260831),
          ('4', DATE '2026-08-31', 'Checking or savings account', 'Checking account', 'Closing an account', 'Company closed your account',
           NULL, 'BANK X', 'TX', NULL, NULL, 'Web', DATE '2026-09-01', 'Closed with explanation', 'Yes', FALSE, 20260831)
        ) AS t(complaint_id, date_received, product, sub_product, issue, sub_issue, company_public_response,
               company, state, zip_code, tags, submitted_via, date_sent_to_company,
               company_response_to_consumer, timely_response, has_narrative, date_received_key)
    """)
    if extra_sql:
        con.execute(extra_sql)
    con.close()
    return open_readonly(path)


@pytest.fixture
def con(tmp_path):
    c = make_store(tmp_path / "t.duckdb")
    yield c
    c.close()


# --------------------------------------------------------------------------- #
# Schema: every column documented, no stale docs
# --------------------------------------------------------------------------- #

def test_schema_lines_one_per_column_in_table_order(con):
    lines = schema_lines(con)
    assert len(lines) == len(COLUMN_DOCS)
    assert lines[0].strip().startswith("complaint_id VARCHAR --")
    assert "has_narrative BOOLEAN --" in "\n".join(lines)


def test_undocumented_column_fails(tmp_path):
    c = make_store(tmp_path / "t.duckdb", "ALTER TABLE complaints ADD COLUMN new_col VARCHAR")
    with pytest.raises(ValueError, match="undocumented=\\['new_col'\\]"):
        schema_lines(c)


def test_doc_for_missing_column_fails(tmp_path):
    c = make_store(tmp_path / "t.duckdb", "ALTER TABLE complaints DROP COLUMN zip_code")
    with pytest.raises(ValueError, match="unknown=\\['zip_code'\\]"):
        schema_lines(c)


# --------------------------------------------------------------------------- #
# Values: read live, hierarchy, which columns are listed
# --------------------------------------------------------------------------- #

def test_hierarchy_groups_issues_under_their_product(con):
    text = "\n".join(hierarchy_lines(con))
    # same idea, product-specific names: each appears under its own product only
    cc, cs = text.index('product = "Credit card"'), text.index('product = "Checking or savings account"')
    assert cs < text.index('"Closing an account"') < cc < text.index('"Closing your account"')


def test_hierarchy_quotes_values_exactly_and_marks_null(con):
    text = "\n".join(hierarchy_lines(con))
    assert '"Can\'t close your account"' in text          # apostrophe kept, value quoted
    assert 'sub_issue: "Company closed your account", (NULL)' in text


def test_values_are_read_live(tmp_path):
    c = make_store(tmp_path / "t.duckdb",
                   "UPDATE complaints SET submitted_via = 'Carrier pigeon' WHERE complaint_id = '1'")
    assert '"Carrier pigeon"' in "\n".join(value_lines(c))


def test_listed_columns_rule(con):
    cols = listed_columns(con)
    assert "state" not in cols                            # NOT_LISTED
    assert not set(cols) & set(sd.HIERARCHY)              # shown as the hierarchy instead
    assert "date_received" not in cols                    # not VARCHAR
    assert "submitted_via" in cols and "company" in cols  # few distinct values in this tiny table


@pytest.mark.parametrize("n, listed", [(LIST_MAX, True), (LIST_MAX + 1, False)])
def test_list_max_boundary(tmp_path, n, listed):
    path = tmp_path / "b.duckdb"
    w = duckdb.connect(str(path))
    w.execute(f"CREATE TABLE complaints AS SELECT 'v' || i::VARCHAR AS col FROM range({n}) t(i)")
    w.close()
    c = open_readonly(path)
    assert ("col" in listed_columns(c)) is listed


def test_null_values_not_listed(con):
    line = next(l for l in value_lines(con) if l.startswith("tags:"))
    assert line == 'tags: "Servicemember"'


# --------------------------------------------------------------------------- #
# Whole description
# --------------------------------------------------------------------------- #

def test_description_fills_rules(con):
    d = build_sql_tool_description(con, max_rows=MAX_ROWS)
    assert f"capped at {MAX_ROWS} rows" in d
    assert "2025-01-01 to 2026-08-31" in d
    assert "{" not in d.split("Table complaints:")[0]   # no unformatted placeholder left in RULES


# --------------------------------------------------------------------------- #
# No-values variant (ablation, design §7): only the value listings and rule 3 go
# --------------------------------------------------------------------------- #

def test_no_values_drops_every_listing_and_rule_3(con):
    d = build_sql_tool_description(con, max_rows=MAX_ROWS, list_values=False)
    assert "Values of" not in d
    assert "product =" not in d and "sub_issue:" not in d
    for v in ['"Getting a credit card"', '"Application denied"', '"Store credit card"', '"Web"', '"In progress"']:
        assert v not in d                                # JSON-quoted values only appear in listings
    assert sd.LISTED_VALUES_RULE.strip()[3:] not in d    # rule 3 text, without its number


def test_no_values_keeps_everything_else(con):
    full = build_sql_tool_description(con, max_rows=MAX_ROWS)
    d = build_sql_tool_description(con, max_rows=MAX_ROWS, list_values=False)
    for line in schema_lines(con):                       # every column line, docs unchanged
        assert line in d
    assert "company = '<exact name>'" in d               # rule 2 (company lookup) stays
    assert "2025-01-01 to 2026-08-31" in d and f"capped at {MAX_ROWS} rows" in d
    # the only differences from full: listings gone, rule 3 gone, rules 4-6 renumbered
    assert d == full.split("\n\nValues of product")[0].replace(sd.LISTED_VALUES_RULE, "") \
        .replace("\n4. ", "\n3. ").replace("\n5. ", "\n4. ").replace("\n6. ", "\n5. ")


def test_no_values_rules_numbered_1_to_5(con):
    d = build_sql_tool_description(con, max_rows=MAX_ROWS, list_values=False)
    numbers = [line.split(".")[0] for line in d.split("Table complaints:")[0].splitlines()
               if line[:1].isdigit()]
    assert numbers == ["1", "2", "3", "4", "5"]


def test_full_rules_unchanged():
    assert sd.rules_text() is sd.RULES and sd.rules_text(list_values=True) is sd.RULES


@pytest.mark.skipif(not STORE.exists(), reason="stores/complaints.duckdb not built")
def test_real_store_every_product_issue_pair_listed():
    c = open_readonly(STORE)
    try:
        d = build_sql_tool_description(c, max_rows=MAX_ROWS)
        pairs = c.execute("SELECT DISTINCT product, issue FROM complaints").fetchall()
        sub_issues = c.execute("SELECT DISTINCT sub_issue FROM complaints WHERE sub_issue IS NOT NULL").fetchall()
    finally:
        c.close()
    assert len(pairs) == 26 and len(sub_issues) == 79   # frozen data: a change here means the store changed
    for _, issue in pairs:
        assert f'issue = "{issue}"' in d
    for (s,) in sub_issues:
        assert f'"{s}"' in d
    assert "company:" not in d                          # 909 companies: looked up by rule 2, never listed
    assert len(d) < 12_000                              # sent on every LLM call; review before it grows


@pytest.mark.skipif(not STORE.exists(), reason="stores/complaints.duckdb not built")
def test_real_store_no_values_lists_nothing():
    c = open_readonly(STORE)
    try:
        d = build_sql_tool_description(c, max_rows=MAX_ROWS, list_values=False)
        sub_issues = c.execute("SELECT DISTINCT sub_issue FROM complaints WHERE sub_issue IS NOT NULL").fetchall()
    finally:
        c.close()
    for (s,) in sub_issues:
        assert f'"{s}"' not in d
    assert len(d) < 3_000                               # ~2.6k: rules + schema only

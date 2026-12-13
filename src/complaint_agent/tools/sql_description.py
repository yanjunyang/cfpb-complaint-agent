"""The SQL tool's description: what the LLM knows about the database (project design §3 NL2SQL).

Built once at agent start-up and registered as the tool's `description`, so it is sent with EVERY
LLM call of the ReAct loop: it is the agent's only source of schema knowledge, and its length is
paid on every call (keep it short).

Three parts:
  * RULES        static text, these are product rules, not prompt decoration;
  * schema       DDL-like lines from the live table (DESCRIBE) + one hand-written line per column
                 (COLUMN_DOCS). A column without a doc, or a doc without a column, fails at start-up;
  * values       read from the live table at start-up, never hard-coded (the data is frozen, so this
                 costs nothing and can never drift from the data):
                   - product -> issue -> sub_issue as one hierarchy (issue names are product-specific,
                     e.g. "Closing your account" vs "Closing an account");
                   - every other VARCHAR column with <= LIST_MAX distinct values, except NOT_LISTED.

`list_values=False` builds the ablation variant "no-values" (design §7): no value listing at all (neither
the hierarchy nor the low-cardinality columns) and no rule 3, which only refers to those listings. Rules
and schema lines are otherwise identical. The default (full) text must stay byte-identical to the one the
layer-1 baseline ran with: tests/test_baseline_sha.py checks its sha256.
"""

from __future__ import annotations

import json

import duckdb

TABLE = "complaints"
LIST_MAX = 100                       # list all values of a column with at most this many distinct values
HIERARCHY = ("product", "issue", "sub_issue")
NOT_LISTED = {"state"}               # standard US state / territory codes; the model knows them

COLUMN_DOCS: dict[str, str] = {
    "complaint_id": "Unique complaint ID (string of digits). One row per complaint.",
    "date_received": "Date the CFPB received the complaint. The default date for filters; use "
                     "date_sent_to_company only when the question is about when complaints were sent.",
    "product": "Product the complaint is about.",
    "sub_product": "Finer product type within `product`.",
    "issue": "What went wrong, as chosen by the consumer. Values depend on `product`.",
    "sub_issue": "Finer category within `issue`; NULL for some issues.",
    "company_public_response": "Company's optional public statement, from a fixed list; mostly NULL.",
    "company": "Company complained about, as its full legal name (e.g. 'JPMORGAN CHASE & CO.').",
    "state": "Consumer's US state or territory code (e.g. 'CA'); can be NULL.",
    "zip_code": "Consumer's ZIP code (string, may be partly masked); can be NULL.",
    "tags": "'Older American' / 'Servicemember' flags; mostly NULL.",
    "submitted_via": "Channel the complaint came in through.",
    "date_sent_to_company": "Date the CFPB forwarded the complaint to the company.",
    "company_response_to_consumer": "Outcome as REPORTED BY THE COMPANY (not verified by the CFPB).",
    "timely_response": "Whether the company responded within the required time ('Yes' / 'No').",
    "has_narrative": "TRUE if the consumer wrote a narrative. The narrative text is NOT in this database.",
    "date_received_key": "date_received as an integer YYYYMMDD, used to join with the narrative index. "
                         "Prefer date_received in SQL.",
}

RULES = """\
Query the complaints database (DuckDB SQL). One SELECT statement per call; results are capped at {max_rows} rows.

Rules:
1. Compute the number you will report inside SQL. For a share or percentage, return it directly, e.g.
   ROUND(100.0 * COUNT(*) FILTER (WHERE ...) / COUNT(*), 1). Do not do arithmetic on returned numbers yourself.
2. Companies are stored under full legal names. First look the name up, e.g.
   SELECT company, COUNT(*) FROM complaints WHERE company ILIKE '%chase%' GROUP BY 1 ORDER BY 2 DESC;
   check which matches are really the company you mean (substring matches catch unrelated companies),
   then filter with company = '<exact name>'.
3. For columns whose values are listed below, filter with the exact listed value (=), not ILIKE.
4. Counts come from this table only. Complaint narrative text is not here; `has_narrative` only says whether one exists.
5. Data covers date_received {min_date} to {max_date}.
6. If a query fails, the error text is returned to you: fix the query and try again.
"""


# Rule 3 of RULES; it refers to the value listings, so the no-values variant drops it.
LISTED_VALUES_RULE = "3. For columns whose values are listed below, filter with the exact listed value (=), not ILIKE.\n"


def rules_text(list_values: bool = True) -> str:
    """RULES, not yet formatted. Without value listings: rule 3 removed and rules 4-6 renumbered 3-5."""
    if list_values:
        return RULES
    if RULES.count(LISTED_VALUES_RULE) != 1:
        raise ValueError("rule 3 must occur exactly once in RULES")
    out = RULES.replace(LISTED_VALUES_RULE, "")
    for old, new in (("\n4. ", "\n3. "), ("\n5. ", "\n4. "), ("\n6. ", "\n5. ")):
        if out.count(old) != 1:
            raise ValueError(f"rule number {old.strip()!r} must occur exactly once in RULES")
        out = out.replace(old, new)
    return out


def _q(con: duckdb.DuckDBPyConnection, sql: str) -> list[tuple]:
    return con.execute(sql).fetchall()


def _s(v: str) -> str:
    """A value exactly as it must appear in SQL-facing text (JSON quoting shows quotes and apostrophes)."""
    return json.dumps(v, ensure_ascii=False)


def schema_lines(con: duckdb.DuckDBPyConnection, table: str = TABLE) -> list[str]:
    """`name TYPE -- doc` for every column, in table order. Raises if COLUMN_DOCS and the table disagree."""
    cols = [(r[0], r[1]) for r in _q(con, f"DESCRIBE {table}")]
    names = {c for c, _ in cols}
    missing, extra = names - COLUMN_DOCS.keys(), COLUMN_DOCS.keys() - names
    if missing or extra:
        raise ValueError(f"COLUMN_DOCS out of sync with {table}: "
                         f"undocumented={sorted(missing)}, unknown={sorted(extra)}")
    return [f"  {c} {t} -- {COLUMN_DOCS[c]}" for c, t in cols] # col_name type -- doc


def hierarchy_lines(con: duckdb.DuckDBPyConnection, table: str = TABLE) -> list[str]:
    """product -> issue -> sub_issue, every combination that occurs. NULL sub_issue is shown as `(NULL)`."""
    p, i, s = HIERARCHY
    rows = _q(con, f"""
        SELECT {p}, {i}, list(DISTINCT {s} ORDER BY {s}) FILTER (WHERE {s} IS NOT NULL) AS sub_issue,
               bool_or({s} IS NULL) AS no_sub_issue
        FROM {table} GROUP BY 1, 2 ORDER BY 1, 2""")
    out, last_product = [], None
    for product, issue, subs, has_null in rows:
        if product != last_product:
            out.append(f"product = {_s(product)}")
            last_product = product
        subs = [_s(x) for x in (subs or [])] + (["(NULL)"] if has_null else [])
        out.append(f"  issue = {_s(issue)}")
        out.append(f"    sub_issue: {', '.join(subs)}")
    return out


def listed_columns(con: duckdb.DuckDBPyConnection, table: str = TABLE) -> list[str]:
    """VARCHAR columns (outside HIERARCHY and NOT_LISTED) with at most LIST_MAX distinct values, in table order."""
    out = []
    for name, typ, *_ in _q(con, f"DESCRIBE {table}"):
        if typ != "VARCHAR" or name in HIERARCHY or name in NOT_LISTED:
            continue
        (n,) = _q(con, f'SELECT COUNT(DISTINCT "{name}") FROM {table}')[0]
        if n <= LIST_MAX:
            out.append(name)
    return out


def value_lines(con: duckdb.DuckDBPyConnection, table: str = TABLE) -> list[str]:
    out = []
    for name in listed_columns(con, table):
        vals = [r[0] for r in _q(con, f'SELECT DISTINCT "{name}" FROM {table} '
                                      f'WHERE "{name}" IS NOT NULL ORDER BY 1')]
        out.append(f"{name}: {', '.join(_s(v) for v in vals)}")
    return out


def build_sql_tool_description(con: duckdb.DuckDBPyConnection, max_rows: int, table: str = TABLE, *,
                               list_values: bool = True) -> str:
    """The tool description. Call once at start-up with the agent's read-only connection.

    list_values=False is the "no-values" ablation variant (see the module docstring)."""
    min_date, max_date = _q(con, f"SELECT MIN(date_received), MAX(date_received) FROM {table}")[0]
    parts = [
        rules_text(list_values).format(max_rows=max_rows, min_date=min_date, max_date=max_date),
        f"Table {table}:",
        *schema_lines(con, table), # unpack list
    ]
    if list_values:
        parts += [
            "",
            "Values of product / issue / sub_issue (only these combinations occur):",
            *hierarchy_lines(con, table),
            "",
            "Values of other low-cardinality columns:",
            *value_lines(con, table),
        ]
    return "\n".join(parts)

"""Build the processed complaint slice and the DuckDB table the SQL tool queries.

    data/interim/<zip>/*.csv  ->  data/processed/complaints.parquet   (slice, with narrative)
                              ->  stores/complaints.duckdb            (table `complaints`, no narrative)

Full rebuild every run: the CFPB archive is frozen and the 13 monthly files do not
overlap, so there is nothing to load incrementally.

Run from the repo root:
    uv run python -m complaint_agent.pipeline.build_tables
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
import re

import duckdb

# --------------------------------------------------------------------------- paths
ROOT = Path(__file__).resolve().parents[3]          # repo root (src/complaint_agent/pipeline/ -> root)
INTERIM_GLOB = ROOT / "data" / "interim" / "*" / "*.csv"   # one folder per zip; ignores interim/*.parquet
PROCESSED_PARQUET = ROOT / "data" / "processed" / "complaints.parquet"
DUCKDB_PATH = ROOT / "stores" / "complaints.duckdb"

# --------------------------------------------------------------------------- slice definition
PRODUCTS = ("Credit card", "Checking or savings account")
DATE_MIN = "2025-01-01"
DATE_MAX = "2026-08-31"

# Frozen data -> expected values are constants. They double as a regression test:
# if a change to cleaning or normalisation alters a count, the build fails.
EXPECTED_ROWS = 299_393
EXPECTED_NARRATIVE_ROWS = 134_734

# --------------------------------------------------------------------------- column contract
# Explicit mapping, not an automatic snake_case conversion: the output schema is a
# contract that the SQL tool's whitelist and the Chroma metadata both depend on.
# A new or renamed column in the raw files should fail loudly, not slip through.
RENAME: dict[str, str] = {
    "Complaint ID": "complaint_id",
    "Date received": "date_received",
    "Product": "product",
    "Sub-product": "sub_product",
    "Issue": "issue",
    "Sub-issue": "sub_issue",
    "Consumer complaint narrative": "consumer_complaint_narrative",
    "Company public response": "company_public_response",
    "Company": "company",
    "State": "state",
    "ZIP code": "zip_code",
    "Tags": "tags",
    "Submitted via": "submitted_via",
    "Date sent to company": "date_sent_to_company",
    "Company response to consumer": "company_response_to_consumer",
    "Timely response?": "timely_response",
}

NARRATIVE_COL = "consumer_complaint_narrative"


# --------------------------------------------------------------------------- redaction rules
R1 = r"(?:X{4}/X{4}/|XX/XX/)(?:(?:year>|scrub>)/)?(\d{4}|\d{2})"
R2 = r"(?:X{4}/X{4}/|XX/XX/)(?:XXXX|year>|scrub>)"
R3 = r"X{2,}(?: +X{2,})*"
R6_1 = r"\\n" # literal backslash + n; a raw string so re.sub does not read \n as a newline
R6_2 = r"[ \t]+" # [ \t] covers spaces and tabs only.
R6_3 = r" *\n *" # spaces around newlines
R6_4 = r"\n{2,}" # 2+ newlines
# Space only where a placeholder is glued to a letter, digit, or another placeholder.
# Punctuation stays attached. A lookbehind must be fixed width, so the 6-char
# [DATE] and the 10-char [REDACTED] are two assertions joined by |.
SEPARATE = (
    r"(?:(?<=\[DATE\])|(?<=\[REDACTED\]))(?=[A-Za-z0-9]|\[DATE\]|\[REDACTED\])"
    r"|(?<=[A-Za-z0-9])(?=\[DATE\]|\[REDACTED\])"
)

# =========================================================================== stage 1: read
def stage_raw(con: duckdb.DuckDBPyConnection) -> None:
    """Create view `raw` over all interim CSVs, every column read as VARCHAR.

    all_varchar: no type inference. Inference guesses from a sample and can silently
    break ZIP codes with leading zeros or IDs; casts happen explicitly in build_slice().
    Fails if the raw header set differs from RENAME (new / missing / renamed column).
    """
    con.execute(f"""
        CREATE OR REPLACE VIEW raw AS
        SELECT * FROM read_csv('{INTERIM_GLOB.as_posix()}',
                               header = true,
                               all_varchar = true,
                               union_by_name = true)
    """)
    actual = {row[0] for row in con.execute("DESCRIBE raw").fetchall()}
    expected = set(RENAME)
    if actual != expected:
        raise RuntimeError(
            f"raw columns differ from RENAME.\n"
            f"  unexpected: {sorted(actual - expected)}\n"
            f"  missing:    {sorted(expected - actual)}"
        )


# =========================================================================== stage 2: transform
def build_slice(con: duckdb.DuckDBPyConnection) -> None:
    """Create table `complaints_slice` from view `raw`.

      1. renames every column per RENAME (build the select list from the dict,
         so the mapping lives in one place)
      2. normalises strings: trim, and empty string -> NULL   (NULLIF(trim(x), ''))
      3. keeps only Product IN PRODUCTS
      4. casts date_received and date_sent_to_company to DATE
         (use TRY_CAST, then let a CHECK catch NULLs — a failed cast should be
          reported, not silently become NULL and disappear)
      5. adds date_received_key INTEGER = YYYYMMDD (for Chroma range filters)
      6. adds has_narrative BOOLEAN = narrative IS NOT NULL *after* step 2
      7. complaint_id stays VARCHAR (digits only): testset_schema.ComplaintId is a
         digit string and Chroma ids must be strings, so one type everywhere
    Does NOT filter on date: the window equals the download range; CHECKS asserts it.
    """
    
    select_list = ", ".join(
        f"NULLIF(trim(\"{ori_col}\"), '') AS {new_col}"
        for ori_col, new_col in RENAME.items()
    )
    con.execute(f'''
    CREATE OR REPLACE VIEW raw_renamed AS
    SELECT {select_list} 
    FROM raw
    WHERE "Product" IN ({", ".join(repr(x) for x in PRODUCTS)})
    ''')

    con.execute(f'''
    CREATE OR REPLACE VIEW raw_renamed_date_casted AS
    SELECT * REPLACE (
        TRY_CAST(date_received AS DATE) AS date_received,
        TRY_CAST(date_sent_to_company AS DATE) AS date_sent_to_company
    )
    from raw_renamed
    ''')

    con.execute(f'''
    CREATE OR REPLACE TABLE complaints_slice AS
    SELECT *,
    (consumer_complaint_narrative IS NOT NULL) AS has_narrative,
    CAST(strftime(date_received, '%Y%m%d') AS INTEGER) AS date_received_key
    FROM raw_renamed_date_casted
    ''')


# =========================================================================== stage 3: clean
def clean_narrative(text: str | None) -> str | None:
    """
    Normalise CFPB redaction artefacts in one narrative (rules R1–R6, project design §1).

    Pure function: no I/O or global state. None in -> None out (NULL narratives must stay NULL,
    or the has_narrative check fails). Order matters: R6_1 first, then R1 before R2 before R3.
    R6_1 runs before SEPARATE so the n in a literal \\n is not treated as a letter.
    """

    if text is None:
        return None
    text = re.sub(R6_1, "\n", text)
    text = re.sub(R1, r"[DATE]\1", text)
    text = re.sub(R2, "[DATE]", text)
    text = re.sub(R3, "[REDACTED]", text)
    text = re.sub(SEPARATE, " ", text)
    text = re.sub(R6_2, " ", text)
    text = re.sub(R6_3, "\n", text)
    text = re.sub(R6_4, "\n\n", text)
    return text.strip()


def apply_cleaning(con: duckdb.DuckDBPyConnection) -> None:
    """Rewrite the narrative column of `complaints_slice` with clean_narrative()."""
    con.create_function(
        "clean_narrative", clean_narrative, [duckdb.sqltypes.VARCHAR], duckdb.sqltypes.VARCHAR,
        null_handling="special",          # pass NULLs into the function instead of skipping it
    )
    con.execute(f"UPDATE complaints_slice SET {NARRATIVE_COL} = clean_narrative({NARRATIVE_COL})")


# =========================================================================== stage 4: audit
# Each check is a query returning the number of violating rows; 0 = pass.
# Same idea as a dbt test (a test is a query that returns failing rows).
CHECKS: dict[str, str] = {
    "complaint_id unique":
        "SELECT count(*) - count(DISTINCT complaint_id) FROM complaints_slice",
    #   row count = EXPECTED_ROWS                (return abs(count - EXPECTED_ROWS))
    "row count":
        f"""SELECT abs(count(*) - {EXPECTED_ROWS}) FROM complaints_slice""",
    #   has_narrative count = EXPECTED_NARRATIVE_ROWS
    "has_narrative count":
        f"""SELECT abs(count(*) - {EXPECTED_NARRATIVE_ROWS}) FROM complaints_slice WHERE has_narrative is true""",
    #   product only in PRODUCTS
    "product check":
    f"""SELECT count(*) FROM complaints_slice
        WHERE product NOT IN ({", ".join(repr(x) for x in PRODUCTS)})""",
    #   date_received not NULL and within [DATE_MIN, DATE_MAX]
    "date_received check":
        f"""SELECT count(*) FROM complaints_slice WHERE date_received is NULL or date_received not between '{DATE_MIN}' and '{DATE_MAX}'""",
    #   valid date_received_key number the same as the with valid date_received number
    "date_received_key check":
        "SELECT count(*) FROM complaints_slice WHERE date_received_key <> year(date_received)*10000 + month(date_received)*100 + day(date_received)",
    #   has_narrative = (narrative IS NOT NULL) on every row
    "has_narrative check":  
        f"""SELECT count(*) FROM complaints_slice WHERE has_narrative <> (consumer_complaint_narrative IS NOT NULL)""",
    # date_sent_to_company not NULL
    "date_sent_to_company check":
    "SELECT count(*) FROM complaints_slice WHERE date_sent_to_company IS NULL",
    
}


def run_checks(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Run every check; return all failures (not just the first) as readable lines."""
    failures = []
    for name, sql in CHECKS.items():
        n = con.execute(sql).fetchone()[0]
        status = "ok  " if n == 0 else "FAIL"
        print(f"  [{status}] {name}: {n}")
        if n != 0:
            failures.append(f"{name}: {n}")
    return failures


# =========================================================================== stage 5: publish
def publish(con: duckdb.DuckDBPyConnection) -> None:
    """Write outputs only after checks pass; write to temp files, then rename.

    A failed or interrupted run never leaves a half-written parquet or database
    behind, and the previous good build stays in place until the new one is complete.
    """
    PROCESSED_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    DUCKDB_PATH.parent.mkdir(parents=True, exist_ok=True)

    tmp_parquet = PROCESSED_PARQUET.with_suffix(".parquet.tmp")
    con.execute(f"""
        COPY (SELECT * FROM complaints_slice ORDER BY complaint_id)
        TO '{tmp_parquet.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
    """)

    # The SQL tool's database has no narrative column: counting comes from SQL,
    # narrative text is only evidence via RAG. (Not physical isolation — the parquet
    # still has it; the query boundary blocks read_parquet and external access.)
    tmp_db = DUCKDB_PATH.with_suffix(".duckdb.tmp")
    tmp_db.unlink(missing_ok=True)
    out = duckdb.connect(str(tmp_db))
    try:
        out.execute(f"""
            CREATE TABLE complaints AS
            SELECT * EXCLUDE ({NARRATIVE_COL})
            FROM read_parquet('{tmp_parquet.as_posix()}')
        """)
    finally:
        out.close()

    os.replace(tmp_parquet, PROCESSED_PARQUET)
    os.replace(tmp_db, DUCKDB_PATH)


# =========================================================================== main
def main() -> int:
    t0 = time.perf_counter()
    con = duckdb.connect()   # in-memory build connection; external file access ON (it reads CSVs)

    print("1/5 reading interim CSVs");            stage_raw(con)
    print("2/5 building slice");                  build_slice(con)
    print("3/5 cleaning narratives");             apply_cleaning(con)
    print("4/5 checks")
    failures = run_checks(con)
    if failures:
        print("\nBuild FAILED, nothing written:\n  " + "\n  ".join(failures), file=sys.stderr)
        return 1
    print("5/5 publishing");                      publish(con)

    print(f"done in {time.perf_counter() - t0:.1f}s -> {PROCESSED_PARQUET.relative_to(ROOT)}, "
          f"{DUCKDB_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

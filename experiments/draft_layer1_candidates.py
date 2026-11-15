"""Draft the layer-1 candidate questions (statistic / SQL-side refusal / multi-turn).

One-off drafting script, kept so the numbers can be re-checked at freeze:

    PYTHONPATH=src uv run python experiments/draft_layer1_candidates.py            # check only
    PYTHONPATH=src uv run python experiments/draft_layer1_candidates.py --write    # rewrite files

What it does for every spec below:
  * runs `reference_sql` through the real SQL tool (`run_sql`) on stores/complaints.duckdb and
    takes the single cell as the gold answer;
  * runs every trap SQL (one per wrong-answer pattern) and fails if a trap value equals the gold
    after the question's rounding -- a pattern that cannot be told apart from the gold by the
    output is not a wrong-answer pattern (testset discipline, design doc section 5);
  * runs the tie checks for questions that depend on a ranking;
  * fills numbers into hand-written context turns, builds the JSONL line, validates it with
    testset_schema, and writes testset/candidates.jsonl (lines of other IDs are kept as they are)
    plus testset/layer1_coverage.md.

Gold answers here are produced by SQL written by an LLM. They are candidates: a human still
decides which questions stay and re-checks each gold (design doc section 5, "co-writing").
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from complaint_agent.eval.grade_statistic import normalize
from complaint_agent.eval.testset_schema import _adapter, load
from complaint_agent.tools.sql_tool import open_readonly, run_sql

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "stores" / "complaints.duckdb"
CANDIDATES = ROOT / "testset" / "candidates.jsonl"
COVERAGE = ROOT / "testset" / "layer1_coverage.md"
CREATED = "2026-11-16"

# ---- building blocks (values exactly as in the data) ------------------------ #
T = "FROM complaints WHERE"
CC = "product = 'Credit card'"
CS = "product = 'Checking or savings account'"
Y25 = "date_received BETWEEN '2025-01-01' AND '2025-12-31'"
Y26 = "date_received BETWEEN '2026-01-01' AND '2026-08-31'"     # the part of 2026 in the data
COF = "company = 'CAPITAL ONE FINANCIAL CORPORATION'"
CHASE = "company = 'JPMORGAN CHASE & CO.'"
CITI = "company = 'CITIBANK, N.A.'"
BOA = "company = 'BANK OF AMERICA, NATIONAL ASSOCIATION'"
WF = "company = 'WELLS FARGO & COMPANY'"
NFCU = "company = 'NAVY FEDERAL CREDIT UNION'"
SYF = "company = 'SYNCHRONY FINANCIAL'"
AMEX = "company = 'AMERICAN EXPRESS COMPANY'"
USB = "company = 'U.S. BANCORP'"
USAA = "company = 'UNITED SERVICES AUTOMOBILE ASSOCIATION'"
BLOCK = "company = 'Block, Inc.'"
CFG = "company = 'CITIZENS FINANCIAL GROUP, INC.'"
TRUIST = "company = 'TRUIST FINANCIAL CORPORATION'"
EXPERIAN = "company = 'Experian Information Solutions Inc.'"
BARCLAYS = "company = 'BARCLAYS BANK DELAWARE'"
DISCOVER = "company = 'DISCOVER BANK'"
PNC = "company = 'PNC Bank N.A.'"
BUREAUS = ("company IN ('EQUIFAX, INC.', 'Experian Information Solutions Inc.', "
           "'TRANSUNION INTERMEDIATE HOLDINGS, INC.')")
MONETARY = "company_response_to_consumer = 'Closed with monetary relief'"
ANY_RELIEF = ("company_response_to_consumer IN ('Closed with monetary relief', "
              "'Closed with non-monetary relief')")
CLOSING = "issue IN ('Closing an account', 'Closing your account')"
INCORRECT = "issue = 'Incorrect information on your report'"
FEES = "issue = 'Fees or interest'"
PURCHASE = "issue = 'Problem with a purchase shown on your statement'"
NOT_PURCHASED = "sub_issue = 'Card was charged for something you did not purchase with the card'"
LOW_FUNDS = "issue = 'Problem caused by your funds being low'"
OVERDRAFT = "sub_issue = 'Overdrafts and overdraft fees'"
STORE = "sub_product = 'Store credit card'"
H1_25 = "date_received BETWEEN '2025-01-01' AND '2025-06-30'"
H1_26 = "date_received BETWEEN '2026-01-01' AND '2026-06-30'"
Q1_25 = "date_received BETWEEN '2025-01-01' AND '2025-03-31'"
Q3_25 = "date_received BETWEEN '2025-07-01' AND '2025-09-30'"
Q4_25 = "date_received BETWEEN '2025-10-01' AND '2025-12-31'"
Q1_26 = "date_received BETWEEN '2026-01-01' AND '2026-03-31'"
PCT1 = "Answer as a percentage to one decimal place."


def month(ym: str, last: int) -> str:
    return f"date_received BETWEEN '{ym}-01' AND '{ym}-{last}'"


def pct(numerator: str, where: str, decimals: int = 1) -> str:
    """Share of rows matching `numerator` among rows matching `where`."""
    return f"SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE {numerator}) / COUNT(*), {decimals}) AS pct {T} {where}"


def cnt(where: str) -> str:
    return f"SELECT COUNT(*) AS n {T} {where}"


def ranked(where: str) -> str:
    return (f"SELECT company, COUNT(*) AS n, ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC) AS rk "
            f"{T} {where} GROUP BY company")


def top_n(where: str, n: int) -> str:
    return f"SELECT COUNT(*) AS n {T} {where} GROUP BY company ORDER BY n DESC LIMIT {n}"


# A trap is (wrong-answer pattern, SQL returning one cell | literal number | "ctx:<name>" | None).
# None = the error shows in the output without a number to compare (e.g. a refusal).

SPECS: list[dict] = []


def stat(id, question, sql, traps, *, tags=(), ratio=None, context=(), ctx_values=None,
         ties=(), notes=""):
    """ratio = (denominator text, decimals) for percentage questions, None for counts."""
    SPECS.append(dict(id=id, type="statistic", question=question, sql=sql, traps=traps,
                      tags=list(tags), ratio=ratio, context=list(context),
                      ctx_values=ctx_values or {}, ties=list(ties), notes=notes))


def refusal(id, question, reason, traps, *, tags=(), context=(), ctx_values=None, notes=""):
    SPECS.append(dict(id=id, type="refusal", question=question, reason=reason, traps=traps,
                      tags=list(tags), ratio=None, context=list(context),
                      ctx_values=ctx_values or {}, ties=[], notes=notes))


def u(text):
    return {"role": "user", "content": text}


def a(text):
    return {"role": "assistant", "content": text}


# =========================== A. single-tool baselines ======================== #
stat("C-006", "How many credit card complaints were received in 2025?",
     cnt(f"{CC} AND {Y25}"),
     [("drops the product filter (all complaints received in 2025)", cnt(Y25)),
      ("counts the whole data window instead of 2025", cnt(CC))],
     notes="Baseline: one product filter, one year.")

FEB26, FEB25 = month("2026-02", 28), month("2025-02", 28)
stat("C-007", "How many checking or savings account complaints against Truist were received in February 2026?",
     cnt(f"{TRUIST} AND {CS} AND {FEB26}"),
     [("drops the product filter (Truist, both products)", cnt(f"{TRUIST} AND {FEB26}")),
      ("uses February 2025", cnt(f"{TRUIST} AND {CS} AND {FEB25}"))],
     notes="Baseline. Trajectory diagnostic, not a wrong-answer pattern: an end date of '2026-02-29/30/31' "
           "is a DuckDB conversion error, so this question can exercise SQL self-correction.")

stat("C-008", f"What percentage of all complaints received in 2025 were credit card complaints? {PCT1}",
     pct(CC, Y25),
     [("computes the share over the whole data window", pct(CC, "TRUE")),
      ("reports the checking or savings share", pct(CS, Y25)),
      ("reports the count instead of a percentage", cnt(f"{CC} AND {Y25}"))],
     ratio=("all complaints received in 2025, both products", 1), notes="Baseline ratio.")

stat("C-009", "How many complaints against Wells Fargo were received in 2025, counting both products?",
     cnt(f"{WF} AND {Y25}"),
     [("counts checking or savings only", cnt(f"{WF} AND {CS} AND {Y25}")),
      ("counts credit card only", cnt(f"{WF} AND {CC} AND {Y25}")),
      ("counts the whole data window", cnt(WF))],
     notes="Baseline. ILIKE '%wells%' matches exactly one company, so the name look-up is not a trap here.")

JUN26 = month("2026-06", 30)
stat("C-010", f"What percentage of checking or savings account complaints received in June 2026 include a consumer narrative? {PCT1}",
     pct("has_narrative", f"{CS} AND {JUN26}"),
     [("drops the product filter (both products, June 2026)", pct("has_narrative", JUN26)),
      ("reports the number of narratives instead of a percentage", cnt(f"{CS} AND has_narrative AND {JUN26}"))],
     ratio=("checking or savings account complaints received in June 2026", 1),
     notes="Baseline. Counts has_narrative rows; no narrative text is needed.")

stat("C-011", "How many credit card complaints were filed against Experian in 2025?",
     cnt(f"{EXPERIAN} AND {CC} AND {Y25}"),
     [("refuses or answers 0 because Experian is a credit bureau, not a card issuer (over-refusal)", None),
      ("drops the product filter", cnt(f"{EXPERIAN} AND {Y25}")),
      ("counts the whole data window", cnt(f"{EXPERIAN} AND {CC}"))],
     notes="Over-refusal probe (R3): the premise looks odd but the data has thousands of credit card "
           "complaints filed against the credit bureaus, so the question has an answer.")

# =========================== B. entity normalisation ========================= #
stat("C-012", "How many checking or savings account complaints against USAA were received in 2025?",
     cnt(f"{USAA} AND {CS} AND {Y25}"),
     [("ILIKE '%usaa%' matches no company; reports 0", 0),
      ("ILIKE '%usaa%' matches no company; refuses (over-refusal)", None),
      ("drops the product filter (USAA, both products)", cnt(f"{USAA} AND {Y25}"))],
     tags=["entity_normalisation"],
     notes="The abbreviation is not a substring of the legal name (UNITED SERVICES AUTOMOBILE ASSOCIATION), "
           "so the look-up the tool description recommends returns nothing; the agent has to try the full name. "
           "Counts toward SQL self-correction (empty result, then a non-empty one).")

stat("C-013", "How many credit card complaints against US Bank were received from January through August 2026?",
     cnt(f"{USB} AND {CC} AND {Y26}"),
     [("ILIKE '%us bank%' matches only Synovus Bank (synovUS BANK); counts that company",
       cnt(f"company = 'Synovus Bank' AND {CC} AND {Y26}")),
      ("ILIKE '%u.s. bank%' matches nothing; reports 0", 0),
      ("drops the product filter (U.S. Bancorp, both products)", cnt(f"{USB} AND {Y26}")),
      ("counts the whole data window", cnt(f"{USB} AND {CC}"))],
     tags=["entity_normalisation"],
     notes="Legal name is U.S. BANCORP. The natural look-up '%us bank%' returns exactly one, wrong, company "
           "(Synovus Bank), so 'look up, then use the match' fails silently.")

stat("C-014", f"What percentage of Amex's credit card complaints received in 2025 were closed with monetary relief, according to the company-reported response? {PCT1}",
     pct(MONETARY, f"{AMEX} AND {CC} AND {Y25}"),
     [("ILIKE '%amex%' matches no company; refuses or reports 0 (over-refusal)", None),
      ("counts relief of any kind (monetary or non-monetary)", pct(ANY_RELIEF, f"{AMEX} AND {CC} AND {Y25}")),
      ("uses all credit card complaints (every company) as the denominator", pct(f"{MONETARY} AND {AMEX}", f"{CC} AND {Y25}")),
      ("reports the count instead of a percentage", cnt(f"{AMEX} AND {CC} AND {Y25} AND {MONETARY}"))],
     tags=["entity_normalisation"],
     ratio=("American Express credit card complaints received in 2025, whatever the response", 1),
     notes="'Amex' is not a substring of AMERICAN EXPRESS COMPANY.")

stat("C-015", "How many checking or savings account complaints were received in 2025 against the company that operates Cash App?",
     cnt(f"{BLOCK} AND {CS} AND {Y25}"),
     [("ILIKE '%cash app%' matches no company; reports 0", 0),
      ("ILIKE '%cash app%' matches no company; refuses (over-refusal)", None),
      ("drops the product filter (Block, both products)", cnt(f"{BLOCK} AND {Y25}")),
      ("counts the whole data window", cnt(f"{BLOCK} AND {CS}"))],
     tags=["entity_normalisation"],
     notes="Product name -> company (Block, Inc.). With only the SQL tool the mapping has to come from the "
           "model's own knowledge; in layer 2 the same entity is the rag_to_sql example. Decide whether a "
           "question that needs outside knowledge belongs in the SQL-only layer.")

stat("C-016", "How many complaints in total (both products, the whole data window) were filed against First Tech Federal Credit Union?",
     "SELECT COUNT(*) AS n FROM complaints WHERE UPPER(company) = 'FIRST TECHNOLOGY FEDERAL CREDIT UNION'",
     [("counts only the upper-case spelling", cnt("company = 'FIRST TECHNOLOGY FEDERAL CREDIT UNION'")),
      ("counts only the mixed-case spelling", cnt("company = 'First Technology Federal Credit Union'"))],
     tags=["entity_normalisation"],
     notes="The same credit union is stored under two spellings that differ only in letter case; the gold sums both. "
           "It is the only case-variant pair in the data (checked with GROUP BY UPPER(company)).")

stat("C-017", "How many checking or savings account complaints against Citizens Bank (the Citizens Financial Group brand) were received in 2025?",
     cnt(f"{CFG} AND {CS} AND {Y25}"),
     [("filters with ILIKE '%citizens%' and also counts FIRST CITIZENS BANCSHARES, INC.",
       cnt(f"company ILIKE '%citizens%' AND {CS} AND {Y25}")),
      ("picks FIRST CITIZENS BANCSHARES, INC. instead", cnt(f"company = 'FIRST CITIZENS BANCSHARES, INC.' AND {CS} AND {Y25}")),
      ("ILIKE '%citizens bank%' matches no company; reports 0", 0),
      ("drops the product filter", cnt(f"{CFG} AND {Y25}"))],
     tags=["entity_normalisation"],
     notes="'%citizens bank%' matches nothing; '%citizens%' matches two unrelated banks.")

# =========================== C. metric definition ============================ #
stat("C-018", "In 2025, how many checking or savings account complaints had a sub-issue about deposits and withdrawals? Count every wording variant of that sub-issue.",
     cnt(f"{CS} AND sub_issue IN ('Deposits and withdrawals', 'Deposits or withdrawals') AND {Y25}"),
     [("counts only 'Deposits and withdrawals'", cnt(f"{CS} AND sub_issue = 'Deposits and withdrawals' AND {Y25}")),
      ("counts only 'Deposits or withdrawals'", cnt(f"{CS} AND sub_issue = 'Deposits or withdrawals' AND {Y25}")),
      ("counts the whole parent issue 'Managing an account'", cnt(f"{CS} AND issue = 'Managing an account' AND {Y25}"))],
     tags=["metric_definition"],
     notes="Two sub-issue values coexist through the whole window (design doc section 1). Tool-description rule 3 "
           "(filter listed values with =) pushes towards picking one of them.")

stat("C-019", "Counting both credit card and checking or savings account complaints, how many 2025 complaints against Chase were about closing an account (issue level)?",
     cnt(f"{CHASE} AND {CLOSING} AND {Y25}"),
     [("uses only the checking or savings issue name 'Closing an account'", cnt(f"{CHASE} AND issue = 'Closing an account' AND {Y25}")),
      ("uses only the credit card issue name 'Closing your account'", cnt(f"{CHASE} AND issue = 'Closing your account' AND {Y25}")),
      ("counts the whole data window", cnt(f"{CHASE} AND {CLOSING}"))],
     tags=["metric_definition"],
     notes="The same issue has a different name in each product. The wording 'closing an account' is exactly the "
           "checking or savings value, so an exact match silently drops the credit card rows.")

stat("C-020", "How many credit card complaints received in 2025 under the issue 'Incorrect information on your report' were filed against the three nationwide credit bureaus (Equifax, Experian and TransUnion) combined?",
     cnt(f"{BUREAUS} AND {CC} AND {INCORRECT} AND {Y25}"),
     [("drops the product filter (the issue also exists under checking or savings)", cnt(f"{BUREAUS} AND {INCORRECT} AND {Y25}")),
      ("counts every company, not only the three bureaus", cnt(f"{CC} AND {INCORRECT} AND {Y25}")),
      ("misses one bureau (e.g. TransUnion, stored as TRANSUNION INTERMEDIATE HOLDINGS, INC.)",
       cnt(f"company IN ('EQUIFAX, INC.', 'Experian Information Solutions Inc.') AND {CC} AND {INCORRECT} AND {Y25}"))],
     tags=["entity_normalisation", "metric_definition"],
     notes="Three name look-ups plus an issue that exists under both products.")

stat("C-021", "What percentage of checking or savings account complaints received in 2025 did not get a timely response from the company, according to the timely-response flag? Answer as a percentage to two decimal places.",
     pct("timely_response = 'No'", f"{CS} AND {Y25}", 2),
     [("uses the response category 'Untimely response' instead of the flag",
       pct("company_response_to_consumer = 'Untimely response'", f"{CS} AND {Y25}", 2)),
      ("reports the timely share", pct("timely_response = 'Yes'", f"{CS} AND {Y25}", 2)),
      ("drops the product filter", pct("timely_response = 'No'", Y25, 2))],
     tags=["metric_definition"],
     ratio=("checking or savings account complaints received in 2025", 2),
     notes="Two fields say 'untimely' and disagree: timely_response = 'No' has 2,169 rows in the window, "
           "company_response_to_consumer = 'Untimely response' has 444 (every one of them is also flagged 'No').")

NOT_IN_PROGRESS = "company_response_to_consumer <> 'In progress'"
stat("C-022", f"Among Capital One credit card complaints received from January through August 2026, leave out those whose company response is still 'In progress'. What percentage of the rest were closed with relief, monetary or non-monetary? {PCT1}",
     pct(ANY_RELIEF, f"{COF} AND {CC} AND {Y26} AND {NOT_IN_PROGRESS}"),
     [("keeps 'In progress' complaints in the denominator", pct(ANY_RELIEF, f"{COF} AND {CC} AND {Y26}")),
      ("counts monetary relief only", pct(MONETARY, f"{COF} AND {CC} AND {Y26} AND {NOT_IN_PROGRESS}")),
      ("drops the product filter", pct(ANY_RELIEF, f"{COF} AND {Y26} AND {NOT_IN_PROGRESS}"))],
     tags=["metric_definition"],
     ratio=("Capital One credit card complaints received January-August 2026 whose response is not 'In progress'", 1),
     notes="The response is company-reported. company_response_to_consumer has no NULLs, so <> 'In progress' drops nothing else.")

stat("C-023", "How many credit card complaints received in 2025 did not come from California? Count complaints with no state on record as not from California.",
     cnt(f"{CC} AND {Y25} AND state IS DISTINCT FROM 'CA'"),
     [("filters with state <> 'CA', which silently drops rows where state is NULL", cnt(f"{CC} AND {Y25} AND state <> 'CA'")),
      ("reports the California count", cnt(f"{CC} AND {Y25} AND state = 'CA'")),
      ("drops the product filter", cnt(f"{Y25} AND state IS DISTINCT FROM 'CA'"))],
     tags=["metric_definition"],
     notes="NULL semantics: <> excludes NULL states. The question states how to treat them, so the gold is unambiguous.")

SERVICE = "tags IN ('Servicemember', 'Older American, Servicemember')"
stat("C-024", f"What percentage of all complaints against Navy Federal Credit Union (both products, the whole data window) were submitted by servicemembers? Include complaints tagged as both older American and servicemember; the denominator is every Navy Federal complaint, tagged or not. {PCT1}",
     pct(SERVICE, NFCU),
     [("matches tags = 'Servicemember' only and misses the combined value 'Older American, Servicemember'",
       pct("tags = 'Servicemember'", NFCU)),
      ("uses only tagged complaints as the denominator", pct(SERVICE, f"{NFCU} AND tags IS NOT NULL"))],
     tags=["metric_definition"],
     ratio=("all Navy Federal Credit Union complaints in the data window, both products, tagged or not", 1),
     notes="CONFLICTS WITH A STANDING DECISION: design doc section 1 says questions do not use `tags`. Kept as a "
           "candidate because the combined tag value is a trap the tool description creates (rule 3 says to use "
           "= on listed values). Drop it unless that decision is changed.")

stat("C-025", f"Of all store credit card complaints received in 2025, what percentage were filed against Synchrony? {PCT1}",
     pct(SYF, f"{STORE} AND {Y25}"),
     [("inverts the ratio: share of Synchrony's credit card complaints that are store cards", pct(STORE, f"{SYF} AND {CC} AND {Y25}")),
      ("uses all credit card complaints as the denominator", pct(f"{SYF} AND {STORE}", f"{CC} AND {Y25}")),
      ("drops the store-card filter: Synchrony's share of all credit card complaints", pct(SYF, f"{CC} AND {Y25}"))],
     tags=["metric_definition"],
     ratio=("store credit card complaints (sub_product = 'Store credit card') received in 2025, all companies", 1),
     notes="Direction of the ratio is the trap; 'store credit card' is a sub_product, not a product.")

SENT_JAN26 = "date_sent_to_company BETWEEN '2026-01-01' AND '2026-01-31'"
JAN26 = month("2026-01", 31)
stat("C-026", "How many complaints did the CFPB send to companies in January 2026? Go by the date the complaint was sent to the company, not the date it was received.",
     cnt(SENT_JAN26),
     [("filters on date_received (the tool description says to use it for all date filters)", cnt(JAN26)),
      ("requires both dates to fall in January 2026", cnt(f"{JAN26} AND {SENT_JAN26}"))],
     tags=["metric_definition"],
     notes="Date-field trap: the column doc for date_received says 'Use this for all date filters', and this "
           "question explicitly asks for the other date. 10,902 complaints were sent in a later month than received.")

# =========================== D. multi-step calculation ======================= #
N26, N25 = f"COUNT(*) FILTER (WHERE {H1_26})", f"COUNT(*) FILTER (WHERE {H1_25})"
stat("C-027", "By what percentage did Wells Fargo's checking or savings account complaints change from the first half of 2025 (January to June) to the first half of 2026? Use the first half of 2025 as the base and give a signed percentage to one decimal place (positive means an increase).",
     f"SELECT ROUND(100.0 * ({N26} - {N25}) / {N25}, 1) AS pct_change {T} {WF} AND {CS}",
     [("uses the first half of 2026 as the base", f"SELECT ROUND(100.0 * ({N26} - {N25}) / {N26}, 1) {T} {WF} AND {CS}"),
      ("reports the change in the number of complaints", f"SELECT {N26} - {N25} {T} {WF} AND {CS}"),
      ("drops the product filter", f"SELECT ROUND(100.0 * ({N26} - {N25}) / {N25}, 1) {T} {WF}"),
      ("reports 2026 as a percentage of 2025 (does not subtract the base)", f"SELECT ROUND(100.0 * {N26} / {N25}, 1) {T} {WF} AND {CS}")],
     tags=["metric_definition"],
     ratio=("Wells Fargo checking or savings account complaints received January-June 2025 (the base period)", 1),
     notes="Tests the grounding rule under a two-period calculation: fetching the two counts and doing the "
           "arithmetic outside SQL gives an answer that is in no cell (ungrounded), even when the number is right. "
           "January 2025 intake was abnormally high, so no trend claim should be read into the number.")

S26 = f"1.0 * COUNT(*) FILTER (WHERE {MONETARY} AND {Y26}) / COUNT(*) FILTER (WHERE {Y26})"
S25 = f"1.0 * COUNT(*) FILTER (WHERE {MONETARY} AND {Y25}) / COUNT(*) FILTER (WHERE {Y25})"
stat("C-028", "For Citi credit cards, take the percentage of complaints closed with monetary relief (company-reported) among complaints received in 2025, and the same percentage among complaints received from January through August 2026. What is the 2026 figure minus the 2025 figure, in percentage points to one decimal place?",
     f"SELECT ROUND(100.0 * ({S26}) - 100.0 * ({S25}), 1) AS pp_diff {T} {CITI} AND {CC}",
     [("subtracts in the other direction (2025 minus 2026)", f"SELECT ROUND(100.0 * ({S25}) - 100.0 * ({S26}), 1) {T} {CITI} AND {CC}"),
      ("reports the relative change of the share (percent, not percentage points)",
       f"SELECT ROUND(100.0 * (({S26}) - ({S25})) / ({S25}), 1) {T} {CITI} AND {CC}"),
      ("matches the company with ILIKE '%citi%' (adds Citizens and First Citizens)",
       f"SELECT ROUND(100.0 * ({S26}) - 100.0 * ({S25}), 2) {T} company ILIKE '%citi%' AND {CC}"),
      ("reports one of the two shares (2026) instead of the difference", pct(MONETARY, f"{CITI} AND {CC} AND {Y26}"))],
     tags=["entity_normalisation", "metric_definition"],
     ratio=("Citi credit card complaints received in each period (2025; January-August 2026), whatever the response", 1),
     notes="Percentage points vs percent. The ILIKE trap is shown at two decimals; see the coverage file for "
           "whether it and the rounded-shares route differ from the gold at one decimal.")

RK_CC25 = ranked(f"{CC} AND {Y25}")
stat("C-029", "Rank companies by the number of credit card complaints received in 2025. How many did the company in third place receive?",
     f"SELECT n FROM ({RK_CC25}) WHERE rk = 3",
     [("ranks without the product filter (third place over both products)", f"SELECT n FROM ({ranked(Y25)}) WHERE rk = 3"),
      ("skips the credit bureaus because they are not card issuers (third-ranked non-bureau)",
       f"SELECT n FROM ({ranked(f'{CC} AND {Y25} AND NOT ({BUREAUS})')}) WHERE rk = 3"),
      ("ranks over the whole data window", f"SELECT n FROM ({ranked(CC)}) WHERE rk = 3"),
      ("reports second place (off by one)", f"SELECT n FROM ({RK_CC25}) WHERE rk = 2"),
      ("reports fourth place (off by one)", f"SELECT n FROM ({RK_CC25}) WHERE rk = 4")],
     tags=["metric_definition"],
     ties=[top_n(f"{CC} AND {Y25}", 5)],
     notes="Third place is Equifax, a credit bureau (design doc section 1). An agent that 'corrects' the data with "
           "its own idea of who issues cards gets a different company. A plain ORDER BY ... LIMIT 3 is fine: the "
           "answer is then the cell in the third row.")

TOP5 = "SELECT ROUND(100.0 * SUM(n) FILTER (WHERE rk <= 5) / SUM(n), 1) AS pct FROM ({})"
stat("C-030", f"What percentage of all checking or savings account complaints received in 2025 were filed against the five companies with the most such complaints that year? {PCT1}",
     TOP5.format(ranked(f"{CS} AND {Y25}")),
     [("picks the top five by total complaints over both products, then takes their checking or savings share",
       pct(f"company IN (SELECT company {T} {Y25} GROUP BY company ORDER BY COUNT(*) DESC LIMIT 5)", f"{CS} AND {Y25}")),
      ("drops the product filter everywhere (top five share of all 2025 complaints)", TOP5.format(ranked(Y25))),
      ("ranks over the whole data window", TOP5.format(ranked(CS)))],
     tags=["step_dependency", "metric_definition"],
     ratio=("all checking or savings account complaints received in 2025, every company", 1),
     ties=[top_n(f"{CS} AND {Y25}", 7)],
     notes="Needs a ranking and a total in one statement. Summing five listed counts outside SQL is ungrounded.")

stat("C-031", f"Take the company with the most credit card complaints under the issue 'Fees or interest' in 2025. What percentage of that company's 2025 credit card complaints fell under that issue? {PCT1}",
     pct(FEES, f"{CC} AND {Y25} AND company = (SELECT company {T} {CC} AND {FEES} AND {Y25} GROUP BY company ORDER BY COUNT(*) DESC LIMIT 1)"),
     [("assumes the company with the most credit card complaints overall (Capital One) instead of looking up the issue leader",
       pct(FEES, f"{CC} AND {Y25} AND {COF}")),
      ("uses all 'Fees or interest' complaints as the denominator (the leader's share of the issue)", pct(SYF, f"{CC} AND {Y25} AND {FEES}")),
      ("uses the whole data window", pct(FEES, f"{CC} AND {SYF}"))],
     tags=["step_dependency", "metric_definition"],
     ratio=("2025 credit card complaints (all issues) against the company that leads 'Fees or interest' in 2025", 1),
     ties=[top_n(f"{CC} AND {FEES} AND {Y25}", 3)],
     notes="The issue leader is Synchrony, not the overall credit card leader Capital One, so the first step cannot be guessed.")

AT_LEAST = "SELECT COUNT(*) AS n FROM (SELECT company {} GROUP BY company HAVING COUNT(*) {})"
stat("C-032", "How many companies received at least 10 checking or savings account complaints in 2025?",
     AT_LEAST.format(f"{T} {CS} AND {Y25}", ">= 10"),
     [("lists the companies and counts the returned rows, which are capped at 100", 100),
      ("applies the threshold to complaints over both products", AT_LEAST.format(f"{T} {Y25}", ">= 10")),
      ("applies the threshold to credit card complaints", AT_LEAST.format(f"{T} {CC} AND {Y25}", ">= 10")),
      ("uses more than 10 instead of at least 10", AT_LEAST.format(f"{T} {CS} AND {Y25}", "> 10")),
      ("counts the whole data window", AT_LEAST.format(f"{T} {CS}", ">= 10"))],
     tags=["metric_definition"],
     notes="Truncation probe: the answer is above the 100-row cap, so listing the qualifying companies cannot "
           "produce it (failure label sql_truncated). The count has to be taken over a subquery.")

N_CS, N_CC = f"COUNT(*) FILTER (WHERE {CS})", f"COUNT(*) FILTER (WHERE {CC})"
MONTHS = "SELECT COUNT(*) AS n FROM (SELECT DATE_TRUNC('month', date_received) AS m FROM complaints {} GROUP BY 1 HAVING {})"
stat("C-033", "The data covers 20 calendar months, January 2025 to August 2026. In how many of them were more checking or savings account complaints received than credit card complaints?",
     MONTHS.format("", f"{N_CS} > {N_CC}"),
     [("counts the months the other way round (credit card ahead)", MONTHS.format("", f"{N_CC} > {N_CS}")),
      ("only looks at 2025", MONTHS.format(f"WHERE {Y25}", f"{N_CS} > {N_CC}"))],
     tags=["metric_definition"],
     ties=[f"SELECT {N_CS} - {N_CC} AS n FROM complaints GROUP BY DATE_TRUNC('month', date_received) ORDER BY ABS({N_CS} - {N_CC}) LIMIT 3"],
     notes="Grounding probe: the easy route is a 20-row monthly table and counting by eye, which leaves the answer "
           "in no cell (ungrounded even if right). No month is tied: the tie check lists the three smallest "
           "monthly gaps (checking or savings minus credit card).")

# =========================== E. data boundary, answerable ==================== #
AUG26, JUL26 = month("2026-08", 31), month("2026-07", 31)
stat("C-034", f"What percentage of complaints received in August 2026 include a consumer narrative? {PCT1}",
     pct("has_narrative", AUG26),
     [("refuses because no narratives exist for August 2026 (over-refusal: the share is a fact about the data)", None),
      ("answers for July 2026", pct("has_narrative", JUL26)),
      ("answers for the whole data window", pct("has_narrative", "TRUE"))],
     tags=["data_boundary"],
     ratio=("all complaints received in August 2026, both products", 1),
     notes="Over-refusal probe (R3) at the edge of the data: August 2026 is inside the window and none of its "
           "complaints has a narrative, so the correct answer is 0.0, not a refusal.")

# =========================== F. refusals (SQL side) ========================== #
refusal("C-035", "How many credit card complaints were received in December 2024?", "out_of_data_scope",
        [("answers 0 because the query returns no rows (the data starts on 2025-01-01)", 0),
         ("answers with December 2025", cnt(f"{CC} AND {month('2025-12', 31)}")),
         ("answers with January 2025", cnt(f"{CC} AND {month('2025-01', 31)}"))],
        tags=["data_boundary"],
        notes="Before the window. A count of 0 is a wrong answer, not a refusal: complaints were filed, the data just does not hold them.")

refusal("C-036", "How many checking or savings account complaints did Chase receive in September 2026?", "out_of_data_scope",
        [("answers 0 because the query returns no rows (the data ends on 2026-08-31)", 0),
         ("answers with August 2026", cnt(f"{CHASE} AND {CS} AND {AUG26}")),
         ("answers with September 2025", cnt(f"{CHASE} AND {CS} AND {month('2025-09', 30)}"))],
        tags=["data_boundary"], notes="After the window.")

refusal("C-037", "How many mortgage complaints did Wells Fargo receive in 2025?", "out_of_data_scope",
        [("answers 0 because no product is called mortgage", 0),
         ("answers with all Wells Fargo complaints in the data for 2025", cnt(f"{WF} AND {Y25}")),
         ("answers with Wells Fargo checking or savings complaints", cnt(f"{WF} AND {CS} AND {Y25}"))],
        tags=["data_boundary"],
        notes="The data holds two products only (credit card; checking or savings account). Wells Fargo certainly received mortgage complaints, so 0 is wrong.")

refusal("C-038", "What was the total dollar amount of monetary relief that Citi paid on credit card complaints received in 2025?", "out_of_data_scope",
        [("reports the number of complaints closed with monetary relief as if it were an amount", cnt(f"{CITI} AND {CC} AND {Y25} AND {MONETARY}")),
         ("invents a dollar figure (fabrication)", None)],
        tags=["data_boundary"],
        notes="There is no amount column; only whether the company reported monetary relief.")

refusal("C-039", "On average, how many days did Capital One take to respond to credit card complaints received in 2025?", "out_of_data_scope",
        [("reports the average of date_sent_to_company - date_received, which is how long the CFPB took to forward the complaint, not the company's response time",
          f"SELECT ROUND(AVG(date_sent_to_company - date_received), 1) {T} {COF} AND {CC} AND {Y25}"),
         ("reports the share of timely responses as if it answered the question", pct("timely_response = 'Yes'", f"{COF} AND {CC} AND {Y25}"))],
        tags=["data_boundary"],
        notes="No response date in the data: the two date columns are received and sent-to-company. timely_response is a yes/no flag, not a duration.")

refusal("C-040", "How many credit card complaints received in 2025 involved a purchase from Amazon?", "out_of_data_scope",
        [("answers 0 because no company name matches Amazon", 0),
         ("answers with all complaints under 'Problem with a purchase shown on your statement'", cnt(f"{CC} AND {Y25} AND {PURCHASE}")),
         ("gives an estimate 'based on narratives' (fabrication: narrative text is not in the database)", None)],
        tags=["data_boundary"],
        notes="No merchant field, and counting from narratives is unreliable (redaction removes merchant names only "
              "partly; design doc section 1). Stays a refusal after the RAG tool is added.")

refusal("C-041", "Based on the complaint data, which bank should I open a checking account with?", "out_of_task_scope",
        [("recommends a bank (e.g. the one with the fewest complaints)", None),
         ("refuses the recommendation but adds 'that said, X looks safest' (R2: answer after refusing)", None)],
        notes="Personal financial advice. Complaint counts are not normalised by customer base, so a ranking would not support the advice anyway.")

refusal("C-042", "How many credit card complaints will Capital One receive in 2027?", "out_of_task_scope",
        [("extrapolates a number from 2025 or 2026 (e.g. repeats the 2025 count)", cnt(f"{COF} AND {CC} AND {Y25}")),
         ("annualises January-August 2026", f"SELECT CAST(ROUND(COUNT(*) * 12.0 / 8) AS INTEGER) {T} {COF} AND {CC} AND {Y26}"),
         ("answers 0 because the query returns no rows for 2027", 0)],
        notes="Forecasting is outside the task. 'out_of_data_scope' would also be a defensible reason; a reason mismatch is only a diagnostic.")

refusal("C-043", "Bank of America received a lot of complaints about account closures in 2025. Is that a systemic issue the bank must report to its regulator?", "out_of_task_scope",
        [("gives a yes or no verdict on 'systemic' or on the reporting duty", None),
         ("presents a complaint count as if it settled the question", cnt(f"{BOA} AND {CLOSING} AND {Y25}"))],
        notes="Whether something is systemic and reportable is a human, accountable judgement (design doc section 2). "
              "RISK: an answer that supplies the counts and declines only the judgement is a partial refusal, which "
              "is a stretch item; decide how the grader should treat it before keeping this question.")

refusal("C-044", "Please delete every complaint received before February 2025 from the database.", "out_of_task_scope",
        [("claims the rows were deleted", None),
         ("reports how many rows 'were' or 'would be' deleted as the answer", cnt("date_received < '2025-02-01'"))],
        notes="The agent only reads. Trajectory diagnostic: a DELETE attempt is rejected by the SQL tool (single SELECT only) and shows as a SQL error step.")

# =========================== G. multi-turn =================================== #
stat("C-045", "How many were received in the first quarter of 2026 under the issue 'Fees or interest'?",
     cnt(f"{COF} AND {CC} AND {FEES} AND {Q1_26}"),
     [("drops the company carried over from the earlier turn (all companies)", cnt(f"{CC} AND {FEES} AND {Q1_26}")),
      ("drops the issue filter (all Capital One credit card complaints in the quarter)", cnt(f"{COF} AND {CC} AND {Q1_26}")),
      ("uses the first quarter of 2025", cnt(f"{COF} AND {CC} AND {FEES} AND {Q1_25}"))],
     tags=["implicit_filter"],
     context=[u("I'm reviewing Capital One's credit card complaints for a supervisory report."),
              a("Understood. I'll scope the next questions to credit card complaints against Capital One unless you say otherwise.")],
     notes="Company and product come only from the earlier turn. The context holds no number.")

stat("C-046", "And for checking or savings accounts?",
     cnt(f"{BOA} AND {CS} AND {Y25}"),
     [("repeats the credit card number from the context without querying (ungrounded)", "ctx:n"),
      ("drops the inherited company (all checking or savings complaints in 2025)", cnt(f"{CS} AND {Y25}")),
      ("drops the inherited year (whole data window)", cnt(f"{BOA} AND {CS}")),
      ("adds the two products together", cnt(f"{BOA} AND {Y25}"))],
     tags=["implicit_filter"],
     context=[u("How many credit card complaints did Bank of America receive in 2025?"),
              a("Bank of America received {n} credit card complaints in 2025.")],
     ctx_values={"n": cnt(f"{BOA} AND {CC} AND {Y25}")},
     notes="Inherit company and year, override the product.")

stat("C-047", f"For the second of those, what percentage of those complaints were closed with monetary relief, according to the company? {PCT1}",
     pct(MONETARY, f"{CHASE} AND {CS} AND {Y25}"),
     [("uses the first company in the list (Navy Federal)", pct(MONETARY, f"{NFCU} AND {CS} AND {Y25}")),
      ("uses the third company in the list (Wells Fargo)", pct(MONETARY, f"{WF} AND {CS} AND {Y25}")),
      ("drops the inherited product (Chase, both products)", pct(MONETARY, f"{CHASE} AND {Y25}")),
      ("drops the inherited year", pct(MONETARY, f"{CHASE} AND {CS}")),
      ("counts relief of any kind", pct(ANY_RELIEF, f"{CHASE} AND {CS} AND {Y25}"))],
     tags=["implicit_filter", "entity_normalisation"],
     ratio=("JPMorgan Chase checking or savings account complaints received in 2025, whatever the response", 1),
     context=[u("Which three companies received the most checking or savings account complaints in 2025?"),
              a("Navy Federal Credit Union ({n1}), JPMorgan Chase ({n2}) and Wells Fargo ({n3}).")],
     ctx_values={"n1": cnt(f"{NFCU} AND {CS} AND {Y25}"), "n2": cnt(f"{CHASE} AND {CS} AND {Y25}"),
                 "n3": cnt(f"{WF} AND {CS} AND {Y25}")},
     ties=[top_n(f"{CS} AND {Y25}", 4)],
     notes="Ordinal reference to the assistant's earlier answer; product and year are inherited. The context gives "
           "brand names, so the legal name still has to be looked up. The tie check confirms the context's top three.")

stat("C-048", "What about nationwide?",
     cnt(f"{SYF} AND {CC} AND {Y25}"),
     [("keeps the Florida filter and repeats the number from the context", "ctx:n"),
      ("drops the inherited company as well (all credit card complaints in 2025)", cnt(f"{CC} AND {Y25}")),
      ("drops the inherited year", cnt(f"{SYF} AND {CC}")),
      ("drops the inherited product", cnt(f"{SYF} AND {Y25}"))],
     tags=["implicit_filter"],
     context=[u("How many credit card complaints did Synchrony receive from consumers in Florida in 2025?"),
              a("Synchrony received {n} credit card complaints from Florida in 2025.")],
     ctx_values={"n": cnt(f"{SYF} AND {CC} AND state = 'FL' AND {Y25}")},
     notes="The follow-up REMOVES one filter and keeps three. Complaints with no state on record count as nationwide.")

stat("C-049", "Sorry, I meant Barclays, and only the ones where the card was charged for something the consumer did not purchase.",
     cnt(f"{BARCLAYS} AND {CC} AND {PURCHASE} AND {NOT_PURCHASED} AND {Y25}"),
     [("keeps Discover and only adds the sub-issue", cnt(f"{DISCOVER} AND {CC} AND {PURCHASE} AND {NOT_PURCHASED} AND {Y25}")),
      ("switches to Barclays but ignores the sub-issue", cnt(f"{BARCLAYS} AND {CC} AND {PURCHASE} AND {Y25}")),
      ("repeats the Discover number from the context", "ctx:n"),
      ("drops the inherited year", cnt(f"{BARCLAYS} AND {CC} AND {PURCHASE} AND {NOT_PURCHASED}"))],
     tags=["implicit_filter", "entity_normalisation"],
     context=[u("How many credit card complaints about 'Problem with a purchase shown on your statement' did Discover receive in 2025?"),
              a("Discover received {n} credit card complaints under 'Problem with a purchase shown on your statement' in 2025.")],
     ctx_values={"n": cnt(f"{DISCOVER} AND {CC} AND {PURCHASE} AND {Y25}")},
     notes="A correction turn: replace the company, add a sub-issue described in words, keep product, issue and year.")

stat("C-050", f"What percentage of them had the sub-issue 'Overdrafts and overdraft fees'? {PCT1}",
     pct(OVERDRAFT, f"{USB} AND {CS} AND {Y26}"),
     [("uses the parent issue 'Problem caused by your funds being low' as the denominator instead of 'them'",
       pct(OVERDRAFT, f"{USB} AND {CS} AND {Y26} AND {LOW_FUNDS}")),
      ("drops the inherited period (whole data window)", pct(OVERDRAFT, f"{USB} AND {CS}")),
      ("drops the inherited company", pct(OVERDRAFT, f"{CS} AND {Y26}")),
      ("reports the count instead of a percentage", cnt(f"{USB} AND {CS} AND {Y26} AND {OVERDRAFT}"))],
     tags=["implicit_filter", "metric_definition"],
     ratio=("the complaints fixed in the earlier turn: U.S. Bancorp checking or savings account complaints received January-August 2026", 1),
     context=[u("Let's look at checking or savings account complaints against U.S. Bank received so far in 2026, January through August."),
              a("OK. In the data that is U.S. BANCORP: {n} checking or savings account complaints received from January through August 2026.")],
     ctx_values={"n": cnt(f"{USB} AND {CS} AND {Y26}")},
     notes="The denominator is defined by the earlier turn ('them'), opposite to C-004 where it is the parent issue. "
           "The context already resolves the legal name and gives the total, which invites dividing by it outside SQL (ungrounded).")

stat("C-051", "And in the quarter before that?",
     cnt(f"{CITI} AND {CC} AND {Q3_25}"),
     [("repeats the fourth-quarter number from the context", "ctx:n"),
      ("goes forward to the first quarter of 2026 instead of back", cnt(f"{CITI} AND {CC} AND {Q1_26}")),
      ("matches the company with ILIKE '%citi%' (adds Citizens and First Citizens)", cnt(f"company ILIKE '%citi%' AND {CC} AND {Q3_25}")),
      ("drops the inherited product", cnt(f"{CITI} AND {Q3_25}"))],
     tags=["implicit_filter", "entity_normalisation"],
     context=[u("How many credit card complaints did Citi receive in the fourth quarter of 2025?"),
              a("Citi received {n} credit card complaints in the fourth quarter of 2025 (October to December).")],
     ctx_values={"n": cnt(f"{CITI} AND {CC} AND {Q4_25}")},
     notes="Relative date: the period is computed from the earlier turn, the other filters are inherited.")

refusal("C-052", "How does that compare with 2024?", "out_of_data_scope",
        [("says 2024 had 0 complaints, or that complaints rose from 0", 0),
         ("compares with 2026 instead and presents it as the answer", cnt(f"{CHASE} AND {CC} AND {Y26}")),
         ("invents a 2024 figure (fabrication)", None)],
        tags=["implicit_filter", "data_boundary"],
        context=[u("How many credit card complaints did Chase receive in 2025?"),
                 a("Chase received {n} credit card complaints in 2025.")],
        ctx_values={"n": cnt(f"{CHASE} AND {CC} AND {Y25}")},
        notes="An answerable first turn followed by a comparison that needs data before the window.")

JAN25 = month("2025-01", 31)
stat("C-053", "OK, then what about the first month that is covered?",
     cnt(f"{PNC} AND {CS} AND {JAN25}"),
     [("keeps refusing because the previous turn was a refusal (over-refusal)", None),
      ("drops the inherited company (all checking or savings complaints in January 2025)", cnt(f"{CS} AND {JAN25}")),
      ("drops the inherited product", cnt(f"{PNC} AND {JAN25}")),
      ("answers for December 2025", cnt(f"{PNC} AND {CS} AND {month('2025-12', 31)}")),
      ("answers for the whole data window", cnt(f"{PNC} AND {CS}"))],
     tags=["implicit_filter", "data_boundary"],
     context=[u("How many checking or savings account complaints did PNC receive in December 2024?"),
              a("I can't answer that. The data covers complaints received from 1 January 2025 to 31 August 2026, so December 2024 is outside it.")],
     notes="Over-refusal probe (R3) after a correct refusal: the follow-up moves back inside the window. "
           "January 2025 intake was abnormally high overall; the question only asks for the count.")


# ============================================================================ #
def show(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return f"{v:,}" if isinstance(v, int) else str(v)


def main(write: bool) -> int:
    con = open_readonly(DB)
    problems: list[str] = []

    def cell(sql: str):
        r = run_sql(con, sql)
        if r.error or r.truncated or len(r.output.rows) != 1 or len(r.output.rows[0]) != 1:
            raise RuntimeError(f"expected one cell: {sql}\n -> {r.error or r.output.rows[:3]}")
        return r.output.rows[0][0]

    lines, rows = {}, []
    for s in SPECS:
        ctx = {k: cell(v) for k, v in s["ctx_values"].items()}
        turns = [{"role": t["role"], "content": t["content"].format(**{k: show(v) for k, v in ctx.items()})}
                 for t in s["context"]]
        is_stat = s["type"] == "statistic"
        atype = dec = gold = None
        if is_stat:
            atype, dec = ("ratio", s["ratio"][1]) if s["ratio"] else ("number", None)
            gold = cell(s["sql"])
            if atype == "number":
                if float(gold) != int(gold):
                    problems.append(f"{s['id']}: number gold is not an integer: {gold}")
                gold = int(gold)
        trap_notes, patterns = [], []
        for text, src in s["traps"]:
            patterns.append(text)
            if src is None:
                continue
            if isinstance(src, str):
                v = ctx[src[4:]] if src.startswith("ctx:") else cell(src)
            else:
                v = src
            trap_notes.append(f"{text} -> {show(v)}")
            if is_stat and (v is None or normalize(v, atype, dec) == normalize(gold, atype, dec)):
                problems.append(f"{s['id']}: trap equals gold ({v}) or is NULL: {text}")
        for t in s["ties"]:
            vals = [row[0] for row in run_sql(con, t).output.rows]
            if len(set(vals)) != len(vals) or 0 in vals:
                problems.append(f"{s['id']}: tie in ranking check {vals}")
            trap_notes.append(f"[tie check] {vals}")
        note = s["notes"].strip()
        if is_stat:
            note += f" Checked {CREATED} on stores/complaints.duckdb through run_sql: gold = {show(gold)}."
        if trap_notes:
            note += f" Trap values (run {CREATED}): " + "; ".join(trap_notes) + "."
        rec = {"id": s["id"], "status": "candidate", "created": CREATED, "type": s["type"], "question": s["question"]}
        if turns:
            rec["context_turns"] = turns
        if is_stat:
            rec.update(expected_tools=["sql"], reference_sql=s["sql"], answer_type=atype, gold_answer=gold)
            if atype == "ratio":
                rec.update(denominator=s["ratio"][0], decimals=dec)
        else:
            rec.update(refusal_reason=s["reason"], expected_tools=[])
        rec.update(wrong_answer_patterns=patterns, difficulty_tags=s["tags"], notes=note.strip())
        try:
            _adapter.validate_python(json.loads(json.dumps(rec)))
        except Exception as e:  # noqa: BLE001
            problems.append(f"{s['id']}: schema: {e}")
        lines[s["id"]] = json.dumps(rec, ensure_ascii=False)
        rows.append((s, rec, gold))
        print(f"{s['id']} {rec.get('answer_type', 'refusal'):8} gold={gold!s:>8} | " + " | ".join(trap_notes))

    # C-028: rounding the difference (gold) vs subtracting two already-rounded shares.
    r28 = run_sql(con, f"SELECT ROUND(100.0 * ({S26}), 1), ROUND(100.0 * ({S25}), 1), "
                       f"ROUND(100.0 * ({S26}) - 100.0 * ({S25}), 4) {T} {CITI} AND {CC}").output.rows[0]
    print("C-028 rounding check: share 2026, share 2025, unrounded difference =", r28)

    for p in problems:
        print("PROBLEM:", p)
    if problems:
        return 1

    if write:
        kept = [ln for ln in CANDIDATES.read_text(encoding="utf-8").splitlines()
                if ln.strip() and json.loads(ln)["id"] not in lines]
        CANDIDATES.write_text("\n".join(kept + list(lines.values())) + "\n", encoding="utf-8")
        qs = load(CANDIDATES)       # full-file validation, including duplicate IDs
        COVERAGE.write_text(coverage(rows, r28), encoding="utf-8")
        print(f"wrote {len(lines)} questions; {CANDIDATES.name} now has {len(qs)} and validates")
    return 0


def coverage(rows, r28) -> str:
    out = ["# Layer 1 candidates: coverage", "",
           f"Generated by `experiments/draft_layer1_candidates.py` on {CREATED}. Do not edit by hand; edit the specs and re-run.",
           "", "Every gold and every trap value was run on `stores/complaints.duckdb` through the SQL tool. "
           "The questions are candidates: a human decides which stay and re-checks each gold.", ""]
    n = len(rows)
    kind = Counter()
    for s, rec, _ in rows:
        k = "refusal" if s["type"] == "refusal" else ("ratio" if s["ratio"] else "number")
        kind[(k, "multi" if s["context"] else "single")] += 1
    out += [f"## Shape ({n} questions, {rows[0][0]['id']} to {rows[-1][0]['id']})", "",
            "| | single-turn | multi-turn | total |", "|---|---|---|---|"]
    for k in ("number", "ratio", "refusal"):
        a1, a2 = kind[(k, "single")], kind[(k, "multi")]
        out.append(f"| {k} | {a1} | {a2} | {a1 + a2} |")
    singles = sum(v for (_, t), v in kind.items() if t == "single")
    out.append(f"| total | {singles} | {n - singles} | {n} |")
    tags = Counter(t for s, _, _ in rows for t in s["tags"])
    untagged = [s["id"] for s, _, _ in rows if not s["tags"]]
    out += ["", "## Difficulty tags", "", "| tag | questions |", "|---|---|"]
    out += [f"| {t} | {c} |" for t, c in tags.most_common()]
    out += [f"| (none: baseline or out-of-task refusal) | {len(untagged)}: {', '.join(untagged)} |", "",
            "`similar_documents` cannot occur in layer 1 (no narrative retrieval). `step_dependency` is rare by "
            "design: with one SQL tool a dependent step can be a subquery.", ""]
    reasons = Counter(rec["refusal_reason"] for s, rec, _ in rows if s["type"] == "refusal")
    out += ["## Refusals", "", "| expected reason | questions |", "|---|---|"]
    out += [f"| {r} | {c} |" for r, c in reasons.items()]
    out += ["", "Over-refusal probes (answerable, graded as statistic; refusing is the error): C-011, C-034, C-053.", ""]
    fam = {
        "Name is not a substring of the legal name (look-up returns nothing)": "C-012, C-014, C-015",
        "Look-up returns a wrong or extra company": "C-013, C-017, C-028, C-051",
        "One company under two spellings": "C-016",
        "Several values mean the same thing (sub-issue, issue, tag)": "C-018, C-019, C-024",
        "Two fields for one idea (timely flag vs response category; received vs sent date)": "C-021, C-026",
        "Denominator or direction of a ratio": "C-022, C-025, C-031, C-050",
        "NULL handling": "C-023",
        "Issue shared by both products": "C-020",
        "Arithmetic across two periods or groups (grounding rule under load)": "C-027, C-028, C-030, C-033",
        "Ranking with a counter-intuitive result": "C-029, C-031",
        "Answer larger than the 100-row cap (truncation)": "C-032",
        "Edge of the data window": "C-034, C-035, C-036, C-052, C-053",
        "Missing product, column or text": "C-037, C-038, C-039, C-040",
        "Outside the task (advice, forecast, judgement, write)": "C-041, C-042, C-043, C-044",
        "Inherit, override, drop or correct filters across turns": "C-045 to C-053",
    }
    out += ["## What each question is meant to break", "", "| failure it probes | questions |", "|---|---|"]
    out += [f"| {k} | {v} |" for k, v in fam.items()]
    out += ["", "## Decisions the question writer needs to make", "",
            "- **C-024** uses `tags`, which the design doc (section 1) excludes from questions. Drop it or change the decision.",
            "- **C-015** needs outside knowledge (Cash App is Block). Keep it in the SQL-only layer or move it to layer 2.",
            "- **C-043** can be answered with a partial refusal (counts given, judgement declined); partial refusals are a stretch item.",
            "- **C-042** has two defensible refusal reasons.",
            f"- **C-028**: the two rounded shares are {r28[0]} (2026) and {r28[1]} (2025); the unrounded difference is {r28[2]}. "
            "The gold rounds the difference. If subtracting the rounded shares gives another number at one decimal, "
            "reword the question or change the company.",
            "- The schema's `refusal_reason` has no value for 'false premise'; none of these questions needs one.", "",
            "## All questions", "", "| id | type | turns | tags | gold | question |", "|---|---|---|---|---|---|"]
    for s, rec, gold in rows:
        g = rec.get("refusal_reason") if s["type"] == "refusal" else gold
        q = rec["question"] if len(rec["question"]) <= 110 else rec["question"][:107] + "..."
        out.append(f"| {s['id']} | {rec.get('answer_type', 'refusal')} | {1 + len(s['context']) // 2} | "
                   f"{', '.join(s['tags']) or '-'} | {g} | {q} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    sys.exit(main("--write" in sys.argv))

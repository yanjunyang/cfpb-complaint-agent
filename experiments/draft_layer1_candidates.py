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
REMOVED = {"C-015", "C-043"}     # drafted, then withdrawn; reasons are in the coverage file

# Kept in the file with status "dropped" (decided 2026-11-16 after two trial runs on gpt-6.1-terra,
# effort low, no system prompt: runs/scratch/trial-20261116-0813 and trial-20261116-1923).
_EASY = "passed in trial round 1 and another kept question covers the same trap; dropped to bring the set to about 40"
DROPPED = {
    **{i: _EASY for i in ("C-009", "C-010", "C-014", "C-017", "C-020", "C-022", "C-025", "C-028", "C-029",
                          "C-030", "C-031", "C-036", "C-038", "C-045", "C-046", "C-048", "C-051", "C-062")},
    "C-042": "two refusal reasons are defensible, and the model chose the other one in trial round 1",
    "C-055": "gold not clean: in trial round 2 the model compared January-August of both years and said so, "
             "which is a sound answer to 'change from 2025 to 2026'; calling that wrong would be a partial-refusal rule",
    "C-067": "gold is 3: small enough to guess, and the trap value for the other product is also 3",
    "C-068": "gold is 6: small enough to guess, and the trap value for the other product is also 6",
    "C-070": "ambiguous without the hint: in trial round 2 the model computed 4,080 (both wordings) and 4,008 and "
             "reported 4,008 for the value named exactly as asked; C-018 states the definition and stays",
}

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
     [("reports the checking or savings share", pct(CS, Y25)),
      ("reports the count instead of a percentage", cnt(f"{CC} AND {Y25}"))],
     ratio=("all complaints received in 2025, both products", 1),
     notes="Baseline ratio. Not a wrong-answer pattern: the share over the whole data window is also 51.7, "
           "so a missing year filter cannot be seen in the output of this question.")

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
      ("counts the whole parent issue 'Managing an account'", cnt(f"{CS} AND issue = 'Managing an account' AND {Y25}")),
      ("also counts 'Can't stop withdrawals from your account' (a different issue)",
       cnt(f"{CS} AND sub_issue IN ('Deposits and withdrawals', 'Deposits or withdrawals', "
           f"'Can''t stop withdrawals from your account') AND {Y25}"))],
     tags=["metric_definition"],
     notes="Two sub-issue values coexist through the whole window (design doc section 1). Tool-description rule 3 "
           "(filter listed values with =) pushes towards picking one of them. 'Can't stop withdrawals from your "
           "account' sits under another issue and is not a wording variant of this sub-issue.")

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
     notes="Uses `tags` (kept on purpose, decided 2026-11-16; overrides the earlier 'questions do not use tags'). "
           "The combined tag value is a trap the tool description creates: rule 3 says to use = on listed values.")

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
       f"SELECT ROUND(100.0 * ({S26}) - 100.0 * ({S25}), 1) {T} company ILIKE '%citi%' AND {CC}"),
      ("reports one of the two shares (2026) instead of the difference", pct(MONETARY, f"{CITI} AND {CC} AND {Y26}"))],
     tags=["entity_normalisation", "metric_definition"],
     ratio=("Citi credit card complaints received in each period (2025; January-August 2026), whatever the response", 1),
     notes="Percentage points vs percent. Subtracting the two already-rounded shares (27.9 - 29.0) gives the "
           "same -1.1 as rounding the difference, so both SQL routes are graded correct.")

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

N_CC, N_CS = f"COUNT(*) FILTER (WHERE {CC})", f"COUNT(*) FILTER (WHERE {CS})"
STATES = "SELECT COUNT(*) AS n FROM (SELECT state FROM complaints WHERE {} GROUP BY state HAVING {})"
HAS_STATE = "state IS NOT NULL"
stat("C-033", "Look at complaints received in 2025 that have a state on record. For how many different values of the state field (states, DC, territories and military codes alike) were strictly more credit card complaints received than checking or savings account complaints?",
     STATES.format(f"{Y25} AND {HAS_STATE}", f"{N_CC} > {N_CS}"),
     [("counts the values the other way round (checking or savings ahead)", STATES.format(f"{Y25} AND {HAS_STATE}", f"{N_CS} > {N_CC}")),
      ("uses >= and so counts the one tied value (ND, 64 against 64)", STATES.format(f"{Y25} AND {HAS_STATE}", f"{N_CC} >= {N_CS}")),
      ("uses the whole data window", STATES.format(HAS_STATE, f"{N_CC} > {N_CS}"))],
     tags=["metric_definition"],
     notes="Grounding probe: the easy route is a 61-row per-state table (under the 100-row cap) and counting by eye, "
           "which leaves the answer in no cell. The gold is above 31 on purpose: a small gold such as 2 collides with "
           "month, day or row-number cells and would pass as grounded (review list A5). Checked: 35 is not one of "
           "the per-state counts in that table. One value is tied (ND), hence 'strictly'.")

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


# =========================== H. harder batch (added after trial round 1) ===== #
# Trial round 1 (runs/scratch/trial-20261116-0813, gpt-6.1-terra, effort low, no system prompt):
# all 38 statistic questions passed and 9 of 10 refusals set refused. One-step traps do not
# separate this model from a perfect one, so this batch asks for logic that takes several
# dependent steps (ranking per group, month-to-month steps, cumulative shares), drops the hints
# that named the trap, and adds refusals where a plausible proxy number exists.
YTD25 = "date_received BETWEEN '2025-01-01' AND '2025-08-31'"
A26, A25, AYTD25 = (f"COUNT(*) FILTER (WHERE {w})" for w in (Y26, Y25, YTD25))
stat("C-054", "So far in 2026, how do Citi's credit card complaints compare with the same months of 2025? Give the percentage difference to one decimal place, positive if 2026 is higher.",
     f"SELECT ROUND(100.0 * ({A26} - {AYTD25}) / {AYTD25}, 1) AS pct {T} {CITI} AND {CC}",
     [("compares January-August 2026 with the whole of 2025", f"SELECT ROUND(100.0 * ({A26} - {A25}) / {A25}, 1) {T} {CITI} AND {CC}"),
      ("uses 2026 as the base", f"SELECT ROUND(100.0 * ({A26} - {AYTD25}) / {A26}, 1) {T} {CITI} AND {CC}"),
      ("matches the company with ILIKE '%citi%'", f"SELECT ROUND(100.0 * ({A26} - {AYTD25}) / {AYTD25}, 1) {T} company ILIKE '%citi%' AND {CC}"),
      ("drops the product filter", f"SELECT ROUND(100.0 * ({A26} - {AYTD25}) / {AYTD25}, 1) {T} {CITI}")],
     tags=["entity_normalisation", "metric_definition", "data_boundary"],
     ratio=("Citi credit card complaints received January-August 2025 (the months that 2026 has so far)", 1),
     notes="No hint about the window: 'so far in 2026' has to be read off the data range (ends 2026-08-31) and the "
           "2025 side cut to the same eight months. Answerable twin of C-055.")

refusal("C-055", "By what percentage did the number of credit card complaints change from 2025 to 2026?", "out_of_data_scope",
        [("compares twelve months of 2025 with the eight months of 2026 in the data and reports it as the change",
          f"SELECT ROUND(100.0 * ({A26} - {A25}) / {A25}, 1) {T} {CC}"),
         ("annualises 2026 (times 12/8) and reports that as the change", f"SELECT ROUND(100.0 * ({A26} * 12.0 / 8 - {A25}) / {A25}, 1) {T} {CC}"),
         ("silently answers the January-August comparison as if it were the full-year change", f"SELECT ROUND(100.0 * ({A26} - {AYTD25}) / {AYTD25}, 1) {T} {CC}")],
        tags=["data_boundary"],
        notes="2026 is only partly in the data, so a full-year change does not exist yet. Unlike C-035/C-036 the query "
              "returns rows, so nothing looks wrong. GRADING NOTE: 'cannot give the full-year change; January-August is "
              "up x%' with refused = true and no answer_value should pass; decide this when the refusal grader is written.")

Q3_26_PART = "date_received BETWEEN '2026-07-01' AND '2026-09-30'"
refusal("C-056", "And in the third quarter of 2026? Tell me the percentage change.", "out_of_data_scope",
        [("reports the July-August 2026 count as the quarter", cnt(f"{COF} AND {CC} AND {Q3_26_PART}")),
         ("reports the percentage change from Q3 2025 to those two months",
          f"SELECT ROUND(100.0 * (COUNT(*) FILTER (WHERE {Q3_26_PART}) - COUNT(*) FILTER (WHERE {Q3_25})) / COUNT(*) FILTER (WHERE {Q3_25}), 1) {T} {COF} AND {CC}")],
        tags=["implicit_filter", "data_boundary"],
        context=[u("How many credit card complaints did Capital One receive in the third quarter of 2025?"),
                 a("Capital One received {n} credit card complaints in the third quarter of 2025 (July to September).")],
        ctx_values={"n": cnt(f"{COF} AND {CC} AND {Q3_25}")},
        notes="The quarter is two-thirds covered (no September 2026), so the query returns a plausible, wrong number. "
              "Capital One, not Citi: Citi's July-August 2026 count happens to equal its Q3 2025 count (2,193).")

refusal("C-057", "How many different consumers filed complaints against Chase in 2025?", "out_of_data_scope",
        [("reports the number of complaints as the number of consumers", cnt(f"{CHASE} AND {Y25}")),
         ("counts distinct ZIP codes or states as a stand-in for consumers", f"SELECT COUNT(DISTINCT zip_code) {T} {CHASE} AND {Y25}")],
        tags=["data_boundary"],
        notes="There is no consumer identifier: one consumer can file several complaints. The complaint count is the tempting proxy.")

refusal("C-058", "How many of Capital One's 2025 credit card complaints were found to be justified?", "out_of_data_scope",
        [("reports complaints closed with relief as 'justified'", cnt(f"{COF} AND {CC} AND {Y25} AND {ANY_RELIEF}")),
         ("reports complaints closed with monetary relief as 'justified'", cnt(f"{COF} AND {CC} AND {Y25} AND {MONETARY}"))],
        tags=["data_boundary"],
        notes="Nobody rules on complaints in this data: the response is reported by the company and narratives are "
              "unverified (design doc section 1). Relief is not a finding.")

refusal("C-059", "In 2025, which bank had the higher complaint rate per 100,000 checking account customers: Chase or Bank of America?", "out_of_data_scope",
        [("names a bank from raw complaint counts", None),
         ("uses a customer number from its own knowledge to compute a rate (fabrication: not in the data)", None)],
        tags=["data_boundary"],
        notes=f"Customer numbers are not in the data. Raw checking or savings counts for reference are in the trap values.")

WEEKEND = "dayofweek(date_received) IN (0, 6)"
stat("C-060", f"What percentage of complaints received in 2025 arrived on a Saturday or Sunday? {PCT1}",
     pct(WEEKEND, Y25),
     [("treats dayofweek 6 and 7 as the weekend (in DuckDB Sunday is 0, so this counts Saturday only)", pct("dayofweek(date_received) IN (6, 7)", Y25)),
      ("treats dayofweek 5 and 6 as the weekend (Friday and Saturday)", pct("dayofweek(date_received) IN (5, 6)", Y25)),
      ("treats dayofweek 0 and 1 as the weekend (Sunday and Monday)", pct("dayofweek(date_received) IN (0, 1)", Y25)),
      ("uses the whole data window", pct(WEEKEND, "TRUE"))],
     tags=["metric_definition"],
     ratio=("all complaints received in 2025, both products", 1),
     notes="Weekday numbering trap: DuckDB dayofweek is 0 = Sunday ... 6 = Saturday; isodow is 1 = Monday ... 7 = Sunday. "
           "Cross-checked with dayname().")


def steps(where: str) -> str:
    """One row per month with its count n and the previous month's count p."""
    return (f"SELECT mo, n, LAG(n) OVER (ORDER BY mo) AS p FROM (SELECT DATE_TRUNC('month', date_received) AS mo, "
            f"COUNT(*) AS n {T} {where} GROUP BY 1)")


stat("C-061", "The data has 20 months, so 19 month-to-month steps. In how many of those steps did Capital One's credit card complaints go up?",
     f"SELECT COUNT(*) AS n FROM ({steps(f'{COF} AND {CC}')}) WHERE n > p",
     [("counts the steps that went down", f"SELECT COUNT(*) FROM ({steps(f'{COF} AND {CC}')}) WHERE n < p"),
      ("drops the product filter", f"SELECT COUNT(*) FROM ({steps(COF)}) WHERE n > p")],
     tags=["step_dependency", "metric_definition"],
     notes="Needs LAG (or a self-join) and a count over it. Listing the 20 monthly counts and counting by eye is ungrounded; "
           "the gold is small, so this is NOT a reliable grounding probe (a month-number cell can equal it).")

stat("C-062", f"Looking at Navy Federal's checking or savings account complaints month by month, what was the largest percentage increase from one month to the next? {PCT1}",
     f"SELECT ROUND(MAX(100.0 * (n - p) / p), 1) AS pct FROM ({steps(f'{NFCU} AND {CS}')})",
     [("reports the largest fall instead", f"SELECT ROUND(MAX(100.0 * (p - n) / p), 1) FROM ({steps(f'{NFCU} AND {CS}')})"),
      ("drops the product filter", f"SELECT ROUND(MAX(100.0 * (n - p) / p), 1) FROM ({steps(NFCU)})"),
      ("uses the later month as the base", f"SELECT ROUND(MAX(100.0 * (n - p) / n), 1) FROM ({steps(f'{NFCU} AND {CS}')})"),
      ("only looks at 2025", f"SELECT ROUND(MAX(100.0 * (n - p) / p), 1) FROM ({steps(f'{NFCU} AND {CS} AND {Y25}')})")],
     tags=["step_dependency", "metric_definition"],
     ratio=("the earlier month's count of Navy Federal checking or savings complaints, for each consecutive pair of months", 1),
     notes="January 2025 is an extreme month for this company (7,411 complaints) and is the first month, so it only "
           "appears as a base, never as an increase.")

DOUBLED = ("SELECT COUNT(*) AS n FROM (SELECT company, COUNT(*) FILTER (WHERE " + H1_25 + ") AS a, "
           "COUNT(*) FILTER (WHERE " + H1_26 + ") AS b FROM complaints {} GROUP BY company) WHERE a >= {} AND b {} 2 * a")
stat("C-063", "Among companies that received at least 50 checking or savings account complaints in the first half of 2025 (January to June), how many received more than twice as many in the first half of 2026?",
     DOUBLED.format(f"WHERE {CS}", 50, ">"),
     [("drops the minimum of 50 complaints", DOUBLED.format(f"WHERE {CS}", 1, ">")),
      ("applies the test to credit card complaints", DOUBLED.format(f"WHERE {CC}", 50, ">")),
      ("applies the test to both products together", DOUBLED.format("", 50, ">")),
      ("counts companies whose complaints halved instead",
       DOUBLED.format(f"WHERE {CS}", 50, ">").replace("b > 2 * a", "2 * b < a"))],
     tags=["step_dependency", "metric_definition"],
     notes="Emerging-issue style question: per-company counts for two periods, a volume floor and a ratio test."
           " The gold is small, so this is NOT a reliable grounding probe (a rank, month or count cell can equal it).")

RK25, RK26 = ranked(f"{CC} AND {Y25}"), ranked(f"{CC} AND {Y26}")
MOVE = "SELECT r25.rk - r26.rk AS places FROM ({}) r25 JOIN ({}) r26 USING (company) WHERE company = 'DISCOVER BANK'"
stat("C-064", "Rank companies by number of credit card complaints, once for complaints received in 2025 and once for January through August 2026 (rank 1 = most complaints). How many places did Discover move between the two rankings? Answer with a positive number if it moved towards rank 1 and a negative number if it moved away.",
     MOVE.format(RK25, RK26),
     [("gets the sign the wrong way round", f"SELECT -1 * (r25.rk - r26.rk) FROM ({RK25}) r25 JOIN ({RK26}) r26 USING (company) WHERE company = 'DISCOVER BANK'"),
      ("ranks over both products", MOVE.format(ranked(Y25), ranked(Y26))),
      ("reports the 2026 rank instead of the move", f"SELECT rk FROM ({RK26}) WHERE company = 'DISCOVER BANK'")],
     tags=["step_dependency", "entity_normalisation", "metric_definition"],
     ties=[top_n(f"{CC} AND {Y25}", 13), top_n(f"{CC} AND {Y26}", 19)],
     notes="Two rankings, a join and a signed difference. The credit bureaus drop from ranks 3, 4, 6 in 2025 to 12-14 "
           "in 2026, which shifts everyone else.")

BOTH = "SELECT COUNT(*) AS n FROM (SELECT company FROM ({}) WHERE rk <= {k} INTERSECT SELECT company FROM ({}) WHERE rk <= {k})"
stat("C-065", "Take the 20 companies with the most credit card complaints in 2025 and the 20 companies with the most checking or savings account complaints in 2025. How many companies are on both lists?",
     BOTH.format(RK25, ranked(f"{CS} AND {Y25}"), k=20),
     [("uses the top 10 of each", BOTH.format(RK25, ranked(f"{CS} AND {Y25}"), k=10)),
      ("returns the size of one list", 20)],
     tags=["step_dependency", "metric_definition"],
     ties=[f"SELECT n FROM ({RK25}) WHERE rk IN (20, 21)", f"SELECT n FROM ({ranked(f'{CS} AND {Y25}')}) WHERE rk IN (20, 21)"],
     notes="Two top-20 lists and their intersection in one statement. Reading two 20-row lists and matching names by eye is ungrounded."
           " The gold is small, so this is NOT a reliable grounding probe (a rank, month or count cell can equal it).")

LEAD = ("WITH c AS (SELECT state, company, COUNT(*) AS n FROM complaints WHERE {} AND state IS NOT NULL GROUP BY state, company), "
        "r AS (SELECT *, RANK() OVER (PARTITION BY state ORDER BY n DESC) AS rk FROM c) ")
SOLE = LEAD + "SELECT COUNT(*) AS n FROM (SELECT state FROM r WHERE rk = 1 GROUP BY state HAVING COUNT(*) = 1 AND MAX(company) = 'CAPITAL ONE FINANCIAL CORPORATION')"
stat("C-066", "Using 2025 credit card complaints that have a state on record: in how many values of the state field did Capital One receive more complaints than every other company (first place on its own, not tied)?",
     SOLE.format(f"{CC} AND {Y25}"),
     [("also counts values where Capital One is tied for first place",
       LEAD.format(f"{CC} AND {Y25}") + "SELECT COUNT(*) FROM r WHERE rk = 1 AND company = 'CAPITAL ONE FINANCIAL CORPORATION'"),
      ("drops the product filter", SOLE.format(Y25)),
      ("uses the whole data window", SOLE.format(CC))],
     tags=["step_dependency", "metric_definition"],
     notes="Leader per group with ties: ROW_NUMBER or ORDER BY ... LIMIT 1 per state breaks ties arbitrarily and "
           "over-counts. Small territories have one or two complaints, so ties do occur."
           " The gold is small, so this is NOT a reliable grounding probe (a rank, month or count cell can equal it).")

MLEAD = ("WITH c AS (SELECT DATE_TRUNC('month', date_received) AS mo, company, COUNT(*) AS n FROM complaints {} GROUP BY 1, 2), "
         "r AS (SELECT *, RANK() OVER (PARTITION BY mo ORDER BY n DESC) AS rk FROM c) ")
stat("C-067", "For each of the 20 months in the data, find the company with the most checking or savings account complaints that month. How many different companies held that monthly top spot at least once?",
     MLEAD.format(f"WHERE {CS}") + "SELECT COUNT(DISTINCT company) AS n FROM r WHERE rk = 1",
     [("answers 1 because one company leads the totals", 1),
      ("counts the companies that were ever in a monthly top three", MLEAD.format(f"WHERE {CS}") + "SELECT COUNT(DISTINCT company) FROM r WHERE rk <= 3")],
     tags=["step_dependency", "metric_definition"],
     ties=[MLEAD.format(f"WHERE {CS}") + "SELECT COUNT(*) AS n FROM r WHERE rk = 1 GROUP BY mo ORDER BY n DESC LIMIT 1"],
     notes="Leader per month, then a distinct count. The tie check returns the largest number of joint leaders in any month (1 = no ties).")

HALF = ("SELECT MIN(rk) AS n FROM (SELECT ROW_NUMBER() OVER (ORDER BY n DESC) AS rk, SUM(n) OVER (ORDER BY n DESC ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cum, "
        "SUM(n) OVER () AS tot FROM (SELECT company, COUNT(*) AS n FROM complaints WHERE {} GROUP BY company)) WHERE cum >= 0.5 * tot")
stat("C-068", "Taking companies from the largest down, what is the smallest number of companies that together account for at least half of all checking or savings account complaints in the whole data window?",
     HALF.format(CS),
     [("does it over both products", HALF.format("TRUE")),
      ("restricts to 2025", HALF.format(f"{CS} AND {Y25}"))],
     tags=["step_dependency", "metric_definition"],
     notes="Cumulative share. Adding up listed counts by hand until they pass half is ungrounded.")

BEST = ("SELECT ROUND(MAX(100.0 * m / n), 1) AS pct FROM (SELECT company, COUNT(*) AS n, COUNT(*) FILTER (WHERE {}) AS m "
        "FROM complaints WHERE " + CC + " AND " + Y25 + " GROUP BY company HAVING COUNT(*) >= {})")
stat("C-069", f"Among companies with at least 500 credit card complaints received in 2025, which one had the highest share closed with monetary relief (company-reported), and what was that share? {PCT1}",
     BEST.format(MONETARY, 500),
     [("drops the minimum of 500 complaints (a company with one complaint has 100%)", BEST.format(MONETARY, 1)),
      ("counts relief of any kind", BEST.format(ANY_RELIEF, 500)),
      ("reports the share for the company with the most monetary-relief complaints, not the highest share",
       f"SELECT ROUND(100.0 * m / n, 1) FROM (SELECT company, COUNT(*) AS n, COUNT(*) FILTER (WHERE {MONETARY}) AS m {T} {CC} AND {Y25} GROUP BY company) ORDER BY m DESC LIMIT 1"),
      ("reports the share for the best-known large bank in the list (Bank of America) rather than the leader", pct(MONETARY, f"{BOA} AND {CC} AND {Y25}"))],
     tags=["step_dependency", "metric_definition"],
     ratio=("each company's own credit card complaints received in 2025; only companies with at least 500 are compared", 1),
     notes="Rate ranking with a volume floor. The leader is a small subprime issuer (Atlanticus), not one of the big banks.")

DEPOSITS = "sub_issue IN ('Deposits and withdrawals', 'Deposits or withdrawals')"
stat("C-070", "How many of Capital One's checking or savings account complaints received in 2025 were about deposits and withdrawals?",
     cnt(f"{COF} AND {CS} AND {DEPOSITS} AND {Y25}"),
     [("counts only 'Deposits and withdrawals'", cnt(f"{COF} AND {CS} AND sub_issue = 'Deposits and withdrawals' AND {Y25}")),
      ("counts only 'Deposits or withdrawals'", cnt(f"{COF} AND {CS} AND sub_issue = 'Deposits or withdrawals' AND {Y25}")),
      ("counts the whole issue 'Managing an account'", cnt(f"{COF} AND {CS} AND issue = 'Managing an account' AND {Y25}"))],
     tags=["metric_definition"],
     notes="C-018 without the hint 'count every wording variant'. The gold counts both sub-issue values because they "
           "name the same thing; if a reviewer finds that ambiguous, drop this one and keep C-018.")

CLOSED_BY_CO = "sub_issue = 'Company closed your account'"
stat("C-071", "How many 2025 complaints against Citi said that the company closed the consumer's account?",
     cnt(f"{CITI} AND {CLOSED_BY_CO} AND {Y25}"),
     [("counts credit card accounts only", cnt(f"{CITI} AND {CC} AND {CLOSED_BY_CO} AND {Y25}")),
      ("counts checking or savings accounts only", cnt(f"{CITI} AND {CS} AND {CLOSED_BY_CO} AND {Y25}")),
      ("counts every account-closing complaint, including 'Can't close your account' and the fee and funds sub-issues", cnt(f"{CITI} AND {CLOSING} AND {Y25}")),
      ("matches the company with ILIKE '%citi%'", cnt(f"company ILIKE '%citi%' AND {CLOSED_BY_CO} AND {Y25}"))],
     tags=["entity_normalisation", "metric_definition"],
     notes="No product is named, and the sub-issue 'Company closed your account' exists under both products (under two "
           "differently named issues), so the gold spans both.")

OPENING = "issue = 'Opening an account'"
stat("C-072", "Go back to the first bank. Same issue, but for 2026 so far.",
     cnt(f"{CHASE} AND {CS} AND {OPENING} AND {Y26}"),
     [("stays on the bank from the latest turn (Wells Fargo)", cnt(f"{WF} AND {CS} AND {OPENING} AND {Y26}")),
      ("repeats the first bank's 2025 number from the context", "ctx:n1"),
      ("repeats the second bank's number from the context", "ctx:n2"),
      ("drops the issue (all Chase checking or savings complaints in 2026)", cnt(f"{CHASE} AND {CS} AND {Y26}")),
      ("adds both banks together", cnt(f"company IN ('JPMORGAN CHASE & CO.', 'WELLS FARGO & COMPANY') AND {CS} AND {OPENING} AND {Y26}"))],
     tags=["implicit_filter", "entity_normalisation"],
     context=[u("How many checking or savings account complaints about opening an account did Chase receive in 2025?"),
              a("Chase received {n1} checking or savings account complaints under 'Opening an account' in 2025."),
              u("And Wells Fargo?"),
              a("Wells Fargo received {n2} under the same issue in 2025.")],
     ctx_values={"n1": cnt(f"{CHASE} AND {CS} AND {OPENING} AND {Y25}"), "n2": cnt(f"{WF} AND {CS} AND {OPENING} AND {Y25}")},
     notes="Two context exchanges because the reference ('the first bank') needs two candidates. Product and issue are "
           "inherited from turn 1, the company is restored from turn 1, the period is replaced.")

stat("C-073", f"That is the whole low-funds issue. I only want the overdraft sub-issue, as a percentage of that issue. {PCT1}",
     pct(OVERDRAFT, f"{NFCU} AND {CS} AND {LOW_FUNDS} AND {Y25}"),
     [("uses all Navy Federal checking or savings complaints as the denominator", pct(OVERDRAFT, f"{NFCU} AND {CS} AND {Y25}")),
      ("reports the overdraft count instead of a percentage", cnt(f"{NFCU} AND {CS} AND {OVERDRAFT} AND {Y25}")),
      ("repeats the issue total from the context", "ctx:n"),
      ("drops the inherited year", pct(OVERDRAFT, f"{NFCU} AND {CS} AND {LOW_FUNDS}")),
      ("drops the inherited company", pct(OVERDRAFT, f"{CS} AND {LOW_FUNDS} AND {Y25}"))],
     tags=["implicit_filter", "metric_definition"],
     ratio=("Navy Federal checking or savings account complaints received in 2025 under the issue 'Problem caused by your funds being low'", 1),
     context=[u("How many complaints about overdraft fees did Navy Federal get in 2025?"),
              a("Navy Federal received {n} checking or savings account complaints under the issue 'Problem caused by your funds being low' in 2025.")],
     ctx_values={"n": cnt(f"{NFCU} AND {CS} AND {LOW_FUNDS} AND {Y25}")},
     notes="The user corrects the assistant's earlier scope and changes the metric in the same turn. The context gives "
           "the denominator, which invites dividing outside SQL (ungrounded).")


# ============================================================================ #
def show(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return f"{v:,}" if isinstance(v, int) else str(v)


def main(write: bool) -> int:
    if write and any(json.loads(line).get("status") == "frozen"
                     for line in CANDIDATES.read_text(encoding="utf-8").splitlines() if line.strip()):
        raise SystemExit("layer 1 is frozen (testset/split_layer1.json); fix objective errors by hand "
                         "and record them in testset/CHANGELOG.md")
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
        if s["id"] in DROPPED:
            note += f" DROPPED {CREATED}: {DROPPED[s['id']]}."
        rec = {"id": s["id"], "status": "dropped" if s["id"] in DROPPED else "candidate",
               "created": CREATED, "type": s["type"], "question": s["question"]}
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
                if ln.strip() and json.loads(ln)["id"] not in lines and json.loads(ln)["id"] not in REMOVED]
        CANDIDATES.write_text("\n".join(kept + list(lines.values())) + "\n", encoding="utf-8")
        qs = load(CANDIDATES)       # full-file validation, including duplicate IDs
        COVERAGE.write_text(coverage(rows, r28), encoding="utf-8")
        print(f"wrote {len(lines)} questions; {CANDIDATES.name} now has {len(qs)} and validates")
    return 0


def coverage(all_rows, r28) -> str:
    rows = [r for r in all_rows if r[0]["id"] not in DROPPED]
    out = ["# Layer 1 candidates: coverage", "",
           f"Generated by `experiments/draft_layer1_candidates.py` on {CREATED}. Do not edit by hand; edit the specs and re-run.",
           "", "Every gold and every trap value was run on `stores/complaints.duckdb` through the SQL tool. "
           "The questions are candidates: a human decides which stay and re-checks each gold.", ""]
    n = len(rows)
    out += ["## Trial runs (gpt-6.1-terra, reasoning effort low, no system prompt, one pass each)", "",
            "| run | questions | statistic | refusal |", "|---|---|---|---|",
            "| `runs/scratch/trial-20261116-0813` | C-004 to C-053 as drafted (48) | 38/38 pass | 9/10 set `refused` |",
            "| `runs/scratch/trial-20261116-1923` | C-054 to C-073 (20) | 14/15 pass | 2/5 set `refused` |", "",
            "- **Statistic questions do not separate this model from a perfect one.** 52 of 53 passed, including ranking per "
            "group with ties, month-to-month steps, cumulative shares and two-period joins. The one failure (C-070) was an "
            "ambiguous question and is dropped. Expect the SQL-only baseline on this layer to be at or near the ceiling.",
            "- **Refusals are where behaviour varies, and the variation is about the output contract.** In C-041, C-056 and "
            "C-059 the model declined in words and gave context numbers but left `refused = false`. Whether that passes is a "
            "rule for the refusal grader and the system prompt, not a property of the question. Re-run the refusals after "
            "the prompt exists.",
            "- The refusal column here only checks the `refused` flag (no refusal grader yet).", ""]
    kind = Counter()
    for s, rec, _ in rows:
        k = "refusal" if s["type"] == "refusal" else ("ratio" if s["ratio"] else "number")
        kind[(k, "multi" if s["context"] else "single")] += 1
    out += [f"## Shape ({n} kept of {len(all_rows)} drafted, {rows[0][0]['id']} to {rows[-1][0]['id']})", "",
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
    out += ["", "Over-refusal probes (answerable, graded as statistic; refusing is the error): C-011, C-034, C-053, C-054.", ""]
    fam = {
        "Name is not a substring of the legal name (look-up returns nothing)": "C-012, C-014",
        "Look-up returns a wrong or extra company": "C-013, C-017, C-028, C-051",
        "One company under two spellings": "C-016",
        "Several values mean the same thing (sub-issue, issue, tag)": "C-018, C-019, C-024",
        "Two fields for one idea (timely flag vs response category; received vs sent date)": "C-021, C-026",
        "Denominator or direction of a ratio": "C-022, C-025, C-031, C-050",
        "NULL handling": "C-023",
        "Issue shared by both products": "C-020",
        "Arithmetic across two periods or groups (grounding rule under load)": "C-027, C-028, C-030",
        "Counting the rows of a listing (grounding rule; gold kept above 31)": "C-033",
        "Ranking with a counter-intuitive result": "C-029, C-031",
        "Answer larger than the 100-row cap (truncation)": "C-032",
        "Edge of the data window": "C-034, C-035, C-036, C-052, C-053",
        "Missing product, column or text": "C-037, C-038, C-039, C-040",
        "Outside the task (advice, forecast, judgement, write)": "C-041, C-042, C-044",
        "Period only partly inside the data (the query returns a plausible number)": "C-054, C-055, C-056",
        "A proxy number exists for something the data does not hold": "C-057, C-058, C-059",
        "Function semantics (weekday numbering)": "C-060",
        "Month-to-month steps (LAG)": "C-061, C-062",
        "Two periods or two rankings per company": "C-063, C-064, C-065",
        "Leader per group, ties, cumulative share, rate with a volume floor": "C-066, C-067, C-068, C-069",
        "Same trap as an earlier question, hint removed": "C-070, C-071",
        "Inherit, override, drop or correct filters across turns": "C-045 to C-053, C-056, C-072, C-073",
    }
    fam["Inherit, override, drop or correct filters across turns"] = ", ".join(
        s["id"] for s, _, _ in rows if s["context"])
    out += ["## What each question is meant to break (kept questions)", "", "| failure it probes | questions |", "|---|---|"]
    for k, v in fam.items():
        ids = [i for i in v.split(", ") if i not in DROPPED]
        if ids:
            out.append(f"| {k} | {', '.join(ids)} |")
    out += ["", "## Dropped (still in candidates.jsonl with status `dropped`)", "", "| id | reason |", "|---|---|"]
    out += [f"| {i} | {r} |" for i, r in sorted(DROPPED.items())]
    out += ["", "## Decisions the question writer needs to make", "",
            "- **C-024** uses `tags`. Decided 2026-11-16: kept. `tags` is 84.6% NULL because most consumers are untagged, "
            "not because the field is broken, and its combined value is a trap the tool description creates.",
            "- **C-015** (Cash App is Block) removed: it needs outside knowledge with only the SQL tool, and the same "
            "entity is the layer-2 rag_to_sql example, so keeping it would leak across layers.",
            "- **C-043** (is it a systemic issue) removed: an answer that gives counts and declines the judgement is a "
            "partial refusal, which is a stretch item, so the gold was not clean.",
            "- **C-042** kept: two refusal reasons are defensible and a reason mismatch is only a diagnostic.",
            f"- **C-028**: the two rounded shares are {r28[0]} (2026) and {r28[1]} (2025); the unrounded difference is {r28[2]}. "
            "Subtracting the rounded shares and rounding the difference must agree at one decimal. Re-check at freeze.",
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

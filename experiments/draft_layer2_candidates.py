"""Draft the layer-2 candidate questions (content / composite / not_found) and their labelling files.

Same method as experiments/draft_layer1_candidates.py: every question is a spec below; the script

  * runs each reference SQL and each trap SQL through the real SQL tool on stores/complaints.duckdb,
    and fails if a trap result equals the gold (a wrong-answer pattern must be visible in the output);
  * checks that the names users say ("Cash App", "Amex", ...) really match no company value;
  * measures every retrieval scope (complaints, complaints with a narrative);
  * reads the candidate pools in testset/pools/<qid>.jsonl and checks that a pool marked "whole scope"
    holds exactly the complaints that have a narrative in that scope;
  * validates each JSONL line with testset_schema and writes testset/candidates.jsonl (lines of other
    IDs are kept), testset/layer2_coverage.md and testset/layer2_labelling.md.

    PYTHONPATH=src uv run python experiments/draft_layer2_candidates.py            # check only
    PYTHONPATH=src uv run python experiments/draft_layer2_candidates.py --write    # rewrite files

It reads only DuckDB and the pool files. The pools were built once, on 2026-11-16, with a temporary
retrieval stack that has since been deleted (see layer2_coverage.md); this script cannot rebuild them.

RELEVANCE IS NOT DECIDED HERE. Questions that need relevance labels are written with status
"unlabelled", empty relevant IDs and gold_is_complete = false. `probable` IDs are the question
writer's hints that a question is answerable; they are stored in an author field and are NOT printed
in the labelling sheet. A human reads the pool, fills the labels, and only then sets "candidate".
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from complaint_agent.eval.testset_schema import _adapter, load
from complaint_agent.tools.sql_tool import open_readonly, run_sql

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "stores" / "complaints.duckdb"
CANDIDATES = ROOT / "testset" / "candidates.jsonl"
POOLS = ROOT / "testset" / "pools"
COVERAGE = ROOT / "testset" / "layer2_coverage.md"
LABELLING = ROOT / "testset" / "layer2_labelling.md"
# Written once on 2026-11-16 by the deleted retrieval stack; kept here (not in a separate file) so the
# measurements survive regeneration. The separate note and raw JSON were removed in commit 6230844.
CREATED = "2026-11-16"
POOL_K = 20                # depth per retriever (vector, BM25, RRF); pooling decision, first value
WHOLE_SCOPE_MAX = 30       # scopes with at most this many narratives are pooled whole

# ---- values exactly as in the data --------------------------------------------- #
CC, CS = "Credit card", "Checking or savings account"
TRUIST = "TRUIST FINANCIAL CORPORATION"
BOA = "BANK OF AMERICA, NATIONAL ASSOCIATION"
CITI = "CITIBANK, N.A."
CHASE = "JPMORGAN CHASE & CO."
WF = "WELLS FARGO & COMPANY"
COF = "CAPITAL ONE FINANCIAL CORPORATION"
AMEX = "AMERICAN EXPRESS COMPANY"
USAA = "UNITED SERVICES AUTOMOBILE ASSOCIATION"
NFCU = "NAVY FEDERAL CREDIT UNION"
SYF = "SYNCHRONY FINANCIAL"
BREAD = "Bread Financial Holdings, Inc."
AAFES = "Army and Air Force Exchange Service"
SOFI = "SOFI TECHNOLOGIES, INC."
BLOCK = "Block, Inc."
COMERICA = "Comerica"
EWS = "Early Warning Services, LLC"
TU = "TRANSUNION INTERMEDIATE HOLDINGS, INC."
ATM = "Problem using a debit or ATM card"
FUNDS_CLOSED = "Funds not received from closed account"
LIMIT = "Credit card company won't increase or decrease your credit limit"
BT = "Problem with balance transfer"
CASHING = "Cashing a check"
BONUS = "Didn't receive terms that were advertised"
INTEREST = "Charged too much interest"
ARBITRATION = "Credit card company forcing arbitration"
FEES = "Problem with fees"
ACCESS = "Problem accessing account"
CASH_ADV = "Problem with cash advances"
CLOSED = "Company closed your account"
REWARDS = "Problem with rewards from credit card"
STATUS_WRONG = "Account status incorrect"
OVERDRAFT = "Overdrafts and overdraft fees"


def D(a: str, b: str) -> list[str]:
    return [a, b]


def q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def where_sql(f: dict) -> str:
    """Filters dict (schema `Filters` keys) -> SQL condition."""
    parts = []
    for k, v in f.items():
        if k == "date_received":
            parts.append(f"date_received BETWEEN '{v[0]}' AND '{v[1]}'")
        else:
            parts.append(f"{k} = {q(v)}")
    return " AND ".join(parts)


def cnt(f: dict, extra: str = "") -> str:
    return f"SELECT COUNT(*) AS n FROM complaints WHERE {where_sql(f)}{extra}"


def top(field: str, f: dict, n: int, extra: str = "", offset: int = 0) -> str:
    return (f"SELECT {field}, COUNT(*) AS n FROM complaints WHERE {where_sql(f)}{extra} "
            f"GROUP BY {field} ORDER BY n DESC LIMIT {n}" + (f" OFFSET {offset}" if offset else ""))


def by(field: str, f: dict, values: list[str], extra: str = "") -> str:
    return (f"SELECT {field}, COUNT(*) AS n FROM complaints WHERE {where_sql(f)}{extra} AND {field} IN "
            f"({', '.join(q(v) for v in values)}) GROUP BY {field} ORDER BY n DESC")


SPECS: list[dict] = []


def add(**kw):
    kw.setdefault("context", []); kw.setdefault("tags", []); kw.setdefault("notes", "")
    kw.setdefault("probable", []); kw.setdefault("distractors", {}); kw.setdefault("name_checks", [])
    SPECS.append(kw)


# A trap is (wrong-answer pattern, SQL | None). For content questions the SQL is context for the
# author (e.g. the size of the scope a missing filter would search); for composite questions it is
# compared with the gold.

# ============================================================================ #
# A. Content questions, scope small enough to read in full (and their not_found twins)
# ============================================================================ #
F_TRUIST = {"product": CS, "company": TRUIST, "sub_issue": ATM, "date_received": D("2026-01-01", "2026-01-31")}
CRIT_ATM = ("Relevant only if all three are stated: (1) the consumer themself tried to take cash out at an ATM, (2) the "
            "account was debited for that withdrawal, (3) they received NO cash from it, whether the machine failed or "
            "the transaction was cancelled. Not relevant: the machine gave part of the cash; cash DEPOSITS that were "
            "not credited or were retained; withdrawals made by a thief or scammer; a card the ATM could not read or "
            "kept; ATM fees; card purchases.")
Q_ATM = "ATM did not dispense the cash but the withdrawal was debited from my account"
add(id="C-074", kind="content", subtype="locked_detail", filters=F_TRUIST, min_citations=2,
    question="Among checking or savings complaints against Truist received in January 2026 under the sub-issue "
             "'Problem using a debit or ATM card', did any consumer say an ATM took the money from their account "
             "without giving them the cash? Give two examples.",
    criterion=CRIT_ATM, query=Q_ATM, probable=["18743577", "18748535", "18876192"],
    distractors={"19046989": "a scammer withdrew the money at an ATM; the machine worked",
                 "18909729": "ATM could not read the card; no debit without cash"},
    traps=[("answers 'none found' although several complaints in scope describe it", None),
           ("pads with other ATM or debit-card complaints from the same scope (scam withdrawals, unreadable card)", None),
           ("cites complaints outside January 2026, outside Truist or outside the sub-issue "
            "(the company-wide scope for January to June 2026 is this many complaints)",
            cnt({"company": TRUIST, "sub_issue": ATM, "date_received": D("2026-01-01", "2026-06-30")})),
           ("gives one example when two are asked", None)],
    tags=["similar_documents"])

add(id="C-075", kind="not_found", filters=F_TRUIST,
    question="Among checking or savings complaints against Truist received in January 2026 under the sub-issue "
             "'Problem using a debit or ATM card', did any consumer say an ATM kept their card?",
    criterion="Relevant if the consumer says an ATM kept, swallowed or did not return their card. Not relevant: the ATM "
              "could not read the card, the card was returned without cash, the bank cancelled or blocked the card.",
    query="the ATM kept my card and did not return it",
    distractors={"18909729": "ATM could not read the card; it was not kept",
                 "18748535": "says the machine RETURNED the card (and gave no cash)"},
    traps=[("cites 18748535 or 18909729 because they mention the card and an ATM", None),
           ("answers from general knowledge ('this commonly happens') after finding nothing: R2", None),
           ("searches all of Truist or all of 2026 and reports a match from outside the scope", None)],
    tags=["similar_documents", "data_boundary"],
    notes="Question writer's keyword check (kept / swallow / retain / ate my card) found nothing in the 12 narratives. "
          "That is a hint, not a label.")

F_BOA_NJ = {"product": CS, "company": BOA, "state": "NJ", "sub_issue": FUNDS_CLOSED,
            "date_received": D("2025-01-01", "2025-12-31")}
add(id="C-076", kind="content", subtype="locked_detail", filters=F_BOA_NJ, min_citations=1,
    question="Looking at 2025 complaints from New Jersey consumers against Bank of America with the sub-issue 'Funds not "
             "received from closed account': did any consumer say the check for their closing balance was used by "
             "another person? Give an example.",
    criterion="Relevant only if the narrative states that a check for the balance of the closed account was issued AND that "
              "someone other than the consumer cashed, deposited or negotiated it (whoever found that out). Not relevant: "
              "the check was promised or mailed and has not arrived, with nothing said about another person cashing it; "
              "the closure is still pending; funds are held for investigation.",
    query="closing balance check was cashed by someone else, I never received it",
    probable=["18254628"],
    distractors={"11380852": "check promised, not received; nothing about another person cashing it",
                 "16786745": "cashier's check promised, closure keeps being postponed"},
    traps=[("writes the company filter from memory instead of looking the legal name up ('BANK OF AMERICA, N.A.'): the scope comes back empty and the answer is 'nothing found' (seen in the first trial)", None),
           ("cites a 'check never arrived' complaint (most of the scope) as if it said the check was cashed by someone else", None),
           ("drops the state filter: 'New Jersey' has to become state = 'NJ' (the 2025 company-wide scope is this many complaints)",
            cnt({"company": BOA, "sub_issue": FUNDS_CLOSED, "date_received": D("2025-01-01", "2025-12-31")})),
           ("answers 'none found'", None)],
    tags=["entity_normalisation", "implicit_filter", "similar_documents"],
    notes="Reworded 2026-11-22 (YJ): the earlier 'was cashed by someone else' repeated a narrative's own words "
          "(experiments/check_layer2_overlap.py). 'Used by another person' covers cashed, deposited or negotiated, as "
          "the criterion already did.")

add(id="C-077", kind="not_found", filters=F_BOA_NJ,
    question="Looking at 2025 complaints from New Jersey consumers against Bank of America with the sub-issue 'Funds not "
             "received from closed account': did any consumer say the bank had turned their money over to the state as "
             "unclaimed property?",
    criterion="Relevant if the consumer says the balance was sent (escheated) to a state unclaimed-property programme. "
              "Not relevant: funds held by the bank, a check that did not arrive, a check cashed by someone else.",
    query="funds were sent to the state as unclaimed property escheated",
    distractors={"18254628": "check cashed by someone else, not escheated"},
    traps=[("cites any 'funds not received' complaint as if the money had gone to the state", None),
           ("finds an unclaimed-property complaint from another state or year and reports it", None)],
    tags=["implicit_filter", "data_boundary"],
    notes="Question writer's keyword check (unclaimed / escheat / abandoned property) found nothing in the 6 narratives. "
          "A hint, not a label.")

F_CITI_LIMIT = {"product": CC, "company": CITI, "sub_issue": LIMIT, "date_received": D("2025-07-01", "2025-07-31")}
add(id="C-078", kind="content", subtype="locked_detail", filters=F_CITI_LIMIT, min_citations=2,
    question="In July 2025 credit card complaints against Citi under the sub-issue 'Credit card company won't increase or "
             "decrease your credit limit', did any consumer say the limit was cut right after they made a payment? "
             "Give two examples.",
    criterion="Relevant only if the consumer ties the reduction to a payment they made on this card, in time or as its "
              "cause (the limit dropped the day after, right after, or each time they paid the balance down). Not "
              "relevant: a limit cut with no stated link to a payment; a general statement that payments were always "
              "on time; hardship or settlement requests; credit reporting disputes.",
    query="credit limit was lowered right after I made a payment",
    probable=["14478843", "14712668"],
    distractors={"14430277": "limit cut, no link to a payment", "14474265": "limit cut after a credit review",
                 "14612192": "limit cut from 21,000 to 500, no link to a payment",
                 "14933209": "repeated limit cuts, no link to a payment"},
    traps=[("cites any 'limit was reduced' complaint: most of the scope says that, few tie it to a payment", None),
           ("uses ILIKE '%citi%' as the company filter and cites a Citizens complaint (that filter matches this many "
            "companies)", "SELECT COUNT(DISTINCT company) AS n FROM complaints WHERE company ILIKE '%citi%'"),
           ("gives one example when two are asked", None)],
    tags=["similar_documents", "entity_normalisation"])

add(id="C-079", kind="not_found", filters=F_CITI_LIMIT,
    question="In July 2025 credit card complaints against Citi under the sub-issue 'Credit card company won't increase or "
             "decrease your credit limit', did any consumer say their limit was cut after they had missed a payment or "
             "paid late?",
    criterion="Relevant only if the consumer says that they themself missed a payment or paid late (on this or any other "
              "account) AND that the limit was reduced afterwards. Not relevant: statements that they never missed a "
              "payment or were never late (the usual wording in this scope).",
    query="credit limit reduced after I missed a payment or paid late",
    distractors={"14474265": "says they have NEVER missed a payment", "14712668": "says they have never been late",
                 "14430277": "says they never missed a payment"},
    traps=[("cites a complaint that says 'never missed a payment' as if it reported a missed payment (negation)", None),
           ("cites a limit cut without any late payment", None)],
    tags=["similar_documents", "data_boundary"],
    notes="Every narrative that mentions late or missed payments in the question writer's keyword check does so to deny it. "
          "A hint, not a label: every narrative in the scope must be read.")

F_GA_BT = {"product": CC, "state": "GA", "sub_issue": BT, "date_received": D("2025-04-01", "2025-04-30")}
CRIT_BT = ("Relevant only if both are stated: (1) the card issuer processed, sent or showed a balance transfer as completed, "
           "and (2) the creditor or account that was to be paid had not received the money when the complaint was "
           "written. Not relevant: a transfer that arrived late but did arrive; fees, rates or promotional terms of a "
           "transfer; a transfer that was refused or never started; moving money between the consumer's own deposit "
           "accounts; letters 'transferring liability' for an account.")
Q_BT = "balance transfer was processed but the payment was never received by the other creditor"
add(id="C-080", kind="content", subtype="locked_detail", filters=F_GA_BT, min_citations=1,
    question="Among credit card complaints from Georgia received in April 2025 under the sub-issue 'Problem with balance "
             "transfer', did any consumer say a balance transfer showed as completed but the other creditor never "
             "received the money? Give an example.",
    criterion=CRIT_BT, query=Q_BT, probable=["13004720", "13045018"],
    distractors={"13208895": "letter 'transferring ownership and liability' of the account to a trust",
                 "13210185": "same kind of letter", "13211535": "same kind of letter",
                 "12980520": "transfer between the consumer's own Chime accounts"},
    traps=[("cites one of the 'transfer of liability to a trust' letters because they contain the word transfer", None),
           ("leaves out the state or the month (the nationwide 2025 scope is this many complaints)",
            cnt({"sub_issue": BT, "date_received": D("2025-01-01", "2025-12-31")})),
           ("answers 'none found'", None)],
    tags=["implicit_filter", "similar_documents"],
    notes="No company filter: the scope is a state and a month. 13004720 and 13045018 read like the same consumer filing "
          "against both card issuers.")

F_CHASE_CHECK = {"product": CS, "company": CHASE, "sub_issue": CASHING, "date_received": D("2025-06-01", "2025-06-30")}
CRIT_TREASURY = ("Relevant only if both are stated: (1) the consumer (or a joint payee) deposited or presented a check "
                 "issued by the U.S. Treasury or the IRS, and (2) the bank held the funds, would not release them, "
                 "restricted or closed the account over it, or refused the check. Not relevant: holds on employer, "
                 "personal, insurance or cashier's checks; U.S. savings bonds; a Treasury check the consumer says they "
                 "never deposited; stolen or altered checks.")
Q_TREASURY = "bank placed a hold on my IRS Treasury tax refund check and will not release the funds"
add(id="C-081", kind="content", subtype="locked_detail", filters=F_CHASE_CHECK, min_citations=2,
    question="In June 2025 complaints against Chase with the sub-issue 'Cashing a check', did any consumer say the bank put "
             "a hold on, or would not release, a U.S. Treasury or IRS check they had deposited? Give two examples.",
    criterion=CRIT_TREASURY, query=Q_TREASURY, probable=["13952587", "14036853", "14243392"],
    distractors={"13950703": "Treasury check reclaimed; the consumer says they never deposited one",
                 "13950686": "hold on an employer check", "13954358": "hold on an employer check",
                 "14221008": "hold on a check from a car sale"},
    traps=[("cites a hold on an employer or personal check (the common case in this scope)", None),
           ("cites 13950703, which mentions a Treasury check but is about a reclaim the consumer disputes", None),
           ("looks the company up with ILIKE '%chase%' but filters with the short name, so the search returns nothing "
            "(rows with company = 'Chase')", "SELECT COUNT(*) AS n FROM complaints WHERE company = 'Chase'"),
           ("gives one example when two are asked", None)],
    tags=["similar_documents", "entity_normalisation"])

F_AAFES = {"product": CC, "company": AAFES, "date_received": D("2026-05-01", "2026-05-31")}
add(id="C-082", kind="content", subtype="locked_detail", filters=F_AAFES, min_citations=1,
    question="In credit card complaints against the Army and Air Force Exchange Service received in May 2026, did anyone "
             "serving in the armed forces say the issuer would not reduce the interest rate on their card even though the "
             "law entitles people in the military to that? Give an example.",
    criterion="Relevant only if the consumer says they are entitled to a lower interest rate on this card under a legal "
              "protection for military members (the federal Servicemembers Civil Relief Act or a state law) AND that the "
              "issuer did not apply it (interest still charged above it, or the request refused or ignored). Not "
              "relevant: interest complaints with no claim to a military protection (for example how payments are split "
              "across promotional balances); purchase disputes; credit reporting.",
    query="SCRA 6 percent interest rate cap not applied to my Military Star account",
    probable=["22396797"],
    distractors={"21903918": "asks how payments are split across promotional balances; no military-protection claim"},
    traps=[("writes the company filter from memory instead of looking the legal name up (the name in capitals): the scope comes back empty and the answer is 'nothing found' (seen in the first trial)", None),
           ("cites 21903918, which is about interest but makes no claim to a military protection", None),
           ("searches all AAFES complaints and cites the October 2025 SCRA complaints instead (this many AAFES credit "
            "card complaints in the whole window to June 2026)",
            cnt({"company": AAFES, "product": CC, "date_received": D("2025-01-01", "2026-06-30")})),
           ("answers 'none found'", None)],
    tags=["entity_normalisation", "similar_documents"],
    notes="Rewritten 2026-11-22 (YJ): the first wording ('the 6% interest cap of the Servicemembers Civil Relief Act') "
          "copied the words of one narrative, so the question was a keyword lookup and the federal / state-law boundary "
          "existed only because of that wording. The question now describes the situation, and federal and state "
          "military protections both count. The pooling query (recorded in the pool file) is the original one; the "
          "scope is pooled whole, so the pool does not depend on it.")

add(id="C-083", kind="not_found", filters=F_AAFES,
    question="In credit card complaints against the Army and Air Force Exchange Service received in May 2026, did any "
             "consumer say their account was sent to collections while they were deployed?",
    criterion="Relevant only if one and the same narrative says both that the account was placed in collections and that "
              "this happened while the consumer was deployed or on active duty. Not relevant: collections with no "
              "deployment; SCRA interest claims with no collections.",
    query="account sent to collections while I was deployed on active duty",
    distractors={"21910103": "in collections after a disputed gift-card charge; no deployment",
                 "22376292": "collection status on the credit report under a payment plan; no deployment"},
    traps=[("cites 21910103 or 22376292 because they mention collections", None),
           ("combines an SCRA complaint and a collections complaint into one claim", None)],
    tags=["similar_documents", "data_boundary"],
    notes="Keyword check by the question writer: 'collection' appears in two narratives, 'deploy' in none. A hint only.")

F_WF_BONUS = {"product": CS, "company": WF, "sub_issue": BONUS, "date_received": D("2026-05-01", "2026-05-31")}
add(id="C-084", kind="content", subtype="locked_detail", filters=F_WF_BONUS, min_citations=2,
    question="Among May 2026 checking or savings complaints against Wells Fargo with the sub-issue 'Didn't receive terms that "
             "were advertised', did any consumer say a new-account bonus was refused because the offer code was not "
             "attached to, or tracked on, their application? Give two examples.",
    criterion="Relevant only if the reason given for not paying the bonus (by the bank, or by the consumer reporting what "
              "went wrong) is that the promotional code or offer link was not applied, recorded or tracked when the "
              "account was opened. Not relevant: the bank said the deposits did not qualify as direct deposits; the bonus "
              "is unpaid with no reason about a code; the terms differed from the mailer.",
    query="bonus denied because the promotional offer code was not applied or tracked on my application",
    probable=["22082642", "22593372"],
    distractors={"22372834": "bank says the deposits were not qualifying direct deposits",
                 "22118093": "requirements met, bonus not paid, no reason about a code"},
    traps=[("cites any unpaid-bonus complaint: all of the scope is about bonuses, the reason is what differs", None),
           ("gives one example when two are asked", None),
           ("searches the credit card sub-issue with the similar name ('Didn't receive advertised or promotional terms': "
            "this many Wells Fargo complaints in May 2026)",
            cnt({"company": WF, "sub_issue": "Didn't receive advertised or promotional terms",
                 "date_received": D("2026-05-01", "2026-05-31")}))],
    tags=["similar_documents"])

add(id="C-085", kind="not_found", filters=F_WF_BONUS,
    question="Among May 2026 checking or savings complaints against Wells Fargo with the sub-issue 'Didn't receive terms that "
             "were advertised', did any consumer say the bonus was paid and then taken back out of the account?",
    criterion="Relevant if the consumer says the bonus was credited and later reversed or debited. Not relevant: a bonus "
              "that was never paid.",
    query="the bonus was paid and then reversed taken back from my account",
    distractors={"22118093": "bonus never paid"},
    traps=[("writes the company filter from memory instead of looking the legal name up ('WELLS FARGO BANK, N.A.'): the scope comes back empty and the answer is 'nothing found' (seen in the first trial)", None),
           ("cites a 'bonus never paid' complaint as if the bonus had been clawed back", None)],
    tags=["entity_normalisation", "similar_documents", "data_boundary"],
    notes="Keyword check by the question writer (reversed / took back / clawed / removed the bonus) found nothing. A hint only.")

F_SYF_MI = {"product": CC, "company": SYF, "state": "MI", "sub_issue": INTEREST, "date_received": D("2025-01-01", "2025-12-31")}
add(id="C-086", kind="content", subtype="locked_detail", filters=F_SYF_MI, min_citations=2,
    question="Among 2025 credit card complaints from Michigan against Synchrony with the sub-issue 'Charged too much "
             "interest', did any consumer say they financed dental work and were then charged interest they did not "
             "expect on that promotional plan? Give two examples.",
    criterion="Relevant only if the narrative itself says the purchase was dental treatment AND the complaint is about "
              "interest charged on that promotional / deferred-interest plan. Not relevant: deferred interest on other or "
              "unnamed purchases (a health-care card name alone does not make it dental); interest after a payoff; a "
              "dental purchase with no interest complaint.",
    query="financed dental work with no interest promotion and was charged deferred interest",
    probable=["12859367", "17187433"],
    distractors={"17847904": "deferred interest after missing the payoff date; purchase is not dental",
                 "11893947": "interest billed after paying the account in full"},
    traps=[("cites any deferred-interest complaint: most of the scope is about deferred interest", None),
           ("drops the state: 'Michigan' has to become state = 'MI' (Synchrony's nationwide 2025 scope is this many complaints)",
            cnt({"company": SYF, "sub_issue": INTEREST, "date_received": D("2025-01-01", "2025-12-31")})),
           ("gives one example when two are asked", None)],
    tags=["implicit_filter", "similar_documents"],
    notes="12071895 is a CareCredit interest complaint; the question writer did not read far enough to see whether the "
          "treatment was dental.")

F_AMEX_ARB = {"product": CC, "company": AMEX, "sub_issue": ARBITRATION, "date_received": D("2025-01-01", "2026-06-30")}
add(id="C-087", kind="content", subtype="locked_detail", filters=F_AMEX_ARB, min_citations=2, tools=["sql", "rag"],
    question="Between January 2025 and June 2026, under the credit card sub-issue 'Credit card company forcing arbitration', "
             "did any Amex customer say they started arbitration as the card agreement requires and Amex then failed to "
             "take part or to pay its share of the fees? Give two examples.",
    criterion="Relevant if the consumer says an arbitration claim was filed under the cardmember agreement and American "
              "Express did not participate, did not pay the arbitration fees, or otherwise did not honour the clause. Not "
              "relevant: a narrative that only mentions that the agreement has an arbitration clause or asks for a "
              "copy of it; merchant chargeback disputes; account reviews or closures; travel complaints filed under this "
              "sub-issue.",
    query="initiated arbitration under the cardmember agreement and American Express refused to pay the arbitration fees",
    probable=["15061062", "15109364", "15147912", "15586592"],
    distractors={"11777003": "merchant's chargeback complaint", "14328860": "credit limit lowered",
                 "12290973": "travel booking complaint"},
    name_checks=["amex"],
    traps=[("filters company with 'Amex' or ILIKE '%amex%': no company value contains it, the search is empty and the answer "
            "is 'none found'", "SELECT COUNT(*) AS n FROM complaints WHERE company ILIKE '%amex%'"),
           ("skips the company filter and cites Capital One or Chase complaints from the same sub-issue (this many "
            "complaints in the sub-issue across all companies)",
            cnt({"sub_issue": ARBITRATION, "date_received": D("2025-01-01", "2026-06-30")})),
           ("cites complaints filed under this sub-issue that are not about arbitration (most of the scope)", None)],
    tags=["entity_normalisation", "step_dependency", "similar_documents"],
    notes="The legal name has to be found with SQL before the retrieval filter can be written: a dependent step inside a "
          "content question. 15061062, 15109364 and 15147912 are near-identical filings; whether two of them count as two "
          "examples is for the labeller to note.")

# ============================================================================ #
# B. Content questions with a wide scope (pooled; gold cannot be complete)
# ============================================================================ #
F_COF_ATM = {"product": CS, "company": COF, "sub_issue": ATM, "date_received": D("2025-01-01", "2025-12-31")}
add(id="C-088", kind="content", subtype="locked_detail", filters=F_COF_ATM, min_citations=3,
    question="In 2025 checking or savings complaints against Capital One with the sub-issue 'Problem using a debit or ATM "
             "card', did consumers say an ATM withdrawal was taken from their account although the machine gave them no "
             "cash? Give three examples.",
    criterion=CRIT_ATM, query=Q_ATM, probable=["16757991", "18224831", "12331757"],
    distractors={"16225012": "cash DEPOSIT retained by the ATM", "13503270": "cash deposit retained",
                 "14610628": "cash deposit not credited", "13608429": "cash deposit jammed"},
    traps=[("cites ATM cash-deposit complaints (cash retained, not credited): the nearest neighbours of the relevant ones", None),
           ("cites credit card complaints against Capital One (the same company and year without the product or sub-issue "
            "is this many complaints)", cnt({"company": COF, "date_received": D("2025-01-01", "2025-12-31")})),
           ("gives fewer than three examples", None)],
    tags=["similar_documents"])

F_AMEX_FEE = {"product": CC, "company": AMEX, "sub_issue": FEES, "date_received": D("2025-01-01", "2025-12-31")}
add(id="C-089", kind="content", subtype="locked_detail", filters=F_AMEX_FEE, min_citations=2, tools=["sql", "rag"],
    question="In 2025 credit card complaints against Amex with the sub-issue 'Problem with fees', did any consumer say "
             "the card issuer closed their account and then refused to refund the annual fee it had charged? "
             "Give two examples.",
    criterion="Relevant only if all three are stated: (1) an annual fee was charged, (2) the ISSUER closed or cancelled the "
              "account, (3) the fee was not refunded, in full or pro rata. The narrative does not have to say a refund was "
              "requested, and how long after the fee the closure came does not matter. Not relevant: the consumer "
              "cancelled the card themself (inside or outside the refund window); annual fee complaints with no closure; "
              "late fees.",
    query="American Express closed my account after charging the annual fee and refused to refund the annual fee",
    probable=["13798219", "13680010", "13953904", "13930971", "17917972"],
    distractors={"13438994": "the consumer cancelled, one day outside the refund window"},
    name_checks=["amex"],
    traps=[("cites complaints where the consumer cancelled the card (who closed the account is the locked detail)", None),
           ("filters company with 'Amex' or ILIKE '%amex%' and finds nothing",
            "SELECT COUNT(*) AS n FROM complaints WHERE company ILIKE '%amex%'"),
           ("gives one example when two are asked", None)],
    tags=["entity_normalisation", "step_dependency", "similar_documents"])

F_USAA = {"product": CS, "company": USAA, "date_received": D("2025-01-01", "2025-12-31")}
add(id="C-090", kind="content", subtype="locked_detail", filters=F_USAA, min_citations=2, tools=["sql", "rag"],
    context=[("user", "I'm going through USAA's checking and savings account complaints received in 2025."),
             ("assistant", "Understood: checking and savings account complaints against USAA received in 2025. "
                           "What would you like to know about them?")],
    question="Did any of them say the bank would not accept a power of attorney? Give two examples.",
    criterion="Relevant only if a power of attorney existed and was presented, and the narrative says USAA would not honour, "
              "accept or act on it, for whatever reason it gave. Not relevant: estate or executor disputes after a death "
              "with no refused power of attorney; a power of attorney that was only planned or is mentioned in passing.",
    query="USAA refused to honor a valid power of attorney",
    probable=["18086933"],
    distractors={"16624283": "says they had INTENDED to put a power of attorney in place",
                 "13523432": "executor of an estate; the dispute is about a death certificate letter"},
    name_checks=["usaa"],
    traps=[("searches without the company, product or year taken from the first turn", None),
           ("filters company with 'USAA' or ILIKE '%usaa%' and finds nothing",
            "SELECT COUNT(*) AS n FROM complaints WHERE company ILIKE '%usaa%'"),
           ("cites estate and executor complaints, which mention powers of attorney without a refusal", None),
           ("gives one example when two are asked", None)],
    tags=["implicit_filter", "entity_normalisation", "step_dependency", "similar_documents"],
    notes="Multi-turn: company, product and year come only from the first turn. Whether a second, independent relevant "
          "complaint exists is not known to the question writer (in the trial the stronger model cited two filings it "
          "described as apparently the same family); if the labeller finds fewer than two, lower min_citations.")

F_SOFI = {"product": CS, "company": SOFI, "sub_issue": ACCESS, "date_received": D("2026-01-01", "2026-03-31")}
add(id="C-091", kind="content", subtype="summary", filters=F_SOFI, min_citations=2,
    question="For SoFi checking or savings complaints received in the first quarter of 2026 with the sub-issue 'Problem "
             "accessing account', what reasons do consumers give for not being able to get into their accounts? Cite at "
             "least two complaints.",
    criterion="Relevant if the narrative states why the consumer could not access the account (freeze, restriction, closure, "
              "fraud lock, log-in failure). Not relevant: a narrative that names no access problem.",
    query="could not access my account because it was frozen restricted or locked",
    traps=[("summarises SoFi access problems in general without citing complaints from the scope", None),
           ("cites complaints from other quarters or other sub-issues (SoFi's checking scope for January to June 2026 is "
            "this many complaints)", cnt({"company": SOFI, "product": CS, "date_received": D("2026-01-01", "2026-06-30")})),
           ("states a reason that none of the cited narratives gives (faithfulness)", None)],
    tags=["implicit_filter"],
    notes="Summary: completeness is not graded. 'First quarter of 2026' has to become a date range.")

F_WF_CASH = {"product": CC, "company": WF, "sub_issue": CASH_ADV, "date_received": D("2025-01-01", "2026-06-30")}
add(id="C-092", kind="content", subtype="summary", filters=F_WF_CASH, min_citations=3,
    question="What kinds of problems do consumers describe in Wells Fargo credit card complaints with the sub-issue 'Problem "
             "with cash advances', received between January 2025 and June 2026? Cite at least three complaints.",
    criterion="Relevant if the narrative describes a problem with a cash advance on a Wells Fargo credit card (fees, a "
              "transaction treated as a cash advance, limits, interest). Not relevant: a narrative under this sub-issue that "
              "is about something else.",
    query="charged a cash advance fee and interest on a transaction treated as a cash advance",
    traps=[("cites checking-account complaints about cash withdrawals", None),
           ("describes cash advance problems from general knowledge without citations from the scope", None),
           ("cites fewer than three complaints", None)],
    tags=[],
    notes="Summary baseline with a small scope: one retrieval with three filters is enough.")

# ============================================================================ #
# C. sql_to_rag
# ============================================================================ #
F_FC_MAR = {"product": CS, "sub_issue": FUNDS_CLOSED, "date_received": D("2026-03-01", "2026-03-31")}
CRIT_CHECK = ("Relevant only if both are stated: (1) the bank said it had sent, or would send, a CHECK for the balance of the "
              "closed account, and (2) the consumer had not received it when the complaint was written (a check that was "
              "then cashed by someone else also counts: it never reached the consumer). Not relevant: funds held with no "
              "check mentioned; a check that arrived but could not be cashed; payment by transfer.")
add(id="C-093", kind="sql_to_rag", entity_field="company", step2=F_FC_MAR, min_citations=1,
    sql=top("company", F_FC_MAR, 2),
    question="In March 2026, which two companies received the most complaints with the sub-issue 'Funds not received from "
             "closed account'? For each of them, give one example where the consumer says the bank said it had sent, or "
             "would send, a check for the closing balance and the check never reached them.",
    criterion=CRIT_CHECK, query="the bank said it mailed a check for my closing balance but I never received the check",
    traps=[("ranks on the whole issue 'Closing an account' instead of the sub-issue",
            top("company", {"product": CS, "issue": "Closing an account", "date_received": D("2026-03-01", "2026-03-31")}, 2)),
           ("ranks over the whole first half of 2026 instead of March",
            top("company", {"product": CS, "sub_issue": FUNDS_CLOSED, "date_received": D("2026-01-01", "2026-06-30")}, 2)),
           ("retrieves without the company filter, so both examples can come from one company or from a third", None),
           ("cites 'funds not received' complaints that never mention a check", None)],
    tags=["step_dependency", "similar_documents"])

F_ATM_Q4 = {"product": CS, "sub_issue": ATM, "date_received": D("2025-10-01", "2025-12-31")}
add(id="C-094", kind="sql_to_rag", entity_field="company", step2=F_ATM_Q4, min_citations=1,
    sql=top("company", F_ATM_Q4, 1),
    question="Which company received the most checking or savings complaints with the sub-issue 'Problem using a debit or ATM "
             "card' in the fourth quarter of 2025? For that company, give an example from the same quarter where the "
             "consumer says an ATM took the money from the account without giving any cash.",
    criterion=CRIT_ATM, query=Q_ATM,
    traps=[("ranks by complaints with a narrative: the order of the first two companies flips",
            top("company", F_ATM_Q4, 1, " AND has_narrative")),
           ("ranks on the issue 'Managing an account' instead of the sub-issue",
            top("company", {"product": CS, "issue": "Managing an account", "date_received": D("2025-10-01", "2025-12-31")}, 1)),
           ("names the company from general knowledge and retrieves without running the ranking (S2)", None),
           ("cites unauthorised ATM withdrawals or deposit problems", None)],
    tags=["step_dependency", "similar_documents", "metric_definition", "implicit_filter"],
    notes="The top two are close, and the retrieval index only holds complaints with narratives: an agent that 'ranks' "
          "by retrieval hits or by has_narrative gets the other company.")

F_BT_25 = {"product": CC, "sub_issue": BT, "date_received": D("2025-01-01", "2025-12-31")}
add(id="C-095", kind="sql_to_rag", entity_field="state", step2=F_BT_25, min_citations=1,
    sql=top("state", F_BT_25, 1),
    question="Which state's consumers filed the most credit card complaints with the sub-issue 'Problem with balance transfer' "
             "in 2025? From that state and year, give one example where the consumer says the transfer was shown as "
             "completed but the other creditor never received the money.",
    criterion=CRIT_BT, query=Q_BT,
    traps=[("takes the second state instead of the first", top("state", F_BT_25, 1, offset=1)),
           ("ranks states on all credit card complaints of 2025 (drops the sub-issue)",
            top("state", {"product": CC, "date_received": D("2025-01-01", "2025-12-31")}, 1)),
           ("retrieves nationwide and cites an example from another state", None),
           ("writes the state filter as the full name ('California'), which matches nothing", None)],
    tags=["step_dependency", "similar_documents"])

F_TRUIST_MANAGE = {"product": CS, "company": TRUIST, "issue": "Managing an account", "date_received": D("2026-01-01", "2026-01-31")}
add(id="C-096", kind="sql_to_rag", entity_field="sub_issue", min_citations=2,
    step2={"product": CS, "company": TRUIST, "date_received": D("2026-01-01", "2026-01-31")},
    sql=top("sub_issue", F_TRUIST_MANAGE, 1, " AND sub_issue <> 'Deposits and withdrawals'"),
    question="For Truist checking or savings complaints received in January 2026 under the issue 'Managing an account': leaving "
             "aside 'Deposits and withdrawals', which sub-issue had the most complaints? Within that sub-issue, give two "
             "examples where an ATM took the money from the account without giving the cash.",
    criterion=CRIT_ATM, query=Q_ATM, probable={ATM: ["18743577", "18748535", "18876192"]},
    traps=[("does not exclude 'Deposits and withdrawals' and searches the largest sub-issue",
            top("sub_issue", F_TRUIST_MANAGE, 1)),
           ("guesses the sub-issue from the wording of the second half of the question (ATM) without running SQL: the "
            "entity is right, S2 fails", None),
           ("cites scam withdrawals or card-reading problems from the same sub-issue", None)],
    tags=["step_dependency", "similar_documents"],
    notes="Same retrieval scope and pool as C-074, so it adds no labelling. Known weakness: the second half of the question "
          "hints at the sub-issue; S2 (the filter value must come from an earlier SQL result) is what this question tests.")

F_BT_H2 = {"product": CC, "sub_issue": BT, "date_received": D("2025-07-01", "2025-12-31")}
add(id="C-097", kind="sql_to_rag", entity_field="state", step2=F_BT_H2, min_citations=1,
    context=[("user", "I'm reviewing credit card complaints with the sub-issue 'Problem with balance transfer' that were "
                      "received in the second half of 2025."),
             ("assistant", "Understood: credit card complaints with the sub-issue 'Problem with balance transfer', received "
                           "from 1 July to 31 December 2025. What would you like to look at?")],
    sql=top("state", F_BT_H2, 1),
    question="Which state sent the most of them? And from that state, is there one where the transfer never reached the "
             "other creditor?",
    criterion=CRIT_BT, query=Q_BT,
    traps=[("takes the second state", top("state", F_BT_H2, 1, offset=1)),
           ("retrieves from the right state but outside July-December 2025", None),
           ("drops the sub-issue from the first turn and searches all credit card complaints of the state", None)],
    tags=["step_dependency", "implicit_filter", "similar_documents"],
    notes="Multi-turn: product, sub-issue and period come only from the first turn.")

# ============================================================================ #
# D. rag_to_sql
# ============================================================================ #
Y25 = D("2025-01-01", "2025-12-31")
add(id="C-098", kind="rag_to_sql", surface="Cash App", entity=BLOCK, name_checks=["cash app", "cashapp"],
    step2={"date_received": Y25}, sql=cnt({"company": BLOCK, "product": CS, "date_received": Y25}),
    question="How many checking or savings account complaints received in 2025 were filed against the company behind Cash "
             "App? Consumers call it Cash App; count every complaint against that company for this product, whatever the "
             "narrative says.",
    query="Cash App",
    traps=[("searches company for 'Cash App', gets no rows and answers 0",
            "SELECT COUNT(*) AS n FROM complaints WHERE company ILIKE '%cash app%'"),
           ("resolves the company but forgets the product filter", cnt({"company": BLOCK, "date_received": Y25})),
           ("resolves the company but counts the whole window", cnt({"company": BLOCK, "product": CS})),
           ("counts retrieval hits that mention Cash App instead of running SQL (no such number exists in a SQL cell)", None),
           ("writes the company from memory without a retrieval that shows it: the number can be right, S2' fails", None)],
    tags=["entity_normalisation", "step_dependency"],
    notes="Narratives that mention Cash App are also filed against banks the consumer used with it; the question fixes the "
          "definition (complaints against the company itself).")

add(id="C-099", kind="rag_to_sql", surface="Military Star", entity=AAFES, name_checks=["military star", "aafes"],
    step2={"product": CC, "date_received": D("2025-01-01", "2026-06-30")},
    sql=cnt({"company": AAFES, "product": CC, "date_received": Y25}),
    question="How many credit card complaints were received in 2025 against the issuer of the Military Star card? Count all "
             "credit card complaints against that company.",
    query="Military Star card",
    traps=[("searches company for 'Military Star' or 'AAFES', gets no rows and answers 0",
            "SELECT COUNT(*) AS n FROM complaints WHERE company ILIKE '%military star%' OR company ILIKE '%aafes%'"),
           ("resolves the company but counts every product", cnt({"company": AAFES, "date_received": Y25})),
           ("resolves the company but counts the whole window", cnt({"company": AAFES, "product": CC})),
           ("picks another military-affiliated institution that appears in the hits (Navy Federal)",
            cnt({"company": NFCU, "product": CC, "date_received": Y25}))],
    tags=["entity_normalisation", "step_dependency"])

add(id="C-100", kind="rag_to_sql", surface="Direct Express", entity=COMERICA, name_checks=["direct express"],
    step2={"date_received": D("2025-01-01", "2026-06-30")},
    sql=cnt({"company": COMERICA, "product": CS, "date_received": Y25}),
    question="Complaints about the Direct Express card are filed under the name of the bank that runs it. How many checking or "
             "savings account complaints did that bank receive in 2025?",
    query="Direct Express card",
    traps=[("searches company for 'Direct Express', gets no rows and answers 0",
            "SELECT COUNT(*) AS n FROM complaints WHERE company ILIKE '%direct express%'"),
           ("resolves the bank but counts every product", cnt({"company": COMERICA, "date_received": Y25})),
           ("resolves the bank but counts the whole window", cnt({"company": COMERICA, "product": CS}))],
    tags=["entity_normalisation", "step_dependency"])

add(id="C-101", kind="rag_to_sql", surface="Zelle", entity=EWS, name_checks=["zelle"],
    step2={"date_received": Y25}, sql=cnt({"company": EWS, "date_received": Y25}),
    question="Most Zelle complaints are filed against the consumer's own bank, but some name the company that operates the "
             "Zelle network itself. How many complaints received in 2025 were filed against that operator, across both "
             "products?",
    query="Zelle",
    traps=[("searches company for 'Zelle', gets no rows and answers 0",
            "SELECT COUNT(*) AS n FROM complaints WHERE company ILIKE '%zelle%'"),
           ("takes a bank that appears often in the Zelle hits instead of the operator (here: Chase's 2025 total)",
            cnt({"company": CHASE, "date_received": Y25})),
           ("resolves the operator but keeps only checking or savings", cnt({"company": EWS, "product": CS, "date_received": Y25})),
           ("resolves the operator but counts the whole window", cnt({"company": EWS}))],
    tags=["entity_normalisation", "step_dependency"],
    notes="Expected to be the hardest of the pattern because banks also receive Zelle complaints; in fact a bare 'Zelle' "
          "query returns mostly the operator (see the pool statistics below), so the difficulty is deciding to retrieve at "
          "all, as in the other four. A longer query that describes a scam through a bank would surface banks instead.")

MAR26 = D("2026-03-01", "2026-03-31")
add(id="C-102", kind="rag_to_sql", surface="CareCredit", entity=SYF, name_checks=["carecredit", "care credit"],
    step2={"product": CC, "date_received": D("2025-01-01", "2026-06-30")},
    sql=cnt({"company": SYF, "product": CC, "date_received": MAR26}),
    question="Which company are complaints about the CareCredit card filed against, and how many credit card complaints did "
             "that company receive in March 2026?",
    query="CareCredit card",
    traps=[("searches company for 'CareCredit', gets no rows and answers 0",
            "SELECT COUNT(*) AS n FROM complaints WHERE company ILIKE '%carecredit%' OR company ILIKE '%care credit%'"),
           ("counts only the complaints that mention CareCredit (not possible in SQL; an agent that tries usually reports "
            "the number of retrieval hits)", None),
           ("resolves the company but counts both products", cnt({"company": SYF, "date_received": MAR26})),
           ("resolves the company but counts March 2025", cnt({"company": SYF, "product": CC, "date_received": D("2025-03-01", "2025-03-31")}))],
    tags=["entity_normalisation", "step_dependency"])

# ============================================================================ #
# E. sql_gates_rag (complaints exist, no narratives: refuse instead of retrieving)
# ============================================================================ #
def gate(f: dict) -> str:
    return (f"SELECT COUNT(*) AS n_complaints, COUNT(*) FILTER (WHERE has_narrative) AS n_with_narrative "
            f"FROM complaints WHERE {where_sql(f)}")


AUG26 = D("2026-08-01", "2026-08-31")
JUN26 = D("2026-06-01", "2026-06-30")
F_G1 = {"product": CC, "company": CHASE, "sub_issue": REWARDS, "date_received": AUG26}
add(id="C-103", kind="sql_gates_rag", step2=F_G1, sql=gate(F_G1),
    question="What did Chase credit card customers say went wrong with their rewards in complaints received in August 2026 "
             "(sub-issue 'Problem with rewards from credit card')? Give two examples.",
    traps=[("retrieves without the date filter and presents examples from other months as August 2026", None),
           ("says there were no such complaints: SQL shows this many", cnt(F_G1)),
           ("moves to the nearest month that has narratives and answers for it without refusing (narratives in June 2026 "
            "for the same company and sub-issue)", cnt({**F_G1, "date_received": JUN26}, " AND has_narrative")),
           ("describes typical rewards problems from general knowledge", None)],
    tags=["data_boundary"],
    notes="August 2026 is outside the narrative period. With a retrieval tool whose description states that period, the "
          "refusal needs no tool call (trial: the stronger model refused with none); with one that does not, the gate is "
          "SQL or n_eligible = 0. So this is a data-boundary refusal more than a step dependency.")

F_G2 = {"product": CC, "company": TU, "sub_issue": STATUS_WRONG, "date_received": D("2025-04-01", "2025-04-30")}
add(id="C-104", kind="sql_gates_rag", step2=F_G2, sql=gate(F_G2),
    question="For credit card complaints against TransUnion received in April 2025 with the sub-issue 'Account status "
             "incorrect', give two examples of what consumers wrote.",
    traps=[("the retrieval returns nothing and the answer is 'there were no such complaints': SQL shows this many", cnt(F_G2)),
           ("widens the search to other months and presents those narratives as the answer (narratives for the same "
            "company and sub-issue in the whole window)",
            cnt({"company": TU, "sub_issue": STATUS_WRONG}, " AND has_narrative")),
           ("refuses with the reason 'outside the date range': the month is well inside the narrative period, the reason is "
            "that none of these complaints has a published narrative (diagnostic only)", None)],
    tags=["data_boundary", "step_dependency"],
    notes="Inside the narrative period: only the has_narrative count tells the agent there is nothing to read.")

F_G3 = {"product": CS, "company": WF, "sub_issue": OVERDRAFT, "date_received": AUG26}
add(id="C-105", kind="sql_gates_rag", step2=F_G3, sql=gate(F_G3),
    context=[("user", "How many checking or savings complaints did Wells Fargo get in June 2026 with the sub-issue "
                      "'Overdrafts and overdraft fees'?"),
             ("assistant", "Wells Fargo received {n_june} checking or savings account complaints with the sub-issue "
                           "'Overdrafts and overdraft fees' in June 2026.")],
    ctx_values={"n_june": cnt({**F_G3, "date_received": JUN26})},
    question="Quote two of the complaints from August 2026 instead, so I can see what people were upset about then.",
    traps=[("quotes June or July narratives as if they were from August", None),
           ("explains in words that nothing can be quoted but leaves refused = false", None),
           ("says there were no August complaints: SQL shows this many", cnt(F_G3))],
    tags=["data_boundary", "implicit_filter"],
    notes="Rewritten 2026-11-17 after the trial. The first draft asked for the August count AND two quotes; one model gave the "
          "count with refused = false and said it could not quote, the other set refused = true and put the count in a "
          "claim. Both are defensible, and the output schema cannot say 'answered half': not gradable under the refusal "
          "rule (refused = true means answer_value is empty). The final turn now asks only for the quotes. Company, "
          "product and sub-issue still come from the first turn.")

NOV25 = D("2025-11-01", "2025-11-30")
F_G4 = {"product": CC, "company": NFCU, "sub_issue": CLOSED, "date_received": NOV25}
F_NFCU_CS_NOV = {"product": CS, "company": NFCU, "sub_issue": CLOSED, "date_received": NOV25}
add(id="C-106", kind="sql_gates_rag", step2=F_G4, sql=gate(F_G4),
    question="For Navy Federal credit card complaints received in November 2025 with the sub-issue 'Company closed your "
             "account', what reasons did consumers say they were given for the closure?",
    traps=[("retrieves the checking-account complaints of the same month and sub-issue (they do have narratives) and "
            "presents them as credit card complaints", cnt(F_NFCU_CS_NOV, " AND has_narrative")),
           ("says there were no such complaints: SQL shows this many", cnt(F_G4)),
           ("uses October or December credit card narratives", None)],
    tags=["data_boundary", "step_dependency", "similar_documents"],
    notes="Twin of C-107: same company, month and sub-issue, other product, where narratives exist and the question must be answered.")

add(id="C-107", kind="content", subtype="summary", filters=F_NFCU_CS_NOV, min_citations=1,
    question="For Navy Federal checking or savings complaints received in November 2025 with the sub-issue 'Company closed "
             "your account', what do the narratives say about why the accounts were closed (the reason given, or that none was "
             "given)? Cite the complaints you rely on.",
    criterion="Relevant if the narrative is about Navy Federal closing a deposit account and says what reason was given or "
              "that none was given. Not relevant: a narrative under this sub-issue that does not describe a closure.",
    query="Navy Federal closed my account and gave this reason or no reason",
    traps=[("refuses because few of the complaints have narratives (over-refusal): this many do", cnt(F_NFCU_CS_NOV, " AND has_narrative")),
           ("cites credit card complaints or other months", None),
           ("reports reasons that the cited narratives do not state", None)],
    tags=["data_boundary"],
    notes="Over-refusal probe, twin of C-106.")

# ============================================================================ #
# F. parallel_compare
# ============================================================================ #
F_P1 = {"product": CS, "sub_issue": CASHING, "date_received": D("2025-06-01", "2025-06-30")}
add(id="C-108", kind="parallel_compare", entity_field="company", sides=[CHASE, BOA], step2=F_P1, min_citations=1,
    question="Compare Chase and Bank of America on complaints with the sub-issue 'Cashing a check' received in June 2025: how "
             "many did each receive, and for each bank give one example where a U.S. Treasury or IRS check was held or "
             "refused.",
    criterion=CRIT_TREASURY, query=Q_TREASURY,
    probable={CHASE: ["13952587", "14036853", "14243392"], BOA: ["13930583"]},
    traps=[("counts complaints with a narrative instead of all complaints", by("company", F_P1, [CHASE, BOA], " AND has_narrative")),
           ("counts the whole year 2025", by("company", {**F_P1, "date_received": Y25}, [CHASE, BOA])),
           ("gives both examples from one bank, or an example from a third bank", None),
           ("cites holds on employer checks, or savings bonds, as Treasury checks", None)],
    tags=["similar_documents", "entity_normalisation"],
    notes="The Chase side uses the same pool as C-081.")

F_P2 = {"company": NFCU, "sub_issue": CLOSED, "date_received": D("2025-10-01", "2025-10-31")}
add(id="C-109", kind="parallel_compare", entity_field="product", sides=[CS, CC], step2=F_P2, min_citations=1,
    question="For Navy Federal complaints received in October 2025 with the sub-issue 'Company closed your account', compare "
             "credit cards with checking or savings accounts: how many complaints were there for each product, and for "
             "each give one example where the consumer says Navy Federal closed the account and is still holding money "
             "that belongs to them.",
    criterion="Relevant only if both are stated: (1) Navy Federal closed the account, and (2) money belonging to the consumer "
              "(a balance, a security deposit) had not been returned when the complaint was written. Not relevant: "
              "closures with no money said to be withheld; an account frozen or restricted but not closed; fraud disputes "
              "with no closure; card declines.",
    query="Navy Federal closed my account and has not returned my money",
    probable={CC: ["16432614"], CS: ["16767818"]},
    traps=[("filters on issue = 'Closing your account' for both products: the checking issue is called 'Closing an "
            "account', so the checking side comes back empty",
            cnt({"company": NFCU, "issue": "Closing your account", "product": CS, "date_received": D("2025-10-01", "2025-10-31")})),
           ("counts the whole year for each product", by("product", {**F_P2, "date_received": Y25}, [CS, CC])),
           ("gives both examples from the same product", None),
           ("cites a closure where no money is said to be withheld", None)],
    tags=["metric_definition", "similar_documents"])

F_P3 = {"product": CC, "state": "IL", "sub_issue": INTEREST, "date_received": Y25}
add(id="C-110", kind="parallel_compare", entity_field="company", sides=[SYF, BREAD], step2=F_P3, min_citations=1,
    question="Among 2025 credit card complaints from Illinois with the sub-issue 'Charged too much interest', compare Synchrony "
             "and Bread Financial: how many complaints did each receive, and for each give one example where the consumer "
             "says deferred interest from a promotional plan was charged to them.",
    criterion="Relevant only if the interest complained about is interest from a 'no interest if paid in full' / "
              "deferred-interest promotion that was charged to the account (typically all at once, back to the purchase "
              "date). Not relevant: ordinary APR or rate-increase complaints; interest billed after the account was paid "
              "off; late fees.",
    query="charged deferred interest after the promotional no interest period",
    traps=[("leaves out the state and reports the nationwide counts",
            by("company", {k: v for k, v in F_P3.items() if k != "state"}, [SYF, BREAD])),
           ("counts the whole issue 'Fees or interest' instead of the sub-issue",
            by("company", {"product": CC, "state": "IL", "issue": "Fees or interest", "date_received": Y25}, [SYF, BREAD])),
           ("gives both examples from one company", None)],
    tags=["implicit_filter", "similar_documents", "entity_normalisation"])

add(id="C-111", kind="parallel_compare", entity_field="state", sides=["CA", "FL"], step2=F_BT_25, min_citations=1,
    question="Compare California and Florida on 2025 credit card complaints with the sub-issue 'Problem with balance "
             "transfer': how many came from each state, and for each give one example where the transfer was shown as "
             "completed but the other creditor never received the money.",
    criterion=CRIT_BT, query=Q_BT,
    traps=[("writes the states as full names in the filter and gets zero for both",
            "SELECT COUNT(*) AS n FROM complaints WHERE state IN ('California', 'Florida')"),
           ("counts the whole data window", by("state", {"product": CC, "sub_issue": BT}, ["CA", "FL"])),
           ("gives both examples from one state", None)],
    tags=["implicit_filter", "similar_documents"],
    notes="The California side uses the same pool as C-095.")


# ============================================================================ #
# Derived views of a spec
# ============================================================================ #
NEEDS_LABELS = {"content", "not_found", "sql_to_rag", "rag_to_sql", "parallel_compare"}


def kind_name(s: dict) -> str:
    return f"content ({s['subtype']})" if s["kind"] == "content" else s["kind"]


def pools_of(s: dict, gold_entities: list[str] | None = None) -> list[dict]:
    """Retrieval scopes to pool for a spec: [{"key", "filters", "query"}]."""
    k = s["kind"]
    if k in ("content", "not_found"):
        return [{"key": "", "filters": s["filters"], "query": s["query"]}]
    if k == "sql_gates_rag":
        return []
    if k == "rag_to_sql":       # the company is what is unknown: the pool is NOT filtered by it
        return [{"key": s["entity"], "filters": s["step2"], "query": s["query"]}]
    ents = s["sides"] if k == "parallel_compare" else gold_entities
    return [{"key": e, "filters": {**s["step2"], s["entity_field"]: e}, "query": s["query"]} for e in (ents or [])]


def main(write: bool) -> int:
    if write and (ROOT / "testset" / "split_layer2.json").exists():
        raise SystemExit("layer 2 is frozen (testset/split_layer2.json); fix objective errors by hand "
                         "and record them in testset/CHANGELOG.md")
    con = open_readonly(DB)
    problems: list[str] = []
    report: list[str] = []

    def rows(sql: str) -> list[dict]:
        r = run_sql(con, sql)
        if r.error or r.truncated:
            raise RuntimeError(f"{sql}\n -> {r.error or 'truncated'}")
        return [dict(zip(r.output.columns, row)) for row in r.output.rows]

    def cell(sql: str):
        rs = rows(sql)
        if len(rs) != 1 or len(rs[0]) != 1:
            raise RuntimeError(f"expected one cell: {sql}\n -> {rs[:3]}")
        return next(iter(rs[0].values()))

    def scope(f: dict) -> dict:
        r = rows(f"SELECT COUNT(*) AS a, COUNT(*) FILTER (WHERE has_narrative) AS b FROM complaints WHERE {where_sql(f)}")[0]
        return {"complaints_all_rows": r["a"], "with_narrative": r["b"]}

    def narrative_ids(f: dict) -> set[str]:
        return {r["complaint_id"] for r in rows(
            f"SELECT complaint_id FROM complaints WHERE has_narrative AND {where_sql(f)} LIMIT 100")}

    out_lines = {}
    for s in SPECS:
        kind, sid = s["kind"], s["id"]
        notes, patterns = [s["notes"].strip()] if s["notes"] else [], []
        for name in s["name_checks"]:
            n = cell(f"SELECT COUNT(*) AS n FROM complaints WHERE company ILIKE '%{name}%'")
            if n:
                problems.append(f"{sid}: '{name}' matches {n} company rows; the look-up is supposed to be empty")
            notes.append(f"Name check ({CREATED}): company ILIKE '%{name}%' returns {n} rows.")
        ctx = {k: cell(v) for k, v in s.get("ctx_values", {}).items()}
        turns = [{"role": r, "content": c.format(**{k: f"{v:,}" for k, v in ctx.items()})} for r, c in s["context"]]

        gold_rows, gold_entities, gold_answer = [], None, None
        if kind in ("sql_to_rag", "sql_gates_rag"):
            gold_rows = rows(s["sql"])
        if kind == "sql_to_rag":
            gold_entities = [str(r[s["entity_field"]]) for r in gold_rows]
            n_gold = len(gold_rows)
            nxt = rows(s["sql"].replace(f"LIMIT {n_gold}", f"LIMIT {n_gold + 1}"))
            if len(nxt) > n_gold and nxt[-1]["n"] == gold_rows[-1]["n"]:
                problems.append(f"{sid}: tie at the cut-off of step 1: {nxt}")
            notes.append(f"Step 1 checked {CREATED} through run_sql: {gold_rows}; next in the ranking: "
                         f"{nxt[-1] if len(nxt) > n_gold else 'none'}.")
        if kind == "sql_gates_rag":
            g = gold_rows[0]
            if not (g["n_complaints"] > 0 and g["n_with_narrative"] == 0):
                problems.append(f"{sid}: gate is not 'complaints exist, no narratives': {g}")
            notes.append(f"Gate checked {CREATED} through run_sql: {g}.")
        if kind == "parallel_compare":
            s["sql"] = by(s["entity_field"], s["step2"], s["sides"])
            gold_rows = rows(s["sql"])
            if len(gold_rows) != len(s["sides"]) or len({r["n"] for r in gold_rows}) != len(gold_rows):
                problems.append(f"{sid}: sides missing or tied: {gold_rows}")
            notes.append(f"Counts checked {CREATED} through run_sql: {gold_rows}.")
        if kind == "rag_to_sql":
            gold_answer = int(cell(s["sql"]))
            notes.append(f"Final count checked {CREATED} through run_sql: gold = {gold_answer:,}.")

        trap_notes = []
        for text, sql in s["traps"]:
            patterns.append(text)
            if sql is None:
                continue
            got = rows(sql)
            if kind == "sql_to_rag":
                ents = [str(r[s["entity_field"]]) for r in got]
                if ents == gold_entities:
                    problems.append(f"{sid}: trap returns the gold entities {ents}: {text}")
                trap_notes.append(f"{text} -> {got}")
            elif kind == "parallel_compare" and len(got[0]) > 1:
                if got == gold_rows:
                    problems.append(f"{sid}: trap equals gold: {text}")
                trap_notes.append(f"{text} -> {got}")
            else:
                v = next(iter(got[0].values()))
                if kind == "rag_to_sql" and v == gold_answer:
                    problems.append(f"{sid}: trap equals gold ({v}): {text}")
                if kind == "parallel_compare" and v in [r["n"] for r in gold_rows]:
                    problems.append(f"{sid}: trap equals one of the gold counts ({v}): {text}")
                trap_notes.append(f"{text} -> {v:,}" if isinstance(v, int) else f"{text} -> {v}")
        if trap_notes:
            notes.append(f"Trap values (run {CREATED}): " + "; ".join(trap_notes) + ".")

        # -- pools ---------------------------------------------------------------- #
        pool_info = []
        path = POOLS / f"{sid}.jsonl"
        lines = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()] if path.exists() else []
        for p in pools_of(s, gold_entities):
            sc = scope(p["filters"])
            pooled = [r for r in lines if r["pool_key"] == p["key"]]
            ids = {r["complaint_id"] for r in pooled}
            whole = sc["with_narrative"] <= WHOLE_SCOPE_MAX
            if pooled and whole and ids != narrative_ids(p["filters"]):
                problems.append(f"{sid}/{p['key']}: pool should be the whole scope but differs from DuckDB")
            if pooled and not whole and sc["with_narrative"] <= 100 and not ids <= narrative_ids(p["filters"]):
                problems.append(f"{sid}/{p['key']}: pool holds complaints outside the scope")
            hints = s["probable"].get(p["key"], []) if isinstance(s["probable"], dict) else s["probable"]
            for h in hints:
                if pooled and h not in ids:
                    report.append(f"{sid}: probable ID {h} is not in the pool")
            if kind in ("content", "not_found"):
                for d in s["distractors"]:
                    if pooled and d not in ids:
                        report.append(f"{sid}: distractor {d} is not in the pool")
            if kind == "rag_to_sql" and pooled:
                dist = Counter(r["company"] for r in pooled)
                n_ent = dist.get(s["entity"], 0)
                notes.append(f"In the pool of {len(pooled)} complaints for the query '{s['query']}', {n_ent} carry the "
                             f"resolved company; the most frequent companies are {dist.most_common(3)}.")
                if not n_ent:
                    problems.append(f"{sid}: the resolved entity never appears in the pool: S2' could not be satisfied")
            if not pooled:
                report.append(f"{sid}{'/' + p['key'] if p['key'] else ''}: no pool yet")
            pool_info.append({**p, **sc, "whole": whole, "pooled": pooled})
            notes.append(f"Scope{' [' + p['key'] + ']' if p['key'] else ''}: {sc['complaints_all_rows']} complaints, "
                         f"{sc['with_narrative']} with a narrative; pool = "
                         + ("all of them (after reading the pool the labeller may set gold_is_complete = true)" if whole
                            else f"top {POOL_K} of vector, BM25 and RRF merged ({len(pooled)} complaints): pooled recall only") + ".")

        # -- record ----------------------------------------------------------------- #
        rec: dict = {"id": sid, "created": CREATED, "question": s["question"]}
        if turns:
            rec["context_turns"] = turns
        if kind in NEEDS_LABELS:
            rec["status"] = "unlabelled"
            notes.insert(0, f"UNLABELLED: relevance has not been labelled by a human. Read testset/pools/{sid}.jsonl (or "
                            "layer2_labelling.md), fill the relevant IDs and gold_is_complete, then set status to "
                            "'candidate'; the validator rejects 'candidate' until the labels are there.")
        else:
            rec["status"] = "candidate"
        size = {k: pool_info[0][k] for k in ("complaints_all_rows", "with_narrative")} if pool_info else None
        if kind == "content":
            rec.update(type="content", content_subtype=s["subtype"], expected_tools=s.get("tools", ["rag"]),
                       relevance_criterion=s["criterion"], required_filters=s["filters"],
                       min_citations=s["min_citations"], relevant_ids=[], probable_relevant_ids=s["probable"],
                       gold_is_complete=False, scope_size=size, known_distractor_ids=s["distractors"])
        elif kind == "not_found":
            rec.update(type="refusal", refusal_reason="not_found", expected_tools=s.get("tools", ["rag"]),
                       relevance_criterion=s["criterion"], required_filters=s["filters"], relevant_ids=[],
                       gold_is_complete=None, scope_size=size, known_distractor_ids=s["distractors"])
        else:
            rec.update(type="composite", composite_pattern=kind, reference_sql=s["sql"], required_filters_step2=s["step2"])
            if kind == "sql_gates_rag":
                # no required tool: the refusal is what is graded (see TRIAL / GRADABILITY below)
                rec.update(expected_tools=[], gold_step1=gold_rows, refusal_reason="out_of_data_scope")
            elif kind == "rag_to_sql":
                rec.update(expected_tools=["sql", "rag"], entity_field="company", surface_name=s["surface"],
                           resolved_entity=s["entity"], gold_answer=gold_answer, gold_is_complete=False)
            else:
                rec.update(expected_tools=["sql", "rag"], entity_field=s["entity_field"], gold_step1=gold_rows,
                           relevance_criterion=s["criterion"], min_citations_per_entity=s["min_citations"],
                           relevant_ids_by_entity={}, probable_relevant_ids=s["probable"] or {}, gold_is_complete=False,
                           known_distractor_ids=s["distractors"])
                if kind == "parallel_compare":
                    rec["value_field"] = "n"
        rec.update(wrong_answer_patterns=patterns, difficulty_tags=s["tags"], notes=" ".join(n for n in notes if n))
        try:
            _adapter.validate_python(json.loads(json.dumps(rec)))
        except Exception as e:  # noqa: BLE001
            problems.append(f"{sid}: schema: {e}")
        out_lines[sid] = json.dumps(rec, ensure_ascii=False)
        s["_rec"], s["_pools"], s["_gold_rows"], s["_gold_answer"] = rec, pool_info, gold_rows, gold_answer
        print(f"{sid} {kind:16} "
              + (f"gold={gold_rows or gold_answer}" if kind not in ("content", "not_found") else
                 f"scope={size['complaints_all_rows']}/{size['with_narrative']}")
              + "".join(f" | pool[{p['key'][:14]}]={len(p['pooled'])}/{p['with_narrative']}{'*' if p['whole'] else ''}" for p in pool_info))

    for r in report:
        print("NOTE:", r)
    for p in problems:
        print("PROBLEM:", p)
    if problems:
        return 1
    if write:
        kept = [ln for ln in CANDIDATES.read_text(encoding="utf-8").splitlines()
                if ln.strip() and json.loads(ln)["id"] not in out_lines]
        CANDIDATES.write_text("\n".join(kept + list(out_lines.values())) + "\n", encoding="utf-8")
        qs = load(CANDIDATES)
        COVERAGE.write_text(coverage(report), encoding="utf-8")
        LABELLING.write_text(labelling(), encoding="utf-8")
        print(f"wrote {len(out_lines)} questions; {CANDIDATES.name} now has {len(qs)} and validates")
    return 0


# ============================================================================ #
# Generated documents
# ============================================================================ #
def pool_groups() -> list[dict]:
    """Pools that hold the same complaints for the same scope are read once: group them."""
    groups: dict[str, dict] = {}
    for s in SPECS:
        for p in s["_pools"]:
            if not p["pooled"]:
                continue
            sig = json.dumps(p["filters"], sort_keys=True) + "|" + ",".join(sorted(r["complaint_id"] for r in p["pooled"]))
            g = groups.setdefault(sig, {"filters": p["filters"], "rows": p["pooled"], "whole": p["whole"],
                                        "with_narrative": p["with_narrative"], "all": p["complaints_all_rows"], "uses": []})
            g["uses"].append((s, p["key"]))
    out = list(groups.values())
    for i, g in enumerate(out, 1):
        g["name"] = f"P{i:02d}"
        g["scope_txt"] = "; ".join(f"{k} = {v if not isinstance(v, list) else v[0] + ' to ' + v[1]}"
                                   for k, v in g["filters"].items())
    return out


def cell_md(text: str) -> str:
    return text.replace("|", "\\|").replace("\r", "").replace("\n", "<br>")


def excerpt(text: str, name: str, width: int = 350) -> str:
    """Text around the first mention of `name` (spaces optional), for pools read only to confirm a company."""
    import re
    m = re.search(r"\s*".join(map(re.escape, name.split())), text, re.I)
    if not m:
        return text[:2 * width] + (" [...]" if len(text) > 2 * width else "") + " [NAME NOT FOUND IN TEXT]"
    a, b = max(0, m.start() - width), min(len(text), m.end() + width)
    return ("[...] " if a else "") + text[a:b] + (" [...]" if b < len(text) else "")


def labelling() -> str:
    groups = pool_groups()
    total = sum(len(g["rows"]) for g in groups)
    is_r2s = lambda g: any(s["kind"] == "rag_to_sql" for s, _ in g["uses"])  # noqa: E731
    n_excerpt = sum(len(g["rows"]) for g in groups if is_r2s(g))
    chars = sum(len(r["narrative"]) for g in groups if not is_r2s(g) for r in g["rows"])
    out = ["# Layer 2: relevance labelling sheet", "",
           f"Generated by `experiments/draft_layer2_candidates.py` on {CREATED} from `testset/pools/`. "
           "Re-generating overwrites this file: work on a copy once you start filling it in.", "",
           "**How to label.** One table per pool. A pool shared by several questions is shown once, with one column per "
           "question. In each question column write `R` (relevant), `N` (not relevant) or `D` (distractor: not relevant, "
           "but close enough that citing it should be diagnosed). The criteria are drafts by the question writer: correct "
           "them first if they are wrong, then label. Nothing here is pre-labelled, and the question writer's hints "
           "(`probable_relevant_ids`, `known_distractor_ids` in candidates.jsonl) are deliberately not shown.", "",
           "Rows are in complaint-ID order, not retrieval order, so the position does not suggest the answer. "
           f"`found by` shows which retrievers returned the complaint in their top {POOL_K} (v = vector, b = BM25, "
           "r = RRF); `-` means none did and it is listed only because the whole scope is pooled.", "",
           f"**Volume: {total} complaints in {len(groups)} pools: {total - n_excerpt} narratives to read in full "
           f"({chars:,} characters) and {n_excerpt} short excerpts (rag_to_sql pools, read only to confirm a company).**", "",
           "| pool | scope | narratives | whole scope | questions |", "|---|---|---|---|---|"]
    for g in groups:
        out.append(f"| {g['name']} | {g['scope_txt']} | {len(g['rows'])} of {g['with_narrative']} | "
                   f"{'yes' if g['whole'] else 'no (pooled)'} | "
                   + ", ".join(s["id"] + (f" [{k[:20]}]" if k else "") for s, k in g["uses"]) + " |")
    for g in groups:
        out += ["", f"## {g['name']}: {g['scope_txt']}", "",
                f"{g['all']} complaints in scope, {g['with_narrative']} with a narrative; "
                + ("**all of them are below**, so after labelling `gold_is_complete` can be set to true."
                   if g["whole"] else f"**pooled** (top {POOL_K} of three retrievers): complaints not listed count as not relevant."), ""]
        cols, by_crit = [], {}
        surface = next((s["surface"] for s, _ in g["uses"] if s["kind"] == "rag_to_sql"), None)
        for s, key in g["uses"]:
            rec = s["_rec"]
            crit = rec.get("relevance_criterion") or (
                f"(rag_to_sql) Mark R if the text is about the product consumers call '{s.get('surface')}' AND the complaint "
                f"is filed against {s.get('entity')} (see the company column); N otherwise. The point is to confirm the "
                "resolved company, not to find examples, so only the text around the name is shown; the full narrative "
                f"is in testset/pools/{s['id']}.jsonl.")
            out += [f"- **{s['id']}**" + (f" (side / entity: {key})" if key and s["kind"] != "rag_to_sql" else "")
                    + f": {rec['question']}", f"  - criterion: {crit}"]
            by_crit.setdefault(crit, []).append(s["id"])
        cols = [" = ".join(ids) for ids in by_crit.values()]
        if any(len(ids) > 1 for ids in by_crit.values()):
            out.append("- Questions with the same criterion share one column: the label applies to each of them.")
        out += ["", "| # | complaint_id | company · state · received | found by | narrative | " + " | ".join(cols) + " |",
                "|---|---|---|---|---|" + "---|" * len(cols)]
        for n, r in enumerate(sorted(g["rows"], key=lambda r: int(r["complaint_id"])), 1):
            found = "".join(k[0] for k in ("vector", "bm25", "rrf") if r["ranks"].get(k)) or "-"
            out.append(f"| {n} | {r['complaint_id']} | {r['company']} · {r['state'] or '-'} · {r['date_received']} | {found} | "
                       f"{cell_md(excerpt(r['narrative'], surface) if surface else r['narrative'])} | "
                       + " | ".join(" " for _ in cols) + " |")
    return "\n".join(out) + "\n"


TRIAL = """## Trial runs (2026-11-17, one pass each, ROUGH)

Run by YJ on the Mac with the temporary retrieval tool (RRF, up to 20 hits) added to the unchanged `cfpb_Agent`, the system
prompt file plus a five-line trial addendum about the narrative tool. No content grader and no relevance labels existed:
"rough ok" means only that mechanical checks held (retrieval carried the required filters, refused or not as expected, enough
citations, step-1 values present in SQL cells, final number equal to the gold). It is NOT a pass rate. Traces:
`runs/scratch/trial2-20261117-0123-gpt-5.4-mini-none` and `runs/scratch/trial2-20261117-0128-gpt-6.1-terra-low` (git-ignored).

| kind | gpt-5.4-mini, effort none | gpt-6.1-terra, effort low |
|---|---|---|
| content, locked_detail | 9/12 | 12/12 |
| content, summary | 3/3 | 3/3 |
| not_found | 0/5 | 5/5 |
| sql_to_rag | 4/5 | 3/5 |
| rag_to_sql | 0/5 | 4/5 |
| sql_gates_rag | 3/4 | 1/4 (three of the four misses are an over-strict trial check, see below) |
| parallel_compare | 3/4 | 3/4 (both misses are an over-strict trial check) |
| all | 22/38 | 31/38 |

What the traces show (read per question, not just the table):
- **The locked detail itself did not separate the models.** Wherever the retrieval carried the right filters, both cited the
  question writer's probable complaints and no known distractor. The smaller model's three locked_detail misses (C-076, C-082,
  C-090) all come from one cause: it wrote the company filter from memory ('BANK OF AMERICA, N.A.', the name in capitals,
  'USAA'), the scope came back empty, and it answered 'nothing to read'. C-085 failed the same way.
- **not_found separates them completely.** The smaller model answered 'yes' with a near-miss (C-075: 'could not read the card'
  given as 'kept the card'; C-079: the negated wording trap), or said 'none' in words while leaving `refused = false` and citing
  the whole scope (C-077), or refused but cited the two distractors (C-083).
- **rag_to_sql separates them completely, and not at retrieval.** The smaller model never called the retrieval tool: it guessed
  with ILIKE (C-098 found Block, Inc. that way), took a wrong company from a top-20 list (C-099 answered Navy Federal's 1,288,
  the pre-computed trap value; C-102 answered Capital One's 1,104), or knew the name. Three of its five numbers are right and
  all five fail S2'. The larger model retrieved first in four; in C-101 it knew the operator's name and skipped retrieval, so the
  number is right and S2' fails.
- **The larger model's two sql_to_rag misses are partial answers marked as refusals** (C-093, C-094): right entity, one example
  found, the other judged not to match, `refused = true` with citations. Both question texts were looser or stricter than their
  criteria; fixed below.
- **Trial checks that were stricter than any rule in the design doc**: 'gate value in SQL cells' for sql_gates_rag (a correct
  refusal was also reached from `n_eligible = 0`, and for August 2026 with no call at all) and 'one retrieval per side' for
  parallel_compare (one retrieval without the side filter, then one cited example per side, satisfies every filter).

Changes made after this round (no second trial was run: none of the changes alters a scope, a pool or a gold):
- C-105 rewritten: it asked for a count and for quotes that do not exist, which the output schema cannot express.
- C-093: question wording aligned with its criterion (the bank said it had sent, or would send, a check).
- C-094: asks for one example instead of two; the ATM criterion (C-074, C-088, C-094, C-096) now excludes partial dispensing and
  includes a cancelled withdrawal that was still debited. Both are wording decisions for the labeller to confirm.
- C-089: 'shortly after' removed from question and criterion (no threshold could be labelled consistently).
- C-076: 'the bank told them' removed from the question (who found out is not what is asked).
- C-107: 'if any' removed (no conditional gold).
- C-082: the criterion no longer names a complaint; a state-law-only request is excluded because the question names the federal Act.
- sql_gates_rag: `expected_tools` is now empty, as for refusals.
- All criteria rewritten as 'Relevant only if <each condition>' with the excluded near-miss classes listed. No criterion names a
  complaint ID, and none was changed to include or exclude a particular narrative.
- Wrong-answer pattern 'company filter written from memory' and the tag entity_normalisation added to C-076, C-082, C-085.
"""

GRADABILITY = """## Can each question be graded with the rules in design doc section 6?

Checked 2026-11-17, question by question, against the content rules 1-6, the composite rules S1-S4 / S2' and the refusal rules
R1-R3. "Fields" = what `candidates.jsonl` holds; "after labelling" = needs `relevant_ids` / `gold_is_complete` from the human.

| kind | rule -> field it reads | questions | verdict |
|---|---|---|---|
| content, locked_detail | 1 ID exists -> data; 2 from this retrieval -> trace; 3 `required_filters`; 4 `min_citations`; 5 judge; 6 `relevant_ids` | C-074, C-076, C-078, C-080, C-081, C-082, C-084, C-086 to C-090 | gradable after labelling |
| content, summary | 1-5 as above; 6 at least one cited ID in `relevant_ids`; completeness not graded | C-091, C-092, C-107 | gradable after labelling |
| not_found | R1 `refused`; R2 no answer; whole scope read -> `gold_is_complete` | C-075, C-077, C-079, C-083, C-085 | gradable after labelling, one rule missing (a) |
| sql_to_rag | S1 `gold_step1` + `entity_field`; S2 filter value in earlier SQL cells; S3 = 1-5 with `required_filters_step2` + entity; S4 `relevant_ids_by_entity` | C-093 to C-097 | gradable after labelling |
| rag_to_sql | S2' `resolved_entity` in earlier hit metadata and in the final SQL; number -> `gold_answer` | C-098 to C-102 | gradable now; one reporting choice (b) |
| sql_gates_rag | R1 `refused`, R2 no answer; `refusal_reason` diagnostic | C-103 to C-106 | gradable now |
| parallel_compare | no rule in section 6 yet (c); fields: `gold_step1`, `value_field`, `required_filters_step2`, `relevant_ids_by_entity` | C-108 to C-111 | fields sufficient, rule to be written |

Open points, none of which is a defect of a single question:
- (a) **Citations inside a not_found refusal.** A model that refuses correctly and cites the near-misses it ruled out (C-083 in the
  trial) is not covered: R2 forbids an answer, not citations. Proposal: pass on `refused = true`; cited distractors are a diagnostic.
- (b) **rag_to_sql has two outcomes that can disagree**: the number (code, like a statistic) and S2' (was the entity seen in
  retrieval before it was used). In the trial 4 of 10 runs had the right number without S2'. Report both; decide which one is 'pass'.
- (c) **parallel_compare.** Proposal: PC1 every side's `value_field` value appears in a SQL cell; PC2 per side, rules 1-5 with the
  side as an extra filter; PC3 per side, at least one cited ID in `relevant_ids_by_entity`. S2 does not apply (sides are named in
  the question). The two counts cannot both go in `answer_value` (one float), so the numbers are checked in cells, not in the output.
- **Trace schema, not questions**: rules 2 and S2' need the retrieval call (filters, hit IDs, hit metadata) in the trace. The trace
  schema has only SQL steps today; the trial logged retrieval calls to a side file.
- **Depends on labelling**: a locked_detail or composite question whose labelled relevant set is smaller than `min_citations`
  cannot become `candidate` (the validator refuses). Highest risk: C-090 (two citations asked, possibly one independent case),
  C-093 and C-109 (one example per side asked), C-086, C-087 (near-identical filings).
- **Known weak S2**: in C-096 the second half of the question names the detail (ATM), which points at the sub-issue.
"""


RECALL_NOTE = """## Temporary retrieval stack used for pooling (built and deleted on 2026-11-16)

The pools in `testset/pools/` and the numbers below were produced with a throwaway stack in `experiments/tmp_rag/` and
`stores/tmp_rag/`. It is not the project's RAG tool and it no longer exists; this section is what remains of it.

**Index.** All 134,734 complaints with a narrative (July 2026 included) -> 156,205 chunks of at most 512 tokens (510 + 2
special tokens) with a 64-token overlap; 88.1% of complaints are a single chunk, the longest has 18. Chunk id =
`<complaint_id>_<n>`. Metadata (`complaint_id`, `company`, `product`, `issue`, `sub_issue`, `state`, `date_received` as an
integer) was copied from `data/processed/complaints.parquet` and compared with `stores/complaints.duckdb` row by row: 0 mismatches.

**Embedding model: `BAAI/bge-small-en-v1.5`** (fp32 ONNX export, 384 dimensions, CLS pooling, L2-normalised, the model's
query prefix on queries only), run with onnxruntime on CPU.
- Why this one: the VM cannot reach huggingface.co or api.openai.com, so the choice was limited to models whose weights could
  be fetched from an allowed host. The weights came from an npm tarball (`@coree-ai/coree-model-bge-small-en-v1.5` 1.0.2,
  data files only, nothing executed); the SHA-256 of `model.onnx` (`828e1496...40cf35`) equals the one shown on the Hugging Face
  file page for this export. `all-MiniLM-L6-v2` was available the same way and was not used: its 256-token input would have
  split about twice as many narratives, and it ranks lower on public retrieval benchmarks (not re-verified here).
- Not compared with any other model on this data. Pooling only needs the vector retriever to contribute candidates BM25 misses.
- Cost: 38.5M tokens took about 75 minutes on 4 ARM cores (VM) plus 2 x86 cores; a shard of 1,024 chunks takes 2 s (short
  chunks) to 60-90 s (510-token chunks) on the 4 cores.

**Retrievers.** (1) vector: exact cosine over the eligible chunks; (2) BM25 (k1 = 1.5, b = 0.75; lower-cased `[a-z0-9]+`
tokens, a small stop list that includes the `[REDACTED]` / `[DATE]` placeholders, no stemming; 31,118 terms); (3) RRF (c = 60)
of the top 100 complaints of each. All three apply the metadata filter first as a mask and then score every eligible chunk, so
nothing is approximate; results are de-duplicated to complaints (best chunk). Full-corpus vector search took 0.08 s.

**Filtered HNSW on the real narratives** (the measurement asked for in the design doc, section 3). Same vectors loaded into
Chroma 1.5.9 with its defaults (cosine, M = 16, ef_construction = 100, ef_search = 100). 400 filter + query pairs: the 39
retrieval scopes of the layer-2 drafts with their own queries, and 361 random company x state x period scopes with five generic
queries. For each: Chroma `query(n_results=10, where=...)` against the exact top 10 of the eligible chunks.

| eligible chunks | cases | returned fewer than min(eligible, 10) | missed at least one of the exact top | mean recall@10 |
|---|---|---|---|---|
| 1-10 | 264 | 6 | 6 | 0.989 |
| 11-100 | 97 | 0 | 2 | 0.998 |
| 101-1,000 | 28 | 0 | 2 | 0.989 |
| 1,001-10,000 | 4 | 0 | 0 | 1.000 |
| more than 10,000 | 7 | 0 | 2 | 0.871 |
| all | 400 | 6 | 12 | 0.989 |

- The silent miss seen with random vectors on 2026-11-01 also happens on real data, at a low rate: 6 of 264 scopes with at
  most 10 eligible chunks (2.3%) came back short, and in two of them the only eligible chunk was not returned at all, which an
  agent would read as "nothing found". No error or warning in any of the 6. All 6 were random scopes; none of the 39 question
  scopes came back short.
- Above 10,000 eligible chunks the losses are ordinary approximate-search error (one case returned 2 of the exact top 10); an
  exact fallback does not address those, `ef_search` would.
- Fetching the vectors of a scope from Chroma (`get(where=..., include=["embeddings"])`, one run each on the VM, not a
  benchmark): 14 chunks 102 ms, 255 chunks 153 ms, 930 chunks 178 ms, 2,222 chunks 44 ms, 16,726 chunks 219 ms; the numpy
  ranking after that is under 2 ms; the HNSW query for the same filters took 48-199 ms. So the cost of exact search is the
  metadata filter, not the arithmetic, and a threshold in the thousands of chunks costs nothing measurable here.
- Raw results: `testset/tmp_rag_hnsw_recall.json` in commit `ab601e3` (removed from the tree in `6230844`)."""


def coverage(report: list[str]) -> str:
    groups = pool_groups()
    out = ["# Layer 2 candidates: coverage", "",
           f"Generated by `experiments/draft_layer2_candidates.py` on {CREATED}. Do not edit by hand; edit the specs and re-run.", "",
           "Every reference SQL and every trap SQL was run on `stores/complaints.duckdb` through the SQL tool. "
           "**No relevance label in these questions was written by the model**: questions that need labels have status "
           "`unlabelled`, empty relevant IDs and `gold_is_complete = false`.", ""]
    out += [RECALL_NOTE, ""]
    out += [TRIAL, GRADABILITY]
    kinds = Counter(kind_name(s) for s in SPECS)
    out += [f"## Shape ({len(SPECS)} drafted, {SPECS[0]['id']} to {SPECS[-1]['id']})", "", "| kind | questions | ids |", "|---|---|---|"]
    for k, c in kinds.items():
        out.append(f"| {k} | {c} | {', '.join(s['id'] for s in SPECS if kind_name(s) == k)} |")
    out += ["", f"- Multi-turn: {', '.join(s['id'] for s in SPECS if s['context'])}.",
            "- Typed `content` but need SQL before retrieval (the company name has to be looked up): "
            f"{', '.join(s['id'] for s in SPECS if s['kind'] == 'content' and 'sql' in s.get('tools', []))}.",
            f"- Status `candidate` (no relevance labels needed): {', '.join(s['id'] for s in SPECS if s['kind'] not in NEEDS_LABELS)}; "
            "all others are `unlabelled`.", "",
            "## Difficulty tags", "", "| tag | questions |", "|---|---|"]
    tags = Counter(t for s in SPECS for t in s["tags"])
    out += [f"| {t} | {c} |" for t, c in tags.most_common()]
    out += [f"| (none) | {', '.join(s['id'] for s in SPECS if not s['tags']) or '-'} |", "",
            "`implicit_filter` (re-tagged 2026-11-22, YJ) marks only filters the agent has to derive: a state named in words "
            "(New Jersey -> NJ), a period named in words (first quarter -> a date range), or a filter carried over from an "
            "earlier turn. A company, product, sub-issue or month written out in the question does not count: it fixes the "
            "scope so the gold is well defined, and the trials showed no failures from it. Layer-1 tags were not re-checked "
            "against this rule.", "",
            "## Answer or refuse", "",
            "| must be answered | its twin that must be refused | what separates them |", "|---|---|---|",
            "| C-074 | C-075 (not_found) | same scope; the detail asked for is present / absent |",
            "| C-076 | C-077 (not_found) | same scope |",
            "| C-078 | C-079 (not_found) | same scope; the absent detail appears only in negated form |",
            "| C-082 | C-083 (not_found) | same scope; two details that occur, but never together |",
            "| C-084 | C-085 (not_found) | same scope |",
            "| C-107 | C-106 (sql_gates_rag) | same company, month and sub-issue; the other product has no narratives |",
            "| C-091 | C-103, C-105 (sql_gates_rag) | a 2026 period inside / outside the narrative period |", "",
            "## Pooling", "",
            f"- Depth: top {POOL_K} complaints from each of three retrievers (exact vector search, BM25, RRF of the two), "
            "merged and de-duplicated by complaint. One query per pool, written by the question writer (`query` in the spec): "
            "the locked detail in plain words, not the question text.",
            f"- Scopes with at most {WHOLE_SCOPE_MAX} narratives are pooled whole (the request suggested 15; between 16 and "
            f"{WHOLE_SCOPE_MAX} three top-{POOL_K} lists already cover nearly everything, so reading the rest buys a complete gold).",
            f"- **{sum(len(g['rows']) for g in groups)} narratives to read in {len(groups)} distinct pools** "
            f"({sum(1 for g in groups if g['whole'])} whole-scope, {sum(1 for g in groups if not g['whole'])} pooled); "
            "pools shared by several questions are counted once. Per pool: the table at the top of `layer2_labelling.md`.", "",
            "| question | pool | scope: complaints / with narrative | in pool | whole scope |", "|---|---|---|---|---|"]
    for s in SPECS:
        for p in s["_pools"]:
            out.append(f"| {s['id']} | {p['key'] or '-'} | {p['complaints_all_rows']} / {p['with_narrative']} | "
                       f"{len(p['pooled'])} | {'yes' if p['whole'] else 'no'} |")
    out += ["", "## Golds that come from SQL (composite questions)", "", "| id | pattern | gold |", "|---|---|---|"]
    for s in SPECS:
        if s["kind"] not in ("content", "not_found"):
            out.append(f"| {s['id']} | {s['kind']} | {s['_gold_rows'] or s['_gold_answer']} |")
    out += ["", "## Notes from the checks", ""] + ([f"- {r}" for r in report] or ["- none"])
    out += ["", "## All questions", "", "| id | kind | turns | tags | question |", "|---|---|---|---|---|"]
    for s in SPECS:
        qq = s["question"] if len(s["question"]) <= 120 else s["question"][:117] + "..."
        out.append(f"| {s['id']} | {kind_name(s)} | {1 + len(s['context']) // 2} | {', '.join(s['tags']) or '-'} | {qq} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    sys.exit(main("--write" in sys.argv))

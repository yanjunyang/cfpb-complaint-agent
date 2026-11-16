"""Second, independently written SQL for every kept statistic question.

    PYTHONPATH=src uv run python experiments/recheck_gold.py            # print
    PYTHONPATH=src uv run python experiments/recheck_gold.py --write    # also testset/gold_recheck.md

The reference SQL and the gold came from one script (draft_layer1_candidates.py), so a mistake in
a shared building block would repeat in every question. The queries here share nothing with it:
  * product is derived from sub_product, never from the product column;
  * companies are matched by a prefix of the legal name, not by equality;
  * dates use year()/month()/strftime or half-open ranges, never BETWEEN;
  * shares use SUM(CASE ...) or AVG, never COUNT(*) FILTER;
  * rankings use counting / self-joins / LIMIT, never ROW_NUMBER.
A third column shows what the agent answered in a trial run, when a trace is given: a different
model deriving the number its own way. Agreement of all three is evidence, not proof; a human
still signs off each gold (design doc section 5).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from complaint_agent.eval.grade_statistic import normalize
from complaint_agent.eval.testset_schema import load
from complaint_agent.tools.sql_tool import open_readonly, run_sql

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "testset" / "gold_recheck.md"

CC = "sub_product IN ('General-purpose credit card or charge card', 'Store credit card')"
CS = "sub_product IN ('Checking account', 'Savings account', 'CD (Certificate of Deposit)', 'Other banking product or service')"
Y25 = "date_received >= DATE '2025-01-01' AND date_received < DATE '2026-01-01'"
Y26 = "date_received >= DATE '2026-01-01' AND date_received < DATE '2026-09-01'"


def ym(s: str) -> str:
    return f"strftime(date_received, '%Y-%m') = '{s}'"


def share(cond: str, where: str, d: int = 1) -> str:
    return f"SELECT ROUND(100.0 * SUM(CASE WHEN {cond} THEN 1 ELSE 0 END) / COUNT(*), {d}) FROM complaints WHERE {where}"


def per_company(where: str) -> str:
    return f"SELECT company, COUNT(*) AS n FROM complaints WHERE {where} GROUP BY company"


CITI, CHASE, COF = "company LIKE 'CITIBANK%'", "company LIKE 'JPMORGAN%'", "company LIKE 'CAPITAL ONE%'"
NFCU, WF, USB = "company LIKE 'NAVY FEDERAL%'", "company LIKE 'WELLS FARGO%'", "company LIKE 'U.S. BANC%'"
H1 = "month(date_received) <= 6"

ALT: dict[str, str] = {
    "C-004": share("sub_issue = 'Application denied'", f"{CITI} AND {CC} AND issue LIKE 'Getting a credit card' AND {ym('2026-04')}"),
    "C-005": share("sub_issue = 'Application denied'", f"{CITI} AND {CC} AND issue LIKE 'Getting a credit card' AND {ym('2025-04')}"),
    "C-006": f"SELECT SUM(n) FROM (SELECT sub_product, COUNT(*) AS n FROM complaints WHERE year(date_received) = 2025 GROUP BY 1) WHERE {CC}",
    "C-007": f"SELECT COUNT(*) FROM complaints WHERE company LIKE 'TRUIST%' AND {CS} AND {ym('2026-02')}",
    "C-008": share(CC, "year(date_received) = 2025"),
    "C-011": f"SELECT COUNT(*) FROM complaints WHERE company ILIKE 'experian%' AND {CC} AND {Y25}",
    "C-012": f"SELECT COUNT(*) FROM complaints WHERE company LIKE 'UNITED SERVICES AUTO%' AND {CS} AND {Y25}",
    "C-013": f"SELECT COUNT(*) FROM complaints WHERE {USB} AND {CC} AND {Y26}",
    "C-016": "SELECT SUM(n) FROM (SELECT company, COUNT(*) AS n FROM complaints GROUP BY 1) WHERE LOWER(company) = 'first technology federal credit union'",
    "C-018": f"SELECT COUNT(*) FROM complaints WHERE {CS} AND sub_issue LIKE 'Deposits % withdrawals' AND year(date_received) = 2025",
    "C-019": f"SELECT (SELECT COUNT(*) FROM complaints WHERE {CHASE} AND {CS} AND issue = 'Closing an account' AND {Y25}) + "
             f"(SELECT COUNT(*) FROM complaints WHERE {CHASE} AND {CC} AND issue = 'Closing your account' AND {Y25})",
    "C-021": f"SELECT ROUND(100.0 * (COUNT(*) - SUM(CASE WHEN timely_response = 'Yes' THEN 1 ELSE 0 END)) / COUNT(*), 2) FROM complaints WHERE {CS} AND {Y25}",
    "C-023": f"SELECT COUNT(*) - COUNT(CASE WHEN state = 'CA' THEN 1 END) FROM complaints WHERE {CC} AND {Y25}",
    "C-024": share("tags LIKE '%Servicemember%'", NFCU),
    "C-026": "SELECT COUNT(*) FROM complaints WHERE strftime(date_sent_to_company, '%Y-%m') = '2026-01'",
    "C-027": f"WITH h AS (SELECT year(date_received) AS y, COUNT(*) AS n FROM complaints WHERE {WF} AND {CS} AND {H1} GROUP BY 1) "
             "SELECT ROUND(100.0 * (MAX(CASE WHEN y = 2026 THEN n END) - MAX(CASE WHEN y = 2025 THEN n END)) / MAX(CASE WHEN y = 2025 THEN n END), 1) FROM h",
    "C-032": f"SELECT SUM(CASE WHEN n >= 10 THEN 1 ELSE 0 END) FROM ({per_company(f'{CS} AND {Y25}')})",
    "C-033": f"WITH s AS (SELECT state, SUM(CASE WHEN {CC} THEN 1 ELSE -1 END) AS d FROM complaints WHERE {Y25} AND state IS NOT NULL GROUP BY 1) "
             "SELECT COUNT(*) FROM s WHERE d > 0",
    "C-034": f"SELECT ROUND(100.0 * AVG(CASE WHEN has_narrative THEN 1.0 ELSE 0.0 END), 1) FROM complaints WHERE {ym('2026-08')}",
    "C-047": share("company_response_to_consumer LIKE '%with monetary relief'", f"{CHASE} AND {CS} AND {Y25}"),
    "C-049": f"SELECT COUNT(*) FROM complaints WHERE company LIKE 'BARCLAYS%' AND sub_issue LIKE 'Card was charged for something you did not purchase%' AND {Y25}",
    "C-050": share("sub_issue LIKE 'Overdrafts%'", f"{USB} AND {CS} AND {Y26}"),
    "C-053": f"SELECT COUNT(*) FROM complaints WHERE company LIKE 'PNC%' AND {CS} AND {ym('2025-01')}",
    "C-054": f"WITH m AS (SELECT year(date_received) AS y, COUNT(*) AS n FROM complaints WHERE {CITI} AND {CC} AND month(date_received) <= 8 GROUP BY 1) "
             "SELECT ROUND(100.0 * (MAX(CASE WHEN y = 2026 THEN n END) - MAX(CASE WHEN y = 2025 THEN n END)) / MAX(CASE WHEN y = 2025 THEN n END), 1) FROM m",
    "C-060": share("dayname(date_received) IN ('Saturday', 'Sunday')", Y25),
    "C-061": f"WITH m AS (SELECT year(date_received) * 12 + month(date_received) AS k, COUNT(*) AS n FROM complaints WHERE {COF} AND {CC} GROUP BY 1) "
             "SELECT COUNT(*) FROM m AS a JOIN m AS b ON b.k = a.k + 1 WHERE b.n > a.n",
    "C-063": f"WITH a AS ({per_company(f'{CS} AND {H1} AND year(date_received) = 2025')}), b AS ({per_company(f'{CS} AND {H1} AND year(date_received) = 2026')}) "
             "SELECT COUNT(*) FROM a JOIN b USING (company) WHERE a.n >= 50 AND b.n > 2 * a.n",
    "C-064": f"WITH c25 AS ({per_company(f'{CC} AND {Y25}')}), c26 AS ({per_company(f'{CC} AND {Y26}')}) "
             "SELECT (SELECT COUNT(*) + 1 FROM c25 WHERE n > (SELECT n FROM c25 WHERE company LIKE 'DISCOVER%')) - "
             "(SELECT COUNT(*) + 1 FROM c26 WHERE n > (SELECT n FROM c26 WHERE company LIKE 'DISCOVER%'))",
    "C-065": f"WITH a AS ({per_company(f'{CC} AND {Y25}')} ORDER BY n DESC LIMIT 20), b AS ({per_company(f'{CS} AND {Y25}')} ORDER BY n DESC LIMIT 20) "
             "SELECT COUNT(*) FROM a JOIN b USING (company)",
    "C-066": f"WITH c AS (SELECT state, company, COUNT(*) AS n FROM complaints WHERE {CC} AND {Y25} AND state IS NOT NULL GROUP BY 1, 2), "
             "mx AS (SELECT state, MAX(n) AS m FROM c GROUP BY 1), "
             "top AS (SELECT c.state, c.company FROM c JOIN mx ON c.state = mx.state AND c.n = mx.m) "
             "SELECT COUNT(*) FROM (SELECT state FROM top GROUP BY state HAVING COUNT(*) = 1 AND MIN(company) LIKE 'CAPITAL ONE%')",
    "C-069": f"WITH r AS (SELECT company, COUNT(*) AS n, SUM(CASE WHEN company_response_to_consumer LIKE '%with monetary relief' THEN 1 ELSE 0 END) AS m "
             f"FROM complaints WHERE {CC} AND {Y25} GROUP BY 1) SELECT ROUND(100.0 * m / n, 1) FROM r WHERE n >= 500 ORDER BY 1.0 * m / n DESC LIMIT 1",
    "C-071": f"SELECT SUM(n) FROM (SELECT sub_product, COUNT(*) AS n FROM complaints WHERE {CITI} AND sub_issue LIKE 'Company closed%' AND {Y25} GROUP BY 1)",
    "C-072": f"SELECT COUNT(*) FROM complaints WHERE {CHASE} AND {CS} AND issue LIKE 'Opening an account' AND {Y26}",
    "C-073": share("sub_issue LIKE 'Overdrafts%'", f"{NFCU} AND {CS} AND issue LIKE 'Problem caused by your funds being low' AND {Y25}"),
}


def main(argv: list[str]) -> int:
    con = open_readonly(ROOT / "stores" / "complaints.duckdb")
    kept = [q for q in load(ROOT / "testset" / "candidates.jsonl") if q.type == "statistic" and q.status == "candidate"]
    traces = {}
    for a in argv:
        if a.endswith(".jsonl"):
            traces = {r["qid"]: r for r in map(json.loads, Path(a).read_text().splitlines())}
    lines = ["# Gold re-check", "", "Generated by `experiments/recheck_gold.py`. `reference` re-runs the question's own SQL, `independent` is a "
             "second query that shares no building block with it, `agent` is the answer in the trial trace (if given).", "",
             "| id | gold | reference | independent | agent | verdict |", "|---|---|---|---|---|---|"]
    bad = 0
    for q in kept:
        norm = lambda v: normalize(v, q.answer_type, q.decimals)   # noqa: E731
        ref = run_sql(con, q.reference_sql).output.rows[0][0]
        if q.id not in ALT:
            lines.append(f"| {q.id} | {q.gold_answer} | {ref} | (none written) | | NOT CHECKED |")
            bad += 1
            continue
        r = run_sql(con, ALT[q.id])
        alt = r.output.rows[0][0] if r.output and r.output.rows else f"ERROR {r.error}"
        out = (traces.get(q.id) or {}).get("final_output") or {}
        agent = out.get("answer_value") if q.id in traces else ""
        ok = norm(ref) == norm(q.gold_answer) == norm(alt)
        agent_note = ""
        if q.id in traces and norm(agent) != norm(q.gold_answer):
            agent_note = " (agent differs: see the trial summary)"
        bad += not ok
        lines.append(f"| {q.id} | {q.gold_answer} | {ref} | {alt} | {agent if agent is not None else 'refused / none'} | "
                     f"{'agree' if ok else 'MISMATCH'}{agent_note} |")
    lines += ["", f"{len(kept) - bad} of {len(kept)} golds reproduced by an independent query."]
    text = "\n".join(lines) + "\n"
    print(text)
    if "--write" in argv:
        OUT.write_text(text, encoding="utf-8")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

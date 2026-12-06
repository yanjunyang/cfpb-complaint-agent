"""Do layer-2 question texts copy the words of the narratives they were written from?

    PYTHONPATH=src uv run python experiments/check_layer2_overlap.py [C-074 ...]

For every content, not_found, sql_to_rag and parallel_compare question (composites: once per step-1 entity or side): the question's content words (stop words and the words that only name the
scope -- company, product, issue, sub-issue, state, month -- removed), how rare each word is in the whole narrative
corpus, how many narratives of the question's own scope contain it, and the longest run of question words found
verbatim in one scope narrative. A question whose rare words, or a 3+ word phrase, point at one or two narratives
is close to a keyword lookup and should be reworded before labelling.

This is a question-writing check. It says nothing about which narratives are relevant.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
PARQUET = ROOT / "data" / "processed" / "complaints.parquet"
WORD = re.compile(r"[a-z0-9%]+")
STOP = set("""a an and are as at be been but by for from had has have he her his i if in into is it its me my of on or
our she so that the their them then there they this to was we were what when which who will with you your not no do did
does am us any all than other some said say says saying give example examples two three one complaints complaint
consumer consumers received under issue sub sub-issue among between looking checking savings account accounts credit
card cards january february march april may june july august september october november december 2025 2026 first
quarter half year whose would could get got also out up down just only more most such been being after before still
redacted date""".split())
STATES = {"GA": "georgia", "NJ": "new jersey", "MI": "michigan", "IL": "illinois", "CA": "california", "FL": "florida"}


def stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def words(text: str) -> list[str]:
    return WORD.findall(text.lower())


def scope_words(q: dict, f: dict) -> set[str]:
    out = set()
    for k in ("company", "product", "issue", "sub_issue"):
        if f.get(k):
            out |= {stem(w) for w in words(f[k])}
    if f.get("state"):
        out |= {stem(w) for w in words(STATES.get(f["state"], f["state"]))}
    out |= {"truist", "citi", "chase", "amex", "usaa", "sofi", "synchrony", "army", "air", "force", "exchange", "service",
            "bank", "america", "well", "fargo", "capital", "one", "navy", "federal", "jersey", "new"}
    return out


def where(f: dict) -> str:
    parts = []
    for k, v in f.items():
        if v is None:
            continue
        if k == "date_received":
            parts.append(f"date_received BETWEEN DATE '{v[0]}' AND DATE '{v[1]}'")
        else:
            parts.append(f"{k} = '" + v.replace("'", "''") + "'")
    return " AND ".join(parts)


def longest_run(q_tokens: list[str], text_tokens: list[str], ignore: set[str]) -> list[str]:
    """Longest contiguous run of question tokens (raw, stems compared) found in the narrative, with at least
    two content words in it."""
    qs, ts = [stem(w) for w in q_tokens], [stem(w) for w in text_tokens]
    pos = {}
    for i, w in enumerate(ts):
        pos.setdefault(w, []).append(i)
    best: list[str] = []
    for i in range(len(qs)):
        for j in pos.get(qs[i], []):
            k = 0
            while i + k < len(qs) and j + k < len(ts) and qs[i + k] == ts[j + k]:
                k += 1
            run = q_tokens[i:i + k]
            content = [w for w in run if w not in STOP and stem(w) not in ignore]
            if len(content) >= 2 and len(run) > len(best):
                best = run
    return best


def main(ids: list[str]) -> int:
    con = duckdb.connect()
    con.execute(f"CREATE VIEW n AS SELECT complaint_id, lower(consumer_complaint_narrative) AS t, {', '.join(['company','product','issue','sub_issue','state','date_received'])} "
                f"FROM '{PARQUET}' WHERE has_narrative AND date_received <= DATE '2026-06-30'")
    total = con.execute("SELECT count(*) FROM n").fetchone()[0]
    qs = [json.loads(l) for l in (ROOT / "testset" / "candidates.jsonl").read_text().splitlines() if l.strip()]
    qs = [q for q in qs if "C-074" <= q["id"] <= "C-111" and (q["type"] == "content" or q.get("refusal_reason") == "not_found"
          or q.get("composite_pattern") in ("sql_to_rag", "parallel_compare"))]
    if ids:
        qs = [q for q in qs if q["id"] in ids]
    df_cache: dict[str, float] = {}
    print(f"corpus: {total:,} narratives received up to 2026-06-30\n")
    cases = []
    for q in qs:
        if q["type"] == "composite":     # one retrieval scope per step-1 entity / side
            for r in q["gold_step1"]:
                f = {**q["required_filters_step2"], q["entity_field"]: str(r[q["entity_field"]])}
                cases.append((q, f, f" [{r[q['entity_field']]}]"))
        else:
            cases.append((q, q["required_filters"], ""))
    for q, filt, label in cases:
        ignore = scope_words(q, filt)
        qtok = words(q["question"])
        terms = sorted({stem(w) for w in qtok if w not in STOP and stem(w) not in ignore and len(w) > 2})
        rows = con.execute(f"SELECT complaint_id, t FROM n WHERE {where(filt)}").fetchall()
        toks = {cid: set(stem(w) for w in words(t)) for cid, t in rows}
        info = []
        for term in terms:
            if term not in df_cache:
                df_cache[term] = con.execute(
                    "SELECT count(*) FILTER (WHERE regexp_matches(t, ?)) * 1.0 / count(*) FROM n",
                    [r"\b" + re.escape(term)]).fetchone()[0]
            hits = sum(term in s for s in toks.values())
            info.append((term, df_cache[term], hits))
        rare = [t for t, df, h in info if df < 0.02]
        per = sorted(((sum(t in toks[c] for t in rare), c) for c in toks), reverse=True)
        runs = sorted(((longest_run(qtok, words(t), ignore), cid) for cid, t in rows), key=lambda x: -len(x[0]))
        pin = [t for t, df, h in info if df < 0.02 and 0 < h <= max(2, len(rows) // 10)]
        flag = []
        if pin:
            flag.append(f"rare words found in only a few scope narratives: {', '.join(pin)}")
        if runs and len(runs[0][0]) >= 3:
            flag.append(f"phrase copied from a narrative: \"{' '.join(runs[0][0])}\"")
        kind = q.get("composite_pattern") or ("content" if q["type"] == "content" else "not_found")
        print(f"## {q['id']}{label} ({kind}, scope {len(rows)} narratives) "
              + ("FLAG" if flag else "ok"))
        print("   question:", q["question"][:220])
        print("   words (corpus share / scope narratives containing it):",
              ", ".join(f"{t} {df:.1%}/{h}" for t, df, h in sorted(info, key=lambda x: x[1])))
        print("   most rare words in one narrative:", f"{per[0][0]} of {len(rare)} rare ({per[0][1]})" if per and rare else "-",
              "| next:", per[1][0] if len(per) > 1 and rare else "-")
        if runs and runs[0][0]:
            print(f"   longest shared run: \"{' '.join(runs[0][0])}\" ({runs[0][1]})")
        for f_ in flag:
            print("   ->", f_)
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

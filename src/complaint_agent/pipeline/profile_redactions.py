"""Profile redaction / markup artefacts in narrative text before deciding cleaning rules.

Schema-free: we don't assume which placeholders exist. Every "suspicious" token
(contains a run of XX, or one of < > { }) is generalised to a *shape*
(a-z -> a, A-Z except X -> A, digits -> 9, runs collapsed; X runs kept verbatim),
then shapes are ranked by document frequency with one example in context.
Rerun after cleaning: the residual shapes should be only the ones you chose to keep.

    python -m complaint_agent.pipeline.profile_redactions                 # all narratives
    python -m complaint_agent.pipeline.profile_redactions --sample 10000  # random sample
    python -m complaint_agent.pipeline.profile_redactions --expand 'XX/XX/a>'   # drill down
    python -m complaint_agent.pipeline.profile_redactions --by-month 'year>' 'scrub>'

Two levels on purpose: shapes give the overview (a few dozen lines instead of
thousands of raw tokens), but collapsing lowercase words to `a` hides *which*
word it was (`year>` and `scrub>` both become `a>`). --expand recovers the
literal variants behind one shape.
"""
from __future__ import annotations

import argparse
import collections
import re

import duckdb

PARQUET = "data/processed/complaints.parquet"
SUSPICIOUS = re.compile(r"\S*(?:XX|[<>{}])\S*")


def shape(token: str) -> str:
    s = re.sub(r"[a-z]+", "a", token)
    s = re.sub(r"[A-WYZ]+", "A", s)
    return re.sub(r"[0-9]+", "9", s)


def load(sample: int | None, seed: int = 42) -> list[tuple[str, str, str]]:
    q = f"""SELECT complaint_id, strftime(date_received, '%Y-%m') AS month, consumer_complaint_narrative
            FROM '{PARQUET}' WHERE consumer_complaint_narrative IS NOT NULL"""
    if sample:  # sample *after* the filter, otherwise we'd sample all rows and keep ~45%
        q = f"SELECT * FROM ({q}) USING SAMPLE {sample} ROWS (reservoir, {seed})"
    return duckdb.connect().execute(q).fetchall()


def profile_shapes(rows, top: int, min_docs: int) -> None:
    tok, doc, ex = collections.Counter(), collections.Counter(), {}
    for cid, _, text in rows:
        seen = set()
        for m in SUSPICIOUS.finditer(text):
            sh = shape(m.group())
            tok[sh] += 1
            if sh not in seen:
                doc[sh] += 1
                seen.add(sh)
            ex.setdefault(sh, (cid, text[max(0, m.start() - 40): m.end() + 30].replace("\n", " ")))
    n = len(rows)
    print(f"{n:,} narratives, {len(tok):,} distinct shapes\n")
    print(f"{'docs':>7} {'doc%':>6} {'tokens':>8}  shape | example (complaint_id)")
    for sh, d in doc.most_common(top):
        if d < min_docs:
            break
        cid, ctx = ex[sh]
        print(f"{d:>7,} {d / n:>6.1%} {tok[sh]:>8,}  {sh!r} | {ctx!r} ({cid})")


def expand(rows, target: str, top: int) -> None:
    """List the literal tokens that generalise to one shape, by document frequency."""
    doc, ex = collections.Counter(), {}
    for cid, _, text in rows:
        seen = set()
        for m in SUSPICIOUS.finditer(text):
            t = m.group()
            if shape(t) != target or t in seen:
                continue
            seen.add(t)
            doc[t] += 1
            ex.setdefault(t, (cid, text[max(0, m.start() - 40): m.end() + 30].replace("\n", " ")))
    print(f"shape {target!r}: {len(doc):,} literal variants\n")
    for t, d in doc.most_common(top):
        cid, ctx = ex[t]
        print(f"{d:>7,}  {t!r} | {ctx!r} ({cid})")


def by_month(rows, needles: list[str]) -> None:
    """Share of narratives containing each literal, per month: spots upstream tooling changes."""
    agg = collections.defaultdict(lambda: collections.Counter())
    for _, month, text in rows:
        agg[month]["_docs"] += 1
        for s in needles:
            agg[month][s] += s in text
    print("month    docs  " + "  ".join(f"{s:>10}" for s in needles))
    for month in sorted(agg):
        c = agg[month]
        print(f"{month} {c['_docs']:>6}  " + "  ".join(f"{c[s] / c['_docs']:>10.1%}" for s in needles))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sample", type=int, help="random sample size (default: all narratives)")
    p.add_argument("--top", type=int, default=60)
    p.add_argument("--min-docs", type=int, default=5, help="hide shapes seen in fewer documents")
    p.add_argument("--expand", metavar="SHAPE", help="list the literal tokens behind one shape")
    p.add_argument("--by-month", nargs="+", metavar="LITERAL", help="monthly share of narratives containing each literal")
    args = p.parse_args(argv)
    rows = load(args.sample)
    if args.expand:
        expand(rows, args.expand, args.top)
    elif args.by_month:
        by_month(rows, args.by_month)
    else:
        profile_shapes(rows, args.top, args.min_docs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

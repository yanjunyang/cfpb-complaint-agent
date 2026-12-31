"""Write the human layer-2 relevance labels into testset/candidates.jsonl.

Inputs (both edited by hand, nothing here judges relevance):
  testset/layer2_labelling yj.md     -- R / N / D per complaint and question column
  testset/layer2_review_uncertain.md -- final decision for every cell that had '?' or was empty

What it writes, per question still 'unlabelled' (questions listed in HOLD are skipped):
  relevant_ids / relevant_ids_by_entity  <- cells labelled R
  known_distractor_ids                   <- cells labelled D, plus the writer's distractors that were
                                            labelled N or D (all are 'not relevant' by that label;
                                            the writer's reason text is kept when there is one)
  gold_is_complete                       <- True only if every pool of the question holds its whole scope
  status                                 <- 'candidate'
rag_to_sql questions get no relevant IDs (they are graded on entity and number); the labels only
confirm the resolved company, and the counts go into notes.

Usage: python3 experiments/import_layer2_labels.py [--write]   (dry run without --write)
"""
import json, re, sys, collections
from pathlib import Path

T = Path(__file__).resolve().parents[1] / "testset"
SHEET, REVIEW, CAND = T / "layer2_labelling yj.md", T / "layer2_review_uncertain.md", T / "candidates.jsonl"
HOLD: set[str] = set()  # questions waiting for a decision
TODAY = "2026-12-06"


def review_decisions():
    out, col, cur = {}, None, None
    for line in REVIEW.read_text().splitlines():
        if m := re.match(r"## (P\d+) · (.+?)（", line):
            col = (m.group(1), m.group(2))
        elif m := re.match(r"### \d+\. (\d+)", line):
            cur = m.group(1)
        elif (m := re.match(r"- 决定：\s*(\S+)", line)) and cur:
            out[(*col, cur)] = m.group(1).upper()
            cur = None
    return out


def read_sheet(overrides):
    labels, entity, whole = {}, {}, {}
    pool = hdr = None
    for line in SHEET.read_text().splitlines():
        if m := re.match(r"\| (P\d+) \|(.+)", line):  # summary table at the top
            whole[m.group(1)] = [c.strip() for c in m.group(2).split("|")][2] == "yes"
        if m := re.match(r"## (P\d+)", line):
            pool = m.group(1)
            continue
        if pool and (m := re.match(r"- \*\*(C-\d+)\*\*(?: \(side / entity: (.+?)\))?:", line)):
            entity[(pool, m.group(1))] = m.group(2)
        if pool and line.startswith("|"):
            c = [x.strip() for x in line.strip().strip("|").split("|")]
            if c[0] == "#":
                hdr = c
            elif c[0].isdigit():
                for h, v in zip(hdr[5:], c[5:]):
                    v = overrides.get((pool, h, c[1]), v)
                    if v not in ("R", "N", "D"):
                        sys.exit(f"unresolved label {v!r}: {pool} {h} {c[1]}")
                    for q in h.split(" = "):
                        labels[(pool, q, c[1])] = v
    return labels, entity, whole


def main(write):
    labels, entity, whole = read_sheet(review_decisions())
    byq = collections.defaultdict(list)
    for (pool, q, cid), v in labels.items():
        byq[q].append((pool, cid, v))
    lines, changed = [], []
    for raw in CAND.read_text().splitlines():
        d = json.loads(raw)
        q = d["id"]
        if d["status"] != "unlabelled" or q in HOLD or q not in byq:
            lines.append(raw)
            continue
        cells = byq[q]
        lab = {cid: v for _, cid, v in cells}
        R = sorted(c for c, v in lab.items() if v == "R")
        complete = all(whole[p] for p in {p for p, _, _ in cells})
        old_d = d.get("known_distractor_ids") or {}
        distr = {c: old_d.get(c, "labelled D (near miss) by YJ") for c, v in sorted(lab.items()) if v == "D"}
        distr |= {c: r for c, r in old_d.items() if lab.get(c) in ("N", "D")}
        dropped = [c for c in old_d if lab.get(c) not in ("N", "D")]
        if dropped:
            sys.exit(f"{q}: writer's distractors not labelled N/D by YJ: {dropped}")
        pattern = d.get("composite_pattern")
        refusal = d.get("refusal_reason")
        if pattern == "rag_to_sql":
            n = collections.Counter(lab.values())
            note = f"Pool labelled by YJ {TODAY}: {n['R']} R / {n['N']} N of {len(lab)} excerpts confirm the resolved company."
        else:
            if d["type"] == "composite":
                by = collections.defaultdict(list)
                for pool, cid, v in cells:
                    if v == "R":
                        by[entity[(pool, q)]].append(cid)
                d["relevant_ids_by_entity"] = {e: sorted(set(v)) for e, v in by.items()}
            else:
                d["relevant_ids"] = R
            d["known_distractor_ids"] = distr
            note = f"Relevance labelled by YJ {TODAY} ({len(R)} R / {len(distr)} distractors of {len(lab)})."
        d["gold_is_complete"] = True if refusal == "not_found" else complete
        d["status"] = "candidate"
        d["notes"] = (d.get("notes", "").rstrip() + " " + note).strip()
        changed.append((q, len(R), complete))
        lines.append(json.dumps(d))
    for c in changed:
        print(*c)
    print(f"{len(changed)} questions -> candidate; held: {sorted(HOLD)}")
    if write:
        CAND.write_text("\n".join(lines) + "\n")
        print("written", CAND)


if __name__ == "__main__":
    main("--write" in sys.argv)

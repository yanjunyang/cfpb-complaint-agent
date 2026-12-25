"""Real-model trial of the RAG-wired agent on questions without a grader yet (C-001 - C-003 by default).

Runs each question once through cfpb_Agent.invoke() and prints what a person needs to judge it by hand:
the final output, every tool call (SQL text / RAG query + filters), and for each RAG hit the start of the
narrative, fetched back from Chroma by chunk_id (the trace keeps ids only). Trace: runs/<stamp>-rag-trial/.

    uv run python experiments/try_rag_questions.py            # C-001 C-002 C-003
    uv run python experiments/try_rag_questions.py C-002      # any ids
    uv run python experiments/try_rag_questions.py -n 3       # each question 3 times
    uv run python experiments/try_rag_questions.py --composite --quiet   # all composite questions, one line each

--quiet prints one line per question and no gold: the trace is the product, it is read afterwards.
"""
import argparse
import json
from datetime import datetime
from pathlib import Path

from complaint_agent.agent.agent import ROOT, cfpb_Agent
from complaint_agent.eval.testset_schema import agent_view, load

ap = argparse.ArgumentParser()
ap.add_argument("ids", nargs="*", default=["C-001", "C-002", "C-003"])
ap.add_argument("-n", "--repeats", type=int, default=1)
ap.add_argument("--composite", action="store_true", help="every composite question instead of ids")
ap.add_argument("--quiet", action="store_true", help="one line per question; everything else is in the trace")
cli = ap.parse_args()
questions = {q.id: q for q in load(ROOT / "testset" / "candidates.jsonl")}
if cli.composite:
    cli.ids = [q.id for q in questions.values() if q.type == "composite" and q.status == "candidate"]
stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
out = ROOT / "runs" / f"{stamp}-rag-trial"
agent = cfpb_Agent()

summary = []
for rep in range(1, cli.repeats + 1):
  for qid in cli.ids:
    q = questions[qid]
    view = agent_view(q)      # question + context_turns: a multi-turn question is meaningless without its history
    rec = agent.invoke(question=view["question"], chat_hist=view["context_turns"], stamp=stamp, qid=qid,
                       eval_mode=True, trace_path=out)
    tools = [s["tool"] for s in rec["steps"] if s["kind"] != "llm"]
    fo = rec["final_output"] or {}
    cited = sorted({c for cl in fo.get("claims", []) for c in cl.get("cited_ids", [])})
    summary.append((qid, rep, "+".join(tools) or "-", fo.get("refused"), fo.get("refusal_reason"), cited, rec["run_error"]))
    if cli.quiet:
        print(f"[{len(summary)}/{len(cli.ids) * cli.repeats}]", *summary[-1], flush=True)
        continue
    print(f"\n{'=' * 100}\n{qid} ({q.type}) run {rep}/{cli.repeats}\nQ: {q.question}\n")
    for s in rec["steps"]:
        if s["kind"] == "llm":
            continue
        if s["tool"] == "sql":
            res = s.get("output") or {"error": s.get("error")}
            print(f"[SQL] {s['args']['query']}\n      -> {json.dumps(res.get('rows', res))[:300]}")
        else:
            print(f"[RAG] query={s['query']!r} filters={s['filters_applied']} k={s['k']} "
                  f"n_eligible={s['n_eligible']} mode={s['search_mode']} error={s['error']}")
            ids_ = [h["chunk_id"] for h in s["hits"]]
            texts = dict(zip(*[agent.chroma_col.get(ids=ids_, include=["documents"])[k] for k in ("ids", "documents")])) if ids_ else {}
            for h in s["hits"]:
                print(f"      {h['complaint_id']}  {h['score']:.3f}  {texts[h['chunk_id']][:200]!r}")
    print(f"\nFINAL: {json.dumps(rec['final_output'], ensure_ascii=False, indent=1)}")
    print(f"run_error: {rec['run_error']}   llm calls: {sum(s['kind'] == 'llm' for s in rec['steps'])}")
    print(f"gold / notes: {json.dumps({k: v for k, v in q.model_dump().items() if k not in ('question', 'id')}, ensure_ascii=False, default=str)[:600]}")

print(f"\n{'=' * 100}\nSUMMARY  qid  run  tools  refused  reason  cited  run_error")
for row in sorted(summary):
    print("  ", *row)
print(f"\nTrace: {out / 'trace.jsonl'}")

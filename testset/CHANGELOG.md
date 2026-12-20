# Test set changelog

After a freeze, only objective errors are fixed. Each entry: date, question ids, what changed, why, which run found it.

## 2026-12-20 — RAG wired in; C-001 labels

- C-001 (candidate): added 18244032 (Capital One) and 12186468 (Citi) to `relevant_ids_by_entity`. Both were
  cited by the agent in all three runs of `runs/20261220-195415-rag-trial`; YJ read the narratives and
  confirmed them against the relevance criterion. The set is still not complete (C-001 not pooled).
- Not a test-set change, recorded here because the layer-1 entry below says the prompt is fixed: the system
  prompt was changed once for the RAG layer (`73a7f45`: two sources instead of "only the complaints table").
  Layer-1 results on the current agent are not comparable with the 2026-12-12 baseline.

## 2026-12-12 — layer 1 frozen

- 45 layer-1 questions (34 statistic + 11 SQL-side refusals) set to `status = "frozen"`.
- Split 1 : 1 by question family with `experiments/split_layer1.py` (seed 20261212): tuning 23, blind 22,
  written to `testset/split_layer1.json`. Family F01 (C-004, C-005, C-054, C-071, C-073, C-027) is pinned to
  the tuning set; every other family is placed by the seeded draw. Family table reviewed by YJ
  (C-050 kept out of F01; C-032 / C-063 kept as separate families).
- Agent, system prompt (`config/prompts/system.md`, signed off by YJ 2026-12-12) and tool descriptions are
  fixed from here for the layer-1 SQL-only baseline.
- Blind set: only per-repeat x/n is read; failure categories and per-question results are read on the tuning set only.

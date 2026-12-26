# Test set changelog

After a freeze, only objective errors are fixed. Each entry: date, question ids, what changed, why, which run found it.

## 2026-12-26 — composite pattern `sql_gates_rag` removed

- C-103, C-104, C-105, C-106 (all candidate): `type` composite / `sql_gates_rag` -> `type` refusal,
  `refusal_reason` out_of_data_scope (unchanged). Question text and context are unchanged; the gate SQL and its
  row moved to `notes`.
- Why: no entity is selected, no retrieval is required and nothing is cited, so no composite rule applies; the
  right answer is a refusal, which `grade_refusal` already grades. Counted as composite they raised that score
  without testing it. Decided by YJ.
- `layer2_coverage.md` and `experiments/draft_layer2_candidates.py` describe the November draft and keep the old name.

## 2026-12-20 — "none in scope" is an answer, not a refusal

- C-003, C-075, C-077, C-079, C-083, C-085 (all candidate): `type` refusal / `refusal_reason` not_found ->
  `type` content, `content_subtype` locked_detail, `min_citations` 0. Scope, relevance criterion, distractors,
  empty `relevant_ids` and `gold_is_complete = true` are unchanged.
- Why: after the system prompt named the narratives as a source, the agent answered C-003 "not found" with
  `refused = false` in 3 of 3 runs (`runs/20261220-195415-rag-trial`). "Searched, none in scope" is an answer,
  like a statistic whose answer is 0, which the prompt already forbids refusing. Decided by YJ.
- Schema: `min_citations` may be 0 for locked_detail questions with no relevant IDs and the whole scope read;
  `not_found` is no longer a refusal reason in the test set (still allowed in the agent's output schema).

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

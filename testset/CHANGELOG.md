# Test set changelog

After a freeze, only objective errors are fixed. Each entry: date, question ids, what changed, why, which run found it.

## 2026-12-30 — layer 2 frozen

- 46 layer-2 questions (27 content, 15 composite, 4 refusal) set to `status = "frozen"`; nothing else in them changed.
- Split 23 : 23 by question family with `experiments/split_layer2.py` (seed 20261230), written to
  `testset/split_layer2.json`. The rules and the limits on the blind set, decided by YJ, are in the script.
- Family = same relevance criterion word for word, or same filters: 8 families with more than one question, 24 single ones.
  C-099 is not in the C-082 / C-083 family, and C-106 / C-107 are two families.
- Pinned to tuning: C-001 - C-003 (prompt changed after reading their traces), C-101 and C-081 with C-108 (known stable
  failures). Because known failures were pinned, the blind score reads high: report the first frozen baseline on all 46 too.
- Blind set: only per-repeat x/n is read. The retrieval ablation shows win / loss / tie counts for blind questions, never
  recall per question; its search text is fixed in advance and not taken from blind traces.

## 2026-12-28 — five content questions added for the retrieval ablation

- Added C-112 to C-116 (`experiments/add_layer2_questions.py`): 200+ narratives in scope each, because the ablation
  cannot tell retrievers apart when the whole scope is returned. Layer 2 is not frozen. Wording approved by YJ.
- Labels: Gemini Neon pre-labelled the 146 pooled complaints; its self-reported confidence above 90 was accepted without
  review (124), YJ decided the other 22. Check on C-088 and C-089, labelled by YJ earlier: 53 of 53 agree on relevant or not.
- While reviewing, YJ settled four criteria (question text unchanged): C-112 any transaction that is not taking out cash
  or moving money to the consumer's own account; C-113 the sub-issue already states the missing consent; C-114 cash put in
  under the check option does not count; C-116 a redacted partner counts only if a flight, airline, hotel or travel
  partner is mentioned.

## 2026-12-28 — label and wording fixes after the layer-2 trial runs

Found by reading `runs/20261226-014218-l2-trial-content-r1-gpt-6.1-terra-low` and `runs/20261226-014741-rag-trial`
against the narratives. All candidate (layer 2 is not frozen). Decided by YJ. No verdict changes on those traces.

- C-082: question and relevance criterion now ask about interest still charged above the legal limit for the military,
  not about an issuer that "would not reduce" the rate. 22396797 reports the interest and no refusal; 22626568 reports
  a refusal and no interest rate. Labels unchanged. Rerun with the new wording: passes, cites 22396797
  (`runs/20261228-104855-rag-trial`).
- C-090: 14162311 relevant -> distractor (a dispute over a late brother's money; no refused power of attorney is
  stated). `min_citations` stays 2, although the two complaints left look like one family.
- C-107: 17455481 relevant -> distractor (permanently restricted, never said to be closed; same line as C-109).
- C-095, C-111 (California): added 14768194, 15865617, 16293123, already relevant in C-097 under the same criterion,
  and 12462825 (was not relevant; same case as 11487743). 14768194 and 16293123 are outside the C-095 / C-111 pool.
- Reviewed, unchanged: C-081, C-108. The question already asks for a U.S. Treasury or IRS check, so 13952587
  ("income tax return check", issuer not stated) stays a distractor.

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

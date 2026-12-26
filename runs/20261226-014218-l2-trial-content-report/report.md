# Evaluation report (2026-12-26T03:29:17+00:00)

Configuration: model `gpt-6.1-terra`, reasoning effort `low`, LLM-call cap 8, variant `full`, commit `c68936a`.

## Task success

22 questions, 1 repeat(s). Passed per repeat: 20/22 (range 20-20).

| repeat | content | all |
|---|---|---|
| 1 | 20/22 | 20/22 |

Across repeats: 20 question(s) passed every time, 2 failed every time, 0 had mixed outcomes.

## Failures by category

| category | repeat 1 |
|---|---|
| 7 retrieval_miss | 1 |
| 8 synthesis_error | 1 |

Subtypes, all repeats: relevant_not_cited 1, retrieval_miss 1.
Category x question type, all repeats: retrieval_miss / content 1, synthesis_error / content 1.

## Latency and cost

| repeat | n | p50 | p95 | max | cost / question | cost total | LLM calls / question |
|---|---|---|---|---|---|---|---|
| 1 | 22 | 10.4s | 16.0s | 16.6s | $0.0068 | $0.1499 | 3.1 |
| pooled | 22 | 10.4s | 16.0s | 16.6s | $0.0068 | $0.1499 | 3.1 |

- Latency: wall time of one question end to end, retries included, questions run one at a time. p95 is nearest-rank: with n = 22 per repeat it is the second slowest question.
- Cost basis: {'cache-aware': 22}. 'list-price' charges every input token the uncached rate (no cache data in the trace); 'cache-aware' prices cache reads and writes separately. Agent cost only: no grading cost (graders are code) and no embedding cost.
- Price for `gpt-6.1-terra`: {'input': 1.0, 'cached_input': 0.05, 'cache_write': 1.25, 'output': 5.0} USD per 1M tokens, standard tier, as of 2026-11-16 (https://developers.openai.com/api/docs/pricing).

## Diagnostics (do not affect pass / fail)

- SQL self-correction, all repeats: 1/1 question-runs recovered after an error or an empty result (0 errors, 1 empty results).
- Correct number that was not a SQL cell (failed as ungrounded): 0.
- Content questions passed while also citing complaints outside the relevant set: 8.

## Per question (tuning set only)

| question | passed |
|---|---|
| C-002 | 1/1 |
| C-003 | 1/1 |
| C-074 | 1/1 |
| C-075 | 1/1 |
| C-076 | 1/1 |
| C-077 | 1/1 |
| C-078 | 1/1 |
| C-079 | 1/1 |
| C-080 | 1/1 |
| C-081 | 0/1 |
| C-082 | 1/1 |
| C-083 | 1/1 |
| C-084 | 1/1 |
| C-085 | 1/1 |
| C-086 | 1/1 |
| C-087 | 1/1 |
| C-088 | 1/1 |
| C-089 | 1/1 |
| C-090 | 0/1 |
| C-091 | 1/1 |
| C-092 | 1/1 |
| C-107 | 1/1 |


# Evaluation report (2026-12-28T05:30:59+00:00)

Configuration: model `gpt-6.1-terra`, reasoning effort `low`, LLM-call cap 8, variant `full`, commit `b9ca448` (uncommitted changes).

## Task success

5 questions, 3 repeat(s). Passed per repeat: 5/5, 5/5, 5/5 (range 5-5).

| repeat | content | all |
|---|---|---|
| 1 | 5/5 | 5/5 |
| 2 | 5/5 | 5/5 |
| 3 | 5/5 | 5/5 |

Across repeats: 5 question(s) passed every time, 0 failed every time, 0 had mixed outcomes.

## Failures by category

| category | repeat 1 | repeat 2 | repeat 3 |
|---|---|---|---|
| (no failures) | | | |

## Latency and cost

| repeat | n | p50 | p95 | max | cost / question | cost total | LLM calls / question |
|---|---|---|---|---|---|---|---|
| 1 | 5 | 12.3s | 12.8s | 12.8s | $0.0074 | $0.0372 | 3.0 |
| 2 | 5 | 10.8s | 11.0s | 11.0s | $0.0076 | $0.0381 | 3.0 |
| 3 | 5 | 10.6s | 11.4s | 11.4s | $0.0054 | $0.0271 | 3.0 |
| pooled | 15 | 11.0s | 12.8s | 12.8s | $0.0068 | $0.1024 | 3.0 |

- Latency: wall time of one question end to end, retries included, questions run one at a time. p95 is nearest-rank: with n = 5 per repeat it is the slowest question.
- Cost basis: {'cache-aware': 15}. 'list-price' charges every input token the uncached rate (no cache data in the trace); 'cache-aware' prices cache reads and writes separately. Agent cost only: no grading cost (graders are code) and no embedding cost.
- Price for `gpt-6.1-terra`: {'input': 1.0, 'cached_input': 0.05, 'cache_write': 1.25, 'output': 5.0} USD per 1M tokens, standard tier, as of 2026-11-16 (https://developers.openai.com/api/docs/pricing).

## Diagnostics (do not affect pass / fail)

- SQL self-correction, all repeats: 0/0 question-runs recovered after an error or an empty result (0 errors, 0 empty results).
- Correct number that was not a SQL cell (failed as ungrounded): 0.
- Content questions passed while also citing complaints outside the relevant set: 0.
- Composite rag_to_sql question-runs passed although no search that returned the company used the name in the question: 0.
- Composite question-runs, passed or failed, citing a complaint nobody has labelled: 0.

## Per question (tuning set only)

| question | passed |
|---|---|
| C-112 | 3/3 |
| C-113 | 3/3 |
| C-114 | 3/3 |
| C-115 | 3/3 |
| C-116 | 3/3 |


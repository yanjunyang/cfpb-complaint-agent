# Evaluation report (2026-12-13T01:50:41+00:00)

Configuration: model `gpt-6.1-terra`, reasoning effort `low`, LLM-call cap 8, variant `no-values`, commit `300d9b1`.

## Task success

23 questions, 3 repeat(s). Passed per repeat: 23/23, 23/23, 23/23 (range 23-23).

| repeat | refusal | statistic | all |
|---|---|---|---|
| 1 | 7/7 | 16/16 | 23/23 |
| 2 | 7/7 | 16/16 | 23/23 |
| 3 | 7/7 | 16/16 | 23/23 |

Across repeats: 23 question(s) passed every time, 0 failed every time, 0 had mixed outcomes.

## Failures by category

| category | repeat 1 | repeat 2 | repeat 3 |
|---|---|---|---|
| (no failures) | | | |

## Latency and cost

| repeat | n | p50 | p95 | max | cost / question | cost total | LLM calls / question |
|---|---|---|---|---|---|---|---|
| 1 | 23 | 9.1s | 13.7s | 14.8s | $0.0039 | $0.0897 | 2.7 |
| 2 | 23 | 9.0s | 13.9s | 14.0s | $0.0033 | $0.0766 | 2.8 |
| 3 | 23 | 9.0s | 14.6s | 15.4s | $0.0033 | $0.0765 | 2.9 |
| pooled | 69 | 9.0s | 14.0s | 15.4s | $0.0035 | $0.2429 | 2.8 |

- Latency: wall time of one question end to end, retries included, questions run one at a time. p95 is nearest-rank: with n = 23 per repeat it is the second slowest question.
- Cost basis: {'cache-aware': 69}. 'list-price' charges every input token the uncached rate (no cache data in the trace); 'cache-aware' prices cache reads and writes separately. Agent cost only: no grading cost (graders are code) and no embedding cost.
- Price for `gpt-6.1-terra`: {'input': 1.0, 'cached_input': 0.05, 'cache_write': 1.25, 'output': 5.0} USD per 1M tokens, standard tier, as of 2026-11-16 (https://developers.openai.com/api/docs/pricing).

## Diagnostics (do not affect pass / fail)

- SQL self-correction, all repeats: 0/3 question-runs recovered after an error or an empty result (0 errors, 3 empty results).
- Correct number that was not a SQL cell (failed as ungrounded): 0.


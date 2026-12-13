# Evaluation report (2026-12-13T00:27:24+00:00)

Configuration: model `gpt-6.1-terra`, reasoning effort `low`, LLM-call cap 8, variant `no-values`, commit `300d9b1`.

## Task success

1 questions, 1 repeat(s). Passed per repeat: 1/1 (range 1-1).

| repeat | statistic | all |
|---|---|---|
| 1 | 1/1 | 1/1 |

Across repeats: 1 question(s) passed every time, 0 failed every time, 0 had mixed outcomes.

## Failures by category

| category | repeat 1 |
|---|---|
| (no failures) | |

## Latency and cost

| repeat | n | p50 | p95 | max | cost / question | cost total | LLM calls / question |
|---|---|---|---|---|---|---|---|
| 1 | 1 | 14.5s | 14.5s | 14.5s | $0.0063 | $0.0063 | 4.0 |
| pooled | 1 | 14.5s | 14.5s | 14.5s | $0.0063 | $0.0063 | 4.0 |

- Latency: wall time of one question end to end, retries included, questions run one at a time. p95 is nearest-rank: with n = 1 per repeat it is the slowest question.
- Cost basis: {'cache-aware': 1}. 'list-price' charges every input token the uncached rate (no cache data in the trace); 'cache-aware' prices cache reads and writes separately. Agent cost only: no grading cost (graders are code) and no embedding cost.
- Price for `gpt-6.1-terra`: {'input': 1.0, 'cached_input': 0.05, 'cache_write': 1.25, 'output': 5.0} USD per 1M tokens, standard tier, as of 2026-11-16 (https://developers.openai.com/api/docs/pricing).

## Diagnostics (do not affect pass / fail)

- SQL self-correction, all repeats: 0/0 question-runs recovered after an error or an empty result (0 errors, 0 empty results).
- Correct number that was not a SQL cell (failed as ungrounded): 0.


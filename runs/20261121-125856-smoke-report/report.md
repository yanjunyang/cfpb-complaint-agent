# Evaluation report (2026-11-21T01:59:24+00:00)

Configuration: model `gpt-6.1-terra`, reasoning effort `low`, LLM-call cap 8, commit `2506333`.

## Task success

2 questions, 1 repeat(s). Passed per repeat: 2/2 (range 2-2).

| repeat | statistic | all |
|---|---|---|
| 1 | 2/2 | 2/2 |

Across repeats: 2 question(s) passed every time, 0 failed every time, 0 had mixed outcomes.

## Failures by category

| category | repeat 1 |
|---|---|
| (no failures) | |

## Latency and cost

| repeat | n | p50 | p95 | max | cost / question | cost total | LLM calls / question |
|---|---|---|---|---|---|---|---|
| 1 | 2 | 8.9s | 10.0s | 10.0s | $0.0025 | $0.0050 | 3.0 |
| pooled | 2 | 8.9s | 10.0s | 10.0s | $0.0025 | $0.0050 | 3.0 |

- Latency: wall time of one question end to end, retries included, questions run one at a time. p95 is nearest-rank: with n = 2 per repeat it is the slowest question.
- Cost basis: {'cache-aware': 2}. 'list-price' charges every input token the uncached rate (no cache data in the trace); 'cache-aware' prices cache reads and writes separately. Agent cost only: no grading cost (graders are code) and no embedding cost.
- Price for `gpt-6.1-terra`: {'input': 1.0, 'cached_input': 0.05, 'cache_write': 1.25, 'output': 5.0} USD per 1M tokens, standard tier, as of 2026-11-16 (https://developers.openai.com/api/docs/pricing).

## Diagnostics (do not affect pass / fail)

- SQL self-correction, all repeats: 0/0 question-runs recovered after an error or an empty result (0 errors, 0 empty results).
- Correct number that was not a SQL cell (failed as ungrounded): 0.


# Evaluation report (2026-12-12T06:43:30+00:00)

Configuration: model `gpt-6.1-terra`, reasoning effort `low`, LLM-call cap 8, commit `3ac3c15`.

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
| 1 | 23 | 7.0s | 11.6s | 12.1s | $0.0018 | $0.0404 | 2.2 |
| 2 | 23 | 6.8s | 10.6s | 10.7s | $0.0016 | $0.0378 | 2.2 |
| 3 | 23 | 7.3s | 10.5s | 10.8s | $0.0016 | $0.0376 | 2.2 |
| pooled | 69 | 7.0s | 10.7s | 12.1s | $0.0017 | $0.1158 | 2.2 |

- Latency: wall time of one question end to end, retries included, questions run one at a time. p95 is nearest-rank: with n = 23 per repeat it is the second slowest question.
- Cost basis: {'cache-aware': 69}. 'list-price' charges every input token the uncached rate (no cache data in the trace); 'cache-aware' prices cache reads and writes separately. Agent cost only: no grading cost (graders are code) and no embedding cost.
- Price for `gpt-6.1-terra`: {'input': 1.0, 'cached_input': 0.05, 'cache_write': 1.25, 'output': 5.0} USD per 1M tokens, standard tier, as of 2026-11-16 (https://developers.openai.com/api/docs/pricing).

## Diagnostics (do not affect pass / fail)

- SQL self-correction, all repeats: 0/0 question-runs recovered after an error or an empty result (0 errors, 0 empty results).
- Correct number that was not a SQL cell (failed as ungrounded): 0.

## Per question (tuning set only)

| question | passed |
|---|---|
| C-004 | 3/3 |
| C-005 | 3/3 |
| C-007 | 3/3 |
| C-008 | 3/3 |
| C-018 | 3/3 |
| C-019 | 3/3 |
| C-027 | 3/3 |
| C-032 | 3/3 |
| C-035 | 3/3 |
| C-037 | 3/3 |
| C-039 | 3/3 |
| C-040 | 3/3 |
| C-044 | 3/3 |
| C-053 | 3/3 |
| C-054 | 3/3 |
| C-057 | 3/3 |
| C-059 | 3/3 |
| C-063 | 3/3 |
| C-064 | 3/3 |
| C-065 | 3/3 |
| C-071 | 3/3 |
| C-072 | 3/3 |
| C-073 | 3/3 |


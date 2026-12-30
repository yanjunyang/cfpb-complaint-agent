# Evaluation report (2026-12-30T06:53:09+00:00)

Configuration: model `gpt-6.1-terra`, reasoning effort `low`, LLM-call cap 8, variant `full`, commit `e56dec4`.

## Task success

23 questions, 3 repeat(s). Passed per repeat: 23/23, 23/23, 23/23 (range 23-23).

| repeat | composite | content | refusal | all |
|---|---|---|---|---|
| 1 | 7/7 | 14/14 | 2/2 | 23/23 |
| 2 | 7/7 | 14/14 | 2/2 | 23/23 |
| 3 | 7/7 | 14/14 | 2/2 | 23/23 |

Blind set: only x/n is reported (failure categories, diagnostics and per-question results are left out by design).

## Latency and cost

| repeat | n | p50 | p95 | max | cost / question | cost total | LLM calls / question |
|---|---|---|---|---|---|---|---|
| 1 | 23 | 11.5s | 17.2s | 20.1s | $0.0073 | $0.1680 | 3.4 |
| 2 | 23 | 12.7s | 16.2s | 18.4s | $0.0072 | $0.1662 | 3.4 |
| 3 | 23 | 11.8s | 17.3s | 18.1s | $0.0072 | $0.1651 | 3.4 |
| pooled | 69 | 11.8s | 17.3s | 20.1s | $0.0072 | $0.4992 | 3.4 |

- Latency: wall time of one question end to end, retries included, questions run one at a time. p95 is nearest-rank: with n = 23 per repeat it is the second slowest question.
- Cost basis: {'cache-aware': 69}. 'list-price' charges every input token the uncached rate (no cache data in the trace); 'cache-aware' prices cache reads and writes separately. Agent cost only: no grading cost (graders are code) and no embedding cost.
- Price for `gpt-6.1-terra`: {'input': 1.0, 'cached_input': 0.05, 'cache_write': 1.25, 'output': 5.0} USD per 1M tokens, standard tier, as of 2026-11-16 (https://developers.openai.com/api/docs/pricing).


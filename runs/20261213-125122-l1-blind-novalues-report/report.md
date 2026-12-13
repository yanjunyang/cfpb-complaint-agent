# Evaluation report (2026-12-13T02:00:05+00:00)

Configuration: model `gpt-6.1-terra`, reasoning effort `low`, LLM-call cap 8, variant `no-values`, commit `300d9b1`.

## Task success

22 questions, 3 repeat(s). Passed per repeat: 21/22, 22/22, 22/22 (range 21-22).

| repeat | refusal | statistic | all |
|---|---|---|---|
| 1 | 4/4 | 17/18 | 21/22 |
| 2 | 4/4 | 18/18 | 22/22 |
| 3 | 4/4 | 18/18 | 22/22 |

Blind set: only x/n is reported (failure categories, diagnostics and per-question results are left out by design).

## Latency and cost

| repeat | n | p50 | p95 | max | cost / question | cost total | LLM calls / question |
|---|---|---|---|---|---|---|---|
| 1 | 22 | 8.3s | 11.7s | 12.2s | $0.0036 | $0.0783 | 2.7 |
| 2 | 22 | 8.6s | 11.9s | 12.1s | $0.0030 | $0.0656 | 2.6 |
| 3 | 22 | 8.5s | 13.9s | 13.9s | $0.0030 | $0.0652 | 2.8 |
| pooled | 66 | 8.5s | 12.2s | 13.9s | $0.0032 | $0.2091 | 2.7 |

- Latency: wall time of one question end to end, retries included, questions run one at a time. p95 is nearest-rank: with n = 22 per repeat it is the second slowest question.
- Cost basis: {'cache-aware': 66}. 'list-price' charges every input token the uncached rate (no cache data in the trace); 'cache-aware' prices cache reads and writes separately. Agent cost only: no grading cost (graders are code) and no embedding cost.
- Price for `gpt-6.1-terra`: {'input': 1.0, 'cached_input': 0.05, 'cache_write': 1.25, 'output': 5.0} USD per 1M tokens, standard tier, as of 2026-11-16 (https://developers.openai.com/api/docs/pricing).


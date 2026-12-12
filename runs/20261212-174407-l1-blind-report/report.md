# Evaluation report (2026-12-12T07:24:45+00:00)

Configuration: model `gpt-6.1-terra`, reasoning effort `low`, LLM-call cap 8, commit `3ac3c15`.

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
| 1 | 22 | 6.5s | 10.3s | 11.3s | $0.0017 | $0.0384 | 2.3 |
| 2 | 22 | 6.7s | 11.1s | 12.2s | $0.0016 | $0.0361 | 2.4 |
| 3 | 22 | 6.3s | 10.1s | 12.3s | $0.0016 | $0.0353 | 2.3 |
| pooled | 66 | 6.5s | 11.1s | 12.3s | $0.0017 | $0.1098 | 2.3 |

- Latency: wall time of one question end to end, retries included, questions run one at a time. p95 is nearest-rank: with n = 22 per repeat it is the second slowest question.
- Cost basis: {'cache-aware': 66}. 'list-price' charges every input token the uncached rate (no cache data in the trace); 'cache-aware' prices cache reads and writes separately. Agent cost only: no grading cost (graders are code) and no embedding cost.
- Price for `gpt-6.1-terra`: {'input': 1.0, 'cached_input': 0.05, 'cache_write': 1.25, 'output': 5.0} USD per 1M tokens, standard tier, as of 2026-11-16 (https://developers.openai.com/api/docs/pricing).


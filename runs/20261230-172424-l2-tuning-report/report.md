# Evaluation report (2026-12-30T06:37:28+00:00)

Configuration: model `gpt-6.1-terra`, reasoning effort `low`, LLM-call cap 8, variant `full`, commit `e56dec4`.

## Task success

23 questions, 3 repeat(s). Passed per repeat: 20/23, 22/23, 19/23 (range 19-22).

| repeat | composite | content | refusal | all |
|---|---|---|---|---|
| 1 | 6/8 | 12/13 | 2/2 | 20/23 |
| 2 | 7/8 | 13/13 | 2/2 | 22/23 |
| 3 | 6/8 | 11/13 | 2/2 | 19/23 |

Across repeats: 18 question(s) passed every time, 1 failed every time, 4 had mixed outcomes.

## Failures by category

| category | repeat 1 | repeat 2 | repeat 3 |
|---|---|---|---|
| 4 tool_selection | 2 | 1 | 1 |
| 8 synthesis_error | 1 | 0 | 3 |

Subtypes, all repeats: relevant_not_cited 4, tool_selection 4.
Category x question type, all repeats: tool_selection / composite 4, synthesis_error / composite 1, synthesis_error / content 3.

## Latency and cost

| repeat | n | p50 | p95 | max | cost / question | cost total | LLM calls / question |
|---|---|---|---|---|---|---|---|
| 1 | 23 | 11.2s | 14.7s | 19.2s | $0.0063 | $0.1445 | 3.1 |
| 2 | 23 | 11.0s | 13.9s | 16.7s | $0.0061 | $0.1403 | 3.0 |
| 3 | 23 | 10.7s | 13.7s | 14.6s | $0.0059 | $0.1359 | 3.0 |
| pooled | 69 | 11.0s | 14.6s | 19.2s | $0.0061 | $0.4207 | 3.1 |

- Latency: wall time of one question end to end, retries included, questions run one at a time. p95 is nearest-rank: with n = 23 per repeat it is the second slowest question.
- Cost basis: {'cache-aware': 69}. 'list-price' charges every input token the uncached rate (no cache data in the trace); 'cache-aware' prices cache reads and writes separately. Agent cost only: no grading cost (graders are code) and no embedding cost.
- Price for `gpt-6.1-terra`: {'input': 1.0, 'cached_input': 0.05, 'cache_write': 1.25, 'output': 5.0} USD per 1M tokens, standard tier, as of 2026-11-16 (https://developers.openai.com/api/docs/pricing).

## Diagnostics (do not affect pass / fail)

- SQL self-correction, all repeats: 0/0 question-runs recovered after an error or an empty result (0 errors, 0 empty results).
- Correct number that was not a SQL cell (failed as ungrounded): 0.
- Content questions passed while also citing complaints outside the relevant set: 9.
- Composite rag_to_sql question-runs passed although no search that returned the company used the name in the question: 0.
- Composite question-runs, passed or failed, citing a complaint nobody has labelled: 0.

## Per question (tuning set only)

| question | passed |
|---|---|
| C-001 | 3/3 |
| C-002 | 2/3 |
| C-003 | 3/3 |
| C-076 | 3/3 |
| C-077 | 3/3 |
| C-078 | 3/3 |
| C-079 | 3/3 |
| C-080 | 3/3 |
| C-081 | 1/3 |
| C-092 | 3/3 |
| C-095 | 2/3 |
| C-097 | 3/3 |
| C-098 | 2/3 |
| C-099 | 3/3 |
| C-101 | 0/3 |
| C-103 | 3/3 |
| C-105 | 3/3 |
| C-108 | 3/3 |
| C-111 | 3/3 |
| C-113 | 3/3 |
| C-114 | 3/3 |
| C-115 | 3/3 |
| C-116 | 3/3 |


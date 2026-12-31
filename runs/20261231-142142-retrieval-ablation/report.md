# Retrieval ablation

Wins / losses / ties by question, first retriever against second.

| pair | k | tuning | blind | all | verdict |
|---|---|---|---|---|---|
| hybrid (RRF) vs vector (primary) | 10 | 1/1/3 | 2/0/3 | 3/1/6 | cannot tell |
| hybrid (RRF) vs vector | 20 | 3/0/2 | 1/0/4 | 4/0/6 | listed only |
| BM25 vs vector | 10 | 2/1/2 | 1/2/2 | 3/3/4 | listed only |
| BM25 vs vector | 20 | 1/2/2 | 0/1/4 | 1/3/6 | listed only |
| hybrid (RRF) vs BM25 | 10 | 1/1/3 | 2/1/2 | 3/2/5 | listed only |
| hybrid (RRF) vs BM25 | 20 | 3/1/1 | 2/0/3 | 5/1/4 | listed only |

Tuning questions, pooled recall:

| question | relevant | vector @10 | BM25 @10 | hybrid (RRF) @10 | vector @20 | BM25 @20 | hybrid (RRF) @20 |
|---|---|---|---|---|---|---|---|
| C-001 | 23 | 22% | 26% | 26% | 48% | 48% | 52% |
| C-113 | 5 | 60% | 60% | 60% | 80% | 60% | 100% |
| C-114 | 16 | 50% | 56% | 50% | 81% | 100% | 94% |
| C-115 | 3 | 100% | 100% | 100% | 100% | 100% | 100% |
| C-116 | 9 | 89% | 67% | 78% | 100% | 78% | 100% |

Unlabelled complaints in the top 20, counted as not relevant: tuning vector 0, BM25 0, hybrid (RRF) 0; blind 1 in total.

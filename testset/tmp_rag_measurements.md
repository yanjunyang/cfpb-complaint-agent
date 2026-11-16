## Temporary retrieval stack used for pooling (built and deleted on 2026-11-16)

The pools in `testset/pools/` and the numbers below were produced with a throwaway stack in `experiments/tmp_rag/` and
`stores/tmp_rag/`. It is not the project's RAG tool and it no longer exists; this section is what remains of it.

**Index.** All 134,734 complaints with a narrative (July 2026 included) -> 156,205 chunks of at most 512 tokens (510 + 2
special tokens) with a 64-token overlap; 88.1% of complaints are a single chunk, the longest has 18. Chunk id =
`<complaint_id>_<n>`. Metadata (`complaint_id`, `company`, `product`, `issue`, `sub_issue`, `state`, `date_received` as an
integer) was copied from `data/processed/complaints.parquet` and compared with `stores/complaints.duckdb` row by row: 0 mismatches.

**Embedding model: `BAAI/bge-small-en-v1.5`** (fp32 ONNX export, 384 dimensions, CLS pooling, L2-normalised, the model's
query prefix on queries only), run with onnxruntime on CPU.
- Why this one: the VM cannot reach huggingface.co or api.openai.com, so the choice was limited to models whose weights could
  be fetched from an allowed host. The weights came from an npm tarball (`@coree-ai/coree-model-bge-small-en-v1.5` 1.0.2,
  data files only, nothing executed); the SHA-256 of `model.onnx` (`828e1496...40cf35`) equals the one shown on the Hugging Face
  file page for this export. `all-MiniLM-L6-v2` was available the same way and was not used: its 256-token input would have
  split about twice as many narratives, and it ranks lower on public retrieval benchmarks (not re-verified here).
- Not compared with any other model on this data. Pooling only needs the vector retriever to contribute candidates BM25 misses.
- Cost: 38.5M tokens took about 75 minutes on 4 ARM cores (VM) plus 2 x86 cores; a shard of 1,024 chunks takes 2 s (short
  chunks) to 60-90 s (510-token chunks) on the 4 cores.

**Retrievers.** (1) vector: exact cosine over the eligible chunks; (2) BM25 (k1 = 1.5, b = 0.75; lower-cased `[a-z0-9]+`
tokens, a small stop list that includes the `[REDACTED]` / `[DATE]` placeholders, no stemming; 31,118 terms); (3) RRF (c = 60)
of the top 100 complaints of each. All three apply the metadata filter first as a mask and then score every eligible chunk, so
nothing is approximate; results are de-duplicated to complaints (best chunk). Full-corpus vector search took 0.08 s.

**Filtered HNSW on the real narratives** (the measurement asked for in the design doc, section 3). Same vectors loaded into
Chroma 1.5.9 with its defaults (cosine, M = 16, ef_construction = 100, ef_search = 100). 400 filter + query pairs: the 39
retrieval scopes of the layer-2 drafts with their own queries, and 361 random company x state x period scopes with five generic
queries. For each: Chroma `query(n_results=10, where=...)` against the exact top 10 of the eligible chunks.

| eligible chunks | cases | returned fewer than min(eligible, 10) | missed at least one of the exact top | mean recall@10 |
|---|---|---|---|---|
| 1-10 | 264 | 6 | 6 | 0.989 |
| 11-100 | 97 | 0 | 2 | 0.998 |
| 101-1,000 | 28 | 0 | 2 | 0.989 |
| 1,001-10,000 | 4 | 0 | 0 | 1.000 |
| more than 10,000 | 7 | 0 | 2 | 0.871 |
| all | 400 | 6 | 12 | 0.989 |

- The silent miss seen with random vectors on 2026-11-01 also happens on real data, at a low rate: 6 of 264 scopes with at
  most 10 eligible chunks (2.3%) came back short, and in two of them the only eligible chunk was not returned at all, which an
  agent would read as "nothing found". No error or warning in any of the 6. All 6 were random scopes; none of the 39 question
  scopes came back short.
- Above 10,000 eligible chunks the losses are ordinary approximate-search error (one case returned 2 of the exact top 10); an
  exact fallback does not address those, `ef_search` would.
- Fetching the vectors of a scope from Chroma (`get(where=..., include=["embeddings"])`, one run each on the VM, not a
  benchmark): 14 chunks 102 ms, 255 chunks 153 ms, 930 chunks 178 ms, 2,222 chunks 44 ms, 16,726 chunks 219 ms; the numpy
  ranking after that is under 2 ms; the HNSW query for the same filters took 48-199 ms. So the cost of exact search is the
  metadata filter, not the arithmetic, and a threshold in the thousands of chunks costs nothing measurable here.
- Raw results: `testset/tmp_rag_hnsw_recall.json`.

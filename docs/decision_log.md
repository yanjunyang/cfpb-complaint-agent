# Decision log

Write an entry the moment a decision is made; compile into README "Design decisions" at the end.
Format: decision / alternatives considered / reasoning / evidence (numbers from ablations or the failure table — fill in later).

---

## 2026-09-29 — Data source: CFPB complaint narratives archive
- Alternatives: Amazon Reviews 2023, AFCA determinations, UK FOS, SEC 10-K, InsuranceQA
- Reasoning: public domain; frozen archive → reproducible eval; structured fields + free text in one table
- Evidence: —

## 2026-09-29 — SQL layer: DuckDB (read-only) over Parquet
- Alternatives: Snowflake, SQLite
- Reasoning: local, zero-config, columnar for aggregate queries; reviewers can clone and rerun
- Evidence: —

## 2026-10-13 — Agent baseline: single ReAct loop + 2 tools
- Alternatives: router + fixed chain, plan-and-execute, multi-agent
- Reasoning: needs SQL results before deciding what to retrieve; self-correct on SQL errors
- Evidence: — (ablation is stretch)

## 2026-10-15 — Tools: thin self-written wrappers, LangGraph for orchestration only
- Alternatives: LangChain SQLDatabaseToolkit / create_retriever_tool, MCP server
- Reasoning: eval needs truncation flag, errors-as-text, complaint IDs and filter args in the trace
- Evidence: —

## 2026-10-17 — Repo layout: raw → interim → processed → stores
- Alternatives: commit full parquet to repo
- Reasoning: stores are rebuildable from pipeline scripts; raw verified by SHA256; GitHub 100MB file limit
- Evidence: slice (Credit card + Checking or savings, 2025–2026) = 134,734 narrative rows → 51.3 MB zstd parquet; all 299,393 rows → 53.1 MB. Both under GitHub's 100 MB limit.

## 2026-10-18 — SQL table holds all slice rows, with a `has_narrative` flag
- Alternatives: only rows that have a narrative
- Reasoning: narrative rows are ~45% of the slice and a self-selected sample; counting "most complained-about company" on them would be biased. RAG still indexes narrative rows only; both stores join on complaint_id. The flag lets the agent confirm "complaints exist but no narratives" before refusing.
- Evidence: slice = 299,393 rows, 134,734 with narrative; parquet 53.1 MB vs 51.3 MB (size is not a factor)

## 2026-10-18 — Time window 2025-01-01 .. 2026-08-31 (full download range)
- Alternatives: cut at 2026-06-30 so both stores cover the same narrative period
- Reasoning: keep true complaint counts for the full period; handle the narrative gap through test-set rules instead of truncating data
- Consequence: narratives stop at end of July 2026 (Jul partial, Aug = 0). Questions that need narratives must stay on or before 2026-06-30; Jul–Aug 2026 content questions become refusal cases ("complaints exist, no public narratives")
- Evidence: monthly counts in notebooks/00_explore_cfpb.ipynb Findings

## 2026-10-18 — Test-set schema lives in Pydantic code, not a YAML data dictionary
- Alternatives: YAML data dictionary + separate parsing code
- Reasoning: a YAML dictionary can't be enforced and drifts from the data; the eval code has to parse the test set with Pydantic anyway, so one definition avoids two diverging copies. Labelling rules (e.g. not_found questions must read the whole scope, narrative questions dated ≤ 2026-06-30, ratio questions state denominator and decimals) become validators that fail with a line number. Every field is tagged with its reader; `agent_view()` exposes only `question` and `context_turns` to prevent answer leakage.
- Evidence: 5 candidate questions pass the validator; gold answers checked against DuckDB

## 2026-10-28 — Pipeline: full rebuild in Python + DuckDB, no incremental load, no dbt
- Alternatives: incremental load partitioned by date_received; dbt project
- Reasoning: the source is a frozen archive — 13 monthly files split by date received, no duplicate IDs across files, no new files coming. Incremental logic would add a failure mode with no business reason. The whole pipeline is the equivalent of one model, so dbt adds setup without benefit. If the data kept updating, I'd partition by date_received and dedupe on complaint_id when merging.
- Evidence: 0 duplicate complaint_ids across the 13 files; full rebuild 22.7 s

## 2026-10-28 — Explicit schema contract: read every column as text, rename by fixed map, cast with TRY_CAST
- Alternatives: automatic type inference; pass through unknown columns
- Reasoning: inference samples rows and can silently corrupt IDs or ZIP codes with leading zeros. TRY_CAST turns failures into NULLs that the checks then report. The column map is a contract shared by the SQL tool's whitelist and the vector store's metadata, so an upstream column change fails the build and lists the added and missing columns.
- Evidence: —

## 2026-10-28 — Data quality: 8 assertions, then write-audit-publish with an atomic swap
- Alternatives: build report only; stop at the first failed check; write outputs directly
- Reasoning: each check is a query returning the number of violating rows (0 = pass), same idea as a dbt test. All checks run before reporting, and any failure means nothing is written. Outputs go to temp files and replace the published files with an atomic rename, so a failed build leaves the last good version in place. Expected row counts are hard-coded because the data is frozen, so the checks double as regression tests.
- Evidence: deliberately corrupting the data showed that row-count checks miss flag errors, so `has_narrative` and `date_received_key` are checked row by row

## 2026-10-28 — Counts only via SQL; narratives only as evidence; narrative text excluded from DuckDB
- Alternatives: let the agent count from retrieved narratives; keep narrative text in the SQL table
- Reasoning: narratives are unverified consumer accounts present on ~45% of complaints, so "how many" must be computed over all rows in SQL. The SQL store has no narrative column. This is not physical isolation (the parquet still has the text and DuckDB can read it with `read_parquet`), so the real guard is the query boundary layer banning table functions, plus disabling external file access on the agent's connection; the build connection is separate.
- Evidence: redaction also deletes numbers and cuts words (see 2026-10-31), so counts taken from narratives would be unreliable even on the ~45%

## 2026-10-31 — Narrative cleaning: profile redaction traces first, store only cleaned text
- Alternatives: hand-write regexes for known placeholders; keep both raw and cleaned text; a clean=True/False switch
- Reasoning: profiling (generalise suspicious tokens into shapes, rank by document frequency, slice by month, drill down with `--expand`) shows the placeholders actually present instead of guessing. Raw text can always be rebuilt from data/raw, and the switch doesn't change any of the questions the project must answer, so it's stretch. Rules: dates → `[DATE]` (exposed year kept as `[DATE] 2025`), other X runs → `[REDACTED]`, a space inserted where placeholders touch letters, digits or other placeholders (needed so BM25 tokenisation doesn't glue word fragments to placeholders), amounts kept, paragraphs kept. Pure function; None in, None out.
- Evidence: 78% of narratives contain `XXXX`; it also deletes numbers (`XXXX-night`) and cuts words (`contacXXXX`). Of ~210k date-like tokens, 98.9% have month/day exactly `XX/XX/`, and leading X runs are only 2 or 6 long (never 3–5), so 6 = a 4-char redaction + `XX`. `year>` / `scrub>` appear only in the year slot, and `scrub>` drops sharply after 2025-10 (likely an upstream tool change). After cleaning: 0 residual `XX` / `year>` / `scrub>` / literal `\n`, 0 non-idempotent rows; the 161 remaining shapes are all intentionally kept. 27 unit tests.

## 2026-11-01 — No ninth pipeline check for cleaning residue
- Alternatives: add an assertion "no `XX` / `year>` / `scrub>` / literal `\n` left after cleaning"
- Reasoning: cleaning is already covered by unit tests on real fragments and by re-running the profile after cleaning; the extra check would only guard against future regressions, which isn't needed for a frozen archive
- Evidence: post-clean profile residual = 0

## 2026-11-01 — RAG tool: exact-search fallback for narrow metadata filters
- Decision: the RAG tool first counts chunks passing the `where` filter (`n_eligible`) and logs it to the tool output and trace. At or below a threshold, it ranks those chunks by exact distance in numpy instead of querying the HNSW index. Threshold TBD after build_index.py, based on embedding-fetch latency on real data.
- Alternatives: rely on Chroma's filtered HNSW query alone; raise `ef_search`
- Reasoning: many test questions use narrow filters (one company / month / state). Chroma's docs say filtered queries only consider matching records, but don't document recall under narrow filters. A silent miss makes the agent answer "nothing found" and the eval would blame retrieval quality for a tool-level miss. Exact search over a small set is cheap and correct by construction. One trial at `ef_search=500` still returned 3/5 (setting not confirmed applied), so tuning gives no guarantee.
- Evidence: experiments/chroma_filter_test.py, chromadb 1.5.9, random 384-dim vectors, n_results=10, ground truth = brute force over the matching set. Fewer matches than n_results → returns only the matches, no error. 5 matches at 100 / 10k / 100k records, random placement → 5/5. 100k records, 5 matches placed far from the query (constructed worst case), 5 seeds → 3–4/5 returned. 50 far matches → 10 returned, 9 in the exact top 10. 500 far matches → 10/10. Real-data miss rate to be measured after build_index.py.
- Eval rule: hits returned < min(n_eligible, n_results) → tool-level miss, not "retrieval miss" in the failure taxonomy. Re-run if the chromadb version changes.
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

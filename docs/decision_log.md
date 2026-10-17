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

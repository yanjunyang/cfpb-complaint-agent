# CFPB Complaint Analysis Agent

An agent that answers questions about 299,393 US bank complaints. It counts with SQL, finds examples with semantic search over 134,734 consumer narratives, and cites the complaint IDs behind its answers. The main work in this repo is the evaluation: a frozen 91-question test set, graders written in code, and experiments whose rules were fixed before they ran.

## Results

Passed questions in each of three runs, `gpt-6.1-terra` at low reasoning effort:

| Test set | Tuning | Blind | p95 latency (blind) | Cost per question (blind) |
|---|---|---|---|---|
| Layer 1: counts, percentages, refusals (45 questions) | 23, 23, 23 of 23 | 21, 22, 22 of 22 | 10–11 s | $0.002 |
| Layer 2: narrative search and two-tool questions (46 questions) | 20, 22, 19 of 23 | 23, 23, 23 of 23 | 16–17 s | $0.007 |

- **The layer-2 blind score is on the easy side.** Two questions that were already known to fail were kept in the tuning set for failure analysis. Over all 46 questions the agent passed 43, 45 and 42.
- **Layer 1 was measured before the search tool was added.** Both layers will be rerun on the final agent.

**What fails.** The 8 failures in the layer-2 tuning runs have two causes, four each:
- The agent named a company from memory instead of confirming it in the data. Asked about the company that operates Zelle, it gave the right count but never searched the narratives that link the two.
- It had the right complaint in its search results and cited a similar one that did not meet the question.

**Two experiments**, each with its prediction and decision rule written down first:

| Question | Result |
|---|---|
| Does listing the valid column values in the SQL tool description help? | Success did not change. Without the list, each question cost about twice as much, because the shorter prompt fell below the provider's caching threshold. |
| Does hybrid search (BM25 + vector) find more relevant complaints than vector search alone? | Cannot tell. At recall@10, hybrid won 3 questions, lost 1 and tied 6; the rule asked for at least 6 wins and no losses, or 8 wins and 1 loss. |

## The problem

The intended user is a complaints analyst at a regulator or dispute body who compares many banks. Some of their questions are a single query. Others need steps that depend on each other:

> How many complaints were filed against the company behind Cash App?

No company in the table is called Cash App. The agent has to find the name in the narratives (Block, Inc.) and then count under it. Other questions run the other way: rank companies first, then find an example for each. A fixed pipeline would need a branch for every such pattern, so this is one ReAct loop that picks its next step from the last result.

## How it works

```
question ─► LLM loop (LangGraph) ─┬─► SQL tool ──► DuckDB: every complaint, no narrative text
                                  ├─► search tool ► Chroma: narratives, filtered by company, product, date, ...
                                  └─► structured answer: claims with cited IDs, a number, or a refusal
```

- **Numbers come only from SQL.** Narratives are redacted and cover about 45% of complaints, so counting them would mislead.
- **The SQL tool is restricted:** read-only connection, no file access, one `SELECT` per call, a row limit and a timeout.
- **Search is exact up to 10,000 text chunks,** because Chroma's approximate index can silently miss results under narrow filters.
- **An unknown company name returns an error, not an empty result,** so a wrong name is not mistaken for "no complaints".

## How it is evaluated

- **Split before tuning.** Related questions stay on the same side. On the blind set I read only how many questions passed, never which one failed. One slip: the first layer-1 blind run also printed the category of its single failure; the runner now has a `--blind` mode that hides it.
- **Graded by code, from the trace.** A number must equal a cell in a SQL result, so arithmetic done by the LLM fails even when it is right. A cited complaint must have been retrieved and be labelled relevant.
- **Every failure gets one category,** such as wrong tool, missing filter or retrieval miss, so it points to a fix.
- **Labels.** I labelled 560 pooled complaints by hand. For five later questions an LLM pre-labelled 146 more, and I decided the 22 it was unsure about. The search experiment also uses labels for one question that came mostly from two LLMs agreeing. LLMs drafted most questions and reference SQL; for the 34 layer-1 counts and percentages, a second query written without shared code gave the same answers.

The questions, labels and change log are in [`testset/`](testset/README.md); traces and reports of the main runs are in [`runs/`](runs/).

## Run it

Needs [uv](https://docs.astral.sh/uv/) and an OpenAI API key.

```bash
uv sync
cp .env.example .env                                   # add OPENAI_API_KEY; set LANGSMITH_TRACING=false if unused

bash src/complaint_agent/pipeline/download_raw.sh      # 13 archive files from the CFPB
git diff --exit-code data/raw/SHA256SUMS               # no output = same files as used here
uv run python -m complaint_agent.pipeline.build_tables
uv run python -m complaint_agent.pipeline.build_index  # embeds locally, about 30 minutes

uv run pytest
uv run python -m complaint_agent.eval.runner run --ids C-004 C-098 --repeats 1 --label smoke
```

## Status

Working and evaluated offline; not deployed. Next: evaluation regression tests in CI, an allow-list for SQL tables and columns, and the final rerun of both layers.

Data: [CFPB Consumer Complaint Database narratives archive](https://www.consumerfinance.gov/foia-requests/foia-electronic-reading-room/cfpb-consumer-complaint-database-narratives-archive/), public domain, credit cards and checking or savings accounts, January 2025 to August 2026. Narratives are consumers' own unverified accounts.

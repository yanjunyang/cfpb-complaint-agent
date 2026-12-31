# CFPB Complaint Analysis Agent

An AI agent that answers questions about 299,393 complaints US consumers made about their banks. It counts with SQL, finds examples by searching what consumers wrote, and cites the complaints it relies on.

**The focus is on measuring whether it is right.** There are 91 test questions, graded automatically and split in two: 46 for improving the agent (**tuning**) and 45 used only for scoring (**blind**).

- **Score:** every question was run three times, and no run failed more than one of the 45 blind questions. The tuning questions include harder ones, and some still fail.
- **Cost and speed:** under one cent per question, and usually under 20 seconds.

## What it is asked

The data comes from the [public complaint archive](https://www.consumerfinance.gov/foia-requests/foia-electronic-reading-room/cfpb-consumer-complaint-database-narratives-archive/) of the Consumer Financial Protection Bureau (CFPB), the US agency that takes complaints about financial companies. It covers credit cards and bank accounts from January 2025 to August 2026. Every complaint has fields such as company, state, date and category. About 45% also have a **narrative**: the consumer's own description of what happened.

| Question type | Example (shortened) | Questions |
|---|---|---|
| **Number:** compute it with SQL | "What percentage of all 2025 complaints were about credit cards?" | 34 |
| **Example:** find narratives that match a situation, or say there are none | "Did any Discover customer say the item they received was counterfeit? Give two examples." | 27 |
| **Combined:** SQL and narrative search together | "How many 2025 complaints were filed against the company behind Cash App?" | 15 |
| **Refusal:** say that the data cannot answer | "How many mortgage complaints did Wells Fargo receive in 2025?" (there are no mortgages in this data) | 15 |

The Cash App question shows why this is an agent and not a fixed sequence of steps. No company in the data has that name. The agent has to find in the narratives that the company is Block, Inc., and only then count.

## Results

The 91 questions come in two parts: 45 that need only SQL, and 46 that also involve the narratives. On the blind questions I see only how many passed, not which ones, so the agent cannot be adjusted to fit them. The three numbers are the three runs; they differ because the model's answers vary.

| | Tuning questions passed | Blind questions passed |
|---|---|---|
| Part 1: number questions and most refusals (SQL only) | 23, 23, 23 of 23 | 21, 22, 22 of 22 |
| Part 2: example and combined questions, other refusals | 20, 22, 19 of 23 | 23, 23, 23 of 23 |

- **Part 2's blind questions are the easier ones,** because two questions known to fail were kept for tuning. Tuning and blind together, the three runs passed 43, 45 and 42 of the 46.
- **Part 1 was measured before narrative search was added.** Both parts will be rerun on the final agent.

**What still fails.** Half of the 8 failures in part 2's tuning runs came from naming a company from memory without confirming it in the data. The other half cited a similar complaint when the right one was in the search results.

**What two experiments showed:**
- Telling the agent which values each column can hold did not change how many questions passed, but it halved the cost, because the longer prompt qualifies for the provider's caching discount.
- Adding keyword search to search by meaning found more of the relevant complaints on 3 questions, fewer on 1, and the same on 6. That is too close to call under the rule I had set.

[How the grading works, who wrote the labels, and the experiments in detail](docs/evaluation.md)

## How it works

```mermaid
flowchart LR
    Q[Question] --> A["Agent<br/>max 8 calls"]
    A <--> S["SQL<br/>read-only"]
    A <--> R["RAG narrative search<br/>exact filters"]
    A -->|submit| F["Answer<br/>schema-checked"]
    F -.->|invalid · retry| A
    A -.->|8 calls| X[Stop]
    F --> G["Graded in code<br/>no LLM judge"]
```

The agent is a LangGraph loop around OpenAI's `gpt-6.1-terra`, which picks each next step from the last result. SQL runs on the complaint fields in DuckDB, and retrieval (RAG) searches the narratives in Chroma. Every number has to come from SQL.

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

GitHub runs the unit tests on every push. The agent itself is checked on my machine: before a push that changes it, a hook reruns 44 tuning questions and stops the push if something broke (enable it with `git config core.hooksPath .githooks`).

This is an offline project; it is not deployed. Code is under the [MIT license](LICENSE). The data is in the public domain; narratives are unverified accounts.

# How the agent is evaluated

Details behind the results in the [README](../README.md), which explains the data, the four question types and the split into tuning and blind questions. In the code and in [`testset/`](../testset/README.md), parts 1 and 2 are called layer 1 and layer 2.

## Grading

Grading is done by code, not by another AI model. It reads the final answer and a log of every step the agent took.

- **Number questions:** the number must match the correct one and must appear in a SQL result. If the model did the arithmetic itself, the answer fails even when it is right, because nobody can check how it got there.
- **Example questions:** the agent must cite enough complaints that were labelled as matching the question, and it must have found them in its own search.
- **Combined questions:** the steps in between are checked too, such as whether the company was really found in the data.
- **Refusals:** the agent must mark the answer as a refusal and not give a number as the answer.

Every failed answer gets one cause, such as "wrong tool" or "relevant complaint not found", so it is clear what to fix.

## Questions and labels

AI models drafted most questions and the SQL for the correct answers; I decided which to keep. For the 34 number questions, a second query written separately gave the same answers. To decide which complaints match an example question, I read and labelled 560 of them by hand. For five questions added later, an AI model labelled 146 more, and I decided the 22 it was unsure about. In the keyword-search experiment, most labels for one more question came from two AI models that agreed.

Related questions, such as two that search the same complaints, always go to the same side of the split, so that improving the agent on one does not give away the other. Twelve questions are follow-ups that only make sense with the earlier conversation.

**One slip.** The first blind run of part 1 also printed the cause of its single failure. The evaluation script now has a `--blind` option that hides this.

## Time and cost

Measured on the blind questions with `gpt-6.1-terra` at low reasoning effort. p95 is the time within which about 95% of questions finish.

| | p95 time per question | Cost per question |
|---|---|---|
| Part 1 | 10–11 s | $0.002 |
| Part 2 | 16–17 s | $0.007 |

## Failures

The 8 failures in the part 2 tuning runs have two causes, four each:

- **It relied on memory instead of the data.** Asked about the company that operates the payment service Zelle, the agent named the company and counted its complaints correctly, but never searched the narratives to confirm the link. That counts as a failure, because nothing in the data backs the answer.
- **It cited the wrong example.** The right complaint was in its search results, but it cited a similar one that did not fit the question.

## Experiments

For each one, I wrote down the expected result and the rule for deciding before running it.

**1. Should the agent be told which values each column can hold?** The description of the SQL tool lists them, for example every product and complaint category. Removing the list did not change how many questions passed, but each question cost about twice as much: the shorter prompt no longer qualified for the provider's discount on repeated text. The list stays.

**2. Does adding keyword search find more of the relevant complaints?** The agent searches by meaning (vector search). I compared that with a hybrid that also matches exact words (BM25), on the 10 questions with enough complaints to tell them apart. For each question I checked which method had more of the relevant complaints in its top 10 results. The hybrid was better on 3, worse on 1 and equal on 6. My rule required at least 6 better and none worse, or 8 better and 1 worse, so this test cannot tell them apart. The agent uses vector search, as decided before the test.

## Search

The agent first narrows the narratives by company, product or date, then ranks them by meaning. Up to 10,000 pieces of text it compares every one, because the vector database's faster approximate search sometimes missed results under narrow filters.

## Where the records are

- [`testset/`](../testset/README.md): questions, labels and a log of every change to them.
- [`runs/`](../runs/): logs and reports of the main runs.

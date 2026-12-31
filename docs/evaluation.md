# How the agent is evaluated

The agent answers questions about bank complaints, using SQL to count and a search tool to read what consumers wrote (their *narratives*). This page explains how I check its answers; the [README](../README.md) has the short version.

## One question, start to finish

> How many 2025 checking or savings complaints were filed against the company behind Cash App?

No company in the data is called Cash App. A good answer takes two steps: search the narratives to find that these complaints are filed under Block, Inc., then count Block's complaints with SQL. The correct number is 3,575.

Every query, search and result goes into a log. Grading code then reads the log and the final answer. This question passes only if the number is 3,575, that number appears in a SQL result, and a complaint against Block appears in the agent's search results. Knowing the company from memory is not enough: the data has to confirm it.

No AI model takes part in the grading, so the same answer always gets the same grade.

## What counts as a pass

There are 91 questions of four types:

| Type | Passes when | Questions |
|---|---|---|
| **Number** | The number is correct and appears in a SQL result. If the model did the arithmetic itself, it fails even when right, because nobody can check how it got there. | 34 |
| **Example** | It cites as many matching complaints as the question asks for, all found by its own search. If none exist, it says so. | 27 |
| **Combined** | Both steps are right, and the link between them comes from the data, as in the Cash App question. | 15 |
| **Refusal** | It marks the answer as a refusal and does not give a number instead. | 15 |

Each failed answer is given one cause, such as "wrong tool" or "matching complaint not found", which shows what to fix.

## Where the correct answers come from

**Numbers** come from SQL queries on a fixed copy of the data. For the 34 number questions, a second query, written separately, gave the same results.

**Matching complaints** had to be decided by reading. Where a question covers few complaints, I read them all. Where it covers hundreds, I read the top 20 results from each of three search methods, and anything outside those counts as not matching. That came to 560 complaints, labelled by hand.

**AI models helped in some places.** They drafted most questions and SQL queries, and I decided which to keep. For five questions added later, an AI model labelled 146 complaints and I decided the 22 it was unsure about; on 53 complaints I had already labelled, it agreed with me every time. For one question in the keyword experiment below, most labels come from two AI models that agreed.

## Keeping the score honest

Scoring the agent on the same questions I used to improve it would mean little. So 46 questions are for improving it (*tuning*) and 45 are only for scoring (*blind*). On the blind ones I see how many passed, not which. Closely related questions always go to the same side.

The model's answers vary, so every question is run three times and all three results are reported. A difference no bigger than that variation is not treated as an improvement.

One slip: the first blind run also printed the cause of its single failure. The script now has a `--blind` option that hides this.

## What still fails

The tuning questions that need narratives had 8 failures over three runs, with two causes, four each.

**Relying on memory.** Asked about the company that operates the payment service Zelle, the agent named it and counted its complaints correctly, but never searched the narratives to confirm the link. Nothing in the data backs that answer, so it fails.

**Citing the wrong example.** The right complaint was in the search results, but the agent cited a similar one that did not fit the question.

## Catching a change that breaks something

A one-line change to the agent's instructions can break questions it used to answer, and nothing crashes when that happens. So before a change to the agent is pushed to GitHub, a script on my machine reruns 44 of the tuning questions and stops the push if the agent got clearly worse. This is called a *regression check*. It takes about 7 minutes and $0.18.

**Why one wrong answer does not stop the push.** The same agent can answer a question correctly now and get it wrong a minute later. When I tested the check with a change that only added a comment, 2 of the 44 questions failed: in one the agent mistyped a complaint number, and in the other the grading code misread a correct answer. Both passed when asked again. So a question that fails is asked up to two more times, and the push stops only in two cases:

- **The same question fails three times in a row.** That question is broken, not unlucky.
- **Six or more questions fail in the first round.** An unchanged agent usually fails one or two, so six means something broke widely.

**It catches a real mistake.** When I first added narrative search, the agent's instructions still said that the complaints table was its only source, and it refused questions it could have answered. I put those old instructions back to test the check: 18 of the 44 questions failed, and the push was stopped.

**What it misses.** I estimated this by simulation, using how often each question had failed before, so the numbers are rough. An unchanged agent is stopped about 3% of the time. A question that always fails is always caught. A question that starts failing half the time is missed about 85% of the time, because it rarely fails three times in a row. Passing therefore means "nothing broke outright", not "nothing got worse". To compare two versions properly, I run the full set three times.

**Three other choices:**

- **Only tuning questions are used.** If a blind question could stop a push, I would end up changing the agent until it passed, and it would no longer be blind.
- **Two tuning questions are left out,** because the current agent fails them most of the time anyway: the Zelle question above, and one about a bank holding U.S. Treasury checks.
- **If the check cannot finish, that is not a pass.** Without a network connection or an API key, it says that it did not run and stops the push.

## Two experiments

For both, I wrote down my prediction and the rule for deciding before running them.

**Should the agent be told which values each column can hold?** The SQL tool's description lists them, such as every product and complaint category. Without the list, just as many questions passed, but each cost about twice as much, because the shorter prompt no longer qualified for the provider's discount on repeated text. The list stays.

**Would adding keyword search find more matching complaints?** The agent searches by meaning, so "fake" can match "counterfeit". I compared that with a mix of meaning and exact keywords (*hybrid search*) on 10 questions, counting the matching complaints in each method's top 10 results. The hybrid found more on 3 questions, fewer on 1, and the same number on 6. My rule needed at least 6 wins with no losses, or 8 wins with 1 loss, because anything closer could easily be chance. So this test cannot tell the two apart, and the agent keeps searching by meaning, as planned.

## Time and cost

Measured on the blind questions with OpenAI's `gpt-6.1-terra` at low reasoning effort.

| Questions | 95% finish within | Cost per question |
|---|---|---|
| SQL only | 10–11 s | $0.002 |
| Also using narratives | 16–17 s | $0.007 |

## Where to look in the repo

The questions, labels and a log of every change to them are in [`testset/`](../testset/README.md), and the logs and reports of the main runs are in [`runs/`](../runs/). There, the 45 SQL-only questions are called layer 1 and the 46 that involve narratives layer 2.

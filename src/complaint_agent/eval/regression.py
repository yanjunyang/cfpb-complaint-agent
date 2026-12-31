"""Evaluation regression check: did a change break questions the agent used to pass?

    uv run python -m complaint_agent.eval.regression

Runs on this machine only (it needs stores/ and an API key). .githooks/pre-push calls it before a push
that touches the agent; it can also be run by hand. Questions are run and graded by eval/runner.py.

Rule:
  * Every question runs once. One that fails runs again, up to two more times.
  * REGRESSION if any question fails three times in a row, or if FIRST_ROUND_LIMIT or more fail in the
    first round (then nothing is rerun).
  * One failure alone is not a regression: the model's answers vary between runs of the same agent.
  * An exception (no API key, no network, a missing store, a crash) means the check DID NOT RUN. That is
    never a pass. Hitting the LLM-call cap is the agent's own failure and counts as a failed question.

Tuning questions only. Changing the agent until a blind question stops blocking the push would be tuning
on the blind set.

Results go to runs/regression/, which is not in git. Exit codes: 0 passed, 3 regression, 4 did not run.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from complaint_agent.eval import runner
from complaint_agent.eval.testset_schema import load

ROOT = Path(__file__).resolve().parents[3]
SPLITS = [ROOT / "testset" / f"split_layer{n}.json" for n in (1, 2)]
OUT = ROOT / "runs" / "regression"

# Tuning questions the unchanged agent already fails most of the time, so a failure says nothing about a
# change: C-101 (complaints against the company that runs Zelle) failed 6 of 6 runs, C-081 (Chase holding
# a Treasury or IRS check) 4 of 6.
EXCLUDED = frozenset({"C-081", "C-101"})

ATTEMPTS = 3
FIRST_ROUND_LIMIT = 6

PASSED, REGRESSION, DID_NOT_RUN = 0, 3, 4       # not 1 or 2: Python and uv use those for their own errors


class DidNotRun(Exception):
    """The check could not be completed, so it says nothing about the agent."""


def question_ids() -> list[str]:
    tuning = [qid for path in SPLITS for qid in json.loads(path.read_text())["tuning"]]
    return [qid for qid in tuning if qid not in EXCLUDED]


class StopOnError:
    """The agent, except that a question that raised stops the check instead of being graded as a wrong
    answer. Also prints progress, because a full check takes minutes."""

    def __init__(self, agent: Any):
        self._agent = agent
        self.done = 0
        self.total = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._agent, name)

    def start_round(self, total: int) -> None:
        self.done, self.total = 0, total

    def invoke(self, **kwargs) -> dict[str, Any]:
        qid = kwargs.get("qid")
        record = self._agent.invoke(**kwargs)
        error = record["run_error"]
        if error and not error.startswith("max_iterations reached"):
            raise DidNotRun(f"{qid or 'the warm-up question'} stopped with an error: {error}")
        if qid:
            self.done += 1
            print(f"  {self.done}/{self.total} {qid}", flush=True)
        return record


@dataclass
class Result:
    regressed: list[str]                          # failed every attempt
    first_round_failures: list[str]
    attempts: dict[str, list[dict[str, Any]]]     # qid -> graded rows, in order
    run_dirs: list[Path] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return bool(self.regressed) or len(self.first_round_failures) >= FIRST_ROUND_LIMIT


def check(agent: Any, questions: list[Any], prices: dict[str, Any], *, out_root: Path = OUT,
          stamp: str | None = None, **run_options: Any) -> Result:
    """Run the questions, rerun the failures, apply the rule. Raises DidNotRun."""
    stamp = stamp or datetime.now().strftime("%Y%m%d-%H%M%S")
    agent = StopOnError(agent)
    by_id = {q.id: q for q in questions}
    attempts: dict[str, list[dict[str, Any]]] = {}
    run_dirs: list[Path] = []
    first_failures: list[str] = []
    failing = list(questions)
    for n in range(1, ATTEMPTS + 1):
        print(f"Round {n}: {len(failing)} question(s)", flush=True)
        agent.start_round(len(failing))
        [run_dir] = runner.run_eval(agent, failing, repeats=1, label=f"round{n}", out_root=out_root,
                                    base_stamp=stamp, warmup=n == 1, **run_options)
        run_dirs.append(run_dir)
        rows = runner.grade_run(run_dir, by_id, prices)["rows"]
        for row in rows:
            attempts.setdefault(row["qid"], []).append(row)
        failing = [by_id[row["qid"]] for row in rows if not row["passed"]]
        if n == 1:
            first_failures = [q.id for q in failing]
            if len(first_failures) >= FIRST_ROUND_LIMIT:
                return Result([], first_failures, attempts, run_dirs)
        if not failing:
            break
    return Result([q.id for q in failing], first_failures, attempts, run_dirs)


def summary(result: Result, questions: list[Any]) -> str:
    text = {q.id: q.question for q in questions}
    rows = [row for tries in result.attempts.values() for row in tries]
    n, failed = len(result.attempts), len(result.first_round_failures)
    out = [f"First round: {n - failed}/{n} passed."]
    if len(result.run_dirs) > 1:
        out[0] += f" Reran the {failed} that failed:"
    for qid in result.first_round_failures:
        first, *reruns = ["passed" if r["passed"] else f"failed ({r['failure_subtype']})" for r in result.attempts[qid]]
        out += [f"  {qid}: {first}" + "".join(f", rerun {i} {r}" for i, r in enumerate(reruns, 1)), f"    {text[qid]}"]
    seconds = sum(r["wall_ms"] or 0 for r in rows) / 1000
    out.append(f"{len(rows)} question runs, {seconds / 60:.1f} min, "
               f"${sum(r['cost_usd'] or 0 for r in rows):.2f}. Logs: {result.run_dirs[0].parent}")
    if result.regressed:
        out.append(f"REGRESSION: failed {ATTEMPTS} times in a row: {', '.join(result.regressed)}.")
    elif result.blocked:
        out.append(f"REGRESSION: {failed} questions failed in the first round (limit {FIRST_ROUND_LIMIT}).")
    else:
        out.append("PASSED: nothing broke outright. Small drops in quality can still go unnoticed.")
    return "\n".join(out)


def load_agent() -> Any:
    """The default agent. Checks first what would otherwise look like wrong answers."""
    from complaint_agent.agent.agent import cfpb_Agent        # also loads .env
    from complaint_agent.pipeline.build_index import CHROMA_PATH, EXPECTED_CHUNKS
    if not os.environ.get("OPENAI_API_KEY"):
        raise DidNotRun("OPENAI_API_KEY is not set (.env)")
    if not CHROMA_PATH.is_dir():                              # Chroma would create an empty index here
        raise DidNotRun(f"{CHROMA_PATH} is missing; build it with complaint_agent.pipeline.build_index")
    agent = cfpb_Agent()
    if agent.chroma_col.count() != EXPECTED_CHUNKS:
        raise DidNotRun(f"the search index is incomplete: {agent.chroma_col.count():,} of {EXPECTED_CHUNKS:,} chunks")
    return agent


def main() -> int:
    try:
        from complaint_agent.agent.agent import STORE
        questions = runner.select_questions(load(runner.QUESTIONS), question_ids())
        prices = json.loads(runner.PRICES.read_text())
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        result = check(load_agent(), questions, prices, stamp=stamp,
                       questions_path=runner.QUESTIONS, store_path=STORE)
        text = summary(result, questions)
        (OUT / f"{stamp}-summary.txt").write_text(text + "\n")
    except KeyboardInterrupt:
        print("\nDID NOT RUN: interrupted. This is not a pass.", file=sys.stderr)
        return DID_NOT_RUN
    except Exception as e:                                    # any failure of the check itself: not a pass
        reason = str(e) if isinstance(e, DidNotRun) else f"{type(e).__name__}: {e}"
        print(f"\nDID NOT RUN: {reason}\nThis is not a pass.", file=sys.stderr)
        return DID_NOT_RUN
    print("\n" + text)
    return REGRESSION if result.blocked else PASSED


if __name__ == "__main__":
    sys.exit(main())

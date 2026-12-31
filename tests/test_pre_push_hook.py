"""Tests for .githooks/pre-push: real pushes to a throwaway remote, with a stand-in for `uv`."""
import os
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".githooks" / "pre-push"
AGENT = "src/complaint_agent/agent/agent.py"


class Repo:
    def __init__(self, root: Path):
        self.dir, self.calls, self.bin = root / "work", root / "calls", root / "bin"
        self.bin.mkdir()
        # git sets GIT_* variables inside its own hooks; drop them so these commands stay in the test repo
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env |= {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "GIT_CONFIG_GLOBAL": os.devnull,
                     "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                     "GIT_COMMITTER_EMAIL": "t@t"}
        subprocess.run(["git", "init", "-q", "--bare", str(root / "remote.git")], check=True, env=self.env)
        subprocess.run(["git", "init", "-q", str(self.dir)], check=True, env=self.env)
        self.git("checkout", "-q", "-b", "main")
        self.git("remote", "add", "origin", str(root / "remote.git"))
        self.commit("README.md", AGENT)
        self.git("push", "-q", "origin", "main")
        self.git("config", "core.hooksPath", str(HOOK.parent))
        self.check_exits(0)

    def git(self, *args, ok=True):
        done = subprocess.run(["git", *args], cwd=self.dir, env=self.env, capture_output=True, text=True)
        assert not ok or done.returncode == 0, done.stderr
        return done

    def write(self, name):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a") as f:
            f.write("x\n")

    def commit(self, *names):
        for name in names:
            self.write(name)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "c")

    def check_exits(self, code):
        """Replace `uv` with a script that records the call and exits with this code."""
        (self.bin / "uv").write_text(f'#!/bin/sh\necho "$@" >> "{self.calls}"\nexit {code}\n')
        (self.bin / "uv").chmod(0o755)

    def push(self, *args):
        done = self.git("push", "origin", *(args or ("main",)), ok=False)
        return done.returncode == 0, done.stdout + done.stderr

    @property
    def checked(self):
        return self.calls.exists()


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path)


@pytest.mark.parametrize("name, checked", [
    ("README.md", False),
    ("src/complaint_agent/eval/grade_content.py", False),
    (AGENT, True),
    ("src/complaint_agent/eval/trace_schema.py", True),       # looks like evaluation, but the model reads it
    ("src/complaint_agent/tools/new_tool.py", True),          # a new file is checked by default
    ("uv.lock", True),
])
def test_which_files_need_the_check(repo, name, checked):
    repo.commit(name)
    pushed, _ = repo.push()
    assert pushed and repo.checked is checked


def test_every_commit_in_the_push_counts(repo):
    repo.commit(AGENT)
    repo.commit("README.md")                                  # the last commit alone would be skipped
    assert repo.push()[0] and repo.checked


def test_a_new_branch_is_compared_with_main(repo):
    repo.git("checkout", "-q", "-b", "docs")
    repo.commit("README.md")
    assert repo.push("docs")[0] and not repo.checked
    repo.git("checkout", "-q", "-b", "agent")
    repo.commit(AGENT)
    assert repo.push("agent")[0] and repo.checked


@pytest.mark.parametrize("code, message", [(3, "REGRESSION"), (4, "DID NOT RUN"), (1, "DID NOT RUN")])
def test_anything_but_a_pass_stops_the_push(repo, code, message):
    repo.commit(AGENT)
    repo.check_exits(code)
    pushed, output = repo.push()
    assert not pushed and message in output


def test_uncommitted_agent_changes_are_reported(repo):
    repo.commit(AGENT)
    assert "WARNING" not in repo.push()[1]
    repo.commit(AGENT)
    repo.write(AGENT)
    pushed, output = repo.push()
    assert pushed and "WARNING: the files being tested are not the ones being pushed" in output


def test_dry_run_runs_the_check_and_deleting_a_branch_does_not(repo):
    repo.commit(AGENT)
    assert repo.push("--dry-run", "main")[0] and repo.checked
    repo.push()
    repo.git("push", "-q", "--no-verify", "origin", "main:old")
    repo.calls.unlink()
    assert repo.push("--delete", "old")[0] and not repo.checked

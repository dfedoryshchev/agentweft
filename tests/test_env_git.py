"""the suite on a machine whose person has a git config of their own: a
hooks path with a hook that fails, signing with no key, autocrlf and another
default branch. the repos a test sets up are the test's, so the suite runs
the same there as on a machine with no config at all."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# a test that commits with git's own hooks on, and one that commits with
# signing left to the config
SET_UP = [
    "tests/test_run_worktree.py::test_without_the_flag_nothing_changes",
    "tests/test_brief.py::"
    "test_a_flow_with_the_brief_off_starts_each_step_from_the_handoff",
]


def a_hostile_config(tmp_path):
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    hook = hooks / "pre-commit"
    hook.write_text("#!/bin/sh\necho the person's hook ran >&2\nexit 1\n",
                    encoding="utf-8")
    hook.chmod(0o755)
    config = tmp_path / "gitconfig"
    config.write_text("[core]\n\tautocrlf = true\n\thooksPath = "
                      + hooks.as_posix() + "\n[init]\n\tdefaultBranch = trunk"
                      "\n[commit]\n\tgpgsign = true\n", encoding="utf-8")
    return config


def test_a_test_s_own_repo_ignores_the_person_s_hostile_global_git_config(
        tmp_path):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=str(a_hostile_config(tmp_path)))
    env.pop("GIT_CONFIG_NOSYSTEM", None)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p",
                        "no:cacheprovider", "--basetemp",
                        str(tmp_path / "base")] + SET_UP,
                       cwd=str(ROOT), env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace",
                       timeout=300)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]

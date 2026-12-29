"""agentweft's own git is started without the provider credentials the run
holds: a place's git config can name commands of its own (a filter driver, a
textconv, a credential helper), and git runs them with the environment it
was started with."""
import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.bench import history
from agentweft.evals import harness
from agentweft.guardrails import fence, owngit, shellwrite, snapshot, worktree
from agentweft.guardrails.gates import redfirst_gate
from agentweft.runner import brief, commits, fan, manifest, summary

DECOYS = {"ANTHROPIC_API_KEY": "decoy-key", "ANTHROPIC_AUTH_TOKEN":
          "decoy-token", "CLAUDE_CODE_OAUTH_TOKEN": "decoy-oauth",
          "API_KEY": "decoy-api", "AWS_SECRET_ACCESS_KEY": "decoy-aws",
          "OPENAI_API_KEY": "decoy-openai", "CODEX_API_KEY": "decoy-codex",
          "AGENTWEFT_KEY_FILE": "decoy-key-file"}

CALLS = {
    "commits": lambda p: commits._git(p, "status", "--porcelain"),
    "summary": lambda p: summary._git(p, "status", "--porcelain"),
    "manifest": lambda p: manifest._git(p, "status", "--porcelain"),
    "snapshot": lambda p: snapshot._git(p, "status", "--porcelain"),
    "fence": lambda p: fence._git(p, "status", "--porcelain"),
    "worktree": lambda p: worktree._git(p, "status", "--porcelain"),
    "fan": lambda p: fan._listed(p),
    "brief": lambda p: brief.ignored(p, "a.txt"),
    "history": lambda p: history.git("-C", str(p), "status", "--porcelain"),
    "harness": lambda p: harness.committed(p),
    "redfirst": lambda p: redfirst_gate.py_files(p),
    "shellwrite": lambda p: shellwrite.ignored(p, "a.txt"),
    "shellwrite-many": lambda p: shellwrite.ignored_of(p, ["a.txt"]),
}


@pytest.fixture(autouse=True)
def decoys(monkeypatch):
    for name, value in DECOYS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PLAIN_VALUE", "kept")
    for name in [n for n in os.environ if n.startswith("GIT_CONFIG_")]:
        monkeypatch.delenv(name)


def spy(monkeypatch):
    """-> the environment of every child started through subprocess.run,
    each still run for real."""
    seen, real = [], subprocess.run

    def run(argv, *a, **kw):
        seen.append((list(argv), kw.get("env", os.environ)))
        return real(argv, *a, **kw)

    monkeypatch.setattr(subprocess, "run", run)
    return seen


def place(tmp_path):
    where = tmp_path / "place"
    where.mkdir()
    subprocess.run(["git", "init", "-q", str(where)], check=True)
    (where / "a.txt").write_text("hi\n")
    return where


def held(env):
    names = {k.upper() for k in env}
    return not names & set(DECOYS) and env.get("PLAIN_VALUE") == "kept"


@pytest.mark.parametrize("name", sorted(CALLS))
def test_agentweft_s_own_git_sees_no_credential(tmp_path, monkeypatch, name):
    where = place(tmp_path)
    seen = spy(monkeypatch)
    CALLS[name](where)
    gits = [(argv, env) for argv, env in seen if argv[:1] == ["git"]]
    assert gits, name
    leaked = [sorted(set(DECOYS) & {k.upper() for k in env})
              for _, env in gits if not held(env)]
    assert leaked == [], name


def test_the_hook_listing_before_every_git_sees_no_credential(tmp_path,
                                                             monkeypatch):
    where = place(tmp_path)
    seen = spy(monkeypatch)
    owngit.argv("-C", str(where), "status")
    assert seen and all(held(env) for _, env in seen)


BY_PATH = ("import importlib.util, json, sys\n"
           "spec = importlib.util.spec_from_file_location('owngit',"
           " sys.argv[1])\n"
           "m = importlib.util.module_from_spec(spec)\n"
           "spec.loader.exec_module(m)\n"
           "print(json.dumps(sorted(m.env())))\n")


def by_path_env(extra=None):
    env = dict(os.environ, **(extra or {}))
    r = subprocess.run([sys.executable, "-I", "-c", BY_PATH, owngit.__file__],
                       capture_output=True, encoding="utf-8", timeout=60,
                       env=env)
    assert r.returncode == 0, r.stderr
    return {n.upper() for n in json.loads(r.stdout)}


def test_owngit_loaded_by_its_path_outside_the_package_strips_the_credentials():
    names = by_path_env()
    assert "PLAIN_VALUE" in names
    assert sorted(names & set(DECOYS)) == []


def test_owngit_loaded_by_its_path_strips_every_credential_the_run_names():
    from agentweft.guardrails.gates import base

    every = {n: "decoy" for n in base.credentials()}
    every.update({p + "X": "decoy" for p in base.CREDENTIAL_PREFIXES})
    assert sorted(by_path_env(every) & {n.upper() for n in every}) == []


@pytest.mark.skipif(os.name == "nt", reason="git for windows runs a filter "
                    "driver through its own sh, where this quoting differs")
def test_a_filter_driver_the_place_names_sees_no_credential(tmp_path):
    where = place(tmp_path)
    record = tmp_path / "filter.env"
    script = tmp_path / "rec.py"
    script.write_text("import os, sys\n"
                      "open(sys.argv[1], 'w').write('\\n'.join(os.environ))\n"
                      "sys.stdout.write(sys.stdin.read())\n")
    (where / ".gitattributes").write_text("*.txt filter=rec\n")
    subprocess.run(["git", "-C", str(where), "config", "filter.rec.clean",
                    "'" + sys.executable + "' '" + str(script) + "' '"
                    + str(record) + "'"], check=True)
    code, _, err = commits._git(where, "add", "-A")
    assert code == 0, err
    names = {n.upper() for n in record.read_text().split("\n")}
    assert "PLAIN_VALUE" in names
    assert sorted(names & set(DECOYS)) == []


GIT_LIST = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.quotepath",
            "GIT_CONFIG_VALUE_0": "false"}


def test_owngit_loaded_by_its_path_keeps_git_s_own_config_list_whole():
    names = by_path_env(GIT_LIST)
    assert sorted(set(GIT_LIST) - names) == []


def test_the_shell_write_check_reads_ignores_under_git_s_own_config_list(
        tmp_path, monkeypatch):
    where = place(tmp_path)
    (where / ".gitignore").write_text("a.txt\n")
    for name, value in GIT_LIST.items():
        monkeypatch.setenv(name, value)
    assert shellwrite.ignored(where, "a.txt") is True
    assert shellwrite.ignored_of(where, ["a.txt", "b.txt"]) == {"a.txt"}


@pytest.mark.skipif(sys.platform == "win32", reason="needs an exec bit")
@pytest.mark.parametrize("first", ["", "."])
def test_agentweft_s_own_git_is_never_one_the_place_holds(tmp_path,
                                                          monkeypatch, first):
    """a relative entry in PATH, or an empty one, names a folder by the
    current one, which is often the place."""
    import subprocess

    from agentweft.guardrails import owngit

    mark = tmp_path / "ran"
    place = tmp_path / "place"
    place.mkdir()
    (place / "git").write_text("#!/bin/sh\necho ran > '" + str(mark)
                               + "'\n", encoding="utf-8")
    (place / "git").chmod(0o755)
    monkeypatch.chdir(place)
    monkeypatch.setenv("PATH", first + os.pathsep + os.environ["PATH"])
    subprocess.run(owngit.argv("-C", str(place), "status"), env=owngit.env(),
                   capture_output=True, timeout=30)
    assert not mark.exists()

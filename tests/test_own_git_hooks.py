"""agentweft's own git runs none of the hooks a place's config declares
(`hook.<name>.command` + `hook.<name>.event`, git 2.54 and later), which a
`core.hooksPath` pointed at nothing does not stop."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import owngit, worktree

WHO = ["-c", "user.name=t", "-c", "user.email=t",
       "-c", "commit.gpgsign=false"]


def git(place, *args):
    r = subprocess.run(["git", "-C", str(place)] + list(args),
                       capture_output=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return r.stdout


def a_repo(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    git(place, "init", "-q")
    git(place, *WHO, "commit", "-q", "--allow-empty", "-m", "start")
    return place


def hook(place, name, event, marker, config=None):
    command = "echo fired >> '" + Path(marker).as_posix() + "'"
    where = ["config"] if config is None else ["config", "-f", str(config)]
    git(place, *where, "hook." + name + ".event", event)
    git(place, *where, "hook." + name + ".command", command)


def fires(place, marker, *args):
    """the same git command, started the way agentweft started it before
    (hooks path at the null device): skip when this git runs no hook a
    config declares, so a pass below is never a git too old to have them."""
    subprocess.run(["git", "-c", "core.fsmonitor=false",
                    "-c", "core.hooksPath=" + os.devnull, "-C", str(place)]
                   + list(args), capture_output=True)
    if not Path(marker).exists():
        pytest.skip("this git runs no hook declared in config")
    Path(marker).unlink()


def own(place, *args):
    return subprocess.run(owngit.argv("-C", str(place), *args),
                          capture_output=True, encoding="utf-8",
                          errors="replace")


COMMIT = WHO + ["commit", "-q", "--allow-empty", "--no-verify", "-m", "x"]


def test_a_hook_in_the_place_s_config_does_not_run_on_a_commit(tmp_path):
    place = a_repo(tmp_path)
    marker = tmp_path / "marker"
    hook(place, "x", "post-commit", marker)
    fires(place, marker, *COMMIT)
    r = own(place, *COMMIT)
    assert r.returncode == 0, r.stderr
    assert not marker.exists()


def test_a_hook_reached_through_an_include_does_not_run(tmp_path):
    place = a_repo(tmp_path)
    marker = tmp_path / "marker"
    hook(place, "x", "post-commit", marker, config=place / ".git" / "more")
    git(place, "config", "include.path", "more")
    fires(place, marker, *COMMIT)
    assert own(place, *COMMIT).returncode == 0
    assert not marker.exists()


@pytest.mark.skipif(sys.platform != "win32",
                    reason="a backslash only separates paths on windows")
def test_an_include_spelled_with_backslashes_is_read(tmp_path):
    place = a_repo(tmp_path)
    marker = tmp_path / "marker"
    more = tmp_path / "elsewhere" / "more"
    more.parent.mkdir()
    hook(place, "x", "post-commit", marker, config=more)
    git(place, "config", "include.path", str(more).replace("/", "\\"))
    fires(place, marker, *COMMIT)
    assert own(place, *COMMIT).returncode == 0
    assert not marker.exists()


def test_a_hook_with_a_non_ascii_name_in_a_non_ascii_file_does_not_run(
        tmp_path):
    place = a_repo(tmp_path)
    marker = tmp_path / "marker"
    accented = "caf" + chr(0xe9)
    more = tmp_path / accented / ("m" + chr(0xe1) + "s")
    more.parent.mkdir()
    hook(place, accented, "post-commit", marker, config=more)
    git(place, "config", "include.path", more.as_posix())
    fires(place, marker, *COMMIT)
    assert own(place, *COMMIT).returncode == 0
    assert not marker.exists()


def test_names_differing_only_in_case_are_each_switched_off(tmp_path):
    place = a_repo(tmp_path)
    marker = tmp_path / "marker"
    hook(place, "Ab", "post-commit", marker)
    hook(place, "ab", "post-commit", tmp_path / "second")
    fires(place, marker, *COMMIT)
    (tmp_path / "second").unlink()
    assert own(place, *COMMIT).returncode == 0
    assert not marker.exists() and not (tmp_path / "second").exists()


def test_a_hook_included_only_on_the_current_branch_does_not_run(tmp_path):
    place = a_repo(tmp_path)
    marker = tmp_path / "marker"
    git(place, "branch", "other")
    git(place, "checkout", "-q", "-b", "side")
    hook(place, "x", "post-checkout", marker, config=place / ".git" / "more")
    git(place, "config", "includeIf.onbranch:side.path", "more")
    fires(place, marker, "checkout", "-q", "other")
    git(place, "checkout", "-q", "side")
    if marker.exists():
        marker.unlink()
    assert own(place, "checkout", "-q", "other").returncode == 0
    assert not marker.exists()


def test_the_replay_checkout_runs_no_hook_the_repo_s_config_declares(
        tmp_path):
    place = a_repo(tmp_path)
    marker = tmp_path / "marker"
    hook(place, "x", "post-checkout", marker)
    sha = git(place, "rev-parse", "HEAD").strip()
    fires(place, marker, "worktree", "add", "--detach",
          str(tmp_path / "control"), sha)
    with worktree.temporary(place, sha) as tree:
        assert tree.is_dir()
    assert not marker.exists()


def test_a_run_s_own_checkout_runs_no_hook_the_repo_s_config_declares(
        tmp_path):
    place = a_repo(tmp_path)
    marker = tmp_path / "marker"
    hook(place, "x", "post-checkout", marker)
    sha = git(place, "rev-parse", "HEAD").strip()
    fires(place, marker, "worktree", "add", "--detach",
          str(tmp_path / "control"), sha)
    inside, _, _ = worktree.for_run(place, tmp_path / "run", sha)
    assert inside.is_dir()
    assert not marker.exists()


def test_enabled_true_written_in_the_config_does_not_switch_it_back_on(
        tmp_path):
    place = a_repo(tmp_path)
    marker = tmp_path / "marker"
    hook(place, "x", "post-commit", marker)
    git(place, "config", "hook.x.enabled", "true")
    fires(place, marker, *COMMIT)
    assert own(place, *COMMIT).returncode == 0
    assert not marker.exists()


def test_a_hook_in_the_person_s_global_config_does_not_run(tmp_path,
                                                          monkeypatch):
    place = a_repo(tmp_path)
    marker = tmp_path / "marker"
    glob = tmp_path / "global"
    hook(place, "g", "post-commit", marker, config=glob)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(glob))
    fires(place, marker, *COMMIT)
    assert own(place, *COMMIT).returncode == 0
    assert not marker.exists()


def not_utf8(place, marker):
    with open(place / ".git" / "config", "ab") as f:
        f.write(b'[hook "caf\xe9"]\n\tevent = post-commit\n\tcommand = echo '
                b"fired >> '" + Path(marker).as_posix().encode() + b"'\n")


def posix(monkeypatch, encoding):
    """argv as a posix python whose filesystem encoding is `encoding` builds
    it -> the bytes that python's subprocess hands git for each argument."""
    monkeypatch.setattr(owngit, "SPELLS_BYTES", True, raising=False)
    monkeypatch.setattr(owngit, "CHECKS_LENGTH", False, raising=False)
    real = os.fsdecode
    monkeypatch.setattr(os, "fsdecode", lambda b: real(b) if isinstance(
        b, str) else b.decode(encoding, "surrogateescape"))
    return lambda s: s.encode(encoding, "surrogateescape")


def test_a_hook_name_that_is_not_utf8_is_spelled_where_argv_takes_bytes(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path)
    not_utf8(place, tmp_path / "marker")
    posix(monkeypatch, "utf-8")
    got = owngit.argv("-C", str(place), "status")
    assert "hook.caf" + chr(0xdce9) + ".enabled=false" in got


def test_a_hook_name_reaches_git_as_the_config_s_bytes_in_a_latin1_locale(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path)
    with open(place / ".git" / "config", "ab") as f:
        f.write(b'[hook "caf\xc3\xa9"]\n\tcommand = true\n'
                b'[hook "\xc3\xa9\xff"]\n\tcommand = true\n')
    fsencode = posix(monkeypatch, "latin-1")
    got = [fsencode(a) for a in owngit.argv("-C", str(place), "status")]
    assert b"hook.caf\xc3\xa9.enabled=false" in got
    assert b"hook.\xc3\xa9\xff.enabled=false" in got


def test_a_hook_name_that_is_not_utf8_refuses_where_argv_cannot_carry_it(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path)
    not_utf8(place, tmp_path / "marker")
    monkeypatch.setattr(owngit, "SPELLS_BYTES", False, raising=False)
    with pytest.raises(owngit.Refused, match="not utf-8"):
        owngit.argv("-C", str(place), "status")


@pytest.mark.skipif(sys.platform == "win32",
                    reason="a windows command line cannot carry the bytes")
def test_a_hook_name_that_is_not_utf8_does_not_run(tmp_path):
    place = a_repo(tmp_path)
    marker = tmp_path / "marker"
    not_utf8(place, marker)
    fires(place, marker, *COMMIT)
    assert own(place, *COMMIT).returncode == 0
    assert not marker.exists()


def many_hooks(place, count):
    with open(place / ".git" / "config", "a", encoding="utf-8") as f:
        f.write("".join('[hook "h%05d"]\n\tcommand = true\n' % i
                        for i in range(count)))


def one_hook(place, name):
    with open(place / ".git" / "config", "a", encoding="utf-8") as f:
        f.write('[hook "' + name.replace('"', '\\"')
                + '"]\n\tcommand = true\n')


def test_more_hooks_than_a_command_line_holds_refuses_naming_the_count(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path)
    many_hooks(place, 3000)
    monkeypatch.setattr(owngit, "CHECKS_LENGTH", True, raising=False)
    with pytest.raises(owngit.Refused, match="3000"):
        owngit.argv("-C", str(place), "status")


def test_where_argv_has_no_short_line_limit_many_hooks_are_all_switched_off(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path)
    many_hooks(place, 3000)
    posix(monkeypatch, "utf-8")
    got = owngit.argv("-C", str(place), "status")
    assert "hook.h00000.enabled=false" in got
    assert "hook.h02999.enabled=false" in got


def test_a_name_whose_quoting_doubles_its_length_refuses_rather_than_spawn(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path)
    one_hook(place, '"' * 16300)
    monkeypatch.setattr(owngit, "CHECKS_LENGTH", True, raising=False)
    with pytest.raises(owngit.Refused, match="32767"):
        owngit.argv("-C", str(place), "status")


LONGEST_GIT = "g" * 129 + " " + "g" * 130


def relaunched(got):
    """-> the command line a launcher that re-runs git under a full path of
    260 characters hands windows for `got`."""
    return subprocess.list2cmdline([LONGEST_GIT] + got[1:])


def a_place_with_one_hook(tmp_path, dirname, name):
    place = tmp_path / dirname
    place.mkdir()
    git(place, "init", "-q")
    one_hook(place, name)
    return place


def test_a_line_a_launcher_cannot_restart_refuses_and_one_short_of_it_passes(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path)
    monkeypatch.setattr(owngit, "CHECKS_LENGTH", True, raising=False)
    bare = len(relaunched(owngit.argv("-C", str(place), "status")))
    room = 32766 - bare - len(" -c hook..enabled=false")
    at = a_place_with_one_hook(tmp_path, "plac2", "a" * (room + 1))
    with pytest.raises(owngit.Refused, match="32767"):
        owngit.argv("-C", str(at), "status")
    under = a_place_with_one_hook(tmp_path, "plac3", "a" * room)
    assert len(relaunched(owngit.argv("-C", str(under), "status"))) == 32766


def test_a_line_well_under_the_limit_spawns_through_any_git_on_path(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path)
    monkeypatch.setattr(owngit, "CHECKS_LENGTH", True, raising=False)
    one_hook(place, "a" * 30000)
    got = owngit.argv("-C", str(place), "status")
    assert subprocess.run(got, capture_output=True).returncode == 0


def test_a_config_git_cannot_read_refuses_the_call(tmp_path):
    place = a_repo(tmp_path)
    with open(place / ".git" / "config", "a", encoding="utf-8") as f:
        f.write("[broken\n")
    with pytest.raises(owngit.Refused):
        owngit.argv("-C", str(place), "status")
    with pytest.raises(ValueError, match="config"):
        worktree._git(place, "status")


def test_a_hook_name_a_command_line_switch_cannot_spell_refuses_the_call(
        tmp_path):
    place = a_repo(tmp_path)
    hook(place, "a=b", "post-commit", tmp_path / "marker")
    with pytest.raises(owngit.Refused, match="hook.a=b"):
        owngit.argv("-C", str(place), *COMMIT)


def test_a_place_with_no_hook_keys_gets_no_extra_switch(tmp_path):
    place = a_repo(tmp_path)
    got = owngit.argv("-C", str(place), "status")
    assert Path(got[0]).stem == "git"
    assert got[1:] == list(owngit.OFF) + ["-C", str(place), "status"]


def test_the_switches_sit_before_the_caller_s_own(tmp_path):
    place = a_repo(tmp_path)
    hook(place, "x", "post-commit", tmp_path / "marker")
    got = owngit.argv("-C", str(place), "-c", "hook.x.enabled=true", "status")
    assert got.index("hook.x.enabled=false") < got.index(
        "hook.x.enabled=true")

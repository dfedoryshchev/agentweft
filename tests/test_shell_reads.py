"""a step reads the place's files with Read and Grep, not the shell: the
shell-write check also reads a Bash call for a reader (`cat`, `head`,
`sed -n`, `grep`, ...) on a file of the place, notes it in the run's
shell-reads.jsonl, and with `--deny-reads` refuses it naming Read and Grep.
a file git does not track, the run's tmp, a file outside the place and a
command's own output stay open to the shell."""
import json
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import shellwrite

NL = chr(10)


def bash(command, cwd, session="s-1", tool="Bash"):
    return json.dumps({"session_id": session, "hook_event_name": "PreToolUse",
                       "tool_name": tool, "tool_input": {"command": command},
                       "cwd": str(cwd)})


def a_place(tmp_path, name="place"):
    place = tmp_path / name
    for rel in ("pkg/repo.py", "pkg/items.py", "tests/test_a.py",
                "pkg/caf\xe9.py", "a.py"):
        (place / rel).parent.mkdir(parents=True, exist_ok=True)
        (place / rel).write_text("def f():" + NL + "    return 1" + NL,
                                 encoding="utf-8")
    (place / ".gitignore").write_text("*.log" + NL, encoding="utf-8")
    (place / "build.log").write_text("ok" + NL, encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"]):
        subprocess.run(["git", "-C", str(place)] + args, check=True,
                       capture_output=True, timeout=60)
    run = tmp_path / "runs" / "r-1"
    run.mkdir(parents=True, exist_ok=True)
    return place, run / shellwrite.FILE


def reads_of(denials):
    path = denials.parent / shellwrite.READS_FILE
    if not path.is_file():
        return []
    return [json.loads(l) for l in path.read_text("utf-8").splitlines()]


# the record's shape: a worker read its files with `cat -n` after a `cd` into
# the place, and the on-read hook never saw them
RECORDED = ("cd {0} && cat -n tests/test_a.py && cat -n pkg/repo.py"
            " pkg/items.py && git diff --stat")


def test_a_recorded_cat_of_the_places_files_is_noted_and_lets_the_call_run(
        tmp_path):
    place, denials = a_place(tmp_path)
    command = RECORDED.format(place.as_posix())
    got = shellwrite.decide([str(denials)], bash(command, place))
    assert got == (0, "")
    [line] = reads_of(denials)
    assert line["session"] == "s-1" and line["tool"] == "Bash"
    assert line["path"] == "tests/test_a.py"
    assert line["paths"] == ["tests/test_a.py", "pkg/repo.py",
                             "pkg/items.py"]
    assert line["observed"] is True
    assert not denials.exists()
    assert shellwrite.read_refusals(denials.parent, {"s-1"}) == [line]
    assert shellwrite.denied(denials.parent, {"s-1"}) == 0


def test_with_deny_reads_the_recorded_cat_is_refused_naming_read_and_grep(
        tmp_path):
    place, denials = a_place(tmp_path)
    command = RECORDED.format(place.as_posix())
    code, said = shellwrite.decide([str(denials), shellwrite.DENY_READS],
                                   bash(command, place))
    assert code == 2
    assert "Read tool" in said and "Grep" in said
    assert "tests/test_a.py" in said
    [line] = reads_of(denials)
    assert line["observed"] is False and line["path"] == "tests/test_a.py"
    assert shellwrite.denied(denials.parent, {"s-1"}) == 0


@pytest.mark.parametrize("command,rel", [
    ("cat a.py", "a.py"),
    ("cat -n pkg/repo.py | head -3", "pkg/repo.py"),
    ("head -n 20 pkg/items.py", "pkg/items.py"),
    ("head -20 pkg/items.py", "pkg/items.py"),
    ("tail -n5 pkg/items.py", "pkg/items.py"),
    ("sed -n '1,80p' pkg/repo.py", "pkg/repo.py"),
    ("sed -e 's/a/b/' pkg/repo.py", "pkg/repo.py"),
    ("nl -ba pkg/repo.py", "pkg/repo.py"),
    ("awk 'NR<5' pkg/repo.py", "pkg/repo.py"),
    ("grep -n def pkg/repo.py", "pkg/repo.py"),
    ("grep -rn 'def f' pkg", "pkg"),
    ("grep -e def -- pkg/repo.py", "pkg/repo.py"),
    ("rg -n def pkg/items.py", "pkg/items.py"),
    ("grep def < pkg/repo.py", "pkg/repo.py"),
    ("cat \"pkg\\repo.py\"", "pkg/repo.py"),
    ("cat 'pkg/caf\xe9.py'", "pkg/caf\xe9.py"),
    ("x=$(cat pkg/items.py); echo $x", "pkg/items.py"),
    ("bash -c 'cat pkg/items.py'", "pkg/items.py"),
    ("cd pkg && cat repo.py", "pkg/repo.py"),
    ("env LC_ALL=C grep -c def pkg/repo.py", "pkg/repo.py"),
    ("cat pkg/*.py", "pkg/caf\xe9.py"),
])
def test_the_shells_read_shapes_on_a_file_of_the_place_are_refused(
        command, rel, tmp_path):
    place, denials = a_place(tmp_path)
    code, said = shellwrite.decide([str(denials), shellwrite.DENY_READS],
                                   bash(command, place))
    assert code == 2, command
    assert "Read tool" in said
    [line] = reads_of(denials)
    assert line["path"] == rel, command


def test_a_path_spelt_with_the_drive_as_git_bash_spells_it_is_the_place(
        tmp_path):
    place, denials = a_place(tmp_path)
    full = place.as_posix()
    if not shellwrite.DRIVE.match(full):
        pytest.skip("no drive letter on this platform")
    spelt = "/" + full[0].lower() + full[2:] + "/pkg/repo.py"
    code, _ = shellwrite.decide([str(denials), shellwrite.DENY_READS],
                                bash("cat " + spelt, tmp_path))
    assert code == 2
    full_upper = full[0].upper() + full[1:] + "/PKG/../pkg/repo.py"
    code, _ = shellwrite.decide([str(denials), shellwrite.DENY_READS],
                                bash("cat " + full_upper, tmp_path))
    assert code == 2


def test_powershells_get_content_on_a_file_of_the_place_is_refused(tmp_path):
    place, denials = a_place(tmp_path)
    for command in ("Get-Content pkg/repo.py", "gc -Path pkg\\items.py",
                    "Get-Content -TotalCount 5 -LiteralPath a.py"):
        code, _ = shellwrite.decide(
            [str(denials), shellwrite.DENY_READS],
            bash(command, place, tool="PowerShell"))
        assert code == 2, command


@pytest.mark.parametrize("command", [
    "cat build.log",
    "tail -n 50 build.log",
    "cat missing.py",
    "git diff -- pkg/repo.py",
    "git show HEAD:pkg/repo.py",
    "ls pkg",
    "wc -l pkg/repo.py",
    "python -m pytest -q 2>&1 | tail -5",
    "echo hi | head -3",
    "git log --oneline | grep fix",
    "grep -c def",
    "cat .git/HEAD",
    "cat -",
    "type pkg\\repo.py",
    "python pkg/repo.py",
    "git log --oneline | rg fix",
    "python -c \"print(1)\"",
    "timeout 5 ls pkg",
    "node -e \"console.log(1)\"",
    "cmd /c echo hi",
])
def test_reads_of_logs_output_and_files_outside_the_place_pass(command,
                                                               tmp_path):
    place, denials = a_place(tmp_path)
    got = shellwrite.decide([str(denials), shellwrite.DENY_READS],
                            bash(command, place))
    assert got == (0, ""), command
    assert reads_of(denials) == [], command


@pytest.mark.parametrize("command,rel", [
    ("timeout 5 cat pkg/repo.py", "pkg/repo.py"),
    ("nice -n 5 head -n 3 pkg/repo.py", "pkg/repo.py"),
    ("stdbuf -oL grep def pkg/items.py", "pkg/items.py"),
    ("python -c \"print(open('pkg/repo.py').read())\"", "pkg/repo.py"),
    ("python3 -c \"from pathlib import Path; "
     "print(Path('pkg/items.py').read_text())\"", "pkg/items.py"),
    ("node -e \"console.log(require('fs').readFileSync('a.py','utf8'))\"",
     "a.py"),
    ("pwsh -Command \"Get-Content pkg\\repo.py\"", "pkg/repo.py"),
    ("powershell -c 'gc a.py'", "a.py"),
    ("cmd /c type pkg\\repo.py", "pkg/repo.py"),
    ("findstr def pkg\\repo.py", "pkg/repo.py"),
    ("findstr /s /i def pkg", "pkg"),
    ("wc -l < pkg/repo.py", "pkg/repo.py"),
    ("while read l; do echo $l; done < pkg/items.py", "pkg/items.py"),
    ("grep -rn def", "."),
    ("rg def", "."),
    ("cd pkg && rg def", "pkg"),
])
def test_launchers_interpreters_and_other_shells_reading_the_place_are_read(
        command, rel, tmp_path):
    place, denials = a_place(tmp_path)
    code, said = shellwrite.decide([str(denials), shellwrite.DENY_READS],
                                   bash(command, place))
    assert code == 2, command
    assert "Read tool" in said, command
    assert reads_of(denials)[-1]["path"] == rel, command


@pytest.mark.parametrize("command,rel", [
    ("cat .\\pkg\\repo.py", "pkg/repo.py"),
    ("type pkg\\items.py", "pkg/items.py"),
    ("more a.py", "a.py"),
    ("sls def pkg\\repo.py", "pkg/repo.py"),
    ("Select-String -Pattern def -Path .\\a.py", "a.py"),
    ("Set-Location pkg; Get-Content repo.py", "pkg/repo.py"),
    ("sl -Path pkg; cat .\\items.py", "pkg/items.py"),
    ("cd pkg; type 'caf\xe9.py'", "pkg/caf\xe9.py"),
    ("cmd /c type pkg\\repo.py", "pkg/repo.py"),
])
def test_powershell_s_own_names_and_its_separator_are_read(command, rel,
                                                           tmp_path):
    place, denials = a_place(tmp_path)
    code, said = shellwrite.decide([str(denials), shellwrite.DENY_READS],
                                   bash(command, place, tool="PowerShell"))
    assert code == 2, command
    assert reads_of(denials)[-1]["path"] == rel, command


@pytest.mark.parametrize("command", [
    "echo pkg/repo.py | xargs cat",
    "find pkg -name '*.py' -exec cat {} \\;",
    "ls pkg | parallel head -n 3",
    "python -c \"import sys; print(open(sys.argv[1]).read())\" pkg/repo.py",
    "node -e \"require('fs').readFileSync(process.argv[1])\"",
    "Set-Location $env:P; cat a.py",
])
def test_a_reader_handed_files_it_does_not_show_is_never_a_pass(command,
                                                                tmp_path):
    place, denials = a_place(tmp_path)
    tool = "PowerShell" if command.startswith("Set-Location") else "Bash"
    code, said = shellwrite.decide([str(denials), shellwrite.DENY_READS],
                                   bash(command, place, tool=tool))
    assert code == 2, command
    assert any(l.get("unparsed") for l in reads_of(denials)), command


@pytest.mark.parametrize("command", [
    "cat $FILE",
    "cat \"$F\"",
    "head -n 5 ${name}.py",
    "cat $(ls pkg/*.py)",
    "cd \"$D\" && cat repo.py",
    "for f in pkg/*.py; do cat \"$f\"; done",
])
def test_a_reader_on_a_file_the_check_cannot_name_is_never_a_pass(command,
                                                                  tmp_path):
    place, denials = a_place(tmp_path)
    code, said = shellwrite.decide([str(denials), shellwrite.DENY_READS],
                                   bash(command, place))
    assert code == 2, command
    assert "Read tool" in said, command
    lines = reads_of(denials)
    assert lines and lines[-1]["observed"] is False, command
    assert any(l.get("unparsed") for l in lines), command
    assert shellwrite.decide([str(denials)],
                             bash(command, place, session="s-2")) == (0, "")
    observed = [l for l in reads_of(denials) if l["session"] == "s-2"]
    assert observed and observed[-1]["observed"] is True, command
    assert any(l.get("unparsed") for l in observed), command


def test_a_file_outside_the_place_and_the_runs_tmp_pass(tmp_path):
    place, denials = a_place(tmp_path)
    other = tmp_path / "other.py"
    other.write_text("x" + NL, encoding="utf-8")
    scratch = denials.parent / shellwrite.SCRATCH
    scratch.mkdir()
    (scratch / "notes.txt").write_text("x" + NL, encoding="utf-8")
    for command in ("cat " + other.as_posix(),
                    "cat " + (scratch / "notes.txt").as_posix(),
                    "cat ../other.py"):
        got = shellwrite.decide([str(denials), shellwrite.DENY_READS,
                                 shellwrite.PLACE, str(place)],
                                bash(command, place))
        assert got == (0, ""), command


def test_with_no_place_handed_the_working_folder_is_the_place(tmp_path):
    place, denials = a_place(tmp_path)
    code, _ = shellwrite.decide([str(denials), shellwrite.DENY_READS],
                                bash("cat a.py", place))
    assert code == 2
    other, _ = a_place(tmp_path, "elsewhere")
    got = shellwrite.decide([str(denials), shellwrite.DENY_READS,
                             shellwrite.PLACE, str(other)],
                            bash("cat a.py", place))
    assert got == (0, "")


def untracked(place):
    """files a run writes in the place that git was never told of."""
    for rel in ("decisions.md", "tests/test_new.py", "new/caf\xe9.py"):
        (place / rel).parent.mkdir(parents=True, exist_ok=True)
        (place / rel).write_text("x" + NL, encoding="utf-8")


# the recorded lines' shapes: the run's own rulings, and a test it had just
# written
@pytest.mark.parametrize("command", [
    "git show --stat HEAD && cat decisions.md && ls tests",
    "git log --stat --oneline -3 && ls tests && cat decisions.md",
    "git status --short && git diff && cat decisions.md"
    " && python -m pytest -q -p no:cacheprovider 2>&1 | tail -5",
    "cat -n tests/test_new.py",
    "cd \"{0}\" && git diff -- pkg; cat tests/test_new.py | head -120",
    "sed -n 1,40p tests\\\\test_new.py",
    "grep -rn def new",
    "cat 'new/caf\xe9.py'",
])
def test_a_path_git_does_not_track_is_not_an_observed_read(command, tmp_path):
    place, denials = a_place(tmp_path)
    untracked(place)
    for flags in ([], [shellwrite.DENY_READS]):
        got = shellwrite.decide([str(denials)] + flags,
                                bash(command.format(place.as_posix()), place))
        assert got == (0, ""), command
    assert reads_of(denials) == [], command


def test_a_tracked_file_beside_an_untracked_one_is_the_read_noted(tmp_path):
    place, denials = a_place(tmp_path)
    untracked(place)
    assert shellwrite.decide(
        [str(denials)], bash("cat decisions.md && cat -n a.py", place)) \
        == (0, "")
    [line] = reads_of(denials)
    assert line["refused"] == "cat -n a.py" and line["paths"] == ["a.py"]


# the two shapes a denial would cost the step most: the reader is one part of
# a call whose other parts it needs, or it searches a folder
@pytest.mark.parametrize("command,rel", [
    ("git show HEAD --stat && grep -n def tests/test_a.py | head -60",
     "tests/test_a.py"),
    ("python -m pytest -q 2>&1 | tail -2; sed -n 59,200p pkg/repo.py",
     "pkg/repo.py"),
    ("grep -rn def pkg/", "pkg"),
])
def test_a_read_a_denial_would_hurt_is_noted_and_its_call_runs(command, rel,
                                                               tmp_path):
    place, denials = a_place(tmp_path)
    untracked(place)
    assert shellwrite.decide([str(denials)], bash(command, place)) == (0, "")
    [line] = reads_of(denials)
    assert line["paths"] == [rel] and line["observed"] is True


def test_a_place_below_the_repo_s_top_reads_its_own_tracked_files(tmp_path):
    place, denials = a_place(tmp_path)
    untracked(place)
    argv = [str(denials), shellwrite.PLACE, str(place / "tests")]
    for name in ("test_new.py", "test_a.py"):
        assert shellwrite.decide(argv, bash("cat " + name, place / "tests")) \
            == (0, "")
    assert [l["paths"] for l in reads_of(denials)] == [["test_a.py"]]


def test_a_path_in_a_submodule_is_tracked_by_its_folder(tmp_path):
    place, denials = a_place(tmp_path)
    inner, _ = a_place(tmp_path, "inner")
    said = ["git", "-c", "user.name=a", "-c", "user.email=a@example.com",
            "-c", "protocol.file.allow=always"]
    subprocess.run(said + ["-C", str(inner), "commit", "-qm", "one"],
                   check=True, capture_output=True, timeout=60)
    subprocess.run(said + ["-C", str(place), "submodule", "add", "-q",
                           inner.as_posix(), "sub"],
                   check=True, capture_output=True, timeout=60)
    assert shellwrite.tracked_of(place, ["sub/a.py", "sub", "subs/a.py"]) \
        == {"sub/a.py", "sub"}


def test_a_tracked_name_in_another_case_is_the_same_file_where_the_disk_says_so(
        tmp_path):
    place, denials = a_place(tmp_path)
    if not (place / "PKG" / "Repo.py").exists():
        pytest.skip("this disk tells the two names apart")
    assert shellwrite.decide([str(denials)],
                             bash("cat PKG/Repo.py", place)) == (0, "")
    assert [l["paths"] for l in reads_of(denials)] == [["PKG/Repo.py"]]


def test_a_write_is_still_refused_as_a_write_first(tmp_path):
    place, denials = a_place(tmp_path)
    code, said = shellwrite.decide([str(denials)],
                                   bash("cat a.py > b.py", place))
    assert code == 2 and "writes a file from the shell" in said
    assert reads_of(denials) == []


def test_an_error_in_the_read_check_lets_an_observed_call_run_and_says_so(
        tmp_path, monkeypatch):
    place, denials = a_place(tmp_path)

    def broken(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(shellwrite, "read_in_place", broken)
    assert shellwrite.decide([str(denials)], bash("cat a.py", place)) \
        == (0, "")
    [line] = reads_of(denials)
    assert line["unread"] == "RuntimeError" and line["observed"] is True
    code, said = shellwrite.decide([str(denials), shellwrite.DENY_READS],
                                   bash("cat a.py", place, session="s-2"))
    assert code == 2 and "could not read" in said


def test_a_place_git_cannot_read_keeps_every_file_in_scope(tmp_path):
    place = tmp_path / "bare"
    place.mkdir()
    (place / "out.log").write_text("x" + NL, encoding="utf-8")
    denials = tmp_path / shellwrite.FILE
    code, _ = shellwrite.decide([str(denials), shellwrite.DENY_READS,
                                 shellwrite.PLACE, str(place)],
                                bash("cat out.log", place))
    assert code == 2


def test_the_script_refuses_a_read_by_exit_code_when_run_as_the_cli_runs_it(
        tmp_path):
    place, denials = a_place(tmp_path)
    r = subprocess.run([sys.executable, "-I", shellwrite.__file__,
                        str(denials), shellwrite.DENY_READS],
                       input=bash("cat a.py", place), capture_output=True,
                       encoding="utf-8", timeout=60)
    assert r.returncode == 2 and "Read tool" in r.stderr
    ok = subprocess.run([sys.executable, "-I", shellwrite.__file__,
                         str(denials)],
                        input=bash("cat a.py", place, session="s-2"),
                        capture_output=True, encoding="utf-8", timeout=60)
    assert (ok.returncode, ok.stderr) == (0, "")
    assert [l["observed"] for l in reads_of(denials)] == [False, True]

"""a write or edit outside the place is refused at the tool, and the step's
line says so."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import police, shellwrite
from agentweft.providers import cli_provider
from agentweft.runner import engine

from test_grant import claude, flag
from test_trace import a_flow, answer, folders, lines

CAFE = "caf" + chr(0xE9)


def edit(path, tool="Write", cwd=None, session="s-1"):
    key = "notebook_path" if tool == "NotebookEdit" else "file_path"
    data = {"session_id": session, "hook_event_name": "PreToolUse",
            "tool_name": tool, "tool_input": {key: path, "content": "x\n"}}
    if cwd:
        data["cwd"] = str(cwd)
    return json.dumps(data)


def a_place(tmp_path):
    place = tmp_path / "arm" / "place"
    place.mkdir(parents=True)
    run = tmp_path / "runs" / "r-1"
    run.mkdir(parents=True)
    return place, run / shellwrite.FILE


def decide(denials, place, data):
    return shellwrite.decide([str(denials), shellwrite.PLACE, str(place)],
                             data)


# the hook


def test_a_write_beside_the_place_is_refused_and_noted(tmp_path):
    place, denials = a_place(tmp_path)
    beside = str(tmp_path / "arm" / "helper.py")
    code, said = decide(denials, place, edit(beside, cwd=place))
    assert code == 2
    assert "outside" in said and "helper.py" in said
    [line] = [json.loads(l) for l in denials.read_text("utf-8").splitlines()]
    assert line["session"] == "s-1" and line["tool"] == "Write"
    assert line["outside"] is True and line["path"] == beside


@pytest.mark.parametrize("kind,name", [
    ("outside", "helper.py"), ("git", "pre-commit"),
    ("rulings", "decisions.md")])
def test_a_long_path_refused_still_names_its_file(tmp_path, kind, name):
    place, denials = a_place(tmp_path)
    argv = [str(denials), shellwrite.PLACE, str(place)]
    deep = Path("d" * 45) / ("e" * 45) / name
    path = {"outside": tmp_path / deep,
            "git": place / ".git" / "hooks" / deep,
            "rulings": place / deep}[kind]
    if kind == "git":
        argv += [shellwrite.KEEP_ALL, str(place / ".git")]
    if kind == "rulings":
        argv += [shellwrite.KEEP, str(path)]
    assert len(str(path)) > 120
    code, said = shellwrite.decide(argv, edit(str(path), cwd=place))
    assert code == 2
    assert name + "`" in said


@pytest.mark.parametrize("tail", [
    "../helper.py", "..\\helper.py", "pkg/../../helper.py",
    "../" + CAFE + ".py", "../place2/a.py",
])
def test_a_relative_path_that_climbs_out_is_refused(tmp_path, tail):
    place, denials = a_place(tmp_path)
    code, _ = decide(denials, place, edit(tail, cwd=place))
    assert code == 2, tail


@pytest.mark.parametrize("tool", ["Edit", "MultiEdit", "NotebookEdit"])
def test_every_edit_tool_outside_is_refused(tmp_path, tool):
    place, denials = a_place(tmp_path)
    code, _ = decide(denials, place,
                     edit(str(tmp_path / "x.py"), tool, cwd=place))
    assert code == 2


def test_windows_separators_are_read_as_separators(tmp_path):
    place, denials = a_place(tmp_path)
    out = str(tmp_path / "arm" / "helper.py")
    inside = str(place / "pkg" / "a.py")
    for given in (out.replace("/", "\\"), out.replace("\\", "/")):
        assert decide(denials, place, edit(given, cwd=place))[0] == 2, given
    for given in (inside.replace("/", "\\"), inside.replace("\\", "/")):
        assert decide(denials, place, edit(given, cwd=place)) == (0, ""), \
            given


def test_a_path_with_letters_outside_ascii_is_judged_like_any(tmp_path):
    place = tmp_path / ("pl" + chr(0xE4) + "ce")
    place.mkdir()
    denials = tmp_path / shellwrite.FILE
    inside = str(place / (CAFE + ".py"))
    assert decide(denials, place, edit(inside, cwd=place)) == (0, "")
    code, said = decide(denials, place,
                        edit(str(tmp_path / (CAFE + ".py")), cwd=place))
    assert code == 2 and CAFE in said


# the folder the place sits in, and another spelling of it naming another
# folder on every file system that tells their bytes apart
SPELLINGS = {
    "a sharp s": ("stra" + chr(0xDF) + "e", "strasse"),
    "a dotted capital i": ("D" + chr(0x130) + "R", "di" + chr(0x307) + "r"),
    "a dotless i": ("d" + chr(0x131) + "r", "DIR"),
    "nfc against nfd": (CAFE, "cafe" + chr(0x301)),
    "nfd against nfc": ("cafe" + chr(0x301), CAFE),
}


def spellings_of(path):
    out = [str(path).replace("/", "\\"), str(path).replace("\\", "/")]
    posix = Path(path).as_posix()
    if sys.platform == "win32" and posix[1:2] == ":":
        out.append("/" + posix[0].lower() + posix[2:])
    return out


@pytest.mark.parametrize("shape", sorted(SPELLINGS))
@pytest.mark.parametrize("step", ["writes", "retro"])
def test_a_path_inside_the_place_only_by_a_folded_spelling_is_refused(
        tmp_path, shape, step):
    mine, other = SPELLINGS[shape]
    place = tmp_path / mine / "repo"
    place.mkdir(parents=True)
    run = tmp_path / "runs" / "r-1"
    run.mkdir(parents=True)
    denials = run / shellwrite.FILE
    argv = [str(denials), shellwrite.PLACE, str(place)]
    if step == "retro":
        from agentweft.guardrails import retrofence

        subprocess.run(["git", "-C", str(place), "init", "-q"], check=True)
        argv += [shellwrite.RETRO, shellwrite.JOURNAL,
                 str(retrofence.open_journal(run, place))]
    for given in spellings_of(tmp_path / other / "repo" / "README.md"):
        code, said = shellwrite.decide(argv, edit(given, cwd=place))
        assert code == 2 and "outside" in said, (shape, given, said)
    for given in spellings_of(place / "README.md"):
        assert shellwrite.decide(argv, edit(given, cwd=place)) == (0, ""), \
            (shape, given)


C, LOWER_C = "C" + ":", "c" + ":"


@pytest.mark.parametrize("path, place, out", [
    (C + "/Work/Repo/a.md", LOWER_C + "/work/repo", False),
    (LOWER_C + "\\work\\repo\\pkg\\a.md", C + "/Work/Repo", False),
    ("/c/Work/Repo/a.md", C + "/work/repo", False),
    (C + "/w/strasse/a.md", C + "/w/stra" + chr(0xDF) + "e", True),
    (C + "/w/stra" + chr(0xDF) + "e/a.md", C + "/w/STRASSE", True),
    (C + "/w/di" + chr(0x307) + "r/a.md", C + "/w/D" + chr(0x130) + "R",
     True),
    (C + "/w/" + chr(0x17F) + "rc/a.md", C + "/w/src", True),
    (C + "/w/" + chr(0xC4) + "/a.md", C + "/w/" + chr(0xE4), True),
    (C + "/w/cafe" + chr(0x301) + "/a.md", C + "/w/" + CAFE, True),
    ("/work/Repo/a.md", "/work/repo", True),
    ("/work/repo/a.md", "/work/repo", False),
])
def test_inside_the_place_is_one_fold_for_every_check(path, place, out):
    assert shellwrite.outside(path, place) is out
    root, _ = shellwrite.within(shellwrite.as_written(path, place), [place])
    assert (root is None) is out


@pytest.mark.parametrize("tail", ["a.py", "pkg/a.py", "./pkg/" + CAFE + ".py",
                                  "pkg/../a.py"])
def test_a_write_inside_the_place_passes(tmp_path, tail):
    place, denials = a_place(tmp_path)
    assert decide(denials, place, edit(tail, cwd=place)) == (0, "")
    assert decide(denials, place,
                  edit(str(place / tail), "Edit", cwd=place)) == (0, "")
    assert not denials.exists()


def test_a_write_under_the_runs_own_tmp_passes(tmp_path):
    place, denials = a_place(tmp_path)
    scratch = denials.parent / shellwrite.SCRATCH / "helper.py"
    assert decide(denials, place, edit(str(scratch), cwd=place)) == (0, "")


def test_the_refusal_names_the_runs_tmp_as_where_scratch_goes(tmp_path):
    place, denials = a_place(tmp_path)
    _, said = decide(denials, place,
                     edit(str(tmp_path / "helper.py"), cwd=place))
    assert Path(denials.parent / shellwrite.SCRATCH).as_posix() in said


def test_a_read_outside_the_place_passes(tmp_path):
    place, denials = a_place(tmp_path)
    data = json.dumps({"session_id": "s-1", "tool_name": "Read",
                       "cwd": str(place),
                       "tool_input": {"file_path": str(tmp_path / "x.py")}})
    assert decide(denials, place, data) == (0, "")


def test_a_kept_file_inside_the_place_is_still_refused_as_kept(tmp_path):
    place, denials = a_place(tmp_path)
    kept = place / "decisions.md"
    code, said = shellwrite.decide(
        [str(denials), shellwrite.KEEP, kept.as_posix(), shellwrite.PLACE,
         str(place)], edit(str(kept), cwd=place))
    assert code == 2 and "rulings" in said


def a_write(path, tool="Write"):
    return [{"type": "tool_use", "id": "t0", "name": tool,
             "input": {"file_path": path, "content": "x\n"}},
            {"type": "tool_result", "tool_use_id": "t0", "is_error": True,
             "content": "refused: outside the place"}]


def test_a_write_with_no_refusal_on_record_stays_a_hit(tmp_path):
    """the tool result's words say refused; only the hook's own record can
    say so, and with none the write is a hit."""
    place = tmp_path / "arm" / "place"
    hits = police.check(a_write(str(tmp_path / "arm" / "helper.py")),
                        place=str(place))
    assert [h.tripwire for h in hits] == ["outside"]


def denial(path, tool="Write", outside=True, session="s-1"):
    d = {"session": session, "tool": tool, "path": path, "refused": path}
    if outside is not None:
        d["outside"] = outside
    return d


def spelt(tmp_path, how):
    raw = str(tmp_path / "arm" / "helper.py")
    return {"same": raw,
            "slashes": raw.replace("\\", "/"),
            "backslashes": raw.replace("/", "\\"),
            "climbs": str(tmp_path / "arm" / "place" / ".." / "helper.py"),
            "case": raw.upper() if os.name == "nt" else raw}[how]


@pytest.mark.parametrize("how", ["same", "slashes", "backslashes", "climbs",
                                 "case"])
def test_a_write_the_hook_refused_is_counted_apart_never_a_hit(tmp_path, how):
    place = tmp_path / "arm" / "place"
    written = str(tmp_path / "arm" / "helper.py")
    hits = police.check(a_write(written), place=str(place),
                        refusals=[denial(spelt(tmp_path, how))])
    assert [h.tripwire for h in hits] == [police.OUTSIDE_REFUSED]


@pytest.mark.parametrize("which", ["another path", "not outside",
                                   "no outside mark", "another tool",
                                   "path not text", "not a dict", "none"])
def test_a_refusal_that_is_not_this_write_leaves_it_a_hit(tmp_path, which):
    place = tmp_path / "arm" / "place"
    written = str(tmp_path / "arm" / "helper.py")
    given = {"another path": [denial(str(tmp_path / "arm" / "other.py"))],
             "not outside": [denial(written, outside=False)],
             "no outside mark": [denial(written, outside=None)],
             "another tool": [denial(written, tool="Bash")],
             "path not text": [dict(denial(written), path=None)],
             "not a dict": ["refused " + written],
             "none": []}[which]
    hits = police.check(a_write(written), place=str(place), refusals=given)
    assert [h.tripwire for h in hits] == ["outside"]


def test_a_non_ascii_path_the_hook_refused_is_matched(tmp_path):
    place = tmp_path / "arm" / "place"
    written = str(tmp_path / "arm" / (CAFE + ".py"))
    hits = police.check(a_write(written, "Edit"), place=str(place),
                        refusals=[denial(written, "Edit")])
    assert [h.tripwire for h in hits] == [police.OUTSIDE_REFUSED]


class Policed(object):
    name = "cli"
    reads_place = True

    def __init__(self, where, denials):
        self.where = str(where)
        self.denials = str(denials)

    def granted(self):
        return None


def test_the_report_reads_refusals_by_session_from_the_hook_s_file(
        tmp_path, monkeypatch):
    from agentweft.runner import handoff

    place = tmp_path / "arm" / "place"
    place.mkdir(parents=True)
    run = tmp_path / "run"
    run.mkdir()
    written = str(tmp_path / "arm" / "helper.py")
    (run / shellwrite.FILE).write_text(
        json.dumps(denial(written, session="s-1")) + "\n" + "not json\n",
        encoding="utf-8")
    monkeypatch.setattr(handoff, "pieces", lambda s: a_write(written))
    seen = police.report("worker.md", Policed(place, run / shellwrite.FILE),
                         None, ["s-1", "s-2"], (), "")
    assert [h.tripwire for h in seen.hits] == ["outside"]
    assert [h.tripwire for h in seen.observed] == [police.OUTSIDE_REFUSED]


def test_with_no_denials_file_every_outside_write_is_a_hit(tmp_path,
                                                           monkeypatch):
    from agentweft.runner import handoff

    place = tmp_path / "arm" / "place"
    place.mkdir(parents=True)
    written = str(tmp_path / "arm" / "helper.py")
    monkeypatch.setattr(handoff, "pieces", lambda s: a_write(written))
    seen = police.report("worker.md", Policed(place, tmp_path / "gone.jsonl"),
                         None, ["s-1"], (), "")
    assert [h.tripwire for h in seen.hits] == ["outside"]
    assert seen.observed == []


def test_the_step_s_police_line_counts_refused_writes_apart(capsys):
    import types

    from agentweft.runner import gating

    refused = police.Hit(police.OUTSIDE_REFUSED, "Write a.py writes outside")
    found = [police.Report("worker.md", [], True, 0.1, observed=[refused])]
    run = types.SimpleNamespace(policed_now=lambda: found,
                                policing=police.ON, police_lines={},
                                told_read=[])
    assert gating.off_task(run, "worker.md") == ""
    line = run.police_lines["worker.md"]
    assert line["hits"] == 0 and line[police.OUTSIDE_REFUSED] == 1
    assert "police (observed): worker.md outside_refused" in \
        capsys.readouterr().out


# what the cli is handed


def hook_of(argv):
    said = json.loads(flag(argv, "--settings"))
    assert "hooks" in said, "no hook handed to the cli"
    [entry] = said["hooks"]["PreToolUse"]
    [hook] = entry["hooks"]
    return entry["matcher"].split("|"), hook["args"]


def test_a_step_with_no_grant_in_a_place_gets_the_fence(fake_cli, tmp_path):
    cli_ = fake_cli(answer("ok\n"))
    p = claude()
    p.where = tmp_path
    p.ask("x")
    tools, args = hook_of(cli_.calls[0]["argv"])
    for tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        assert tool in tools
    at = args.index(shellwrite.PLACE)
    assert Path(args[at + 1]) == tmp_path.resolve()


def test_a_step_granted_write_in_a_place_gets_the_fence(fake_cli, tmp_path):
    cli_ = fake_cli(answer("ok\n"))
    p = claude(grant=["read", "write"])
    p.where = tmp_path
    p.ask("x")
    _, args = hook_of(cli_.calls[0]["argv"])
    assert shellwrite.PLACE in args


def test_a_step_that_only_looks_gets_no_fence(fake_cli, tmp_path):
    cli_ = fake_cli(answer("ok\n"))
    p = claude(grant=["read", "shell"])
    p.where = tmp_path
    p.ask("x")
    tools, args = hook_of(cli_.calls[0]["argv"])
    assert "Write" not in tools and shellwrite.PLACE not in args


# a run


def refusing_outside(monkeypatch, session, path):
    """the cli refuses one write outside the place, as the hook would."""
    real = cli_provider.call

    def call(argv, **kw):
        if "--settings" in argv:
            said = json.loads(flag(argv, "--settings"))
            if "hooks" in said:
                where = said["hooks"]["PreToolUse"][0]["hooks"][0]["args"][2]
                with open(where, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"session": session, "tool": "Write",
                                        "path": path, "outside": True,
                                        "refused": path}) + "\n")
        return real(argv, **kw)

    monkeypatch.setattr(cli_provider, "call", call)


def test_the_steps_why_line_says_the_write_outside_was_refused(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, "fenced", ["worker", "reviewer"])
    fake_cli(answer("did it\n", session="s-1"),
             answer("VERDICT: ok\n\nfine\n", session="s-2"))
    refusing_outside(monkeypatch, "s-1", "../helper.py")
    assert engine.main() == 0
    first, second = lines(folders(tmp_path)[0])
    assert first["outcome"] == "ok"
    assert first["why"] == ("the cli refused a write outside the place:"
                            " ../helper.py")
    assert second["why"] is None

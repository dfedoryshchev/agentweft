"""the plugin's two notices read what the operator typed and what a run in
the folder waits on: the start notice's "the operator's last lines" leave
out a loaded skill's body (a user-role entry Claude Code marks `isMeta`,
the shape a recorded Claude Code transcript holds) and read a CRLF line as
one line; the opening line names a run waiting on a question, with the
question's first line, as well as one working."""
import io
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.mcp import notice
from agentweft.runner import door, manifest, stops

TYPED_1 = "fix the empty list case in calc.py"
TYPED_2 = "yes, start it"
SKILL = ("Base directory for this skill: /x/skills/agentweft\r\n\r\n"
         "# agentweft\r\n\r\nYou supervise agentweft runs.\r\n")


def typed_entry(text):
    return {"type": "user", "promptId": "p-1",
            "message": {"role": "user", "content": text},
            "uuid": "u-" + str(len(text))}


def skill_entry():
    return {"type": "user", "promptId": "p-1", "isMeta": True,
            "sourceToolUseID": "toolu_x",
            "message": {"role": "user",
                        "content": [{"type": "text", "text": SKILL}]},
            "uuid": "u-skill"}


def transcript(path, entries):
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\n",
                    encoding="utf-8")
    return path


def test_a_skill_body_is_not_the_operator_s_line(tmp_path):
    path = transcript(tmp_path / "t.jsonl", [
        typed_entry(TYPED_1), skill_entry(), typed_entry(TYPED_2)])
    assert notice.last_typed(str(path)) == [TYPED_1, TYPED_2]


def test_the_start_notice_shows_no_skill_text_and_no_written_out_cr(
        tmp_path, monkeypatch):
    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    path = transcript(tmp_path / "t.jsonl", [
        typed_entry(TYPED_1), skill_entry(),
        typed_entry("two lines\r\nfrom a windows paste")])
    said, _ = notice.shown_task({
        "tool_input": {"flow": "fix-with-test", "task": "do it\r\nnow"},
        "transcript_path": str(path)})
    assert "Base directory" not in said and "You supervise" not in said
    assert "\\r" not in said
    mine = said.split("the operator's last lines:\n", 1)[1]
    assert "    " + TYPED_1 + "\n" in mine
    assert "    two lines\n    from a windows paste\n" in mine
    assert "    do it\n    now\n" in said


def test_a_lone_control_character_is_still_written_out(tmp_path):
    path = transcript(tmp_path / "t.jsonl", [typed_entry("a\rb\x1b[2J")])
    said, _ = notice.shown_task({"tool_input": {"flow": "f", "task": "x"},
                                 "transcript_path": str(path)})
    assert "a\\rb\\x1b[2J" in said


def a_parked_run(runs, place, leg="f-1"):
    rec = manifest.Manifest.new(runs / leg, leg, "f", "f", ["a.md"],
                                ("d", {}), workdir=str(place))
    rec.data["state"] = manifest.STOPPED
    rec.data["stopped"] = {"step": "a.md", "cause": stops.PARKED,
                           "why": "asks"}
    rec.save()
    return rec


@pytest.fixture
def place(tmp_path, monkeypatch):
    from agentweft.mcp import hooked

    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(hooked, "dialog_hooked", lambda: False)
    out = tmp_path / "place"
    out.mkdir()
    return out


def waiting(run, text):
    return {"run": run, "leg": run, "status": "input_required",
            "questions": [{"id": run, "text": text}]}


def test_the_opening_line_names_a_run_waiting_on_a_question(place,
                                                            monkeypatch):
    a_parked_run(place.parent / "runs", place)
    monkeypatch.setattr(door, "status", lambda run: waiting(
        run, "NEEDS: what should total([]) return?\nwhy: no line says"))
    lines = notice.hello_lines(str(place))
    said = " | ".join(lines)
    assert "run f-1 is waiting on a question in this folder" in said
    assert "NEEDS: what should total([]) return?" in said
    assert "why: no line says" not in said
    assert "run_answer" in said


def test_the_opening_line_names_a_budget_park_by_its_cause(place,
                                                          monkeypatch):
    rec = a_parked_run(place.parent / "runs", place)
    rec.data["stopped"] = {"step": "a.md", "cause": stops.BUDGET, "why": ""}
    rec.save()
    asked = waiting("f-1", "")
    asked["questions"][0]["kind"] = "budget"
    monkeypatch.setattr(door, "status", lambda run: asked)
    said = " | ".join(notice.hello_lines(str(place)))
    assert "run f-1 is waiting on a raise of its spend cap in this folder;" \
        " run_wait f-1" in said, said
    assert "question" not in said and ": ;" not in said


def test_the_opening_line_names_the_run_id_not_a_later_leg(place,
                                                          monkeypatch):
    runs = place.parent / "runs"
    a_parked_run(runs, place)
    later = manifest.Manifest.new(runs / "f-2", "f-2", "f", "f", ["a.md"],
                                  ("d", {}), workdir=str(place),
                                  origin="f-1", resumes="f-1")
    later.data["state"] = manifest.STOPPED
    later.data["stopped"] = {"step": "a.md", "cause": stops.PARKED,
                             "why": "asks"}
    later.save()
    monkeypatch.setattr(door, "status", lambda run: waiting(run, "NEEDS: x"))
    said = " | ".join(notice.hello_lines(str(place)))
    assert "run f-1 is waiting" in said and "f-2" not in said


def test_the_opening_line_names_a_working_run_as_before(place, monkeypatch):
    rec = manifest.Manifest.new(place.parent / "runs" / "f-1", "f-1", "f",
                                "f", ["a.md"], ("d", {}), workdir=str(place))
    rec.save()
    monkeypatch.setattr(door, "status", lambda run: {"status": "working"})
    said = " | ".join(notice.hello_lines(str(place)))
    assert "run f-1 is working in this folder; run_wait f-1 picks it up" \
        in said


def opened(data):
    out = io.BytesIO()
    assert notice.hello([], io.BytesIO(json.dumps(data).encode("utf-8")),
                        out) == 0
    return json.loads(out.getvalue()) if out.getvalue() else None


def test_the_opening_hook_says_ready_when_the_run_completed(place):
    rec = a_parked_run(place.parent / "runs", place)
    rec.data["state"] = manifest.FINISHED
    rec.save()
    got = opened({"cwd": str(place), "source": "startup"})
    assert got == {"systemMessage": "agentweft ready"}


def test_the_ready_line_is_left_out_after_a_compaction(place):
    assert opened({"cwd": str(place), "source": "compact"}) is None


def test_a_run_in_the_folder_is_named_with_no_ready_line(place,
                                                         monkeypatch):
    a_parked_run(place.parent / "runs", place)
    monkeypatch.setattr(door, "status", lambda run: waiting(run, "NEEDS: x"))
    got = opened({"cwd": str(place), "source": "startup"})
    assert "ready" not in got["systemMessage"]
    assert got["systemMessage"].startswith("agentweft: run f-1 is waiting")


def git(place, *args):
    import subprocess

    subprocess.run(["git", "-C", str(place), "-c", "user.name=t", "-c",
                    "user.email=t@t", "-c", "commit.gpgsign=false"]
                   + list(args), check=True, capture_output=True)


def test_the_start_notice_names_changes_already_in_the_folder(place):
    git(place, "init", "-q")
    (place / "calc.py").write_text("x = 1\n", encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-q", "-m", "start")
    said, _ = notice.shown_task({"tool_input": {
        "flow": "fix-with-test", "task": "t", "place": str(place)}})
    assert "uncommitted" not in said
    (place / "calc.py").write_text("x = 2\n", encoding="utf-8")
    (place / "left.py").write_text("y = 1\n", encoding="utf-8")
    said, _ = notice.shown_task({"tool_input": {
        "flow": "fix-with-test", "task": "t", "place": str(place)}})
    assert "the folder already holds uncommitted changes, which the run" \
        " starts on top of: calc.py, left.py\n" in said
    assert said.endswith("if that is not the task, say so: the run can be"
                         " cancelled")


def test_the_start_notice_lists_only_the_operator_s_files(place,
                                                         monkeypatch):
    git(place, "init", "-q")
    (place / "calc.py").write_text("x = 1\n", encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-q", "-m", "start")
    (place / "calc.py").write_text("x = 2\n", encoding="utf-8")
    for name in ("__pycache__/calc.cpython-314.pyc", "sub/__pycache__/a.pyc",
                 "old.pyc", "facts/F-1.md", "facts/INDEX.md",
                 "runs/r-1/manifest.json"):
        path = place / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n", encoding="utf-8")
    monkeypatch.setattr(door.state, "RUNS", place / "runs")
    said, _ = notice.shown_task({"tool_input": {
        "flow": "fix-with-test", "task": "t", "place": str(place)}})
    assert "starts on top of: calc.py\n" in said, said


def test_the_start_notice_cuts_a_long_list_of_changes(place):
    git(place, "init", "-q")
    for i in range(notice.CHANGED_MOST + 2):
        (place / ("f%d.py" % i)).write_text("x\n", encoding="utf-8")
    said, _ = notice.shown_task({"tool_input": {
        "flow": "f", "task": "t", "place": str(place)}})
    assert ", and 2 more\n" in said


def test_the_start_notice_says_nothing_of_a_folder_outside_git(place):
    (place / "a.py").write_text("x\n", encoding="utf-8")
    said, _ = notice.shown_task({"tool_input": {
        "flow": "f", "task": "t", "place": str(place / "nosuch")}})
    assert "uncommitted" not in said

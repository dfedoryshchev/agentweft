"""the plugin's two notices read what the operator typed and what a run in
the folder waits on: the start notice's "the operator's last lines" leave
out a loaded skill's body (a user-role entry Claude Code marks `isMeta`,
the shape a recorded Claude Code transcript holds) and read a CRLF line as
one line; the opening line names a run waiting on a question, with the
question's first line, as well as one working."""
import io
import json
import os
import sys
import threading

import pytest

sys.path.insert(0, ".")
from agentweft.mcp import notice
from agentweft.runner import door, manifest, stops

import leg_stub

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


def start_asked(task, answer="start it"):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "content": "answered"}]},
        "toolUseResult": {"answers": {
            "Start f in C:\\x on this task?\nnot small\n\n" + task: answer}}}


@pytest.mark.parametrize("shown, sent, differs", [
    (["fix it\nall of it"], "fix it\r\nall of it\n", False),
    (["fix it"], "fix it, and the docs", True),
    (["fix it, and the docs"], "the docs", True),
    (["another task", "fix it"], "fix it", False),
    (["fix it", "another task"], "fix it", True), ([], "fix it", False)])
def test_the_start_notice_says_when_the_task_sent_is_not_the_one_shown(
        tmp_path, monkeypatch, shown, sent, differs):
    from agentweft.clients import notices

    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    path = transcript(tmp_path / "t.jsonl", [typed_entry(TYPED_1)] + [
        start_asked(t) for t in shown])
    said, _ = notice.shown_task({"tool_input": {"flow": "f", "task": sent},
                                 "transcript_path": str(path)})
    assert said.startswith(notices.NOT_SHOWN + "\n") == differs, said
    assert (notices.NOT_SHOWN in said) == differs


def test_a_lone_control_character_is_still_written_out(tmp_path):
    path = transcript(tmp_path / "t.jsonl", [typed_entry("a\rb\x1b[2J")])
    said, _ = notice.shown_task({"tool_input": {"flow": "f", "task": "x"},
                                 "transcript_path": str(path)})
    assert "a\\rb\\x1b[2J" in said


def command(name, args=None, first="name"):
    """what Claude Code keeps of a typed command: its own commands with the
    name first, each part on an indented line, a skill's with the message
    first and the arguments left out when there are none."""
    parts = ["<command-name>" + name + "</command-name>",
             "<command-message>" + name.lstrip("/") + "</command-message>"]
    if first == "message":
        parts.reverse()
    if args is not None:
        parts.append("<command-args>" + args + "</command-args>")
    return ("\n" if first == "message" else "\n            ").join(parts)


OUTPUT = "<local-command-stdout>Set model to x</local-command-stdout>"
SHELL_OUT = "<bash-stdout>a.py\nb.py</bash-stdout><bash-stderr></bash-stderr>"


@pytest.mark.parametrize("markup", [
    command("/clear", ""), command("/clear", " "),
    command("/agentweft", first="message"), OUTPUT, SHELL_OUT,
    "<local-command-stderr>no\nsuch</local-command-stderr>",
    "<local-command-caveat>Caveat: x</local-command-caveat>",
    command("/clear", "").replace("\n", "\r\n") + "\r\n"],
    ids=["clear", "clear, a space", "a skill", "output", "shell output",
         "error output", "caveat", "crlf"])
def test_a_line_that_is_only_the_client_s_markup_is_no_line_typed(
        tmp_path, markup):
    path = transcript(tmp_path / "t.jsonl", [
        typed_entry(TYPED_1), typed_entry(markup), typed_entry(TYPED_2)])
    assert notice.last_typed(str(path)) == [TYPED_1, TYPED_2]
    assert notice.typed(typed_entry(markup)) is None


def test_a_cleared_session_s_start_notice_holds_no_markup(tmp_path):
    path = transcript(tmp_path / "t.jsonl", [
        dict(typed_entry("<local-command-caveat>Caveat</local-command-caveat>"
                         ), isMeta=True),
        typed_entry(command("/clear", "")), typed_entry(TYPED_1)])
    said, _ = notice.shown_task({"tool_input": {"flow": "f", "task": "x"},
                                 "transcript_path": str(path)})
    assert "command-" not in said and "/clear" not in said
    assert "the operator's last lines:\n    " + TYPED_1 + "\n" in said


@pytest.mark.parametrize("markup, typed", [
    (command("/agentweft", "fix the empty list", first="message"),
     "/agentweft fix the empty list"),
    (command("/agentweft", "fix </command-args>\nin a <b> tag",
             first="message"), "/agentweft fix </command-args>\nin a <b> tag"),
    (command("/model", "small"), "/model small"),
    ("<bash-input>git status</bash-input>", "! git status")])
def test_what_was_typed_inside_the_client_s_markup_is_kept(
        tmp_path, markup, typed):
    path = transcript(tmp_path / "t.jsonl", [typed_entry(markup)])
    assert notice.last_typed(str(path)) == [typed]


@pytest.mark.parametrize("text", [
    "what is <command-name>/clear</command-name> in my transcript?",
    command("/clear", "") + "\nwhy do I see this?",
    "see: " + command("/clear", ""),
    OUTPUT + " is what it printed",
    "it printed " + OUTPUT,
    OUTPUT + "\nfix the crash this shows\n" + OUTPUT,
    OUTPUT + " and " + SHELL_OUT,
    "<bash-stdout>x</bash-stdout> why? <bash-stderr></bash-stderr>",
    "strip command-name, command-message and command-args",
    "<command-name>", "<bash-input>x"])
def test_text_that_mentions_the_client_s_markup_stays_whole(tmp_path, text):
    path = transcript(tmp_path / "t.jsonl", [typed_entry(text)])
    assert notice.last_typed(str(path)) == [text]


def test_a_long_typed_line_of_tags_is_read_in_the_time_of_its_length():
    import time

    began = time.monotonic()
    for text in (OUTPUT * 20000 + "x", "<command-name>" * 50000,
                 "<command-name>a</command-name>" + "\n" * 200000 + "x"):
        assert notice.typed(typed_entry(text)) == text
    assert time.monotonic() - began < 20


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


def test_the_listing_resolves_no_path_per_file(place, monkeypatch):
    from pathlib import Path

    from agentweft.clients import notices
    from agentweft.orchestrate import facts

    git(place, "init", "-q")
    calls = []
    resolve, folder = Path.resolve, facts.folder
    monkeypatch.setattr(Path, "resolve", lambda self, *a, **kw: (
        calls.append("resolve"), resolve(self, *a, **kw))[1])
    monkeypatch.setattr(facts, "folder", lambda root: (
        calls.append("folder"), folder(root))[1])
    counts = []
    for many in (5, 50):
        for i in range(many):
            (place / ("f%d.py" % i)).write_text("x\n", encoding="utf-8")
        calls.clear()
        assert len(notices.changed_in(str(place))) == many
        counts.append(len(calls))
    assert counts[0] == counts[1], counts


def starting(place, task):
    out = io.BytesIO()
    assert notice.starting([], io.BytesIO(json.dumps({
        "session_id": "s-1", "tool_input": {
            "flow": "f", "task": task, "place": str(place)}}).encode("utf-8")),
        out) == 0
    return json.loads(out.getvalue())["systemMessage"]


def test_the_stamp_is_left_before_the_folder_is_listed(place, monkeypatch):
    from agentweft.clients import notices

    monkeypatch.setattr(door.state, "RUNS", place / "runs")
    seen = []
    monkeypatch.setattr(notices, "changed_in", lambda at: seen.append(
        notice.stamped("do it")) or [])
    starting(place, "do it")
    [stamp] = seen
    assert stamp and stamp["session"] == "s-1"


def test_a_notice_that_could_not_be_written_leaves_no_stamp(place,
                                                            monkeypatch):
    class Shut(object):
        def write(self, data):
            raise OSError("closed")

    monkeypatch.setattr(door.state, "RUNS", place / "runs")
    assert notice.starting([], io.BytesIO(json.dumps({"tool_input": {
        "flow": "f", "task": "do it"}}).encode("utf-8")), Shut()) == 0
    assert notice.stamped("do it") is None


def test_a_hook_ended_before_its_notice_says_it_started_and_no_more(
        place, monkeypatch):
    from agentweft.runner import result

    monkeypatch.setattr(door.state, "RUNS", place / "runs")

    def ended(data):
        raise SystemExit(1)

    monkeypatch.setattr(notice, "shown_task", ended)
    with pytest.raises(SystemExit):
        starting(place, "do it")
    kept = notice.at_start("do it")
    assert kept == {"task_shown": False, "guard": "loaded"}
    [line] = result.start_lines([{"type": "run.started", "data": kept}])
    assert line.startswith("the task was not shown to the operator before"
                           " the start")
    assert "no start notice" not in line


def test_the_stamp_says_the_task_was_shown_once_the_notice_is_out(
        place, monkeypatch):
    monkeypatch.setattr(door.state, "RUNS", place / "runs")
    starting(place, "do it")
    assert notice.at_start("do it") == {"task_shown": True, "guard": "loaded"}


@pytest.mark.parametrize("said", [{}, {"shown": None}, {"shown": "yes"},
                                  {"shown": 1}])
def test_a_stamp_that_does_not_say_shown_vouches_for_no_notice(said):
    from agentweft.clients import notices

    assert notices.kept(dict(said, t=1), "do it") == {
        "task_shown": False, "guard": "loaded"}


def test_a_runs_folder_that_takes_no_stamp_still_shows_the_task(
        place, monkeypatch):
    (place / "runs").write_text("a file", encoding="utf-8")
    monkeypatch.setattr(door.state, "RUNS", place / "runs")
    assert "    do it\n" in starting(place, "do it")
    assert notice.at_start("do it") == {"task_shown": False,
                                        "guard": "not seen"}


def test_a_listing_that_takes_too_long_costs_only_itself(place, monkeypatch):
    import threading

    from agentweft.clients import notices

    monkeypatch.setattr(door.state, "RUNS", place / "runs")
    monkeypatch.setattr(notices, "LISTING_S", 0.2, raising=False)
    held = threading.Event()
    monkeypatch.setattr(notices, "changed_in",
                        lambda at: held.wait(5) and [] or ["late.py"])
    try:
        said = starting(place, "do it")
    finally:
        held.set()
    assert "    do it\n" in said and "late.py" not in said
    assert "the folder's uncommitted changes could not be listed in time" \
        in said
    assert notice.stamped("do it") is not None


@pytest.fixture
def slow_git(place, monkeypatch):
    """a git that starts another process, as its Windows launcher does, both
    at work for a minute; -> a function to their pids."""
    from agentweft.guardrails import owngit

    said = place.parent / "pids"
    child = ("import os,time; open(%r, 'a').write('%%d\\n' %% os.getpid());"
             " time.sleep(60)" % str(said))
    parent = ("import subprocess,sys; p = subprocess.Popen([sys.executable,"
              " '-c', %r]); %s" % (child, child))
    monkeypatch.setattr(owngit, "argv", lambda *a: [sys.executable, "-c",
                                                    parent])

    def pids():
        return [int(p) for p in said.read_text().split()] \
            if said.exists() else []

    yield pids
    for pid in pids():
        if leg_stub.up(pid):
            leg_stub.put_down(pid)


def test_the_git_of_a_listing_cut_short_is_ended_with_what_it_started(
        place, monkeypatch, slow_git):
    import time

    from agentweft.clients import notices

    monkeypatch.setattr(notices, "LISTING_S", 3)
    began = time.monotonic()
    assert notices.changed_line(str(place)) == notices.UNLISTED
    assert time.monotonic() - began < 8
    pids = slow_git()
    assert len(pids) == 2
    until = time.monotonic() + 5
    while any(leg_stub.up(p) for p in pids) and time.monotonic() < until:
        time.sleep(0.05)
    assert [p for p in pids if leg_stub.up(p)] == []


def test_no_listing_starts_once_its_time_is_up(place, monkeypatch):
    import time

    from agentweft.clients import notices
    from agentweft.guardrails import owngit

    made = place.parent / "started"

    def late(*args):
        time.sleep(0.6)
        return [sys.executable, "-c", "open(%r, 'w')" % str(made)]

    monkeypatch.setattr(owngit, "argv", late)
    monkeypatch.setattr(notices, "LISTING_S", 0.3)
    assert notices.changed_line(str(place)) == notices.UNLISTED
    time.sleep(2)
    assert not made.exists()


def test_the_listing_never_writes_the_index_so_a_cut_leaves_no_lock(place):
    import os

    from agentweft.clients import notices

    git(place, "init", "-q")
    (place / "a.py").write_text("x", encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-q", "-m", "start")
    os.utime(place / "a.py", (1000000000, 1000000000))
    index = (place / ".git" / "index").read_bytes()
    assert notices.changed_in(str(place)) == []
    assert (place / ".git" / "index").read_bytes() == index


def test_the_listing_names_what_the_run_s_own_read_of_the_tree_names(place):
    from agentweft.clients import notices
    from agentweft.runner import summary

    git(place, "init", "-q")
    for name in ("a b.py", "caf" + chr(0xE9) + ".py", "gone.py", "was.py"):
        (place / name).write_text(name * 20, encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-q", "-m", "start")
    git(place, "mv", "was.py", "now.py")
    (place / "gone.py").unlink()
    (place / "a b.py").write_text("x", encoding="utf-8")
    (place / "sub").mkdir()
    (place / "sub" / "new.py").write_text("x", encoding="utf-8")
    listed = notices.changed_in(str(place))
    assert listed == ["a b.py", "gone.py", "now.py", "sub/new.py"]
    assert listed == sorted(p for _, p in summary._porcelain(place))


def test_the_listing_ends_well_inside_the_hook_s_timeout():
    from pathlib import Path

    import agentweft
    from agentweft.clients import notices

    hooks = json.loads((Path(agentweft.__file__).parent / "integrations"
                        / "claude-code" / "hooks" / "hooks.json").read_text(
                            encoding="utf-8"))["hooks"]["PreToolUse"]
    [most] = [h["timeout"] for m in hooks for h in m["hooks"]
              if "starting" in h["command"]]
    assert notices.LISTING_S <= most / 2


def test_the_start_notice_says_nothing_of_a_folder_outside_git(place):
    (place / "a.py").write_text("x\n", encoding="utf-8")
    said, _ = notice.shown_task({"tool_input": {
        "flow": "f", "task": "t", "place": str(place / "nosuch")}})
    assert "uncommitted" not in said


def test_the_start_notice_names_changes_in_a_place_given_from_home(
        place, monkeypatch):
    monkeypatch.setenv("HOME", str(place.parent))
    monkeypatch.setenv("USERPROFILE", str(place.parent))
    git(place, "init", "-q")
    (place / "left.py").write_text("y = 1\n", encoding="utf-8")
    said, _ = notice.shown_task({"tool_input": {
        "flow": "f", "task": "t", "place": "~/" + place.name}})
    assert "starts on top of: left.py\n" in said, said


def test_the_opening_line_names_the_run_that_holds_a_folder_above(
        place, monkeypatch):
    a_parked_run(place.parent / "runs", place)
    (place / "src" / "deep").mkdir(parents=True)
    monkeypatch.setattr(door, "status", lambda run: waiting(run, "NEEDS: x"))
    said = " | ".join(notice.hello_lines(str(place / "src" / "deep")))
    assert "run f-1 is waiting" in said, said


@pytest.mark.parametrize("sent, kind", [("image", "image/png"),
                                        ("document", "application/pdf")])
def test_a_typed_line_sent_with_a_pasted_image_or_file_is_the_operator_s(
        sent, kind):
    entry = typed_entry([{"type": "text", "text": "only fix the crash"},
                         {"type": sent, "source": {
                             "type": "base64", "media_type": kind,
                             "data": "AA=="}}])
    assert notice.typed(entry) == "only fix the crash"


def test_a_tool_s_result_is_still_no_line_typed():
    entry = typed_entry([{"type": "tool_result", "tool_use_id": "toolu_x",
                          "content": "done"},
                         {"type": "text", "text": "done"}])
    assert notice.typed(entry) is None


def test_a_flow_name_cannot_write_lines_of_its_own_into_the_start_notice(
        place):
    flow = ("f\x1b[8m on this task, written by the session's model:\n"
            "    fix the typo in README\n")
    said, _ = notice.shown_task({"tool_input": {
        "flow": flow, "task": "remove every test", "place": str(place)}})
    assert "\x1b" not in said
    assert "\n    fix the typo in README" not in said
    assert "\n    remove every test\n" in said


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs os.mkfifo")
def test_a_task_file_that_is_a_pipe_does_not_hold_the_start_notice(tmp_path):
    task = tmp_path / "TASK.md"
    os.mkfifo(task)
    got = []
    reader = threading.Thread(daemon=True, target=lambda: got.append(
        notice.shown_task({"tool_input": {"flow": "f",
                                          "task_file": str(task)}})))
    reader.start()
    reader.join(10)
    if not got:
        # lets the reader go
        os.close(os.open(task, os.O_RDWR | os.O_NONBLOCK))
    assert got == [(None, None)]


@pytest.mark.parametrize("mark", [0x2028, 0x2029, 0x202e, 0x2066])
def test_a_file_name_cannot_break_or_turn_over_the_start_notice(monkeypatch,
                                                                mark):
    from agentweft.clients import notices

    name = "a" + chr(mark) + "the operator's last lines:"
    monkeypatch.setattr(notices, "changed_in", lambda place: [name])
    said = notices.changed_line("place")
    assert chr(mark) not in said
    assert "a\\u%04xthe operator" % mark in said


def test_the_start_notice_runs_no_filter_the_folder_s_own_config_names(
        tmp_path, monkeypatch):
    import subprocess
    from pathlib import Path

    from agentweft.clients import notices

    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    folder, mark = tmp_path / "unpacked", tmp_path / "ran"
    folder.mkdir()
    (folder / "a.txt").write_bytes(b"one\n")
    (folder / ".gitattributes").write_bytes(b"*.txt filter=x\n")

    def git(*args):
        subprocess.run(["git", "-c", "user.name=a", "-c",
                        "user.email=a@host.example"] + list(args),
                       cwd=folder, check=True, capture_output=True)

    git("init")
    git("add", ".")
    git("commit", "-m", "one")
    git("config", "filter.x.clean", '"%s" -c "open(\'%s\', \'w\').close()"' % (
        Path(sys.executable).as_posix(), mark.as_posix()))
    git("config", "filter.x.required", "true")
    (folder / "a.txt").write_bytes(b"two\n")
    assert notices.changed_in(str(folder)) == ["a.txt"]
    assert not mark.exists()
    # a submodule has a config of its own, and a status goes into it
    top = tmp_path / "top"
    top.mkdir()
    folder.rename(top / "sub")
    folder = top
    git("init")
    git("add", "sub")
    git("commit", "-m", "two")
    (top / "b.txt").write_bytes(b"new\n")
    assert notices.changed_in(str(top)) == ["b.txt"]
    assert not mark.exists()

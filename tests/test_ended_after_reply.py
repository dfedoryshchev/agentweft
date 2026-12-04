"""a cli that wrote its final message down but stays open, held by a task it
moved to the background, is ended at the step's timeout and the step's reply
is built from the transcript, never a retry; before that it is left to wake
and answer, and it is told to end its background work before the timeout.
these start real processes: a cli that never exits is only proven where one
runs."""
import json
import os
import subprocess
import sys
import time
import types

import pytest

sys.path.insert(0, ".")
from agentweft import providers
from agentweft.providers import cli_provider
from agentweft.runner import handoff, trace

CEILING = 60
OUTLASTS = CEILING * 2

STAYS_OPEN = r"""
import json, os, subprocess, sys, time, uuid
prompt = sys.stdin.buffer.read().decode("utf-8")
argv = sys.argv[1:]
session = argv[argv.index("--session-id") + 1] if "--session-id" in argv \
    else str(uuid.uuid4())
folder = os.path.join({projects!r}, "D--place")
os.makedirs(folder, exist_ok=True)
path = os.path.join(folder, session + ".jsonl")
rows = {earlier} + ([
    {{"type": "user", "sessionId": session,
      "message": {{"role": "user", "content": prompt}}}},
    {{"type": "assistant", "sessionId": session,
      "message": {{"id": "m-1", "role": "assistant", "model": "claude-x",
                   "stop_reason": "tool_use",
                   "content": [{{"type": "tool_use", "id": "t-1", "name": "Bash",
                                 "input": {{"command": "python -"}}}}],
                   "usage": {{"input_tokens": 10, "output_tokens": 5}}}}}},
    {{"type": "user", "sessionId": session,
      "message": {{"role": "user", "content": [
          {{"type": "tool_result", "tool_use_id": "t-1",
            "content": "moved to the background"}}]}}}},
] + {last} if {body} else [])
with open(path, "w", encoding="utf-8") as f:
    for row in rows:
        f.write(json.dumps(row) + "\n")
flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep({sleep})"],
                         stdout=sys.stdout, stderr=sys.stderr, creationflags=flags)
open({pids!r}, "a").write(str(child.pid) + "\n")
with open(path, "a", encoding="utf-8") as f:
    f.write(json.dumps({{"type": "last-prompt", "sessionId": session}}) + "\n")
time.sleep({sleep})
"""

FINAL = [{"type": "assistant", "message": {
    "id": "m-2", "role": "assistant", "model": "claude-x",
    "stop_reason": "end_turn",
    "content": [{"type": "text", "text": "DONE: the handoff"}],
    "usage": {"input_tokens": 20, "output_tokens": 7}}}]

STILL_CALLING = [{"type": "assistant", "message": {
    "id": "m-2", "role": "assistant", "model": "claude-x",
    "stop_reason": "tool_use",
    "content": [{"type": "text", "text": "one more look"},
                {"type": "tool_use", "id": "t-2", "name": "Read",
                 "input": {"file_path": "a.py"}}],
    "usage": {"input_tokens": 20, "output_tokens": 7}}}]


def alive(pid):
    if os.name == "nt":
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = ctypes.c_ulong()
        kernel32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return code.value == 259
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def gone(pid, within=CEILING):
    end = time.time() + within
    while time.time() < end:
        if not alive(pid):
            return True
        time.sleep(0.1)
    return not alive(pid)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """-> a function writing a fake cli that writes its transcript and then
    never exits; every child it starts is ended at teardown."""
    pids = tmp_path / "children.txt"
    projects = tmp_path / "home" / "projects"
    monkeypatch.setattr(handoff, "PROJECTS", str(projects))
    monkeypatch.setattr(handoff, "HOMES", [])

    def make(last=FINAL, earlier=(), carry=True, body=True):
        script = tmp_path / "fake_cli.py"
        script.write_text(STAYS_OPEN.format(
            projects=str(projects), sleep=OUTLASTS, pids=str(pids),
            earlier=repr(list(earlier)), last=repr(list(last)), body=body),
            encoding="utf-8")

        def real(argv):
            return [sys.executable, str(script)] + list(argv[1:])

        monkeypatch.setattr(cli_provider, "subprocess", types.SimpleNamespace(
            run=lambda argv, **kw: subprocess.run(real(argv), **kw),
            Popen=lambda argv, **kw: subprocess.Popen(real(argv), **kw),
            TimeoutExpired=subprocess.TimeoutExpired))
        p = providers.build({"provider": "cli", "command": "claude"})
        if carry:
            p.carry = {"from": None}
        return p

    make.children = lambda: [int(n) for n in pids.read_text().split()] \
        if pids.exists() else []
    yield make
    for pid in make.children():
        if alive(pid):
            os.kill(pid, 9)


def timed(p, timeout=CEILING):
    began = time.time()
    r = p.ask("go", timeout=timeout)
    return r, time.time() - began


def test_a_cli_held_open_after_its_final_message_ends_with_it_at_the_timeout(
        fake):
    r, took = timed(fake(), timeout=8)
    assert 8 <= took < CEILING
    assert r.text == "DONE: the handoff"
    assert not r.retryable
    assert r.metered == "transcript"
    assert r.usage is not None and r.usage.output_tokens == 12
    # a child started with no window has a console host of its own on Windows
    assert r.killed >= 1
    assert "ended after its reply" in r.ended
    assert ", " + str(r.killed) + " process" in r.ended
    [child] = fake.children()
    assert gone(child)


def test_a_session_with_no_id_given_is_found_by_its_prompt(fake):
    r, took = timed(fake(carry=False), timeout=8)
    assert 8 <= took < CEILING
    assert r.text == "DONE: the handoff"
    assert r.metered == "transcript"


def test_a_session_still_calling_tools_is_held_to_its_timeout(fake):
    r, took = timed(fake(last=STILL_CALLING), timeout=8)
    assert r.text == ""
    assert r.detail == "timed out after 8s" and r.retryable
    assert r.ended is None
    assert took >= 8


def test_the_carried_session_s_final_message_is_not_this_call_s(fake):
    """a session carried on starts with a copy of the old one's rows, its
    final message among them; that message never answers the new call."""
    copied = [dict(FINAL[0], message=dict(FINAL[0]["message"], id="old-1"))]
    p = fake(earlier=copied, body=False)
    p.carry = {"from": "old"}
    folder = os.path.join(handoff.PROJECTS, "D--place")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "old.jsonl"), "w", encoding="utf-8") as f:
        f.write(json.dumps(copied[0]) + "\n")
    r, took = timed(p, timeout=8)
    assert r.detail == "timed out after 8s" and r.retryable
    assert r.ended is None


def rows(*last):
    return [{"type": "user", "message": {"role": "user", "content": "go"}}] \
        + list(last)


def said(stop, *pieces, id="m-1"):
    return {"type": "assistant", "message": {
        "id": id, "role": "assistant", "stop_reason": stop,
        "content": list(pieces)}}


TEXT = {"type": "text", "text": "the handoff"}
THOUGHT = {"type": "thinking", "thinking": "..."}
TOOL = {"type": "tool_use", "id": "t", "name": "Bash", "input": {}}


@pytest.mark.parametrize("given, final", [
    (rows(said("end_turn", TEXT)), "the handoff"),
    # one message the cli wrote in two rows, its thinking first
    (rows(said("end_turn", THOUGHT), said("end_turn", TEXT)), "the handoff"),
    (rows(said("end_turn", TEXT), {"type": "last-prompt"},
          {"type": "atis-latch"}), "the handoff"),
    (rows(said("end_turn", THOUGHT)), None),
    (rows(said("end_turn", TEXT, TOOL)), None),
    (rows(said("end_turn", TOOL), said("end_turn", TEXT)), None),
    (rows(said("tool_use", TEXT)), None),
    (rows(said(None, TEXT)), None),
    (rows(said("end_turn", TEXT),
          {"type": "user", "message": {"role": "user", "content": "more"}}),
     None),
    (rows(), None),
    ([], None),
    (rows(said("end_turn", {"type": "text", "text": "  \n"})), None),
    (rows(said("end_turn", {"type": "text", "text": "na\u00efve C:\\a\\b"})),
     "na\u00efve C:\\a\\b"),
    (rows(said("end_turn", "not a piece", TEXT)), "the handoff"),
    (rows({"type": "assistant", "message": "not a message"}), None),
])
def test_the_final_message_s_shapes(given, final):
    assert cli_provider.final_of(given) == final


def test_rows_copied_from_the_carried_session_are_left_out():
    old = said("end_turn", TEXT, id="old-1")
    assert cli_provider.final_of(rows(old), earlier={"old-1"}) is None


def test_the_step_line_says_the_session_was_ended_after_its_reply():
    class Said(object):
        name, command = "cli", "claude"

        def asks_for(self):
            return None

        def granted(self):
            return None

    a = trace.Attempt()
    a.seconds = 1.0
    a.replies = [types.SimpleNamespace(
        usage=None, cost=None, session=None, model=None, killed=2,
        ended="the session was ended after its reply, 2 processes still"
              " running")]
    a.retries = {}
    entry = trace.Entry(1, "tester", [a], Said(), None, None, False)
    line = trace.line(entry, "ok")
    assert line["ended"] == a.replies[0].ended
    a.replies[0].ended = None
    assert "ended" not in trace.line(entry, "ok")


WOKEN = r"""
import json, os, sys, time
prompt = sys.stdin.buffer.read().decode("utf-8")
argv = sys.argv[1:]
session = argv[argv.index("--session-id") + 1]
open({env!r}, "w").write(os.environ.get("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS",
                                          "unset"))
folder = os.path.join({projects!r}, "D--place")
os.makedirs(folder, exist_ok=True)
path = os.path.join(folder, session + ".jsonl")
def put(row):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
put({{"type": "user", "sessionId": session,
     "message": {{"role": "user", "content": prompt}}}})
put({{"type": "assistant", "sessionId": session, "message": {{
    "id": "m-1", "role": "assistant", "stop_reason": "end_turn",
    "content": [{{"type": "text", "text": "the suite runs in the background"}}],
    "usage": {{"input_tokens": 10, "output_tokens": 5}}}}}})
time.sleep({gap})
put({{"type": "user", "sessionId": session, "message": {{"role": "user",
     "content": "<task-notification>suite finished</task-notification>"}}}})
put({{"type": "assistant", "sessionId": session, "message": {{
    "id": "m-2", "role": "assistant", "stop_reason": "end_turn",
    "content": [{{"type": "text", "text": "DONE: the real handoff"}}],
    "usage": {{"input_tokens": 20, "output_tokens": 7}}}}}})
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False,
                  "result": "DONE: the real handoff", "session_id": session,
                  "usage": {{"input_tokens": 30, "output_tokens": 12}},
                  "total_cost_usd": 0.01}}))
"""


def woken(tmp_path, monkeypatch, gap):
    projects = tmp_path / "home" / "projects"
    monkeypatch.setattr(handoff, "PROJECTS", str(projects))
    monkeypatch.setattr(handoff, "HOMES", [])
    env = tmp_path / "env.txt"
    script = tmp_path / "fake_cli.py"
    script.write_text(WOKEN.format(projects=str(projects), gap=gap,
                                   env=str(env)), encoding="utf-8")

    def real(argv):
        return [sys.executable, str(script)] + list(argv[1:])

    monkeypatch.setattr(cli_provider, "subprocess", types.SimpleNamespace(
        run=lambda argv, **kw: subprocess.run(real(argv), **kw),
        Popen=lambda argv, **kw: subprocess.Popen(real(argv), **kw),
        TimeoutExpired=subprocess.TimeoutExpired))
    p = providers.build({"provider": "cli", "command": "claude"})
    p.carry = {"from": None}
    return p, env


def test_a_session_woken_after_its_turn_answers_with_its_real_message(
        tmp_path, monkeypatch):
    """the cli's print mode waits after the last turn for background work
    and wakes the session with its result; an end turn followed by a still
    file is not the answer."""
    p, _ = woken(tmp_path, monkeypatch, 4)
    r = p.ask("go", timeout=30)
    assert r.text == "DONE: the real handoff"
    assert r.ended is None


@pytest.mark.parametrize("timeout, ceiling", [
    (300, "240000"), (600, "480000"), (60, "30000"), (8, "4000")])
def test_the_cli_is_told_to_end_its_background_work_before_the_timeout(
        tmp_path, monkeypatch, timeout, ceiling):
    p, env = woken(tmp_path, monkeypatch, 0)
    p.ask("go", timeout=timeout)
    assert env.read_text() == ceiling


def test_an_operator_s_lower_ceiling_is_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS", "1000")
    p, env = woken(tmp_path, monkeypatch, 0)
    p.ask("go", timeout=300)
    assert env.read_text() == "1000"


@pytest.mark.parametrize("given", ["900000", "soon", ""])
def test_an_operator_s_ceiling_past_the_timeout_is_lowered(
        tmp_path, monkeypatch, given):
    monkeypatch.setenv("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS", given)
    p, env = woken(tmp_path, monkeypatch, 0)
    p.ask("go", timeout=300)
    assert env.read_text() == "240000"

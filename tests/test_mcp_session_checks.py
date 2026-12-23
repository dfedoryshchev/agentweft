"""every behaviour the operator checked by hand in a Claude Code session is
held here end to end, through the stdio server as the claude-code client
drives it: each result a one-line box with the data under the fold;
run_start and run_answer handed back at once as background tasks whose
status line names the run; "how's it going" on a run the session follows
answered in one line; the end view's shape; a later session taking a run
up and its task completing into the question; a run that ends failed
handed back as a result, never as an error."""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from test_door import NL
from test_mcp_front import data, gate_pids, gated, home, put_down  # noqa: F401

from agentweft.mcp import server


def boxed(got):
    """the box Claude Code shows folds a text result to three lines: the
    line, then the two blank lines before the data."""
    assert "structuredContent" not in got, got
    [block] = got["content"]
    lines = block["text"].split("\n")
    assert lines[0] and "{" not in lines[0]
    assert lines[1:3] in ([], ["", ""]), lines[:4]
    return lines[0]


def test_a_session_s_run_start_answer_and_end_through_the_stdio_server(home):
    tmp_path, said, open_ = home
    said.write_text("NEEDS: which colour? Options are blue, red" + NL,
                    encoding="utf-8")
    c = open_(name="claude-code")
    got = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))
    assert got["resultType"] == "task" and got["status"] == "working", got
    run = got["taskId"]
    assert got["statusMessage"].startswith("agentweft | " + run + " working")
    asked = c.poll(run, ("completed", "failed", "input_required"))
    assert asked["status"] == "completed", asked
    boxed(asked["result"])
    view = data(asked["result"])
    assert [o["label"] for o in view["ask"]["picker"]["options"]] == [
        "blue", "red"]
    said.write_text("done b" + NL, encoding="utf-8")
    sent = c.call("run_answer", run=run, question=view["question"],
                  picked="red")
    assert sent["resultType"] == "task", sent
    assert sent["statusMessage"].startswith("agentweft | " + run), sent
    done = c.poll(sent["taskId"], ("completed", "failed", "cancelled"))
    line = boxed(done["result"])
    assert line.startswith("run " + run + " completed")
    end = data(done["result"])
    assert set(end) == {"run", "status", "show"}
    shown = end["show"].split("\n")
    assert shown[0] == line or shown[0].startswith("run " + run)
    assert shown[-1].startswith("handoff: ") and shown[-2] == ""
    assert "waits on you:" not in shown
    assert not done["result"]["isError"]
    below = done["result"]["content"][0]["text"].split(server.FOLD, 1)[1]
    assert below == end["show"] and "{" not in below.split("\n")[0], below


def test_a_cancel_s_result_holds_the_view_and_no_data_block(home):
    tmp_path, said, open_ = home
    said.write_text("NEEDS: which colour? Options are blue, red" + NL,
                    encoding="utf-8")
    c = open_(name="claude-code")
    run = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    c.poll(run, ("completed", "failed", "input_required"))
    got = c.call("run_cancel", run=run)
    if got.get("resultType") == "task":
        got = c.poll(got["taskId"], ("completed", "failed",
                                     "cancelled"))["result"]
    line = boxed(got)
    assert "cancelled" in line, line
    text = got["content"][0]["text"]
    below = text.split(server.FOLD, 1)[1] if server.FOLD in text else ""
    assert '"run"' not in text and '"show"' not in text, text
    assert "cancelled at" not in below, text
    assert "unanswered when cancelled" in below, text
    assert data(got)["status"] == "cancelled"


def test_a_cancel_s_view_is_whole_in_its_own_box_and_the_session_adds_none(
        home):
    from test_supervisor_skill import item

    tmp_path, said, open_ = home
    said.write_text("NEEDS: which colour? Options are blue, red" + NL,
                    encoding="utf-8")
    c = open_(name="claude-code")
    run = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    c.poll(run, ("completed", "failed", "input_required"))
    got = c.call("run_cancel", run=run)
    assert got.get("resultType") != "task", got
    text = got["content"][0]["text"]
    show = data(got)["show"]
    assert text == show.replace("\n\n", server.FOLD, 1), text
    assert show.split("\n")[0] == "run " + run + " cancelled at b.md by" \
        " relayed:claude-code", show
    assert text.count("cancelled at") == text.count(
        "run " + run + " cancelled") == 1, text
    for line in ("to know:", "- unanswered when cancelled: which colour?"
                 " Options are blue, red"):
        assert line in show.split("\n"), show
    assert show.split("\n")[-1].startswith("handoff: "), show
    eight = " ".join(item(8).split())
    assert "An end that comes back to your own `run_cancel`, or to a" \
        " `run_wait` that came back at once, is shown to the operator whole" \
        " in that tool's box and nothing follows it: say nothing after it," \
        " neither `show` nor a line of your own, and never promise that more" \
        " will come." in eight


def cancelled_end(**more):
    from agentweft.runner import stops, taskstate

    found = {"run": "f-1", "leg": "f-1", "flow": "f",
             "status": taskstate.CANCELLED, "reason": taskstate.INTERRUPTED,
             "exit": 130, "outcome": stops.outcome(stops.INTERRUPT),
             "head": "# f f-1: cancelled at b.md by relayed:claude-code\n\n"
             "## not done\ndoubts, left as they are:\n- na" + chr(0xEF)
             + "ve totals (a)",
             "handoff": {"md": "runs/f-1/handoff.md", "json": None},
             "questions": [], "decided_for_you": [], "cost": None}
    found.update(more)
    return found


SESSION = {"_meta": {
    server.META_CLIENT: {"name": "claude-code", "version": "1"},
    server.META_CAPS: {"extensions": {server.TASKS: {}}}}}


@pytest.fixture
def no_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "operator_mcp", lambda: {})
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")


@pytest.mark.parametrize("policed", [False, True])
def test_a_cancelled_end_says_its_outcome_once_and_is_the_view_alone(
        no_runs, monkeypatch, policed):
    from agentweft.clients.claude_code import ClaudeCode
    from agentweft.guardrails import police

    monkeypatch.setattr(server, "policed", lambda found: policed)
    got = server.called(cancelled_end(), client=ClaudeCode())
    [block] = got["content"]
    lines = block["text"].split("\n")
    line = "run f-1 cancelled at b.md by relayed:claude-code"
    assert block["text"].count("run f-1") - policed == 1, block["text"]
    at = 2 if policed else 0
    assert lines[at:at + 4] == [line, "", "", "to know:"], lines
    assert lines[-1] == "handoff: runs/f-1/handoff.md"
    if policed:
        assert lines[0].startswith(police.UNTRUSTED) and lines[1] == "```"
        assert lines[-3] == "```" and "untrusted-data-" not in block["text"]
    assert data(got) == {
        "run": "f-1", "status": "cancelled",
        "show": block["text"].replace(server.FOLD, "\n\n", 1)}


def test_a_cancelled_end_with_nothing_to_know_is_its_line_alone(no_runs):
    from agentweft.clients.claude_code import ClaudeCode

    got = server.called(cancelled_end(
        head="# f f-1: cancelled at b.md by operator:cli", handoff=None),
        client=ClaudeCode())
    line = "run f-1 cancelled at b.md by operator:cli"
    assert got["content"][0]["text"] == line
    assert data(got) == {"run": "f-1", "status": "cancelled", "show": line}


def test_the_cancel_tool_itself_says_its_result_is_the_whole_answer(no_runs):
    def cancel(params):
        [tool] = [t for t in server.tools(params)
                  if t["name"] == "run_cancel"]
        return tool["description"]

    assert cancel(SESSION).endswith(
        "once it is cancelled the result is the whole answer to the operator,"
        " who reads it in this tool's box: end the turn there, with no word"
        " after it")
    # a client that hands its model the data still has the end to tell
    assert cancel({}) == "cancel the run: its leg is stopped and the run closed"


@pytest.mark.parametrize("how", ["closed in the call", "closed later",
                                 "the task cancelled", "from a terminal"])
def test_a_cancelled_run_s_end_reaches_the_session_once(no_runs, monkeypatch,
                                                        how):
    from agentweft.runner import door, taskstate

    monkeypatch.setattr(server, "TOLD", set(), raising=False)
    end = cancelled_end()
    working = dict(end, status=taskstate.WORKING, reason=None, head=None,
                   outcome="", stopping={"at": 0})
    now = [working]

    def cancel(run, by, wait):
        now[0] = working if how == "closed later" else end
        return now[0]

    monkeypatch.setattr(door, "status", lambda run: now[0])
    monkeypatch.setattr(door, "read_legs", lambda run: ({}, {}))
    monkeypatch.setattr(door, "cancel", cancel)
    said = []
    if how == "the task cancelled":
        assert server.task_cancel(dict(SESSION, taskId="f-1")) == {}
    elif how != "from a terminal":
        said.append(server.run_cancel({"run": "f-1"}, SESSION, False))
    now[0] = end
    task = server.task_get(dict(SESSION, taskId="f-1"))
    own = how in ("closed in the call", "the task cancelled")
    assert task["status"] == ("cancelled" if own else "completed"), task
    assert ("result" in task) is not own, task
    said.append(task.get("result") or {"content": [{"text": ""}]})
    shown = [s for s in said
             if "run f-1 cancelled at b.md" in s["content"][0]["text"]]
    assert len(shown) == (0 if how == "the task cancelled" else 1), said


def test_a_run_cancelled_from_a_terminal_hands_the_session_its_end(home):
    import time

    from agentweft.runner import door

    tmp_path, _, open_ = home
    notes = gated(tmp_path)
    c = open_(name="claude-code")
    run = c.call("run_start", flow="h", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    try:
        end = time.monotonic() + 60
        while not gate_pids(notes):
            assert time.monotonic() < end
            time.sleep(0.1)
        door.cancel(run, by="operator:cli", wait=0)
        done = c.poll(run, ("completed", "failed", "cancelled"))
        assert done["status"] == "completed", done
        line = boxed(done["result"])
        assert line.startswith("run " + run + " cancelled at a.md by"
                               " operator:cli"), line
        assert data(done["result"])["status"] == "cancelled"
    finally:
        put_down(run, notes)


def test_an_answer_hands_back_its_task_at_once_and_a_refusal_ends_it(home):
    tmp_path, said, open_ = home
    said.write_text("NEEDS: which colour? Options are blue, red" + NL,
                    encoding="utf-8")
    c = open_(name="claude-code")
    run = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    view = data(c.poll(run, ("completed", "failed",
                             "input_required"))["result"])
    (tmp_path / "flows" / "f" / "b.md").write_text(
        "you are b, edited." + NL, encoding="utf-8")
    sent = c.call("run_answer", run=run, question=view["question"],
                  picked="red")
    assert sent.get("resultType") == "task", sent
    done = c.poll(sent["taskId"], ("completed", "failed", "cancelled"))
    assert done["status"] == "completed", done
    assert done["result"]["isError"] is True, done
    assert "has changed since" in done["result"]["content"][0]["text"], done


def test_how_is_it_going_on_a_run_the_session_follows_is_one_line(home):
    tmp_path, _, open_ = home
    notes = gated(tmp_path)
    c = open_(name="claude-code")
    run = c.call("run_start", flow="h", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    try:
        import time

        end = time.monotonic() + 60
        while not gate_pids(notes):
            assert time.monotonic() < end
            time.sleep(0.1)
        got = c.call("run_wait", run=run)
        assert got.get("resultType") != "task", got
        line = boxed(got)
        assert run in line and "\n" not in got["content"][0]["text"].strip()
        assert not got["isError"]
    finally:
        put_down(run, notes)


def test_a_later_session_takes_the_run_up_and_its_task_completes_into_the_ask(
        home):
    tmp_path, said, open_ = home
    said.write_text("NEEDS: which colour? Options are blue, red" + NL,
                    encoding="utf-8")
    c = open_(name="claude-code")
    run = c.call("run_start", flow="g", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    c.proc.kill()
    c.proc.wait(20)
    later = open_(name="claude-code")
    got = later.call("run_wait", run=run)
    if got.get("resultType") == "task":
        assert got["taskId"] == run
        got = later.poll(run, ("completed",))["result"]
    boxed(got)
    view = data(got)
    assert view["status"] == "input_required", view
    assert [o["label"] for o in view["ask"]["picker"]["options"]] == [
        "blue", "red"]


def test_a_run_that_ended_failed_is_a_result_in_the_session_s_view(
        monkeypatch, tmp_path):
    from agentweft.clients.claude_code import ClaudeCode
    from agentweft.runner import taskstate

    monkeypatch.setattr(server, "operator_mcp", lambda: {})
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    monkeypatch.setattr(server, "policed", lambda found: False)
    monkeypatch.setattr(server, "words", lambda found, client=None: None)
    failed = {"run": "f-1", "leg": "f-2", "flow": "f",
              "status": taskstate.FAILED, "reason": "gate_failed", "exit": 1,
              "outcome": "failed at patcher", "head": "# f f-1: failed",
              "handoff": {"md": "runs/f-1/handoff.md", "json": None},
              "questions": [], "decided_for_you": [], "cost": None}
    task = server.leg_task(failed, "f-2", ClaudeCode())
    assert task["status"] == "completed", task
    assert task["result"]["isError"] is False
    assert "error" not in task
    view = data(task["result"])
    assert view["status"] == taskstate.FAILED
    assert view["show"].split("\n")[0].startswith("run f-1 failed")
    monkeypatch.setattr(server, "now_of", lambda run: failed)
    p = {"_meta": {server.META_CLIENT: {"name": "claude-code", "version": "1"},
                   server.META_CAPS: {"extensions": {server.TASKS: {}}}}}
    got = server.run_wait({"run": "f-1"}, p, False)
    assert got["isError"] is False and data(got)["status"] == taskstate.FAILED

"""a run's question asked through the client adapter's picker: for
claude-code the park comes back as data with an `ask` block (the picker,
one option per answer with its effect, and `show`), also inside run_start's
wait, and the answer the picker gives is mapped back by a program
(`answer_of`) and recorded relayed:<client>. the plain client keeps the
form. every shape `of_stop` makes goes round the trip."""
import json
from pathlib import Path

import pytest

from agentweft.clients import schema
from agentweft.clients.claude_code import ClaudeCode
from agentweft.clients.plain import Plain
from agentweft.guardrails import police
from agentweft.mcp import server
from agentweft.runner import question, ruling, stops

NO_RED_Q = "NEEDS: b.md" + ruling.NO_RED + "should an empty list total 0?"
NEEDS_Q = ("NEEDS: which colour should the button be?\n"
           "CITES: spec.md:3 \"the button is visible\"\n"
           "OPTIONS:\n- blue\n- red\n"
           "RECOMMEND: blue, it matches the header\n"
           "SIZE: one line")
SHOWN_Q = ('which colour should the button be?\n"the button is visible"'
           " (spec.md:3)")


def of(stopped, leads=True, q=None):
    return question.of_stop(stopped, "b-2", role="b", leads=leads, question=q)


SHAPES = {
    "conflict, a lead": of({"cause": stops.CONFLICT, "step": "b.md",
                            "why": "CONFLICT: the spec says red\n"
                            "RECOMMEND: override: red is old"}),
    "conflict, no lead": of({"cause": stops.CONFLICT, "step": "b.md",
                             "why": "CONFLICT: the spec says red"},
                            leads=False),
    "none again": of({"cause": stops.NONE_AGAIN, "step": "b.md",
                      "why": "NEEDS: the test passed again"}),
    "held edits": of({"cause": stops.PARKED, "step": "b.md",
                      "runner": {"held": True, "id": ruling.TEST_EDITS,
                                 "tests": ["t.py::test_a"]}},
                     q="NEEDS: t.py::test_a was changed"),
    "close pick": of({"cause": stops.PARKED, "step": "b.md"}, q=NO_RED_Q),
    "stands": of({"cause": stops.PARKED, "step": "b.md",
                  "runner": {"id": ruling.SPEC_LINES,
                             "lines": ["spec.md:3"]}},
                 q="NEEDS: may spec.md:3 change?"),
    "plain needs": of({"cause": stops.PARKED, "step": "b.md"}, q=NEEDS_Q),
    "words only": of({"cause": stops.PARKED, "step": "b.md"}, leads=False,
                     q="NEEDS: which colour?"),
    "pause": of({"cause": stops.PARKED, "step": "b.md",
                 "why": "the run was paused"}),
    "budget": of({"cause": stops.BUDGET, "step": "b.md",
                  "why": "spent 40 of max_calls 40"}),
    "takeover": of({"step": "b.md", "why": "the connector is down",
                    "question": {"kind": question.TAKEOVER,
                                 "recommended": question.WAIT}}),
}


def words_for(option):
    return "250" if option["id"] == question.RAISE else "the operator's words"


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_every_shape_goes_round_the_picker(name):
    q = SHAPES[name]
    assert q is not None, name
    asking = question.asking(q, "b-1")
    assert schema.check("asking", asking) == []
    ask = ClaudeCode().ask(asking, True)
    assert ask["route"] == "picker", name
    assert schema.check("ask", ask) == []
    picker = ask.get("picker") or ask["words"]
    labels = [o["label"] for o in picker["options"]] if "picker" in ask \
        else picker["answers"]
    assert (2 <= len(labels) <= 4) == ("picker" in ask), name
    assert len(set(labels)) == len(labels)
    assert picker["question"] == "\n".join(
        [asking["title"]] + (asking["cited"] if "picker" in ask else []))
    assert "show" not in ask
    reached = set()
    for option in asking["options"]:
        said = {"picked": option["label"],
                "words": words_for(option) if option["words"] != "none"
                else ""}
        got = ClaudeCode().answer_of(asking, said)
        assert got is not None and got[0] == option["id"], (name, option)
        reached.add(got[0])
        if q["kind"] == question.TAKEOVER:
            with pytest.raises(ValueError) as e:
                question.resume_args(q, *got)
            assert "takeover is not answered on resume" in str(e.value)
        else:
            question.resume_args(q, *got)
    assert reached == set(question.ids_of(q))
    for nothing in ({"picked": ""}, {"picked": None},
                    {"picked": "[No preference]"}):
        assert ClaudeCode().answer_of(asking, nothing) is None


NAMED_Q = ("NEEDS: what should an empty list total?\nOPTIONS:\n- 0\n- None\n"
           "- raise ValueError\nRECOMMEND: 0")
META = ("reply in words", "leave it waiting", ruling.CLOSE,
        "insist on a change")


def labels_of(asking):
    return [o["label"] for o in ClaudeCode().ask(asking, False)["picker"][
        "options"]]


def test_the_picker_holds_the_answers_the_run_named_recommended_first():
    q = of({"cause": stops.PARKED, "step": "b.md"}, leads=False, q=NAMED_Q)
    asking = question.asking(q, "b-1")
    assert labels_of(asking) == ["0 (recommended)", "None",
                                 "raise ValueError"]
    mine = ClaudeCode()
    assert mine.answer_of(asking, {"picked": "0 (recommended)"}) == (
        question.ANSWER, "0")
    assert mine.answer_of(asking, {"picked": "raise ValueError"}) == (
        question.ANSWER, "raise ValueError")
    assert mine.answer_of(asking, {"picked": "1"}) == (question.ANSWER, "1")
    assert question.resume_args(q, question.ANSWER, "0") == ["--answer", "0"]


@pytest.mark.parametrize("options, recommend, marked", [
    (["0", "0.0"], "0.0", "0.0"),
    (["None", "None of these"], "None of these, since x", "None of these"),
    (["None of these", "None"], "None, as the spec says", "None")])
def test_the_recommended_answer_is_the_longest_named_one_it_opens_with(
        options, recommend, marked):
    text = ("NEEDS: which?\nOPTIONS:\n" + "".join("- " + o + "\n"
                                                  for o in options)
            + "RECOMMEND: " + recommend)
    q = of({"cause": stops.PARKED, "step": "b.md"}, leads=False, q=text)
    asking = question.asking(q, "b-1")
    assert [n["text"] for n in asking["named"] if n["recommended"]] == [
        marked]
    assert labels_of(asking)[0] == marked + " (recommended)"
    assert sum("(recommended)" in l for l in labels_of(asking)) == 1


ASK_THE_OPERATOR = ("RECOMMEND: none. The request says the behaviour \"is not"
                    " yet decided - ask the operator\", so only the operator"
                    " holds the answer")


@pytest.mark.parametrize("text", [
    "NEEDS: what should total(None) do?\n" + ASK_THE_OPERATOR,
    "NEEDS: what should total(None) do?\nOPTIONS:\n- 0\n- None\n"
    + ASK_THE_OPERATOR,
    "NEEDS: which colour?\nRECOMMEND: blue"])
def test_a_recommend_that_names_no_answer_is_no_answer(text):
    for leads in (True, False):
        q = of({"cause": stops.PARKED, "step": "b.md"}, leads=leads, q=text)
        asking = question.asking(q, "b-1")
        assert not any(n["recommended"] for n in asking["named"])
        assert [n["text"] for n in asking["named"]] == [
            i for i in ("0", "None") if "OPTIONS" in text]
        ask = ClaudeCode().ask(asking, False)
        shown = json.dumps(ask)
        assert "(recommended)" not in shown, (leads, ask)
        for o in (ask.get("picker") or {}).get("options") or []:
            assert not o["label"].lower().startswith(("none.", "blue")), o


def test_no_picker_offers_a_meta_option():
    for name, q in SHAPES.items():
        ask = ClaudeCode().ask(question.asking(q, "b-1"), False)
        for o in (ask.get("picker") or {}).get("options") or []:
            assert o["label"] not in META, (name, o["label"])
            assert "recommends it" not in o["description"], name


def test_close_and_insist_are_said_in_plain_words_and_map_back():
    asking = question.asking(SHAPES["close pick"], "b-1")
    labels = labels_of(asking)
    assert not set(labels) & set(META)
    ids = [ClaudeCode().answer_of(asking, {"picked": l, "words": ""})[0]
           for l in labels]
    assert question.CLOSE in ids and question.OVERRIDE in ids


def test_the_recommended_protocol_answer_is_first_and_marked():
    asking = question.asking(SHAPES["conflict, a lead"], "b-1")
    labels = labels_of(asking)
    assert labels[0] == question.LABELS[question.OVERRIDE][0] + \
        " (recommended)"
    assert sum("(recommended)" in l for l in labels) == 1


def test_a_question_with_fewer_than_two_answers_is_asked_in_words():
    for name in ("pause", "budget", "words only"):
        asking = question.asking(SHAPES[name], "b-1")
        ask = ClaudeCode().ask(asking, False)
        assert "picker" not in ask and ask["route"] == "picker", name
        assert ask["words"]["question"] == asking["title"]
        assert not set(ask["words"]["answers"]) & set(META), name
    asking = question.asking(SHAPES["pause"], "b-1")
    assert ClaudeCode().ask(asking, False)["words"]["answers"] == [
        "carry on"]
    assert ClaudeCode().answer_of(asking, {"picked": "carry on"}) == (
        question.GO, "")
    got = server.parked(waiting(SHAPES["pause"]), params("claude-code"),
                        False)
    assert set(server.unfolded(got)["ask"]) == {"words"}


def test_a_words_question_whose_answer_needs_words_says_what_to_type():
    asking = question.asking(SHAPES["budget"], "b-1")
    shown = ClaudeCode().ask(asking, False)["words"]["answers"]
    assert shown == ["type the new cap, a whole number"]
    for typed in ("300", " 300 "):
        got = ClaudeCode().answer_of(asking, {"picked": typed})
        assert question.resume_args(SHAPES["budget"], *got)
    one = of({"cause": stops.PARKED, "step": "b.md"}, leads=False,
             q="NEEDS: which colour?\nOPTIONS:\n- blue\nRECOMMEND: blue")
    asking = question.asking(one, "b-1")
    assert ClaudeCode().ask(asking, False)["words"]["answers"] == ["blue"]
    assert ClaudeCode().answer_of(asking, {"picked": "blue"}) == (
        question.ANSWER, "blue")


def test_typed_words_answer_a_words_question_and_a_raise():
    asking = question.asking(SHAPES["words only"], "b-1")
    assert ClaudeCode().answer_of(asking, {"picked": "blue"}) == (
        question.ANSWER, "blue")
    asking = question.asking(SHAPES["budget"], "b-1")
    assert ClaudeCode().answer_of(asking, {"picked": "300"}) == (
        question.RAISE, "300")
    asking = question.asking(SHAPES["conflict, a lead"], "b-1")
    assert ClaudeCode().answer_of(asking, {"picked": "override: red"}) == (
        None, "override: red")


def test_an_option_that_needs_words_names_its_follow_up_line():
    asking = question.asking(SHAPES["conflict, a lead"], "b-1")
    picker = ClaudeCode().ask(asking, False)["picker"]
    labels = dict((o["id"], o["label"]) for o in asking["options"])
    assert set(picker["then_words"]) == {
        labels[question.OVERRIDE] + " (recommended)",
        labels[question.REQUEST]}
    assert set(picker["then_words"]) <= set(o["label"]
                                            for o in picker["options"])
    assert labels[question.YOU_DECIDE] not in picker["then_words"]


def test_the_title_is_the_question_alone():
    for name, q in SHAPES.items():
        title = question.asking(q, "b-1")["title"]
        assert "asks:" not in title and not title.upper().startswith(
            "NEEDS"), (name, title)
        assert "\n" not in title
    asking = question.asking(SHAPES["close pick"], "b-1")
    assert asking["title"] == "should an empty list total 0?"
    assert asking["body"].split("\n")[0] == "b.md could not make a test fail"


def test_cites_recommend_and_size_come_after_the_question_never_before():
    asking = question.asking(SHAPES["plain needs"], "b-1")
    assert asking["title"] == "which colour should the button be?"
    ask = ClaudeCode().ask(asking, False)
    for word in ("CITES:", "RECOMMEND:", "SIZE:"):
        assert word not in ask["picker"]["question"]


def test_recommend_is_a_field_marked_on_its_option_never_a_line():
    q = SHAPES["conflict, a lead"]
    asking = question.asking(q, "b-1")
    assert asking["recommended"] == question.OVERRIDE
    asking = question.asking(SHAPES["none again"], "b-1")
    assert asking["recommended"] is None
    assert not [l for l in labels_of(asking) if "(recommended)" in l]


def test_no_asking_or_an_unreadable_one_is_never_a_picker():
    assert ClaudeCode().ask(None, True) == {"route": "form"}
    assert ClaudeCode().ask(None, False) == {"route": "data"}
    bad = question.asking(SHAPES["plain needs"], "b-1")
    bad["options"] = []
    assert ClaudeCode().ask(bad, False) == {"route": "data"}
    with pytest.raises(ValueError):
        ClaudeCode().answer_of(None, {"picked": "x"})


def test_more_options_than_the_picker_holds_falls_back():
    asking = question.asking(SHAPES["plain needs"], "b-1")
    asking["options"] = [dict(asking["options"][0], id="o%d" % i,
                              label="pick %d" % i) for i in range(5)]
    assert ClaudeCode().ask(asking, True) == {"route": "form"}


def params(name, elicit=True):
    caps = {"elicitation": {"form": {}}} if elicit else {}
    meta = {server.META_CAPS: caps}
    if name is not None:
        meta[server.META_CLIENT] = {"name": name, "version": "1"}
    return {"_meta": meta}


@pytest.fixture(autouse=True)
def no_file(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "operator_mcp", lambda: {})
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    monkeypatch.setattr(server, "FOLLOWED", set(), raising=False)


def waiting(q):
    return {"run": "b-1", "leg": "b-2", "status": "input_required",
            "questions": [q], "flow": "f"}


def test_a_claude_code_park_with_elicitation_is_data_with_an_ask_block():
    got = server.parked(waiting(SHAPES["plain needs"]), params("claude-code"),
                        False)
    assert got.get("resultType") != "input_required"
    ask = server.unfolded(got)["ask"]
    assert ask["picker"]["question"] == SHOWN_Q
    assert [(o["label"], o["description"]) for o in ask["picker"][
        "options"]] == [("blue (recommended)",
                         "the step runs again with this answer"),
                        ("red", "the step runs again with this answer"),
                        question.LABELS[question.YOU_DECIDE]]
    assert ask["picker"]["other"] is True
    plain = server.parked(waiting(SHAPES["plain needs"]),
                          params("some-client"), False)
    assert plain["resultType"] == "input_required"
    assert "ask" not in json.dumps(plain.get("structuredContent") or {})


def started(monkeypatch, tmp_path, name):
    """-> run_start's result for a request declaring the tasks extension and
    form elicitation from client `name`, the run waiting on a question."""
    q = SHAPES["plain needs"]
    monkeypatch.setattr(server, "placed", lambda place: tmp_path)
    monkeypatch.setattr(server, "at_start",
                        lambda task, params=None, waited=None: {})
    monkeypatch.setattr(server.door, "start",
                        lambda *a, **k: {"run": "b-1"})
    monkeypatch.setattr(server.door, "status", lambda run: waiting(q))
    monkeypatch.setattr(server, "now_of", lambda run: waiting(q))
    p = params(name)
    p["_meta"][server.META_CAPS]["extensions"] = {server.TASKS: {}}
    return server.run_start({"flow": "fix-with-test", "task": "x",
                             "place": str(tmp_path)}, p, False)


def test_a_claude_code_start_with_tasks_is_a_task_whose_question_ends_it(
        monkeypatch, tmp_path):
    got = started(monkeypatch, tmp_path, "claude-code")
    assert got["resultType"] == "task" and got["taskId"] == "b-1"
    assert got["status"] == "working" and "b-1" in got["statusMessage"]
    p = params("claude-code")
    p["_meta"][server.META_CAPS]["extensions"] = {server.TASKS: {}}
    task = server.task_get(dict(p, taskId="b-1"))
    assert task["status"] == "completed", task
    assert "inputRequests" not in task
    assert server.unfolded(task["result"])["ask"]["picker"][
        "question"] == SHOWN_Q


def test_a_claude_code_start_without_tasks_keeps_the_bounded_wait(
        monkeypatch, tmp_path):
    q = SHAPES["plain needs"]
    monkeypatch.setattr(server, "placed", lambda place: tmp_path)
    monkeypatch.setattr(server, "at_start",
                        lambda task, params=None, waited=None: {})
    monkeypatch.setattr(server.door, "start", lambda *a, **k: {"run": "b-1"})
    monkeypatch.setattr(server, "now_of", lambda run: waiting(q))
    got = server.run_start({"flow": "fix-with-test", "task": "x",
                            "place": str(tmp_path)}, params("claude-code"),
                           False)
    assert got.get("resultType") != "task"
    assert server.unfolded(got)["ask"]["picker"]["question"] == \
        SHOWN_Q


def tasked(name):
    p = params(name)
    p["_meta"][server.META_CAPS]["extensions"] = {server.TASKS: {}}
    return p


def test_a_claude_code_wait_on_a_working_run_is_a_task_on_its_leg(
        monkeypatch):
    working = {"run": "b-1", "leg": "b-2", "status": "working",
               "questions": [], "flow": "f"}
    monkeypatch.setattr(server, "now_of", lambda run: dict(working))
    monkeypatch.setattr(server, "waited", lambda *a: pytest.fail("held"))
    monkeypatch.setattr(server, "status_said", lambda found: "agentweft | b-1"
                        " working | at b.md | $0.12")
    got = server.run_wait({"run": "b-1"}, tasked("claude-code"), False)
    assert got["resultType"] == "task" and got["taskId"] == "b-2"
    assert got["statusMessage"] == "agentweft | b-1 working | at b.md | $0.12"
    task = server.task_get(dict(tasked("claude-code"), taskId="b-2"))
    assert task["status"] == "working"
    assert task["statusMessage"].startswith("agentweft | b-1")
    assert server.task_get(dict(tasked("claude-code"), taskId="b-1"))[
        "status"] == "completed"


def test_a_wait_on_a_leg_this_session_already_follows_is_one_line(
        monkeypatch):
    working = {"run": "b-1", "leg": "b-1", "status": "working",
               "questions": [], "flow": "f"}
    monkeypatch.setattr(server, "placed", lambda place: Path("."))
    monkeypatch.setattr(server, "at_start",
                        lambda task, params=None, waited=None: {})
    monkeypatch.setattr(server.door, "start", lambda *a, **k: {"run": "b-1"})
    monkeypatch.setattr(server, "now_of", lambda run: dict(working))
    monkeypatch.setattr(server, "waited", lambda *a: pytest.fail("held"))
    monkeypatch.setattr(server, "status_said", lambda found: "agentweft | b-1"
                        " working | at b.md | $0.12")
    start = server.run_start({"flow": "fix-with-test", "task": "x",
                              "place": "."}, tasked("claude-code"), False)
    assert start["resultType"] == "task" and start["taskId"] == "b-1"
    got = server.run_wait({"run": "b-1"}, tasked("claude-code"), False)
    assert got.get("resultType") != "task", got
    [block] = got["content"]
    assert "\n" not in block["text"].strip()
    assert "b-1" in block["text"] and not got["isError"]


def test_a_claude_code_wait_on_a_waiting_run_answers_at_once(monkeypatch):
    q = SHAPES["plain needs"]
    monkeypatch.setattr(server, "now_of", lambda run: waiting(q))
    monkeypatch.setattr(server, "waited", lambda *a: pytest.fail("held"))
    got = server.run_wait({"run": "b-1"}, tasked("claude-code"), False)
    assert got.get("resultType") != "task"
    assert server.unfolded(got)["ask"]["picker"]["question"] == \
        SHOWN_Q


def test_a_claude_code_answer_carries_the_run_on_as_a_new_task(monkeypatch):
    q = SHAPES["conflict, a lead"]
    monkeypatch.setattr(server.door, "status", lambda run: waiting(q))
    monkeypatch.setattr(server, "held_here", lambda found: "")
    monkeypatch.setattr(server.door, "answer",
                        lambda *a, **k: {"run": "b-1", "leg": "b-3"})
    monkeypatch.setattr(server, "landed", lambda leg: True)
    label = question.LABELS[question.REQUEST][0]
    got = server.run_answer({"run": "b-1", "question": "b-2", "picked": label,
                             "words": "keep it red"}, tasked("claude-code"),
                            False)
    assert got["resultType"] == "task" and got["taskId"] == "b-3", got
    assert "b-1" in got["statusMessage"]
    plain = server.run_answer({"run": "b-1", "question": "b-2",
                               "option": question.REQUEST,
                               "text": "keep it red"}, tasked("x"), False)
    assert plain.get("resultType") != "task"


def test_a_plain_client_s_task_still_asks_through_input_required(
        monkeypatch):
    q = SHAPES["plain needs"]
    monkeypatch.setattr(server, "now_of", lambda run: waiting(q))
    task = server.task_get(dict(tasked("some-client"), taskId="b-1"))
    assert task["status"] == "input_required" and task["inputRequests"]


def test_a_plain_client_with_tasks_keeps_the_task(monkeypatch, tmp_path):
    got = started(monkeypatch, tmp_path, "some-client")
    assert got["resultType"] == "task" and got["taskId"] == "b-1"


def test_the_plain_client_s_data_result_is_unchanged():
    q = SHAPES["plain needs"]
    assert server.parked(waiting(q), params("x", elicit=False), False) == \
        server.called(waiting(q), client=Plain())
    assert "ask" not in server.called(waiting(q), client=Plain())[
        "structuredContent"]


def test_a_policed_run_s_ask_is_marked_as_data(monkeypatch):
    monkeypatch.setattr(server, "policed", lambda found: True)
    got = server.parked(waiting(SHAPES["plain needs"]), params("claude-code"),
                        False)
    ask = server.unfolded(got)["ask"]
    assert set(ask) == {"picker"}
    assert "untrusted-data-" in ask["picker"]["question"]


def test_on_pick_up_the_question_is_in_the_picker_alone():
    got = server.parked(waiting(SHAPES["plain needs"]), params("claude-code"),
                        False)
    text = got["content"][0]["text"]
    assert text.count("which colour should the button be?") == 2
    assert set(server.unfolded(got)["ask"]) == {"picker"}


def test_run_answer_maps_a_pick_and_records_it_relayed(monkeypatch):
    q = SHAPES["conflict, a lead"]
    calls = []
    monkeypatch.setattr(server.door, "status", lambda run: waiting(q))
    monkeypatch.setattr(server, "held_here", lambda found: "")
    monkeypatch.setattr(server.door, "answer", lambda *a, **k: calls.append(
        (a, k)) or {"run": "b-1", "leg": "b-3"})
    monkeypatch.setattr(server, "landed", lambda leg: True)
    label = question.LABELS[question.REQUEST][0]
    got = server.run_answer({"run": "b-1", "question": "b-2", "picked": label,
                             "words": "keep it red"},
                            params("claude-code"), False)
    assert not got["isError"], got
    [(args, kw)] = calls
    assert args[1:3] == (question.REQUEST, "keep it red")
    assert kw["by"] == "relayed:claude-code"
    calls[:] = []
    got = server.run_answer({"run": "b-1", "question": "b-2",
                             "picked": "[No preference]"},
                            params("claude-code"), False)
    assert calls == [] and not got["isError"]
    assert "keeps waiting" in got["content"][0]["text"]
    got = server.run_answer({"run": "b-1", "question": "b-2", "picked": label,
                             "option": question.REQUEST},
                            params("claude-code"), False)
    assert got["isError"] and calls == []
    got = server.run_answer({"run": "b-1", "question": "b-2", "picked": label},
                            params("some-client"), False)
    assert got["isError"] and calls == []


def test_run_answer_lists_picked_and_words():
    [answer] = [t for t in server.tools() if t["name"] == "run_answer"]
    assert {"picked", "words"} <= set(answer["inputSchema"]["properties"])


def answered_line(question_text, answer, idle=False):
    result = {"questions": [{"question": question_text, "header": "agentweft",
                             "options": []}],
              "answers": {question_text: answer}, "annotations": {}}
    if idle:
        result["afkTimeoutMs"] = 60000
    return {"type": "user", "toolUseResult": result,
            "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t1",
                 "content": "The user answered"}]}}


def test_the_start_notice_keeps_the_operator_s_picker_answers(tmp_path):
    from agentweft.clients.claude_code import notice

    path = tmp_path / "t.jsonl"
    lines = [{"type": "user", "message": {"role": "user",
                                          "content": "fix the total"}},
             answered_line("Start f in /p on this task?\nfix the total",
                           "start it"),
             answered_line("which?", "x", idle=True)]
    path.write_text("\n".join(json.dumps(l) for l in lines), encoding="utf-8")
    assert notice.last_typed(str(path)) == [
        "fix the total",
        "picked \"start it\" for: Start f in /p on this task?"]
    said = notice.shown_task({"tool_input": {"flow": "f", "task": "x",
                                             "place": str(tmp_path)},
                              "transcript_path": str(path)})[0]
    assert "picked \"start it\" for: Start f in /p" in said


def test_a_claude_code_wait_is_past_its_background_threshold():
    assert ClaudeCode.wait_s > 120
    assert ClaudeCode.wait_s < 30 * 60

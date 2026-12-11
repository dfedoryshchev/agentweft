"""the dialog a run's question is asked in: its first line is the question
itself (who asks, at which step, and the question's own first line), since a
client may show only that line; the recommended option the RECOMMEND line
repeats is shown once; each answer says what it does on its own line of the
message, never in one joined field; and each label says what the answer
does."""
import sys

sys.path.insert(0, ".")
from agentweft.mcp import server
from agentweft.runner import events, question, ruling, said, stops

NL = chr(10)


def red_park(recommend="keep total an int", leads=True):
    text = ruling.red_asks("worker.md", "calc.py:2 already sums",
                           ["calc.py:2"], {"recommend": recommend,
                                           "size": "none"})
    stopped = {"step": "worker.md", "cause": stops.PARKED, "why": "x"}
    return question.of_stop(stopped, "r-1", role="worker", leads=leads,
                            question=text)


def said_of(q, monkeypatch):
    monkeypatch.setattr(said.door, "of_events", lambda run, since=None: [
        {"seq": 1, "type": events.QUESTION_ASKED, "data": {"question": q}}])
    return said.words_of(q["id"], 1)


def test_the_first_line_of_the_dialog_is_the_question():
    q = red_park()
    first = server.asking(q)["params"]["message"].split(NL)[0]
    assert first == ("worker at worker.md asks: NEEDS: worker.md could not"
                     " make a test fail, and asks: calc.py:2 already sums")


def test_the_rest_of_the_question_follows_its_first_line():
    q = red_park()
    lines = server.asking(q)["params"]["message"].split(NL)
    block = question.shown(q).split(NL)
    assert lines[1:len(block)] == block[1:]
    assert not any(l.startswith("asked by ") for l in lines)


def test_the_recommended_option_is_shown_once(monkeypatch):
    q = red_park()
    shown = question.shown(q).split(NL)
    assert [l for l in shown if l.endswith("keep total an int")] == [
        "RECOMMEND: keep total an int"]
    for face in (server.asking(q)["params"]["message"],
                 said_of(q, monkeypatch)):
        assert sum(1 for l in face.split(NL)
                   if l.endswith("keep total an int")) == 1, face


def test_an_option_the_recommend_line_does_not_repeat_is_shown():
    q = red_park(recommend=None)
    q2 = question.shaped("r-1", question.NEEDS, "worker", "worker.md",
                         NL.join(["NEEDS: which?", "OPTIONS:", "- blue",
                                  "- red", "RECOMMEND: red, it reads well"]),
                         [question.ANSWER], None)
    assert "- red" in question.shown(q2).split(NL)
    assert "- " + ruling.CLOSE in question.shown(q).split(NL)


def test_each_answer_says_what_it_does_on_its_own_line():
    q = red_park()
    asked = server.asking(q)["params"]
    lines = asked["message"].split(NL)
    for o in q["options"]:
        assert lines.count(o["label"] + ": " + o["effect"]) == 1, o
    option = asked["requestedSchema"]["properties"]["option"]
    assert NL not in option.get("description", "")
    for field in asked["requestedSchema"]["properties"].values():
        assert NL not in field.get("description", "")


def test_the_message_and_the_form_are_ascii():
    q = red_park()
    asked = server.asking(q)["params"]
    assert asked["message"].isascii()
    assert str(asked["requestedSchema"]).isascii()


def test_each_label_says_what_the_answer_does():
    q = red_park()
    labels = dict((o["id"], o["label"]) for o in q["options"])
    assert labels["answer"] == "reply in words"
    assert labels["close"] == "close: the request already holds"
    assert labels["override"] == "insist on a change"
    assert [o["id"] for o in q["options"]] == ["answer", "close", "override",
                                               "you-decide"]
    assert question.compose(q, "close") == ruling.CLOSE

"""the shown question is a filter over whole lines, never a re-reading: for
any text, the lines shown are the text's own lines, in order, each identical
to the byte, and every line left out is one of the two lines the runner
writes for the flow's lead, or an option its RECOMMEND line repeats word for
word. held over generated texts, over every writer of
a question through its real function, and over every step page the suite
keeps."""
import ast
import json
import random
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import test_shown_question as faces_of
from agentweft.runner import (asking, consult, lead, question, ruling, stops,
                              verbs, wrongtest)

NL = chr(10)
REPO = Path(__file__).resolve().parent.parent
RUNNER = REPO / "agentweft" / "runner"
SHAPES = REPO / "tests" / "fixtures" / "shown"


def holds(q):
    """the property, for one question object."""
    text = q["text"]
    shown = question.shown(q)
    lines, kept = text.split(NL), shown.split(NL) if shown else []
    i, last, left = 0, -1, []
    for line in kept:
        while i < len(lines) and lines[i] != line:
            left.append((i, lines[i]))
            i += 1
        assert i < len(lines), ("not a line of the text, in order", line)
        last = i
        i += 1
    left.extend((n, lines[n]) for n in range(i, len(lines)))
    plain = [l.rstrip("\r") for l in lines]
    for n, line in left:
        protocol = any(p.fullmatch(line.rstrip("\r"))
                       for p in question.PROTOCOL) or (
            line.startswith("- ")
            and "RECOMMEND: " + line.rstrip("\r")[2:] in plain)
        # the blank line ends after the last shown line are no lines of it
        assert protocol or (line == "" and n > last), ("left out", line)
    return shown


# generated texts


def parts(rng, step):
    lead_line = "- " + ruling.LEAD_TOLD + step + ruling.LEAD_TOLD_END
    note = ruling.RED_NOTE_A + ruling.CLOSE + ruling.RED_NOTE_B + step \
        + ruling.RED_NOTE_C + step + ruling.RED_NOTE_D
    keys = ["NEEDS: ", "CITES:", "OPTIONS:", "RECOMMEND: ", "SIZE: ",
            "SPLIT: ", "UNREAD: ", "needs: ", "cites:", "why: ", "source: ",
            "SPLIT (found by the architect): "]
    word = rng.choice(["total", "calc.py:3", "src\\calc.py:3", "caf" + chr(233),
                       "x" * 2000, "`close`", ""])
    return [rng.choice(keys) + word, "- " + word, "  @@ -2 +2 @@",
            "  -    assert total([]) == 0", "    +    x", "\t- tabbed",
            "  - " + word, "", lead_line, note, " " + lead_line,
            lead_line + " now", note.replace(step, step + " two", 1),
            "- anything else is told to " + step + ", which runs again with"
            " it", "- " + ruling.CLOSE, word + "\r"]


def generated(seed, count):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        step = rng.choice(["worker.md", "fix-it.v2.md", "a_b.md"])
        pool = parts(rng, step)
        lines = ["NEEDS: " + step + ruling.NO_RED + "x"] if rng.random() < .8 \
            else []
        lines += [rng.choice(pool) for _ in range(rng.randint(0, 14))]
        end = rng.choice(["", NL, NL + NL])
        crlf = rng.random() < .2
        text = NL.join(lines) + end
        if crlf:
            text = text.replace(NL, "\r" + NL)
        ids = rng.choice([[question.ANSWER], [question.ANSWER,
                                              question.CLOSE],
                          [question.CLOSE, question.OVERRIDE]])
        out.append(question.shaped("r-1", question.NEEDS, "w", step, text,
                                   ids, None))
    return out


def test_the_shown_lines_are_the_text_s_own_lines_in_order():
    for q in generated(1208, 500):
        holds(q)
        if not any(l.startswith("NEEDS: ") for l in q["text"].split(NL)):
            assert question.shown(q) == q["text"]
    empty = question.shaped("r-1", question.NEEDS, "w", "w.md", "",
                            [question.ANSWER], None)
    assert question.shown(empty) == ""


def test_a_line_near_a_lead_line_is_shown():
    step = "worker.md"
    near = [" - " + ruling.LEAD_TOLD + step + ruling.LEAD_TOLD_END,
            "- " + ruling.LEAD_TOLD + step + ruling.LEAD_TOLD_END + ".",
            "- " + ruling.LEAD_TOLD + "two words" + ruling.LEAD_TOLD_END,
            "- anything else is told to " + step + ", which runs again with"
            " it"]
    text = NL.join(["NEEDS: " + step + ruling.NO_RED + "x"] + near)
    q = question.shaped("r-1", question.NEEDS, "w", step, text,
                        [question.ANSWER, question.CLOSE], None)
    assert question.shown(q) == text


# every writer, through its real function


class Run(types.SimpleNamespace):
    def rule(self, *args, **kwargs):
        return None


def a_run(tmp_path, **more):
    return Run(lead="planner.md", workdir=str(tmp_path), start=None,
               kept=None, **more)


def stop(text, cause=stops.PARKED, runner=None, step="worker.md",
         leads=True):
    stopped = {"step": step, "cause": cause, "why": "x"}
    if runner is not None:
        stopped["runner"] = runner
    return question.of_stop(stopped, "r-1", role=step[:-3], leads=leads,
                            question=text)


def page(*lines):
    return NL.join(lines) + NL


def writers(tmp_path, monkeypatch):
    """-> [(the shape's name, its question object)], each text written by
    the function that writes it in the runner, on the ids `of_stop` gives
    its park."""
    out = []

    def add(name, q):
        assert q is not None, name
        out.append((name, q))

    w = str(tmp_path)
    one = page("NEEDS: which colour does the button take?", "CITES:",
               '- SPEC.md:4 "the button is blue"', "OPTIONS:", "- blue",
               "- red")
    add("W1 one", stop(ruling.asked_of(one, w)[1]))
    two = one + page("NEEDS: which size?", "OPTIONS:", "- small", "- large")
    numbered = ruling.asked_of(two, w)[1]
    add("W1 numbered", stop(numbered))
    monkeypatch.setattr(asking, "assumed_items", lambda run, step: [
        ("planner.md", 1, "the button is blue", [("SPEC.md", 4, 4)], "")])
    monkeypatch.setattr(asking, "spec_cites", lambda text, workdir, start,
                        now=False: [("SPEC.md", 4, 4)] if "SPEC.md:4" in text
                        else [])
    _, left = asking.assumed_answer(a_run(tmp_path), "worker.md", numbered,
                                    "r-0")
    assert left.startswith("NEEDS: which size?")
    add("W1 renumbered", stop(left))
    refused = page("REFUSED: the request is out of scope")
    add("W2 refused", stop(ruling.asked_of(refused, w)[1]))
    add("W2 park", stop(ruling.asked_of(page("VERDICT: park",
                                             "the spec is gone"), w)[1]))
    add("W3", stop(ruling.spec_change_of(page(
        "VERDICT: spec change request", "the request rewrites SPEC.md:2"))))
    for cites in ([], ["calc.py:2"]):
        for asked in ({}, {"recommend": "close it: calc.py:2 sums",
                           "size": "none"}):
            text = ruling.red_asks("worker.md", "calc.py:2 already sums",
                                   cites, asked)
            add("W4 first " + str(len(cites)) + str(len(asked)), stop(text))
            add("W4 none-again " + str(len(cites)) + str(len(asked)),
                stop(text, cause=stops.NONE_AGAIN))
    old = page("NEEDS: worker.md" + ruling.NO_RED + "calc.py:2 sums",
               "CITES:", "- calc.py:2", "OPTIONS:", "- " + ruling.CLOSE,
               "- anything else is told to worker.md, which runs again with"
               " it")
    add("W4 recorded", stop(old))
    add("W5", stop(ruling.question_of_conflict(
        ["SPEC.md:4"], ["the button is blue"], "make it red"),
        cause=stops.CONFLICT))
    add("W6", stop(ruling.question_of_start_tests(
        "worker.md", [("tests/t.py::test_a", "assert 3 == 4")]),
        cause=stops.CONFLICT))
    edits = [("tests/t.py::test_a", "changed"), ("tests/t.py::test_b",
                                                 "removed")]
    add("W7", stop(ruling.question_of_test_edits(
        "worker.md", edits, [("skip",), ()], [(2, "in one file")]),
        runner=ruling.edits_asked([t for t, _ in edits], held=True)))
    add("W8", stop(ruling.question_of_spec_lines(
        "implementer.md", [("SPEC.md", 3, "sums are ints", "sums are floats"),
                           ("SPEC.md", 4, "no floats", None)]),
        runner=ruling.lines_asked(["sums are ints", "no floats"]),
        step="implementer.md"))
    add("W9", stop(asking.asked_as("NEEDS: which total?", ["calc.py:3"],
                                   "the running one", "small")))
    monkeypatch.setattr(asking, "start_tests", lambda run, texts, dropped=None:
                        (["tests/test_a.py"], ["tests/test_a.py::test_one"]))
    monkeypatch.setattr(asking, "effect_seen", lambda *a: None)
    text, record = asking.risk_of(a_run(tmp_path), "planner.md",
                                  "NEEDS: may test_one change?", ["calc.py:3"],
                                  "let it change", "one test", ["x"], "")
    add("W10", stop(text, runner=record, step="planner.md"))
    monkeypatch.setattr(asking, "split_checked",
                        lambda run, split: ruling.THE_REQUEST)
    out_goes_up = consult.goes_up(a_run(tmp_path), "planner.md", "architect",
                                  "NEEDS: may test_one change?", "keep it",
                                  ["calc.py:3"], "small",
                                  ("test", "tests/test_a.py::test_one"))
    add("W17 test", stop(out_goes_up[0], runner=out_goes_up[1],
                         step="planner.md"))
    monkeypatch.setattr(asking, "start_tests", lambda run, texts, dropped=None:
                        ([], []))
    text, _ = asking.risk_of(a_run(tmp_path), "planner.md",
                             "NEEDS: which sum?", ["calc.py:3"], "the first",
                             "small", [], '"sum them" reads as a total, or as'
                             " a running total")
    add("W11 split", stop(text, step="planner.md"))
    split_up = consult.goes_up(a_run(tmp_path), "planner.md", "architect",
                               "NEEDS: which sum?", "the first", [], "small",
                               ("split", '"sum them" reads as a total, or as a'
                                " running total"))
    assert "SPLIT (found by the architect): " in split_up[0]
    add("W17 split", stop(split_up[0], step="planner.md"))
    not_test = consult.goes_up(a_run(tmp_path), "planner.md", "architect",
                               "NEEDS: which sum?", "the first", [], "small",
                               ("test", "tests/test_z.py::test_gone"))
    add("W17 not a start test", stop(not_test[0], step="planner.md"))
    beside_page = page("NEEDS: which sum?", "SPLIT: a reads as b, or as c",
                       "SPLIT: d reads as e, or as f")
    monkeypatch.setattr(asking, "answered_here", lambda run: [])
    monkeypatch.setattr(asking, "marked", lambda run, step, out, answered=():
                        [])
    monkeypatch.setattr(asking, "lead_questions",
                        lambda run, step, out, answered=(): [
                            ("NEEDS: which sum?", "the first", ["calc.py:3"],
                             "small", "", "")])
    said, _ = asking.lead_parks(a_run(tmp_path), "planner.md",
                                types.SimpleNamespace(output=beside_page,
                                                      block={}))
    assert said.count(NL + "SPLIT: ") == 2
    add("W11 beside", stop(said, step="planner.md"))
    monkeypatch.setattr(asking, "lead_questions",
                        lambda run, step, out, answered=(): [])
    said, _ = asking.lead_parks(a_run(tmp_path), "planner.md",
                                types.SimpleNamespace(output=beside_page,
                                                      block={}))
    assert said.startswith(asking.BESIDE)
    add("W11 BESIDE", stop(said, step="planner.md"))
    marks = ['spec: breaks SPEC.md:3 "sums are ints"']
    monkeypatch.setattr(ruling, "marks_asked", lambda *a, **k: None)
    monkeypatch.setattr(asking, "marked", lambda run, step, out, answered=():
                        list(marks))
    said, _ = asking.lead_parks(a_run(tmp_path), "planner.md",
                                types.SimpleNamespace(output="", block={}))
    assert said.startswith(asking.UNASKED)
    add("W12 UNASKED", stop(said, step="planner.md"))
    monkeypatch.setattr(asking, "lead_questions",
                        lambda run, step, out, answered=(): [
                            ("NEEDS: which sum?", "the first", ["calc.py:3"],
                             "small", "", "")])
    said, _ = asking.lead_parks(a_run(tmp_path), "planner.md",
                                types.SimpleNamespace(output="", block={}))
    add("W12 marks", stop(said, step="planner.md"))
    monkeypatch.setattr(asking, "marked", lambda run, step, out, answered=():
                        [])
    monkeypatch.setattr(asking, "lead_questions",
                        lambda run, step, out, answered=(): [])
    said, _ = asking.lead_parks(a_run(tmp_path), "planner.md",
                                types.SimpleNamespace(
                                    output=page("SPLIT - a reads as b"),
                                    block={}))
    assert said.startswith(asking.UNREAD)
    add("W12 UNREAD", stop(said, step="planner.md"))
    said, _ = asking.needs_risk(a_run(tmp_path), "worker.md",
                                ruling.asked_of(one, w)[1],
                                page("NEEDS: x", "SPLIT - a reads as b"))
    assert said.split(NL)[-1].startswith("UNREAD: ")
    add("W13", stop(said))
    monkeypatch.setattr(asking, "cite_line", lambda run, cite, now=True: (
        "the line at " + cite, "start"))
    add("W14", stop(asking.finding_question(a_run(tmp_path), [
        ("spec line 3 and calc.py:4 disagree", [("SPEC.md:3", "calc.py:4")]),
        ("spec line 9 is untested", [("SPEC.md:9",)])])))
    add("W15 marks", stop(asking.not_shown(
        a_run(tmp_path), list(marks), "no sibling test shows it")))
    _, said = asking.sibling_unfixed(a_run(tmp_path, state_unread="the"
                                           " marks could not be read"))
    add("W15 unread", stop(said))
    add("W16 one", stop(wrongtest.asked("worker.md", "tests/t.py::a",
                                        "asserts 4", 'SPEC.md:2 "x"',
                                        wrongtest.THEIRS)))
    add("W16 many", stop(wrongtest.asked_all("worker.md", [
        ("tests/t.py::a", "asserts 4", 'SPEC.md:2 "x"'),
        ("tests/t.py::b", "", 'SPEC.md:2 "x"')])))
    fact = types.SimpleNamespace(
        id="T-3", scopes=["calc.py"], claim="sums drift past a cent",
        get=lambda k: {"why": "seen in  the review",
                       "source": "reviewer.md"}[k])
    add("W18", stop(lead.ticket_question(fact)))
    _, closing, record = faces_of.closing_claim(monkeypatch)
    add("W19", stop(closing, runner=record))
    first = ruling.red_asks("worker.md", "calc.py:2 already sums",
                            ["calc.py:2"], {"recommend": "close it"})
    add("W20 on W4", stop(lead.passed(first, "it asked the operator")))
    add("W20 on W9", stop(lead.passed(asking.asked_as(
        "NEEDS: which total?", ["calc.py:3"], "", ""), "no line cited")))
    no_lead = asking.no_lead_question(
        a_run(tmp_path), "worker.md", types.SimpleNamespace(block={
            "state": asking.PRESENT, "questions": [{
                "question": "which total?", "recommend": "the running one",
                "size": "small"}]}), object())
    assert no_lead.split(NL)[0] == "NEEDS: which total?"
    add("W21 no lead", stop(no_lead))
    no_lead = asking.no_lead_question(
        a_run(tmp_path), "worker.md", types.SimpleNamespace(block={
            "state": asking.PRESENT, "questions": [
                {"question": "which total?", "recommend": "the running one",
                 "size": "small"},
                {"question": "which size?", "recommend": "the small one"}]}),
        object())
    assert no_lead.split(NL) == [
        "NEEDS: 1. which total?", "RECOMMEND: the running one", "SIZE: small",
        "NEEDS: 2. which size?", "RECOMMEND: the small one"]
    add("W21 no lead parts", stop(no_lead))
    no_lead = asking.no_lead_question(
        a_run(tmp_path), "worker.md", types.SimpleNamespace(block={
            "state": asking.PRESENT, "questions": [
                {"question": "which total?", "recommend": "the running one,"
                 " as sum", "options": ["the running one", "the last one"],
                 "size": "small"},
                {"question": "which size?", "recommend": "small, as now",
                 "options": ["small", "large"]}]}),
        object())
    assert no_lead.split(NL) == [
        "NEEDS: 1. which total?", "OPTIONS:", "- the running one",
        "- the last one", "RECOMMEND: the running one, as sum", "SIZE: small",
        "NEEDS: 2. which size?", "OPTIONS:", "- small", "- large",
        "RECOMMEND: small, as now"]
    add("W21 no lead options", stop(no_lead))
    add("pause", stop("the operator paused the run before tester.md"))
    add("budget", stop("max_calls 4 reached", cause=stops.BUDGET))
    add("takeover", question.of_stop({
        "step": "worker.md", "cause": stops.PARKED, "why": "the connector is"
        " out", "question": {"kind": question.TAKEOVER,
                             "recommended": question.WAIT}}, "r-1"))
    return out


def test_every_writer_s_question_is_shown_line_for_line(tmp_path,
                                                        monkeypatch):
    found = writers(tmp_path, monkeypatch)
    for name, q in found:
        shown = holds(q)
        for face in faces_of.faces(q, monkeypatch):
            faces_of.kept(q, face)
            faces_of.once(q, face)
        lines = q["text"].split(NL)
        if name.startswith("W4"):
            assert "- " + ruling.CLOSE in shown.split(NL), name
            assert question.CLOSE in question.ids_of(q), name
            if name == "W4 recorded":
                assert lines[-2] in shown.split(NL)
            else:
                assert not any(p.fullmatch(l) for p in question.PROTOCOL
                               for l in shown.split(NL)), name
        elif name.startswith("W20"):
            assert shown.split(NL)[-2:] == lines[-2:], name
        else:
            assert shown == q["text"].rstrip(NL), name
    by = dict(found)
    numbered = by["W1 numbered"]["text"].split(NL)
    second = numbered.index("NEEDS: 2. which size?")
    assert numbered[second - 2:second] == ["- blue", "- red"]
    assert "- small" in numbered[second:]


def needs_constants():
    """-> {(module, function)} of every function of the runner holding a
    string that opens "NEEDS: ", the module's own constants as "<module>"."""
    out = set()
    for path in sorted(RUNNER.glob("*.py")):
        tree = ast.parse(path.read_bytes().decode("utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for inner in ast.walk(node):
                    if isinstance(inner, ast.Constant) and isinstance(
                            inner.value, str) and inner.value.startswith(
                                "NEEDS: "):
                        out.add((path.stem, node.name))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                    isinstance(c, ast.Constant) and isinstance(c.value, str)
                    and c.value.startswith("NEEDS: ")
                    for c in ast.walk(node.value)):
                out.add((path.stem, "<module>"))
    return out


# the functions that write a question the operator can be shown, each
# walked above by the shape it writes
WRITERS = {
    ("ruling", "question_of"): "W1 one",
    ("ruling", "asked_of"): "W2 park",
    ("ruling", "spec_change_of"): "W3",
    ("ruling", "red_asks"): "W4 first 12",
    ("ruling", "question_of_conflict"): "W5",
    ("ruling", "question_of_start_tests"): "W6",
    ("ruling", "question_of_test_edits"): "W7",
    ("ruling", "question_of_spec_lines"): "W8",
    ("asking", "assumed_answer"): "W1 renumbered",
    ("asking", "finding_question"): "W14",
    ("asking", "not_shown"): "W15 marks",
    ("asking", "sibling_unfixed"): "W15 unread",
    ("asking", "lead_questions"): "W12 marks",
    ("asking", "no_lead_question"): "W21 no lead",
    ("asking", "<module>"): "W11 BESIDE",
    ("lead", "ticket_question"): "W18",
    ("run", "closing_claim"): "W19",
    ("wrongtest", "asked"): "W16 one",
    ("wrongtest", "asked_all"): "W16 many",
}
# the functions that only read the words back, or write them where no face
# shows them (the lead's own record of a redo past the cap)
READERS = {("asking", "stopped_decided"), ("asking", "cap_pass"),
           ("asking", "own_options"),
           ("consult", "wanted"), ("loop", "go"), ("once", "steps_of"),
           ("ruling", "close_pick"), ("run", "ruled_no_change"),
           ("question", "shown")}


def test_every_writer_of_a_question_is_walked(tmp_path, monkeypatch):
    assert needs_constants() == set(WRITERS) | READERS
    names = dict(writers(tmp_path, monkeypatch))
    for name in WRITERS.values():
        assert name in names, name


# the two lines match the writer, and no other writer's line


def test_only_the_lead_s_two_lines_match_the_protocol(tmp_path, monkeypatch):
    for step in ("worker.md", "fix-it.v2.md", "a_b.md"):
        text = ruling.red_asks(step, "calc.py:2 sums", ["calc.py:2"],
                               {"recommend": "close it"})
        hit = [l for l in text.split(NL)
               if any(p.fullmatch(l) for p in question.PROTOCOL)]
        assert hit == [
            "- " + ruling.LEAD_TOLD + step + ruling.LEAD_TOLD_END,
            ruling.RED_NOTE_A + ruling.CLOSE + ruling.RED_NOTE_B + step
            + ruling.RED_NOTE_C + step + ruling.RED_NOTE_D]
    for name, q in writers(tmp_path, monkeypatch):
        if name.startswith(("W4 first", "W4 none", "W20 on W4")):
            continue
        assert not any(p.fullmatch(l) for p in question.PROTOCOL
                       for l in q["text"].split(NL)), name


# every step page the suite keeps, and the thirteen shapes


def pages():
    out = []
    for path in sorted((REPO / "evals").rglob("recording.json")):
        for call in json.loads(path.read_bytes().decode("utf-8"))["calls"]:
            if call.get("say"):
                out.append((path.parent.name + " " + call["step"],
                            call["step"], call["say"]))
    records = REPO / "tests" / "fixtures"
    for path in sorted(records.rglob("steps/*.md")):
        step = path.name.split("-", 1)[1]
        out.append((path.as_posix(), step,
                    path.read_bytes().decode("utf-8")))
    for path in sorted((REPO / "tests" / "lead_questions").glob("*.md")):
        out.append((path.name, "planner.md",
                    path.read_bytes().decode("utf-8")))
    return out


def test_every_kept_step_page_round_trips(tmp_path, monkeypatch):
    asked = 0
    found = pages()
    assert len(found) > 50
    for name, step, said in found:
        got = ruling.asked_of(said, str(tmp_path))
        texts = [got[1]] if got and got[0] == ruling.ASKED else []
        red = ruling.no_red(step, said, str(tmp_path))
        if red:
            texts.append(red)
        for text in texts:
            asked += 1
            q = stop(text, step=step)
            holds(q)
            for face in faces_of.faces(q, monkeypatch):
                faces_of.kept(q, face)
    assert asked > 0


@pytest.mark.parametrize("path", sorted(SHAPES.glob("*.md")),
                         ids=lambda p: p.stem)
def test_each_recorded_shape_round_trips(path, monkeypatch):
    text = path.read_bytes().decode("utf-8").replace("\r\n", NL)
    q = stop(text, step="worker.md")
    shown = holds(q)
    for face in faces_of.faces(q, monkeypatch):
        faces_of.kept(q, face)
        faces_of.once(q, face)
    if ruling.close_pick("worker.md", text) is None:
        assert shown == text.rstrip(NL)


def test_the_thirteen_shapes_are_there():
    assert len(list(SHAPES.glob("*.md"))) == 13

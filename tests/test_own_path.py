"""what breaks on the path the request builds is put right in the run, whatever
line its finder cites; what lies far off it costs nobody a pass past the one
that reads it on the code.

each ADJACENT item says on a line of its own whether it is on the request's
path. the flow's lead rules on one marked `yes`, on one that says neither, and
on one marked `no` where that cannot be taken: before the code was written, or
in a file this run changed. a ruling is asked for again once the code it cites
changed. what the lead does not send back is said on the head, on the
request's path or beside it; nothing here asks the person or stops a run.
"""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.orchestrate import facts
from agentweft.runner import asking, besides, engine, front, handoff, stops
from agentweft.runner import fate, ownpath, summary

import test_already_broken as ab
import test_beside_request as br
import test_lead as tl

NL = chr(10)
SHARED = "told ends in a second line, against TASK.md:4, at calc.py:6"
MARK = 'spec: breaks TASK.md:4, already at calc.py:6 "return said + chr(10)"'
PUT_RIGHT = br.THROUGH.replace("said + chr(10)", "said")
TWICE = ab.ALL + ["planner.md"] + ab.ALL[1:]


def through(tmp_path, monkeypatch, item=SHARED, finder="reviewer.md", **kw):
    return br.late(tmp_path, monkeypatch, finder, br.THROUGH, item, MARK,
                   PUT_RIGHT, **kw)


@pytest.mark.parametrize("path", ["yes", None, "no", "maybe"], ids=[
    "marked yes", "the older form, no mark", "marked no, in a file it changed",
    "a mark that says neither"])
@pytest.mark.parametrize("finder", ["reviewer.md", "worker.md"])
def test_a_breach_through_a_shared_line_is_fixed_though_only_that_is_cited(
        tmp_path, monkeypatch, path, finder):
    asked, _, code, folder, place = through(tmp_path, monkeypatch, path=path,
                                            finder=finder)
    assert asked.count("tester.md") == 2, asked
    assert code == stops.EXIT_OK
    assert "return said" + NL in (place / "calc.py").read_text(
        encoding="utf-8")
    head = br.head_of(folder)
    assert SHARED in head.split(front.PUT_RIGHT + NL)[1].split(NL)[0]
    assert front.OWN_LEFT not in head and front.BESIDE_LEFT not in head
    assert not (folder / "question.md").exists()


@pytest.mark.parametrize("item, path", [
    ("told ends in a second line, at calc.py:14", "no"),
    ("told ends in a second line, at calc.py:13-14", "no"),
    ("told ends in a second line", "yes"),
    ("told ends in a second line, against TASK.md:4", None)],
    ids=["its own line, no spec line", "a range that holds its own line",
         "no line at all", "a spec line alone"])
def test_an_item_with_no_pair_of_lines_reaches_the_lead_all_the_same(
        tmp_path, monkeypatch, item, path):
    asked, prompts, code, _, _ = through(tmp_path, monkeypatch, item=item,
                                         path=path)
    assert asked.count("tester.md") == 2, asked
    assert code == stops.EXIT_OK
    assert "told ends in a second line" in prompts[4]


def test_a_fault_that_breaks_no_spec_line_can_be_sent_back(tmp_path,
                                                           monkeypatch):
    says = ("FIX 1: the request for told" + NL + "spec: breaks the request,"
            ' already at calc.py:14 "return show(str(mul(a, b)))"' + NL)
    asked, prompts, code, folder, _ = through(
        tmp_path, monkeypatch, item="told(None, 2) dies, at calc.py:14",
        says=says)
    assert asked == TWICE[:4] + TWICE[5:] + [tl.ACCEPT, tl.RETRO]
    assert "breaks the request, already at calc.py:14" in prompts[5]
    # the round put another line right, so nobody can tell of this one
    assert code == stops.EXIT_OK
    assert "but no line it cites changed" in br.head_of(folder).split(
        front.UNSETTLED + NL)[1].split(NL)[0]


@pytest.mark.parametrize("finder, plan", [
    ("planner.md", None), ("tester.md", None),
    ("planner.md", tl.PLAN + "  " + MARK + NL)],
    ids=["the planner", "the tester", "a mark of the plan"])
def test_an_item_found_before_the_code_is_read_again_once_it_is_built(
        tmp_path, monkeypatch, finder, plan):
    monkeypatch.setattr(tl, "PLAN", plan or tl.PLAN)
    item = SHARED.replace("told ends", "show ends")
    asked, prompts, code, folder, place = through(
        tmp_path, monkeypatch, finder=finder, path="no",
        item=item if plan is None else "search is slow, at conftest.py:1",
        says=None if plan is None else "DECIDED 1: beside the request" + NL
        + "why: slow is not wrong" + NL + "FIX 2: TASK.md:4 for told" + NL
        + MARK + NL)
    assert "rule on it again, on the code as it is now" in prompts[3]
    assert asked[:4] == ["planner.md", "tester.md", "worker.md",
                         "planner.md"], asked
    assert asked.count("tester.md") == 2 and code == stops.EXIT_OK
    assert "return said" + NL in (place / "calc.py").read_text(
        encoding="utf-8")


def test_one_far_off_defect_four_steps_name_costs_one_pass(tmp_path,
                                                           monkeypatch):
    monkeypatch.setattr(tl, "BEFORE", br.SHOW)
    far = "show ends in a second line, against TASK.md:4, at calc.py:6"
    asked, _, code, folder, _ = tl.run_it(
        tmp_path, monkeypatch, "build-feature", {
            "planner.md": [br.page(tl.PLAN, far), br.BESIDE],
            "tester.md": [br.page(tl.TESTER, far)],
            "worker.md": [br.page(tl.WORKER, far)],
            "reviewer.md": [br.page(tl.OK, far)],
            "reviewer-runs.md": [br.page(tl.OK, far)]}, {
            "tester.md": [("tests/test_mul.py", tl.TEST)],
            "worker.md": [("calc.py", br.SHOW + ab.MUL)]},
        start=[("TASK.md", br.ONE_LINE)])
    assert asked == br.ONCE + [tl.ACCEPT, tl.RETRO]
    assert code == stops.EXIT_OK
    assert not (folder / "question.md").exists()
    [said, _] = br.lines(folder, (front.BESIDE_LEFT,))
    assert "ruled beside by planner.md" in said and "F-0001" in said


@pytest.mark.parametrize("says, group, words", [
    ("DECIDED 1: beside the request" + NL + "why: only show does" + NL,
     front.BESIDE_LEFT, "ruled beside by planner.md"),
    ("ESCALATE 1: show may be meant so" + NL, front.UNSETTLED,
     fate.LEFT + "show may be meant so"),
    ("ESCALATE: ask" + NL, front.UNSETTLED, fate.LEFT + "ask"),
    ("it is fine, I think" + NL, front.UNSETTLED,
     "in calc.py, which this run changed, not ruled on since; "
     + fate.ASK_SAID[fate.NOT_READ]),
    ("DECIDED 1: leave it, tests/test_old.py::test_old holds it" + NL
     + "why: it is an old test" + NL, front.BESIDE_LEFT, "by planner.md")],
    ids=["beside it", "escalated", "all escalated", "in no form",
         "a decision that names a start test"])
def test_the_lead_s_word_is_on_the_head_and_never_parks(
        tmp_path, monkeypatch, says, group, words):
    asked, _, code, folder, place = through(tmp_path, monkeypatch, says=says)
    again = ["planner.md"] if fate.ASK_SAID[fate.NOT_READ] in words else []
    assert asked == ab.ALL[:4] + ["planner.md", "reviewer-runs.md"] + again \
        + [tl.ACCEPT, tl.RETRO]
    assert code == stops.EXIT_OK
    assert not (folder / "question.md").exists()
    line = br.head_of(folder).split(group + NL)[1].split(NL)[0]
    assert SHARED in line and words in line
    assert [f.id for f in facts.read(place) if f.kind == facts.TICKET] == [
        "F-0001"]


def test_an_own_breach_the_lead_answers_in_no_form_is_said_on_its_path(
        tmp_path, monkeypatch):
    _, _, code, folder, _ = through(tmp_path, monkeypatch, path="yes",
                                    says="fine" + NL)
    assert code == stops.EXIT_PART
    head = br.head_of(folder)
    line = head.split(front.OWN_LEFT + NL)[1].split(NL)[0]
    assert SHARED in line and "its finder marks it so" in line
    assert front.BESIDE_LEFT not in head


PLAIN = NL.join([
    "name: plain", "lead: planner", "steps:", "  - role: planner",
    "    prompt: planner.md", "    writes: none", "  - role: worker",
    "    prompt: worker.md", "    writes: product", "  - role: reviewer",
    "    prompt: reviewer.md", "    writes: none", ""])


def plain_flow(tmp_path, monkeypatch, spec=PLAIN):
    flows = tmp_path / "flows"
    (flows / "plain").mkdir(parents=True)
    (flows / "plain" / "flow.yaml").write_text(spec, encoding="utf-8")
    for name in ("planner", "worker", "reviewer"):
        (flows / "plain" / (name + ".md")).write_text(
            "do it: {TASK}" + NL, encoding="utf-8")
    monkeypatch.setattr(tl, "FLOWS", flows)
    started = engine.main

    def main():
        # the flow holds no step to a red test, so its product step runs only
        # with the tests skipped by name
        sys.argv = sys.argv + ["--skip-tests", "no test gate"]
        return started()
    monkeypatch.setattr(engine, "main", main)


def test_a_fix_no_step_can_be_sent_out_for_is_said_not_fixed(tmp_path,
                                                             monkeypatch):
    plain_flow(tmp_path, monkeypatch)
    monkeypatch.setattr(tl, "BEFORE", br.SHOW)
    asked, _, code, folder, _ = tl.run_it(
        tmp_path, monkeypatch, "plain", {
            "planner.md": [tl.PLAN, "FIX 1: TASK.md:4 for told" + NL + MARK
                           + NL], "worker.md": [tl.WORKER],
            "reviewer.md": [br.page(tl.OK, SHARED, mark="yes")]},
        {"worker.md": [("calc.py", br.THROUGH)]},
        start=[("TASK.md", br.ONE_LINE)])
    assert asked.count("worker.md") == 1 and asked.count("planner.md") == 2
    assert code == stops.EXIT_PART
    head = br.head_of(folder)
    line = head.split(front.OWN_LEFT + NL)[1].split(NL)[0]
    assert SHARED in line and fate.NO_STEP in line
    assert front.BESIDE_LEFT not in head


def test_a_flow_with_no_lead_says_what_nobody_ruled_on(tmp_path, monkeypatch):
    plain_flow(tmp_path, monkeypatch, PLAIN.replace("lead: planner",
                                                    "lead: none"))
    monkeypatch.setattr(tl, "BEFORE", br.SHOW)
    asked, _, code, folder, _ = tl.run_it(
        tmp_path, monkeypatch, "plain", {
            "planner.md": [tl.PLAN], "worker.md": [tl.WORKER],
            "reviewer.md": [br.page(tl.OK, SHARED)]},
        {"worker.md": [("calc.py", br.THROUGH)]},
        start=[("TASK.md", br.ONE_LINE)])
    assert asked.count("planner.md") == 1 and code == stops.EXIT_OK
    [line] = br.lines(folder, (front.UNSETTLED,))[:-1]
    assert "marked beside by reviewer.md in calc.py, which this run changed," \
        " not ruled on since" in line


def test_what_the_lead_finds_while_it_answers_keeps_its_line(tmp_path,
                                                             monkeypatch):
    lead = br.page(tl.DECIDED, br.UNSORTED)
    out = tl.run_it(tmp_path, monkeypatch, "build-feature", {
        "planner.md": [tl.PLAN, lead], "tester.md": [tl.TESTER],
        "worker.md": [tl.NEEDS, tl.WORKER], "reviewer.md": [tl.OK],
        "reviewer-runs.md": [tl.OK]}, {
        "tester.md": [("tests/test_mul.py", tl.TEST)],
        "worker.md": [("", ""), ("calc.py", tl.AFTER)]}, start=br.START)
    [said] = br.left(out[3])
    assert br.UNSORTED in said and besides.UNPLACED not in said
    [ticket] = [f for f in facts.read(out[4]) if f.kind == facts.TICKET]
    assert ticket.get("where").startswith("search.py:2")


def test_an_item_of_a_go_cut_short_by_its_question_is_not_lost(tmp_path,
                                                               monkeypatch):
    asks = br.page(tl.NEEDS, SHARED, mark="yes")
    monkeypatch.setattr(tl, "BEFORE", br.SHOW)
    asked, _, code, folder, place = tl.run_it(
        tmp_path, monkeypatch, "build-feature", {
            "planner.md": [tl.PLAN, tl.DECIDED, "FIX 1: TASK.md:4 for told"
                           + NL + MARK + NL],
            "tester.md": [tl.TESTER], "worker.md": [asks, tl.WORKER],
            "reviewer.md": [tl.OK], "reviewer-runs.md": [tl.OK]}, {
            "tester.md": [("tests/test_mul.py", tl.TEST),
                          ("tests/test_mul.py", br.TOLD_TEST)],
            "worker.md": [("", ""), ("calc.py", br.THROUGH),
                          ("calc.py", PUT_RIGHT)]},
        start=[("TASK.md", br.ONE_LINE)])
    assert asked.count("planner.md") == 3 and asked.count("tester.md") == 2
    assert code == stops.EXIT_OK
    assert "return said" + NL in (place / "calc.py").read_text(
        encoding="utf-8")


def test_a_carried_on_run_reads_what_the_leg_before_it_found(tmp_path,
                                                             monkeypatch):
    """the first leg finds it, marked no, before the code, and parks; the leg
    that carries it on builds through that line."""
    monkeypatch.setattr(tl, "BEFORE", br.SHOW)
    asked, _, code, first, place = tl.run_it(
        tmp_path, monkeypatch, "build-feature", {
            "planner.md": [br.page(tl.PLAN, SHARED.replace("told", "show")),
                           "ESCALATE: the operator's call" + NL,
                           "FIX 1: TASK.md:4 for told" + NL + MARK + NL],
            "tester.md": [tl.TESTER], "worker.md": [tl.NEEDS, tl.WORKER],
            "reviewer.md": [tl.OK], "reviewer-runs.md": [tl.OK]}, {
            "tester.md": [("tests/test_mul.py", tl.TEST),
                          ("tests/test_mul.py", br.TOLD_TEST)],
            "worker.md": [("", ""), ("calc.py", br.THROUGH),
                          ("calc.py", PUT_RIGHT)]},
        start=[("TASK.md", br.ONE_LINE)])
    assert code == stops.EXIT_STOP
    monkeypatch.setattr(sys, "argv", [
        "run.py", "build-feature", "--force", "--flows", str(tl.FLOWS),
        "--resume", first.name, "--answer", "keep"])
    assert engine.main() == stops.EXIT_OK
    assert asked.count("planner.md") == 3 and asked.count("tester.md") == 2
    [again] = [p for p in (tmp_path / "runs").iterdir()
               if p.is_dir() and p != first]
    assert "show ends in a second line" in br.head_of(again).split(
        front.PUT_RIGHT + NL)[1].split(NL)[0]


@pytest.mark.parametrize("line, said", [
    ("  on the request's path: yes", "yes"), ("on the request\u2019s path: No.",
                                             "no"),
    ("on the request's own path: `no`", "no"),
    ("on the request's path: no, only search uses it", "no"),
    ("on the request's path: not sure", "unread"),
    ("on the request's path: yes or no", "unread"),
    ("on the request's path:", "unread"), ("on the path: yes", None),
    ("", None), (None, None)])
def test_the_mark_is_a_typed_line_and_no_other_word_is_one(line, said):
    assert handoff.on_path(line) == said


def test_the_mark_is_the_item_s_own_line_and_no_part_of_its_words():
    block = handoff.parse(br.page("done", br.RAW, mark="yes"))
    [item] = block["adjacent"]
    assert summary.beside(item) == {"defect": br.RAW, "fixed": False,
                                    "test": "", "path": "yes"}
    assert asking.split_found(item) == (br.RAW, False, "")
    old = handoff.parse(br.page("done", br.RAW, mark=None))["adjacent"][0]
    assert summary.beside(old) == {"defect": br.RAW, "fixed": False,
                                   "test": ""}


def names(text, n):
    return [name for _, found in ownpath.holders(text.split(NL), n)
            for name in found]


PY = NL.join(["LIMIT = 5", "", "class Page(object):", "    size = 1", "",
              "    def show(self,", "             said):", "        # a remark",
              "        if said:", "            return (said +",
              "                    chr(10))", "", "x = LIMIT"])
JS = NL.join(["export const Row = ({ said }) => {", "  useEffect(() => {",
              "    tick(said)", "  }, [])", "  return (", "    <div>",
              "      {said}", "    </div>", "  )", "}", "",
              "export function show(", "  said,", ") {", "  if (said) {",
              "    go()", "  } else {", "    return said + '\\n'", "  }", "}"])
CS = NL.join(["public class Page", "{", "    public async Task<int> Show(int x)",
              "    {", "        return x;", "    }", "}"])
GO = NL.join(["func (p *Page) Show(said string) string {",
              "\treturn said + \"\\n\"", "}"])
SQL = NL.join(["CREATE FUNCTION show(said text)", "BEGIN", "  RETURN said;",
               "END"])


@pytest.mark.parametrize("text, n, said", [
    (PY, 10, ["show", "Page"]), (PY, 6, ["show", "Page"]), (PY, 4, ["Page"]),
    (PY, 1, ["LIMIT"]), (PY, 13, []), (JS, 3, ["Row"]),
    (JS, 7, ["Row"]), (JS, 18, ["show"]), (CS, 5, ["Show", "Page"]),
    (GO, 2, ["Show"]), (SQL, 3, []),
    ("def \u00e9crire(a):" + NL + "    return a", 2, ["\u00e9crire"]),
    ("x = " + "a = b : " * 9000 + "(" + NL + "  y", 2, [])],
    ids=["python, past a remark and a split head", "the head itself",
         "a class's own line", "a value named at the top", "a plain line",
         "a hook in a component", "a tag in a component",
         "past an else and a split head", "braces of their own",
         "a method with a receiver", "a block with no head of its own",
         "a name that is no ascii", "a generated line"])
def test_the_blocks_a_line_sits_in_are_named_in_any_language(text, n, said):
    assert names(text, n) == said


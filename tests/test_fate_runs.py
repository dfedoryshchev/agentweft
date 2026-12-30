"""whole runs that leave a defect: the head says what became of it, the ones
on the request's own path first, each with its ticket, and a breach that is
still in the code is never said fixed or beside the request."""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.clients.claude_code import render
from agentweft.orchestrate import facts
from agentweft.runner import fate, front, stops

import test_already_broken as ab
import test_beside_request as br
import test_lead as tl
import test_own_path as op

NL = chr(10)
FIX = "FIX 1: TASK.md:4 for told" + NL + op.MARK + NL
BESIDE = "DECIDED 1: beside the request" + NL + "why: only show does" + NL
OTHER = (tl.TEST + NL + NL + "def test_told_has_the_number():" + NL
         + "    from calc import told" + NL + NL
         + '    assert told(2, 3).startswith("= 6")' + NL)
WEAK = OTHER.replace('"= 6"', '"6"')
BLANK = br.THROUGH.replace("said + chr(10)", "said + chr(10)  # end")
OWN_WAY = br.THROUGH.replace("show(str(mul(a, b)))", "str(mul(a, b))")


def go(tmp_path, monkeypatch, planner, tester=None, worker=None,
       reviewer=None, codes=(br.THROUGH, op.PUT_RIGHT), tests=None, start=(),
       runs=None):
    monkeypatch.setattr(tl, "BEFORE", br.SHOW)
    return tl.run_it(tmp_path, monkeypatch, "build-feature", {
        "planner.md": planner, "tester.md": tester or [tl.TESTER],
        "worker.md": worker or [tl.WORKER],
        "reviewer.md": reviewer or [tl.OK],
        "reviewer-runs.md": runs or [tl.OK]}, {
        "tester.md": tests or [("tests/test_mul.py", tl.TEST),
                               ("tests/test_mul.py", br.TOLD_TEST)],
        "worker.md": [("calc.py", c) for c in codes]},
        start=[("TASK.md", br.ONE_LINE)] + list(start))


def under(folder, label):
    """-> the items of the head's group `label`, [] when it holds none."""
    lines, out = br.head_of(folder).split(NL), []
    if label not in lines:
        return out
    for line in lines[lines.index(label) + 1:]:
        if not line.startswith("- "):
            break
        if not line.startswith("- " + front.TAKE_UP):
            out.append(line)
    return out


def tickets(place):
    return [f for f in facts.read(place) if f.kind == facts.TICKET
            and f.status == facts.LIVE]


def broken(place):
    return "return said + chr(10)" in (place / "calc.py").read_text(
        encoding="utf-8")


def top(folder):
    return br.head_of(folder).split(NL)[0]


@pytest.mark.parametrize("tests, code, sure, why", [
    (tl.TEST, br.THROUGH, True, "and no product file changed since"),
    (OTHER, br.THROUGH.replace("show(str(", 'show("= " + str('), False,
     "worker.md changed the code since and"
     " tests/test_mul.py::test_told_has_the_number went from red to green, but"
     " no line it cites changed"),
    (tl.TEST, BLANK, False, "worker.md changed the code since, and no new"
     " test is green"),
    (WEAK, BLANK, False, "worker.md changed the code since, and"
     " tests/test_mul.py::test_told_has_the_number was added and is green, not"
     " proven"),
    (br.TOLD_TEST, OWN_WAY, False, "went from red to green, but no line it"
     " cites changed")],
    ids=["not a byte changed", "another thing changed",
         "a comment on the line",
         "a comment on the line, and a test that passed before it",
         "put right in the caller"])
def test_one_sent_back_with_no_proof_is_left_or_not_settled_with_its_ticket(
        tmp_path, monkeypatch, tests, code, sure, why):
    """a program is sure it is left only when nothing changed since: what lies
    between, a fix elsewhere among it, never ends the run in part."""
    asked, _, exit_, folder, place = go(
        tmp_path, monkeypatch, [tl.PLAN, FIX],
        reviewer=[br.page(tl.OK, op.SHARED, mark="yes"), tl.OK],
        tests=[("tests/test_mul.py", tl.TEST), ("tests/test_mul.py", tests)],
        codes=(br.THROUGH, code))
    assert asked.count("tester.md") == 2
    assert exit_ == (stops.EXIT_PART if sure else stops.EXIT_OK)
    [line] = under(folder, front.OWN_LEFT if sure else front.UNSETTLED)
    assert op.SHARED in line and "sent back to tester.md" in line
    assert why in line and "ticket F-0001" in line
    [ticket] = tickets(place)
    assert ticket.id == "F-0001"
    assert (": done in part, with 1 defect left on the request's own path - "
            if sure else ": done, with 1 finding not settled - ") \
        in top(folder)


def test_the_lead_s_own_yes_whose_line_was_touched_is_not_silent(tmp_path,
                                                                 monkeypatch):
    """the plan marks it `yes`, the code is built through it and a comment is
    put on its line: with no word of the lead's it is not settled, and has its
    ticket."""
    _, _, code, folder, place = go(
        tmp_path, monkeypatch, [br.page(tl.PLAN, op.SHARED, mark="yes"),
                                "fine" + NL], codes=(BLANK,))
    assert broken(place) and code == stops.EXIT_OK
    [line] = under(folder, front.UNSETTLED)
    assert "its finder marks it on the path, worker.md changed the code" \
        " since" in line and "ticket F-0001" in line
    assert front.NOTHING_WAITS not in br.head_of(folder)


def test_a_false_yes_the_lead_rules_beside_on_the_code_leaves_the_run_done(
        tmp_path, monkeypatch):
    _, _, code, folder, _ = go(
        tmp_path, monkeypatch, [tl.PLAN, BESIDE],
        worker=[br.page(tl.WORKER, op.SHARED, mark=None)],
        reviewer=[br.page(tl.OK, op.SHARED, mark="yes")], codes=(OWN_WAY,),
        tests=[("tests/test_mul.py", br.TOLD_TEST)])
    assert code == stops.EXIT_OK and not under(folder, front.OWN_LEFT)
    assert "nobody ruled" not in br.head_of(folder)


@pytest.mark.parametrize("tests, code", [(WEAK, BLANK),
                                         (br.TOLD_TEST, op.PUT_RIGHT)],
                         ids=["still broken", "put right, with its proof"])
def test_one_a_later_reviewer_names_after_the_change_is_not_settled(
        tmp_path, monkeypatch, tests, code):
    """the reviewer who read the new code still names the breach: that is
    said, with its ticket, and is no ground to end the run in part."""
    asked, _, exit_, folder, place = go(
        tmp_path, monkeypatch, [tl.PLAN, FIX],
        reviewer=[br.page(tl.OK, op.SHARED, mark="yes")],
        tests=[("tests/test_mul.py", tl.TEST), ("tests/test_mul.py", tests)],
        codes=(br.THROUGH, code))
    assert asked.count("tester.md") == 2 and asked.count("reviewer.md") == 2
    assert exit_ == stops.EXIT_OK
    [line] = under(folder, front.UNSETTLED)
    assert fate.STILL in line and "ticket F-0001" in line
    assert not under(folder, front.PUT_RIGHT)


def test_a_test_a_step_wrote_with_its_own_fix_proves_nothing(tmp_path,
                                                             monkeypatch):
    """the worker builds through the line, says it fixed it and names the test
    it wrote; the lead calls for a fix and the round changes nothing."""
    def build(place):
        (place / "tests" / "test_told.py").write_text(
            WEAK.replace(tl.TEST + NL + NL, ""), encoding="utf-8")
        return br.THROUGH
    says = br.page(tl.WORKER, op.SHARED, mark="yes").replace(
        "fixed: no", "fixed: yes").replace(
            "test: none", "test: tests/test_told.py::test_told_has_the_number")
    _, _, code, folder, place = go(
        tmp_path, monkeypatch, [tl.PLAN, FIX], worker=[says, tl.WORKER],
        codes=(build,), tests=[("tests/test_mul.py", tl.TEST)])
    assert broken(place) and code == stops.EXIT_PART
    assert front.ALSO_FIXED not in br.head_of(folder)
    assert len(under(folder, front.OWN_LEFT)) == 1 == len(tickets(place))


SIGN = br.SHOW.replace("return said + chr(10)",
                       "return said.lstrip('-') + chr(10)")


def test_the_second_defect_on_a_line_is_asked_about_and_not_lost(
        tmp_path, monkeypatch):
    built = br.THROUGH.replace(br.SHOW, SIGN)
    fix = ("FIX 1: TASK.md:4 for told" + NL + "spec: breaks TASK.md:4,"
           " already at calc.py:6 \"return said.lstrip('-') + chr(10)\"" + NL)
    monkeypatch.setattr(br, "SHOW", SIGN)
    _, prompts, code, folder, place = go(
        tmp_path, monkeypatch, [tl.PLAN, fix], reviewer=[br.page(
            tl.OK, "told ends in a second line, against TASK.md:4, at"
            " calc.py:6", "told(-2, 3) reads 6, its sign is dropped, against"
            " TASK.md:4, at calc.py:6", mark="yes"), tl.OK],
        codes=(built, built.replace(" + chr(10)", "")))
    assert "sign is dropped" in prompts[4].split("what it hands you:")[-1]
    [line] = under(folder, front.UNSETTLED)
    assert "sign is dropped" in line and "ticket F-0001" in line
    [fixed] = under(folder, front.PUT_RIGHT)
    assert "second line" in fixed and "sign" not in fixed
    assert code == stops.EXIT_OK and len(tickets(place)) == 1


@pytest.mark.parametrize("rel", ["told.txt", "told.md"])
def test_a_fix_in_a_text_file_of_the_product_is_a_change_of_it(
        tmp_path, monkeypatch, rel):
    """the breach is in the template and the lead's mark on the line that
    prints it: the template is changed, and no code file is."""
    built = br.TOLD + ('    with open("' + rel + '", encoding="utf-8") as f:'
                       + NL + "        return f.read().format(mul(a, b))" + NL)

    def second(place):
        (place / rel).write_text("{}", encoding="utf-8")
        return built
    fix = ("FIX 1: TASK.md:4 for told" + NL + "spec: breaks TASK.md:4,"
           ' already at calc.py:15 "return f.read().format(mul(a, b))"' + NL)
    asked, _, code, folder, place = go(
        tmp_path, monkeypatch, [tl.PLAN, fix], reviewer=[br.page(
            tl.OK, "told ends in a second line, against TASK.md:4, at "
            + rel + ":1 and calc.py:15", mark="yes"), tl.OK],
        codes=(built, second), start=[(rel, "{}" + NL)])
    assert asked.count("worker.md") == 2 and code == stops.EXIT_OK
    assert not under(folder, front.OWN_LEFT)
    assert "no product file changed" not in br.head_of(folder)


@pytest.mark.parametrize("by", ["worker.md", "tester.md", ""],
                         ids=["the worker reports it as it is taught to",
                              "the tester names what it was sent for",
                              "nobody names it"])
def test_one_put_right_is_said_with_its_line_and_its_test_and_no_ticket(
        tmp_path, monkeypatch, by):
    says = br.page(tl.WORKER if by == "worker.md" else tl.TESTER, op.SHARED,
                   mark="yes")
    kw = {"tester": [tl.TESTER, says]} if by == "tester.md" else {
        "worker": [tl.WORKER, says.replace("fixed: no", "fixed: yes").replace(
            "test: none", "test: tests/test_mul.py::test_told_is_one_line")]} \
        if by else {}
    _, _, code, folder, place = go(
        tmp_path, monkeypatch, [tl.PLAN, FIX],
        reviewer=[br.page(tl.OK, op.SHARED, mark="yes"), tl.OK], **kw)
    assert code == stops.EXIT_OK and not broken(place)
    [line] = under(folder, front.PUT_RIGHT)
    assert "calc.py:6 changed by worker.md after it" in line
    assert "shown by tests/test_mul.py::test_told_is_one_line, red before" \
        " and green now" in line
    assert not tickets(place) and ": done - " in top(folder)


def test_the_head_says_an_own_breach_before_anything_else_not_done(
        tmp_path, monkeypatch):
    _, _, code, folder, _ = go(
        tmp_path, monkeypatch, [tl.PLAN, "fine" + NL],
        reviewer=[br.page(tl.OK, op.SHARED, mark="yes"), tl.OK])
    head = br.head_of(folder)
    assert code == stops.EXIT_PART
    assert head.split("## not done" + NL)[1].startswith(front.OWN_LEFT + NL)
    assert front.WOULD_STOP in head
    assert front.nothing(1) in head and front.NOTHING_WAITS not in head
    [line] = under(folder, front.OWN_LEFT)
    assert fate.ASK_SAID[fate.NOT_READ] in line
    shown = [l for block in render.view(head) for l in block]
    assert any(op.SHARED in l for l in shown)
    assert not any(front.NOTHING_HOLDS in l for l in shown)


def test_two_far_off_defects_are_beside_and_the_run_is_done(tmp_path,
                                                            monkeypatch):
    far = ["the count is off, at far.py:2", "the name is cut, at far.py:6"]
    asked, _, code, folder, place = go(
        tmp_path, monkeypatch, [tl.PLAN], reviewer=[br.page(tl.OK, *far)],
        codes=(br.SHOW + ab.MUL,), start=[("far.py", (
            "def count(x):" + NL + "    return 1" + NL + NL + NL
            + "def name(x):" + NL + "    return x[:1]" + NL))])
    assert asked == ab.ALL + [tl.ACCEPT, tl.RETRO] and code == stops.EXIT_OK
    lines = under(folder, front.BESIDE_LEFT)
    assert len(lines) == 2 == len(tickets(place))
    assert all("marked beside by reviewer.md, " + fate.FAR in l
               for l in lines)
    assert front.NOTHING_WAITS in br.head_of(folder)
    assert not under(folder, front.UNSETTLED)


@pytest.mark.parametrize("test, said", [
    ("tests/test_mul.py::test_mul", "said fixed, shown by"
     " tests/test_mul.py::test_mul, which nothing the runner saw ties to it"),
    ("none", "said fixed, and no test is named")],
    ids=["the run's own first test, red first and green", "no test"])
def test_a_breach_a_step_says_it_fixed_is_asked_and_judged_like_any_other(
        tmp_path, monkeypatch, test, said):
    item = br.page(tl.OK, op.SHARED, mark="yes").replace(
        "fixed: no", "fixed: yes").replace("test: none", "test: " + test)
    asked, _, code, folder, place = go(
        tmp_path, monkeypatch, [tl.PLAN, FIX], reviewer=[item, tl.OK],
        tests=[("tests/test_mul.py", tl.TEST)], codes=(br.THROUGH,))
    assert asked.count("planner.md") == 2 and asked.count("tester.md") == 2
    assert broken(place) and code == stops.EXIT_PART
    [line] = under(folder, front.OWN_LEFT)
    assert op.SHARED in line and said in line and "ticket F-0001" in line
    assert len(tickets(place)) == 1
    assert front.ALSO_FIXED not in br.head_of(folder)


REVIEW = NL.join([
    "name: look", "lead: none", "steps:", "  - role: reviewer",
    "    prompt: reviewer.md", "    writes: none", ""])


def test_a_flow_that_builds_nothing_lists_what_it_found_as_found(
        tmp_path, monkeypatch):
    flows = tmp_path / "flows"
    (flows / "look").mkdir(parents=True)
    (flows / "look" / "flow.yaml").write_text(REVIEW, encoding="utf-8")
    (flows / "look" / "reviewer.md").write_text("read it: {TASK}" + NL,
                                                encoding="utf-8")
    monkeypatch.setattr(tl, "FLOWS", flows)
    monkeypatch.setattr(tl, "BEFORE", br.THROUGH)
    _, _, code, folder, place = tl.run_it(
        tmp_path, monkeypatch, "look", {"reviewer.md": [
            br.page(tl.OK, op.SHARED, mark="yes")]}, {},
        start=[("TASK.md", br.ONE_LINE)])
    assert code == stops.EXIT_OK
    [line] = under(folder, front.ONLY_FOUND)
    assert op.SHARED in line and len(tickets(place)) == 1
    assert not under(folder, front.OWN_LEFT)

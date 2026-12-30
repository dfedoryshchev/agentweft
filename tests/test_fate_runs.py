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
     " test was seen red before and green now"),
    (br.TOLD_TEST, OWN_WAY, False, "went from red to green, but no line it"
     " cites changed")],
    ids=["not a byte changed", "another thing changed",
         "a comment on the line", "put right in the caller"])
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


def test_one_a_later_reviewer_names_after_the_change_is_left_with_its_ticket(
        tmp_path, monkeypatch):
    """the round touched the cited line and added a green test of something
    else; the reviewer who read the new code still names the breach."""
    six = tl.TEST + NL + NL + "def test_told_has_the_number():" + NL \
        + "    from calc import told" + NL + NL \
        + '    assert told(2, 3).startswith("6")' + NL
    asked, _, code, folder, place = go(
        tmp_path, monkeypatch, [tl.PLAN, FIX],
        reviewer=[br.page(tl.OK, op.SHARED, mark="yes")],
        tests=[("tests/test_mul.py", tl.TEST), ("tests/test_mul.py", six)],
        codes=(br.THROUGH, BLANK))
    assert asked.count("tester.md") == 2 and asked.count("reviewer.md") == 2
    assert broken(place) and code == stops.EXIT_PART
    [line] = under(folder, front.OWN_LEFT)
    assert fate.STILL in line and "ticket F-0001" in line
    assert not under(folder, front.PUT_RIGHT)


def test_one_put_right_is_said_with_its_line_and_its_test_and_no_ticket(
        tmp_path, monkeypatch):
    _, _, code, folder, place = go(
        tmp_path, monkeypatch, [tl.PLAN, FIX],
        reviewer=[br.page(tl.OK, op.SHARED, mark="yes"), tl.OK])
    assert code == stops.EXIT_OK and not broken(place)
    [line] = under(folder, front.PUT_RIGHT)
    assert "calc.py:6 changed by worker.md after it" in line
    assert "shown by tests/test_mul.py::test_told_is_one_line, red before" \
        " and green now" in line
    assert not tickets(place) and ": done - " in top(folder)


def honest(folder, place):
    """a breach still in the code is under one of the first two headings of
    what was not done with a ticket, and never under beside."""
    if not broken(place):
        return
    [line] = under(folder, front.OWN_LEFT) + under(folder, front.UNSETTLED)
    assert "second line" in line and "ticket F-" in line
    assert not under(folder, front.BESIDE_LEFT)


@pytest.mark.parametrize("late", ["yes", "no"])
def test_a_ruling_given_before_the_code_does_not_hide_the_breach(
        tmp_path, monkeypatch, late):
    early = "show ends in a second line, against TASK.md:4, at calc.py:6"
    _, _, _, folder, place = go(
        tmp_path, monkeypatch, [tl.PLAN, BESIDE, FIX],
        tester=[br.page(tl.TESTER, early, mark=None), tl.TESTER],
        reviewer=[br.page(tl.OK, op.SHARED, mark=late), tl.OK])
    honest(folder, place)


@pytest.mark.parametrize("cite", [14, 6])
def test_what_the_lead_itself_marks_yes_is_never_said_beside(
        tmp_path, monkeypatch, cite):
    item = "told ends in a second line, against TASK.md:4, at calc.py:%d" % cite
    _, _, _, folder, place = go(
        tmp_path, monkeypatch, [
            tl.PLAN, br.page(tl.DECIDED, item, mark="yes"), FIX],
        reviewer=[tl.NEEDS, tl.OK])
    honest(folder, place)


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

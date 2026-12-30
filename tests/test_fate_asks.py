"""what the lead is asked about, and what that costs: a finding no word holds
on, once a step for all of them and twice at most for each, never a word that
holds and never a park."""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import asking, engine, fate, front, loop, stops

import test_already_broken as ab
import test_beside_request as br
import test_fate_runs as fr
import test_finding_fate as ff
import test_lead as tl

NL = chr(10)


def owed(goes, now):
    every = fate.records(goes, "planner.md")
    return [(rec["id"], why) for rec, why, _ in fate.owed(
        every, ff.reader(now), "planner.md")]


def asked(fid, how, now, *cites):
    return [ff.ruled(fid, how, now, *cites)]


OLD, NEW, FAR = ff.OLD, ff.NEW, ff.FAR
START, BUILT, AGAIN = ff.START, ff.BUILT, ff.AGAIN


@pytest.mark.parametrize("goes, now, want", [
    ([ff.go("reviewer.md", [ff.item("4.1", BUILT, FAR)])], BUILT, []),
    ([ff.go("tester.md", [ff.item("2.1", START, FAR)])], START, []),
    ([ff.go("tester.md", [ff.item("2.1", START, FAR)])], BUILT,
     [("2.1", fate.NO_CODE_YET)]),
    ([ff.go("reviewer.md", [ff.item("4.1", BUILT, OLD)])], BUILT,
     [("4.1", fate.RUNS_FILE)]),
    ([ff.go("reviewer.md", [ff.item("4.1", BUILT, OLD)], "yes")], BUILT,
     [("4.1", fate.OPEN)]),
    ([ff.go("planner.md", [ff.item("1.1", START, OLD)], "yes")], START, []),
    ([ff.go("planner.md", [ff.item("1.1", START, OLD)], "yes")], BUILT,
     [("1.1", fate.OPEN)]),
    ([ff.go("planner.md", [ff.item("1.1", START, OLD)], "yes")], ff.MENDED,
     [("1.1", fate.OPEN)]),
    ([ff.go("planner.md", [ff.item("1.1", START)])], BUILT, []),
    (ff.SENT_, BUILT, []),
    (ff.SENT_ + [ff.go("reviewer.md", [ff.item("7.1", ff.MENDED, OLD)],
                       "yes")], ff.MENDED, []),
    ([ff.go("worker.md", [ff.item("3.1", BUILT, OLD)], None,
            asked("3.1", fate.LEFT_TO, BUILT, OLD))], AGAIN, []),
    ([ff.go("worker.md", [ff.item("3.1", BUILT, OLD)], None,
            asked("3.1", fate.UNPAID, BUILT, OLD))], BUILT,
     [("3.1", fate.NO_WORD)]),
    ([ff.go("worker.md", [ff.item("3.1", BUILT, OLD)], "yes", fixed="yes",
            test="tests/a.py::t")], BUILT, [("3.1", fate.OPEN)]),
    ([ff.go("worker.md", [ff.item("3.1", BUILT, OLD)], None,
            asked("3.1", fate.BESIDE_IT, None))], BUILT,
     [("3.1", fate.NO_HASHES)])],
    ids=["no, far off", "no, before the code, no code yet",
         "no, before the code, now built", "no, in a file it changed", "yes",
         "the lead's yes, no code yet", "the lead's yes, built",
         "the lead's yes, its line changed", "no, with no product line",
         "sent back",
         "named again once sent back", "left to the operator",
         "the lead was not paid", "said fixed by a test",
         "a ruling of an older record"])
def test_a_finding_is_asked_about_while_no_word_on_it_holds(goes, now, want):
    assert owed(goes, now) == want


def test_a_finding_is_asked_about_twice_at_most():
    goes = [ff.go("tester.md", [ff.item("2.1", START, OLD)], None, asked(
        "2.1", fate.BESIDE_IT, START, OLD))]
    assert owed(goes, BUILT) == [("2.1", fate.CHANGED_SINCE)]
    goes.append(ff.go("worker.md", ruled=asked("2.1", fate.BESIDE_IT, BUILT,
                                               OLD)))
    assert owed(goes, BUILT) == [] == owed(goes, AGAIN)
    goes.append(ff.go("reviewer.md", [ff.item("5.1", AGAIN, OLD)], None))
    assert owed(goes, AGAIN) == []
    goes.append(ff.go("reviewer.md", [ff.item("6.1", AGAIN, OLD)], "yes"))
    assert owed(goes, AGAIN) == []
    got = ff.end(goes, AGAIN, 2)
    assert (got["state"], got["why"]) == (fate.UNSETTLED, fate.RULED_BEFORE)


def test_two_defects_one_page_puts_on_one_line_are_both_asked():
    two = [ff.item("4.1", BUILT, OLD), ff.item("4.2", BUILT, OLD)]
    goes = [ff.go("reviewer.md", two, "yes", words=[
        "told ends in a second line", "told drops the sign"])]
    assert [i for i, _ in owed(goes, BUILT)] == ["4.1", "4.2"]
    goes[0] = ff.go("reviewer.md", two, "yes", words=[
        "told ends in a second line", "told ends in a second line, twice"])
    assert [i for i, _ in owed(goes, BUILT)] == ["4.1"]


def test_a_line_nobody_can_read_is_asked_about_once():
    gone = ff.tree("x1", **{OLD: ""})
    goes = [ff.go("worker.md", [ff.item("3.1", gone, OLD)])]
    assert owed(goes, gone) == [("3.1", fate.NO_WORD)]
    goes = [ff.go("worker.md", [ff.item("3.1", gone, OLD)], "no", asked(
        "3.1", fate.BESIDE_IT, gone, OLD))]
    assert owed(goes, gone) == []
    early = ff.tree(**{OLD: ""})
    goes = [ff.go("planner.md", [ff.item("1.1", early, OLD)])]
    assert owed(goes, early) == []
    assert owed(goes, gone) == [("1.1", fate.NO_WORD)]


def test_steps_that_name_one_finding_ask_it_once_by_the_one_marked_yes():
    goes = [ff.go("planner.md", [ff.item("1.1", START, OLD)]),
            ff.go("tester.md", [ff.item("2.1", START, OLD)]),
            ff.go("worker.md", [ff.item("3.1", BUILT, OLD)], "yes")]
    assert owed(goes, BUILT) == [("3.1", fate.OPEN)]
    assert [i for i, _ in owed(goes[:2], BUILT)] == ["1.1"]


def many(tmp_path, monkeypatch, **kw):
    """three far-off items of the planner's, named again by every step."""
    far = [n + " has a fault, at far.py:%d" % (2 + 4 * k)
           for k, n in enumerate(("get", "name", "index"))]
    text = "".join("def %s(x):" % n + NL + "    return x" + NL + NL + NL
                   for n in ("get", "name", "index"))
    says = "".join("DECIDED %d: beside the request" % n + NL + "why: far"
                   + NL for n in (1, 2, 3))
    early = kw.get("early", True)
    return fr.go(
        tmp_path, monkeypatch,
        [br.page(tl.PLAN, *far) if early else tl.PLAN, says],
        tester=[br.page(tl.TESTER, *far) if early else tl.TESTER],
        worker=[br.page(tl.WORKER, *far)], reviewer=[br.page(tl.OK, *far)],
        runs=[br.page(tl.OK, *far)], codes=(br.SHOW + ab.MUL,),
        start=[("far.py", text)])


@pytest.mark.parametrize("early", [True, False], ids=[
    "found before the code", "found after it"])
def test_three_far_off_findings_cost_one_pass_or_none_and_no_park(
        tmp_path, monkeypatch, early):
    asked_, prompts, code, folder, place = many(tmp_path, monkeypatch,
                                                early=early)
    assert asked_ == (br.ONCE if early else ab.ALL) + [tl.ACCEPT, tl.RETRO]
    assert code == stops.EXIT_OK and not (folder / "question.md").exists()
    assert not fr.under(folder, front.UNSETTLED)
    assert len(fr.under(folder, front.BESIDE_LEFT)) == 3 == len(
        fr.tickets(place))
    if early:
        assert all("NEEDS: %d. " % n in prompts[3] for n in (1, 2, 3))


WAYS = [("calc.py:6", "a helper that calls it"), ("pages.py:2", "an alias"),
        ("cfg.json:2", "a key of a json file"),
        ("told.tpl:2", "a template opened by name"),
        ("calc.py:4", "a cite one line off"), ("Makefile:2", "a makefile")]


def test_whatever_way_the_code_reaches_an_early_no_the_lead_reads_it_again(
        tmp_path, monkeypatch):
    """six ways to build through a line, none of which holds the function's
    own name: all are asked in the one pass after the code."""
    asked_, prompts, _, folder, _ = fr.go(
        tmp_path, monkeypatch, [
            br.page(tl.PLAN, *["the page ends twice by " + how + ", at " + at
                               for at, how in WAYS]),
            "".join("DECIDED %d: beside the request" % n + NL + "why: read"
                    + NL for n in range(1, 7))],
        codes=(br.THROUGH,), start=[
            ("pages.py", "def show(said):" + NL + "    return said" + NL),
            ("cfg.json", "{" + NL + '  "ending": "x"' + NL + "}" + NL),
            ("told.tpl", "<p>" + NL + "  {said}" + NL + "</p>" + NL),
            ("Makefile", "all:" + NL + "\techo" + NL)])
    assert asked_ == br.ONCE + [tl.ACCEPT, tl.RETRO]
    assert all(how in prompts[3] for _, how in WAYS)
    assert not fr.under(folder, front.UNSETTLED)


GUARDED = (br.SHOW + NL + NL + "def page(x):" + NL + "    x = x or ''" + NL
           + "    y = x" + NL + "    return y + 'p'" + NL)


def test_what_a_deleted_line_broke_is_asked_though_marked_no(tmp_path,
                                                             monkeypatch):
    built = GUARDED.replace("    x = x or ''" + NL, "") + ab.MUL
    monkeypatch.setattr(br, "SHOW", GUARDED)
    asked_, prompts, _, _, _ = fr.go(
        tmp_path, monkeypatch, [tl.PLAN, fr.BESIDE], codes=(built,),
        reviewer=[br.page(tl.OK, "page(None) dies, at calc.py:11")])
    assert asked_.count("planner.md") == 2
    assert "this run changed calc.py, which it cites" in prompts[4]


def test_a_ruling_from_before_the_code_is_asked_again_and_the_breach_fixed(
        tmp_path, monkeypatch):
    early = "show ends in a second line, against TASK.md:4, at calc.py:6"
    asked_, prompts, code, folder, place = fr.go(
        tmp_path, monkeypatch, [tl.PLAN, fr.BESIDE, fr.FIX],
        tester=[br.page(tl.TESTER, early, mark=None), tl.TESTER])
    assert asked_[:5] == ["planner.md", "tester.md", "planner.md",
                          "worker.md", "planner.md"]
    assert "you ruled it beside the request, and calc.py changed after that" \
        in prompts[4]
    assert code == stops.EXIT_OK and not fr.broken(place)
    assert not fr.under(folder, front.OWN_LEFT)


def test_a_record_written_before_the_code_was_kept_with_it_is_asked_again(
        tmp_path, monkeypatch):
    """a leg of an older version wrote its item with no `at` and asked nobody
    about it: carried on, it is never read as beside the request until the
    lead has ruled on it."""
    now, asks = asking.stamped, loop.in_request
    monkeypatch.setattr(asking, "stamped", lambda run, found: found)
    monkeypatch.setattr(loop, "in_request", lambda *a: [])
    monkeypatch.setattr(tl, "BEFORE", br.SHOW)
    asked_, prompts, code, first, _ = tl.run_it(
        tmp_path, monkeypatch, "build-feature", {
            "planner.md": [br.page(tl.PLAN, "far is slow, at far.py:1"),
                           "ESCALATE: the operator's call" + NL, fr.BESIDE],
            "tester.md": [tl.TESTER], "worker.md": [tl.NEEDS, tl.WORKER],
            "reviewer.md": [tl.OK], "reviewer-runs.md": [tl.OK]}, {
            "tester.md": [("tests/test_mul.py", tl.TEST)],
            "worker.md": [("", ""), ("calc.py", br.SHOW + ab.MUL)]},
        start=[("far.py", "x = 1" + NL)])
    assert code == stops.EXIT_STOP
    [line] = fr.under(first, front.UNSETTLED)
    assert "does not hold how the code stood" in line
    monkeypatch.setattr(asking, "stamped", now)
    monkeypatch.setattr(loop, "in_request", asks)
    monkeypatch.setattr(sys, "argv", [
        "run.py", "build-feature", "--force", "--flows", str(tl.FLOWS),
        "--resume", first.name, "--answer", "keep"])
    assert engine.main() == stops.EXIT_OK
    assert asked_.count("planner.md") == 3
    assert "how the code stood when it was written is not on record" \
        in prompts[asked_.index("worker.md", 4) + 1]
    [again] = [p for p in (tmp_path / "runs").iterdir()
               if p.is_dir() and p != first]
    [line] = fr.under(again, front.BESIDE_LEFT)
    assert "ruled beside by planner.md" in line


def test_the_lead_s_own_yes_on_a_line_the_run_wrote_is_sent_back(
        tmp_path, monkeypatch):
    item = "told ends in a second line, against TASK.md:4, at calc.py:14"
    asked_, _, code, _, place = fr.go(tmp_path, monkeypatch, [
        tl.PLAN, br.page(tl.DECIDED, item, mark="yes"), fr.FIX],
        reviewer=[tl.NEEDS, tl.OK])
    assert asked_.count("tester.md") == 2 and code == stops.EXIT_OK
    assert not fr.broken(place)

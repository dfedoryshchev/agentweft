"""what a run finds beside the request it leaves alone and says.

a run changes what the request needs and nothing else. a defect a step finds
on the way, one that breaks the same spec line included, sends no step out,
asks nothing and stops nothing, whoever found it: the head lists each once,
under `found beside the request, not changed:`, with its line, the spec line
it breaks and whether it lies on the request's own user flow, those first.
a product file the run changed that neither the request nor the plan names
is said on the head with the step's own reason for it.
"""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import besides, front, handoff, stops

import test_already_broken as ab
import test_lead as tl

NL = chr(10)
RESERVED = ("def listing(books):" + NL + "    return sorted(books)" + NL)
SEARCH = ("def search(books, word):" + NL
          + "    return [b for b in books if word in b]" + NL)
START = [("reserved.py", RESERVED), ("search.py", SEARCH)]
BUILT = "import reserved" + NL + NL + NL + ab.FIXED
# every step once, and the lead asked once, when the code is there
ONCE = ab.ALL[:3] + ["planner.md"] + ab.ALL[3:]


def adjacent(*items, **kw):
    """`mark` is what each item says of the request's path, None for the
    older form, which says nothing of it."""
    mark = kw.get("mark", "no")
    return "ADJACENT:" + NL + "".join(
        "- " + i + NL + "  fixed: no" + NL + "  test: none" + NL
        + ("" if mark is None else "  on the request's path: " + mark + NL)
        for i in items)


def page(said, *items, **kw):
    return (said + NL + "HANDOFF" + NL + "DID:" + NL + "- "
            + kw.get("did", "did the step") + NL
            + ("BECAUSE:" + NL + kw["because"] if "because" in kw else "")
            + adjacent(*items, mark=kw.get("mark", "no")) + "END HANDOFF" + NL)


RAW = "reserved books go by raw title, against TASK.md:3, at reserved.py:2"
BESIDE = "DECIDED 1: beside the request" + NL + "why: another path" + NL
AGAIN = "the reserved list is out of order, against TASK.md:3; reserved.py:2"
UNSORTED = "search results are never sorted, against TASK.md:3, at search.py:2"


def head_of(folder):
    return (folder / "handoff.md").read_text(encoding="utf-8").split(
        NL + "## full record")[0]


def lines(folder, labels=(front.UNSETTLED, front.BESIDE_LEFT)):
    """-> the head's lines under the headings for what was left and is not
    said to lie on the request's own path."""
    said = head_of(folder).split(NL)
    assert any(label in said for label in labels), NL.join(said)
    out = []
    for label in labels:
        for line in said[said.index(label) + 1:] if label in said else ():
            if not line.startswith("- "):
                break
            out.append(line)
    return out


def left(folder):
    """-> those lines, the one on how to take a ticket up left out."""
    return [l for l in lines(folder) if not l.startswith("- "
                                                         + front.TAKE_UP)]


def feature(tmp_path, monkeypatch, plan=None, worker=None, built=BUILT,
            reviewer=None, writes=(), lead=None):
    monkeypatch.setattr(tl, "BEFORE", ab.FIXED.split(ab.MUL)[0])
    answers = {"planner.md": [plan or page(tl.PLAN, RAW), lead or BESIDE],
               "tester.md": [page(tl.TESTER, AGAIN)],
               "worker.md": [worker or page(tl.WORKER, UNSORTED)]
               + ([tl.WORKER] if lead else []),
               "reviewer.md": [reviewer or page(tl.OK, UNSORTED)],
               "reviewer-runs.md": [tl.OK]}

    def build(place):
        for rel, text in writes:
            (place / rel).write_text(text, encoding="utf-8")
        return built
    return tl.run_it(tmp_path, monkeypatch, "build-feature", answers,
                     {"tester.md": [("tests/test_mul.py", tl.TEST)],
                      "worker.md": [("calc.py", build)]}, start=START)


def test_the_heading_says_it_in_words_a_person_reads():
    assert front.BESIDE_LEFT == "found beside the request, not changed:"


def test_a_feature_run_leaves_what_every_step_found_and_says_each_once(
        tmp_path, monkeypatch):
    """what was found before the code is put to the lead once, when the code
    is there; what was found after it in a file the run did not change is
    not."""
    asked, prompts, code, folder, where = feature(tmp_path, monkeypatch)
    assert asked == ONCE + [tl.ACCEPT, tl.RETRO]
    assert RAW in prompts[3] and AGAIN not in prompts[3].split(
        "what it hands you:")[1] and UNSORTED not in prompts[3].split(
            "what it hands you:")[1]
    assert code == stops.EXIT_OK
    assert not (folder / "question.md").exists()
    said = left(folder)
    assert len(said) == 2, said
    assert said[0].startswith("- " + RAW), said
    assert "same user flow" in said[0]
    assert "planner, tester" in said[0]
    assert said[1].startswith("- " + UNSORTED), said
    assert "elsewhere" in said[1]
    assert "worker, reviewer" in said[1]


def test_a_fix_run_leaves_a_sibling_that_breaks_the_same_spec_line(
        tmp_path, monkeypatch):
    monkeypatch.setattr(tl, "BEFORE", ab.BROKEN)
    answers = {"worker.md": [page(tl.TESTER, UNSORTED)],
               "patcher.md": [page(tl.WORKER)], "architect.md": [BESIDE]}
    asked, _, code, folder, _ = tl.run_it(
        tmp_path, monkeypatch, "fix-with-test", answers,
        {"worker.md": [("tests/test_mul.py", tl.TEST)],
         "patcher.md": [("calc.py", ab.FIXED)]}, start=START)
    assert [a for a in asked if a not in (tl.ACCEPT, tl.RETRO)] == [
        "worker.md", "patcher.md", "architect.md"]
    assert code == stops.EXIT_OK
    [said] = lines(folder, (front.BESIDE_LEFT,))[:-1]
    assert UNSORTED in said


@pytest.mark.parametrize("quote, group", [
    ("return a - b", front.BESIDE_LEFT), ("return a / b", front.UNSETTLED)],
    ids=["on its line", "on no line"])
def test_a_plan_that_marks_an_old_breach_is_ruled_on_once_and_routes_nothing(
        tmp_path, monkeypatch, quote, group):
    asked, _, code, folder, _ = ab.run(
        tmp_path, monkeypatch, plan=ab.PLAN.replace("return a - b", quote),
        tester=tl.TESTER, tests=tl.TEST, fixed=ab.BROKEN + ab.MUL, old=False,
        lead=BESIDE)
    assert asked == ONCE + [tl.ACCEPT, tl.RETRO]
    assert code == stops.EXIT_OK
    [said] = lines(folder, (group,))[:-1]
    assert "TASK.md:3" in said and "calc.py:2" in said
    assert "sibling" not in head_of(folder)


@pytest.mark.parametrize("quote", ["return a - b", "nowhere"],
                         ids=["on its line", "on no line"])
@pytest.mark.parametrize("first", [True, False],
                         ids=["the break first", "the old breach first"])
def test_a_plain_break_is_asked_whatever_old_breach_stands_beside_it(
        tmp_path, monkeypatch, quote, first):
    """`already at` says the code broke the line before; the plain mark says
    the request breaks it, and only that one is put to the person."""
    marks = ["  spec: breaks TASK.md:3",
             "  " + ab.MARK.replace("return a - b", quote)]
    plan = NL.join(["- behaviour: mul(2, 3) is 7", "  file: calc.py"]
                   + (marks if first else marks[::-1]) + [""])
    asked, _, code, folder, _ = ab.run(
        tmp_path, monkeypatch, plan=plan, tester=tl.TESTER, tests=tl.TEST,
        fixed=ab.BROKEN + ab.MUL, old=False)
    assert asked == ["planner.md"]
    assert code == stops.EXIT_STOP
    question = (folder / "question.md").read_text(encoding="utf-8")
    assert "- spec: breaks TASK.md:3" + NL in question
    assert "already at" not in question.split("CITES:")[1].split(NL + NL)[0]


def test_the_steps_after_a_plan_that_plans_an_old_breach_are_told_to_leave_it(
        tmp_path, monkeypatch):
    _, prompts, _, _, _ = ab.run(
        tmp_path, monkeypatch, tester=tl.TESTER, tests=tl.TEST,
        fixed=ab.BROKEN + ab.MUL, old=False)
    told = [p for p in prompts if "NOT PART OF THIS RUN" in str(p)]
    assert len(told) >= 2


ONE_LINE = tl.SPEC + "every answer is told on exactly one line" + NL
SHOW = (ab.FIXED.split(ab.MUL)[0] + NL + NL + "def show(said):" + NL
        + "    return said + chr(10)" + NL)
TOLD = SHOW + ab.MUL + NL + NL + "def told(a, b):" + NL
OWN_LATE = TOLD + "    return str(mul(a, b)) + chr(10)" + NL
THROUGH = TOLD + "    return show(str(mul(a, b)))" + NL
TOLD_TEST = (tl.TEST + NL + NL + "def test_told_is_one_line():" + NL
             + "    from calc import told" + NL + NL
             + '    assert told(2, 3) == "6"' + NL)


def late(tmp_path, monkeypatch, finder, built, item, mark, fixed, path="no",
         says=None):
    """a run whose `finder` reports, once the code is built, that what the
    request built breaks TASK.md:4; the lead marks it, or answers `says`.
    `path` is the finder's own word on whether it is on the request's path."""
    monkeypatch.setattr(tl, "BEFORE", SHOW)
    fix = says or "FIX 1: TASK.md:4 for told" + NL + mark + NL
    first = {"planner.md": tl.PLAN, "tester.md": tl.TESTER,
             "worker.md": tl.WORKER, "reviewer.md": tl.OK}
    answers = {"planner.md": [tl.PLAN, fix],
               "tester.md": [tl.TESTER], "worker.md": [tl.WORKER],
               "reviewer.md": [tl.OK], "reviewer-runs.md": [tl.OK]}
    answers[finder] = [page(first[finder], item, mark=path)] + (
        answers[finder][1:] or [first[finder]])
    return tl.run_it(tmp_path, monkeypatch, "build-feature", answers, {
        "tester.md": [("tests/test_mul.py", tl.TEST),
                      ("tests/test_mul.py", TOLD_TEST)],
        "worker.md": [("calc.py", built), ("calc.py", fixed)]},
        start=[("TASK.md", ONE_LINE), ("tests/test_old.py", "def test_old():"
                                       + NL + "    assert True" + NL)])


@pytest.mark.parametrize("finder", ["reviewer.md", "worker.md"])
def test_a_breach_on_the_request_s_own_path_found_late_is_still_fixed(
        tmp_path, monkeypatch, finder):
    asked, prompts, code, folder, place = late(
        tmp_path, monkeypatch, finder, OWN_LATE,
        "told ends in a second line, against TASK.md:4, at calc.py:14",
        'spec: breaks TASK.md:4, already at calc.py:14 "return str(mul(a, b))'
        ' + chr(10)"', TOLD + "    return str(mul(a, b))" + NL)
    first = ab.ALL[:ab.ALL.index(finder) + 1]
    assert asked == first + ["planner.md"] + ab.ALL[1:] + [
        tl.ACCEPT, tl.RETRO]
    assert code == stops.EXIT_OK
    assert "return str(mul(a, b))" + NL in (place / "calc.py").read_text(
        encoding="utf-8")
    head = head_of(folder)
    assert front.BESIDE_LEFT not in head
    said = head.split(front.PUT_RIGHT + NL)[1].split(NL)[0]
    assert "told ends in a second line" in said
    assert "would stop the run" not in head


def test_a_shared_line_the_own_path_needs_changed_is_changed_and_said(
        tmp_path, monkeypatch):
    asked, _, code, folder, place = late(
        tmp_path, monkeypatch, "reviewer.md", THROUGH,
        "told ends in a second line, against TASK.md:4, at calc.py:14 through"
        " calc.py:6", 'spec: breaks TASK.md:4, already at calc.py:6 "return'
        ' said + chr(10)"', THROUGH.replace("said + chr(10)", "said"))
    assert asked.count("tester.md") == 2 and code == stops.EXIT_OK
    assert "return said" + NL in (place / "calc.py").read_text(
        encoding="utf-8")
    head = head_of(folder)
    assert ("the shared line calc.py:6 was changed for it, so every other"
            " path through it changed too") in head
    assert front.BESIDE_LEFT not in head


def test_a_file_beyond_the_plan_is_said_with_the_step_s_own_reason(
        tmp_path, monkeypatch):
    why = ("- the two lists share one order" + NL + "  from: own read" + NL
           + "  led to: search.py:2" + NL)
    _, _, code, folder, _ = feature(
        tmp_path, monkeypatch, worker=page(tl.WORKER, because=why),
        reviewer=tl.OK, writes=[("search.py", SEARCH.replace("[b for", "sorted(b for")
                 .replace("in b]", "in b)"))])
    assert code == stops.EXIT_OK
    head = head_of(folder)
    assert besides.BEYOND in head, head
    line = head.split(besides.BEYOND + NL)[1].split(NL)[0]
    assert line == ("- search.py: worker says: the two lists share one order")


def test_no_file_beyond_the_plan_says_nothing(tmp_path, monkeypatch):
    _, _, _, folder, _ = feature(tmp_path, monkeypatch)
    assert besides.BEYOND not in head_of(folder)


@pytest.mark.parametrize("changes", [{}, {"git": False}, {"git": True}],
                         ids=["none", "no git", "no files"])
def test_with_nothing_to_read_beyond_says_nothing(changes):
    assert besides.beyond("a request", "", changes, [], None) == []


PLANNED = NL.join([
    "HANDOFF", "DID:", "- planned it", "ASSUMED:",
    "- The rate becomes a constant in src/config/rules.ts",
    "  why: the other limits live there",
    "ADJACENT:", "- Search is never sorted. At src/ui/SearchBox.ts:20",
    "  fixed: no", "MUST NOT MISS:",
    "- src/ui/Borrowed.ts:6 - this private key goes when the shared one arrives",
    "END HANDOFF", ""])


def past(rel, before=PLANNED, writes=(None, "product")):
    """-> the lines for one changed file, `before` the page of the step that
    ran ahead of the one that wrote it."""
    pages = [before, page("ok", because="- it had to go" + NL + "  led to: "
                          + rel + NL)]
    passes = [{"role": role, "block": handoff.parse(p), "writes": w}
              for role, p, w in zip(("planner", "worker"), pages, writes)]
    return besides.beyond("Both lists should use it", "- file: src/ui/Card.ts",
                          {"git": True, "files": [(rel, 1, 0, "")]}, passes,
                          None)


@pytest.mark.parametrize("rel", ["src/config/rules.ts", "src/ui/Borrowed.ts",
                                 "src\\ui\\Borrowed.ts", "src/ui/Card.ts"],
                         ids=["assumed", "not to be missed", "a windows path",
                              "on the plan's page"])
def test_a_file_a_step_named_before_the_change_is_not_listed(rel):
    assert past(rel) == []


def test_a_file_named_by_nobody_before_the_change_is_listed_with_its_reason():
    assert past("src/ui/Héader.ts") == [
        "src/ui/Héader.ts: worker says: it had to go"]


def test_a_file_a_step_only_read_before_the_change_is_listed():
    read = PLANNED.replace("ASSUMED:", "READ:" + NL + "- src/auth.ts:1-9"
                           + NL + "ASSUMED:")
    assert "src/auth.ts" in str(handoff.parse(read)["read"])
    assert past("src/auth.ts", read) == [
        "src/auth.ts: worker says: it had to go"]


def test_a_file_named_only_once_the_code_was_written_is_listed():
    assert past("src/ui/Borrowed.ts", writes=("product", "product")) == [
        "src/ui/Borrowed.ts: worker says: it had to go"]


def test_a_file_named_only_as_found_beside_the_request_says_so():
    assert past("src/ui/SearchBox.ts") == [
        "src/ui/SearchBox.ts, named before only as found beside the request:"
        " worker says: it had to go"]


def test_the_heading_claims_no_more_than_names():
    assert besides.BEYOND == ("changed, and not named by the request or by a"
                              " step before the change (it stops nothing):")


def one(words, at, spec=("TASK.md:3",), **kw):
    return (dict({"defect": words, "fixed": False, "test": "",
                  "placed": [(at, at)] if at else [], "unplaced": [],
                  "rules": list(spec)}, **kw), [words[0]])


def test_one_defect_two_steps_worded_apart_is_one_line_with_both_wordings():
    got = besides.merged([
        one("a list goes by raw title", "x.py:2", ()),
        one("by raw title goes the list", "x.py:2"),
        one("c", "y.py:2"), one("d", "x.py:2", ("TASK.md:4",)),
        one("e", None), one("g", None), one("h is out of order", "x.py:2"),
        one("it dies on None", "x.py:2", ())])
    assert [(d["defect"], r, d.get("also", [])) for d, r in got] == [
        ("by raw title goes the list", ["a", "b", "h"],
         [("a list goes by raw title", ["a"]), ("h is out of order", ["h"])]),
        ("c", ["c"], []), ("d", ["d"], []), ("e", ["e"], []),
        ("g", ["g"], []), ("it dies on None", ["i"], [])]


def test_no_wording_a_step_wrote_is_lost_by_joining():
    said = ["listing goes by raw title", "the order is wrong", "sold is shown",
            "it dies on None", "it dies on none", "listing is slow"]
    found = [one(w, "x.py:2", spec) for w in said
             for spec in (("TASK.md:3",), (), ("TASK.md:4",))]
    got = besides.merged(found)
    kept = [w for f, _ in got for w in [f["defect"]] + [
        a for a, _ in f.get("also") or ()]]
    assert set(besides.flat(w) for w in said) <= set(
        besides.flat(w) for w in kept)


@pytest.mark.parametrize("text, stem, holds", [
    ("src\\ui\\Search.ts holds it", False, True),
    ("import { Search } from '@/ui/Search'", True, True),
    ("the Search box", False, False),
    ("src/ui/ReSearch.ts", True, False),
    ("Search.tsx", False, False),
    ("", True, False),
    (None, True, False),
], ids=["a windows path", "an import", "a word is no file", "another file",
        "another ending", "empty", "none"])
def test_a_text_names_a_file_by_its_whole_name(text, stem, holds):
    assert besides.named("src/ui/Search.ts", text, stem=stem) is holds
    assert besides.named("", text, stem=stem) is False


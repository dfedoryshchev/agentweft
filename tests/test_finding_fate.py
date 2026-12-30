"""what a finding ends as is read off its own record and the tree the run
leaves: a typed mark, the lead's rulings, how the code stood as each was
written, and a test's result. a word holds only while the code it was given on
stands so, and what cannot be read is never a word."""
import sys
import types

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import snapshot
from agentweft.runner import asking, besides, fate, summary

import test_lead as tl

NL = chr(10)
OLD, NEW = "calc.py:6", "calc.py:14"
FAR = "far.py:2"


def tree(code="", calc="c0", far="f0", found="c0", **lines):
    """how the code stands: `code` the run's product, "" for none yet."""
    return {"code": code, "files": {"calc.py": calc, "far.py": far},
            "found": {"calc.py": found, "far.py": "f0"},
            "lines": dict({OLD: "shared", NEW: "own", FAR: "far"}, **lines)}


def at(now, *cites):
    files = set(c.rpartition(":")[0] for c in cites)
    return {"code": now["code"],
            "files": dict((f, now["files"][f]) for f in files),
            "lines": dict((c, now["lines"][c]) for c in cites)}


def item(k, now, *cites, **kw):
    """a placed item of a step line, the run's own line with no start."""
    out = {"id": k, "spec": kw.get("spec", ["TASK.md:4"]), "cites": [
        {"as": c, "start": None if c == NEW else c,
         "why": asking.ADDED_HERE if c == NEW else ""} for c in cites]}
    if now is not None:
        out["at"] = at(now, *cites)
    return out


def go(step, found=(), mark="no", ruled=(), words="told ends twice",
       fixed="no", test="none"):
    said = words + NL + "  fixed: " + fixed + NL + "  test: " + test + (
        "" if mark is None else NL + "  on the request's path: " + mark)
    return (step, {"adjacent": [said] * len(found)}, list(found), list(ruled))


def ruled(fid, how, now, *cites, **kw):
    return dict({"id": fid, "how": how}, **kw, **(
        {} if now is None else {"at": at(now, *cites)}))


def reader(now):
    def read(cites, had=None):
        names = [c["as"] for c in cites]
        out = at(now, *names)
        return dict(out, found=dict((f, now["found"][f])
                                    for f in out["files"]))
    return read


def end(goes, now, n=0, since=(), red=(), claim=None, builds=True):
    """`since` is the tests added after a ruling that went from red to green,
    `red` the ones red now, `claim` what an item's `fixed: yes` comes to."""
    every = fate.records(goes, "planner.md")
    return fate.fate(
        every[n], every, reader(now),
        lambda had: {"shown": list(since), "red": list(red)},
        lambda rec: (claim or fate.SAID) if rec["fixed"] else "", builds)


START = tree()
BUILT = tree("x1", calc="c1")
AGAIN = tree("x2", calc="c2")
MENDED = tree("x2", calc="c2", **{OLD: "put right"})
SENT_ = [go("reviewer.md", [item("4.1", BUILT, OLD)], "yes", [
    ruled("4.1", fate.SENT, BUILT, OLD, to="tester.md")])]
CLAIMED = [go("reviewer.md", [item("4.1", BUILT, OLD)], "yes", fixed="yes",
              test="tests/test_mul.py::test_mul")]


@pytest.mark.parametrize("goes, now, kw, state, why", [
    (SENT_, BUILT, {"builds": False}, fate.FOUND, ""),
    (SENT_, MENDED, {"since": ["t::new"]}, fate.FIXED, "round"),
    (CLAIMED, BUILT, {"claim": fate.SHOWN}, fate.FIXED, "claimed"),
    (SENT_, BUILT, {}, fate.OWN, fate.SENT),
    (SENT_, MENDED, {"red": ["t::new"]}, fate.OWN, fate.RED),
    ([go("reviewer.md", [item("4.1", BUILT, OLD)], "yes", [
        ruled("4.1", fate.NOWHERE, BUILT, OLD)])], BUILT, {}, fate.OWN,
     fate.NOWHERE),
    ([go("reviewer.md", [item("4.1", BUILT, OLD)], "yes")], BUILT, {},
     fate.OWN, fate.OPEN),
    (CLAIMED, BUILT, {"claim": fate.RED}, fate.OWN, fate.RED),
    (SENT_, AGAIN, {"since": ["t::told"]}, fate.UNSETTLED, "tests"),
    (SENT_, MENDED, {}, fate.UNSETTLED, "code"),
    ([go("reviewer.md", [item("4.1", BUILT, OLD)], "yes", [
        ruled("4.1", fate.NOWHERE, BUILT, OLD)])], MENDED, {},
     fate.UNSETTLED, "code"),
    (CLAIMED, BUILT, {}, fate.UNSETTLED, fate.SAID),
    ([go("tester.md", [item("2.1", START, OLD)], "yes")], MENDED, {},
     fate.UNSETTLED, fate.OPEN),
    ([go("planner.md", [item("1.1", START, FAR)])], BUILT, {}, fate.BESIDE,
     fate.NO_CODE_YET),
    ([go("tester.md", [item("2.1", START, FAR)], None, [
        ruled("2.1", fate.BESIDE_IT, START, FAR)])], BUILT, {}, fate.BESIDE,
     fate.NO_CODE_YET),
    ([go("worker.md", [item("3.1", BUILT)])], BUILT, {}, fate.BESIDE, ""),
    ([go("planner.md", [item("1.1", START)])], BUILT, {}, fate.BESIDE, ""),
    ([go("planner.md", [item("5.1", BUILT, NEW)], "yes")], BUILT, {},
     fate.OWN, fate.OPEN),
    ([go("worker.md", [item("3.1", BUILT, OLD)], None, [
        ruled("3.1", fate.BESIDE_IT, BUILT, OLD)])], BUILT, {}, fate.BESIDE,
     ""),
    ([go("reviewer.md", [item("4.1", BUILT, FAR)])], BUILT, {}, fate.BESIDE,
     ""),
    ([go("worker.md", [item("3.1", BUILT, OLD)], None, [
        ruled("3.1", fate.LEFT_TO, BUILT, OLD)])], BUILT, {}, fate.UNSETTLED,
     fate.LEFT_TO)],
    ids=["found: a flow that builds nothing",
         "fixed: its line changed and a test went green",
         "fixed: a test written for it went green",
         "own: sent back, not a byte changed", "own: sent back, its test red",
         "own: no step for it", "own: yes, and nobody ruled",
         "own: said fixed, its test red",
         "not settled: the caller fixed in place of the shared line",
         "not settled: a comment on the line, no test",
         "not settled: no step for it, and the code changed",
         "not settled: said fixed, no proof",
         "not settled: yes before the code, changed after it",
         "beside: no before the code, far off",
         "beside: ruled before the code, far off",
         "beside: no, with no product line",
         "beside: the lead's own no, with no product line",
         "own: the lead's own yes on a line the run wrote",
         "beside: the lead's word after the code",
         "beside: its finder's, far off",
         "not settled: left to the operator"])
def test_a_finding_ends_by_the_first_rule_that_matches(goes, now, kw, state,
                                                       why):
    got = end(goes, now, **kw)
    assert (got["state"], got["why"]) == (state, why)


@pytest.mark.parametrize("goes, now, why, words", [
    ([go("worker.md", [item("3.1", BUILT, FAR)], None)], BUILT, fate.NO_WORD,
     "did not say"),
    ([go("worker.md", [item("3.1", BUILT, FAR)], "maybe")], BUILT,
     fate.NO_WORD, "did not say"),
    ([go("worker.md", [item("3.1", tree("x1", **{OLD: ""}), OLD, FAR)])],
     BUILT, fate.NO_WORD, "calc.py:6, which it cites, cannot be read"),
    ([go("planner.md", [item("1.1", START, OLD)])], BUILT,
     fate.CHANGED_SINCE, "marked beside by planner.md before worker.md"
     " changed calc.py"),
    ([go("tester.md", [item("2.1", START, OLD)], None, [
        ruled("2.1", fate.BESIDE_IT, START, OLD)])], BUILT,
     fate.CHANGED_SINCE, "ruled beside by planner.md before"),
    ([go("worker.md", [item("3.1", BUILT, OLD)], None, [
        ruled("3.1", fate.BESIDE_IT, BUILT, OLD)])], AGAIN,
     fate.CHANGED_SINCE, "before worker.md changed calc.py"),
    ([go("worker.md", [item("3.1", BUILT, OLD)], None, [
        ruled("3.1", fate.BESIDE_IT, BUILT, OLD)])],
     tree("x2", calc=None, **{OLD: ""}), fate.CHANGED_SINCE, "calc.py"),
    ([go("reviewer.md", [item("4.1", BUILT, OLD)])], BUILT, fate.RUNS_FILE,
     "calc.py, which this run changed"),
    ([go("reviewer.md", [item("4.1", None, FAR)])], BUILT, fate.NO_HASHES,
     "does not hold how the code stood"),
    ([go("worker.md", [item("3.1", BUILT, OLD)], None, [
        ruled("3.1", fate.BESIDE_IT, None)])], BUILT, fate.NO_HASHES,
     "when it was ruled on"),
    ([go("worker.md", [item("3.1", BUILT)], None, [
        ruled("3.1", fate.BESIDE_IT, BUILT)])], AGAIN, fate.CHANGED_SINCE,
     "changed the code")],
    ids=["A no mark", "A a mark that is neither",
         "A one line of two not read", "D its finder's word, before the code",
         "D the lead's, before the code", "D the file changed since",
         "D the file is gone", "D a file the run changed", "E an old item",
         "E an old ruling", "D the code, for one with no line"])
def test_a_word_that_does_not_hold_ends_not_settled_and_says_why(
        goes, now, why, words):
    got = end(goes, now)
    assert (got["state"], got["why"]) == (fate.UNSETTLED, why)
    said = fate.said(fate.records(goes, "planner.md")[0], got,
                     lambda n, rel: "worker.md")
    assert words in said


@pytest.mark.parametrize("before, mark, ask", [
    (None, "yes", True), (None, "no", False), ("yes", "yes", False)],
    ids=["yes after one that was not", "no after it", "yes after a yes"])
def test_a_later_item_takes_a_ruling_that_was_given_on_what_it_says(
        before, mark, ask):
    goes = [go("worker.md", [item("3.1", BUILT, OLD)], before, [
        ruled("3.1", fate.BESIDE_IT, BUILT, OLD)]),
            go("reviewer.md", [item("4.1", BUILT, OLD)], mark,
               words="told is wrong")]
    got = end(goes, BUILT, 1)
    assert got["state"] == (fate.UNSETTLED if ask else fate.BESIDE)
    assert end(goes, BUILT)["state"] == fate.BESIDE
    if ask:
        assert fate.said(fate.records(goes, "planner.md")[1], got).startswith(
            "ruled beside by planner.md on the code as it is, and reviewer.md"
            " marks it on the path after that")


def test_a_ruling_that_no_longer_holds_is_taken_by_nobody():
    goes = [go("tester.md", [item("2.1", START, OLD)], None, [
        ruled("2.1", fate.BESIDE_IT, START, OLD)]),
            go("reviewer.md", [item("4.1", BUILT, OLD)], None)]
    assert end(goes, BUILT, 1)["why"] == fate.NO_WORD


@pytest.mark.parametrize("mark, state", [
    ("yes", fate.OWN), (None, fate.UNSETTLED), ("no", fate.UNSETTLED)])
def test_a_finding_named_again_after_the_change_is_never_fixed(mark, state):
    """its line changed since it was sent back and a test added since went
    green, but the reader who looked after the change names it still."""
    goes = SENT_ + [go("reviewer.md", [item("7.1", MENDED, OLD)], mark)]
    got = end(goes, MENDED, 1, since=["t::new"])
    assert (got["state"], got["why"]) == (state, "again")
    assert end(goes, MENDED, since=["t::new"])["state"] == fate.UNSETTLED


TWO = tl.NL.join(["def told(a):", "    x = a", "    return show(x)", "", "",
                  "def other(x):", "    return show(x)", ""])


@pytest.mark.parametrize("now, changed", [
    (TWO.replace("x = a\n    return show(x)", "x = a\n    return str(x)"),
     True), ("import os\n" + TWO, False)], ids=["put right", "moved"])
def test_a_line_that_reads_as_another_of_its_file_is_seen_to_change(
        tmp_path, now, changed):
    run = place(tmp_path)
    (tmp_path / "calc.py").write_text(CALC + TWO, encoding="utf-8")
    [f] = placed(run, 1, "told ends twice, at calc.py:9")
    (tmp_path / "calc.py").write_text(CALC + now, encoding="utf-8")
    assert fate.moved(f["cites"], f["at"], asking.reader(run)) is changed


@pytest.mark.parametrize("ran, want, holds", [
    ("ui/a.test.ts", "ui/a.test.ts::sorts it", True),
    ("ui/a.test.ts", "ui/b.test.ts::sorts it", False),
    ("t/test_a.py::test_x[1]", "t/test_a.py::test_x", True),
    ("t/test_a.py::test_y", "t/test_a.py::test_x", False)])
def test_a_record_of_a_whole_file_holds_each_test_in_it(ran, want, holds):
    end_ = summary.End([{"gates": [{"gate": "red-first", "detail": "", "tests":
                                    [{"test": ran, "before": "red",
                                      "after": "green"}]}]}])
    assert (end_.seen_red(want), end_.held_green(want)) == (holds, holds)


def test_a_run_that_stopped_before_the_round_ended_says_so():
    got = end(SENT_, BUILT)
    assert fate.said(fate.records(SENT_)[0], got, stopped=True) == (
        "sent back to tester.md, and the run stopped before that was shown")


def test_one_defect_in_two_states_is_one_line_under_the_one_that_asks_more():
    def left(words, state, why):
        return ({"defect": words, "fixed": False, "rules": ["TASK.md:4"],
                 "placed": [(OLD, OLD)], "ids": [words], "state": state,
                 "why": why}, [words])
    [(one, roles)] = besides.merged([
        left("a", fate.BESIDE, "far"), left("b", fate.OWN, "sent back")])
    assert (one["defect"], one["state"], one["why"], roles) == (
        "b", fate.OWN, "sent back", ["a", "b"])
    assert one["also"] == [("a", ["a"])] and one["ids"] == ["b", "a"]


@pytest.mark.parametrize("one, other, same", [
    ((OLD, ["TASK.md:4"], "a"), (OLD, ["TASK.md:4"], "b"), True),
    ((OLD, ["TASK.md:4"], "a"), (OLD, ["TASK.md:3"], "a"), False),
    ((OLD, [], "told dies on None"), (OLD, ["TASK.md:4"], "it is out of order"),
     False),
    ((OLD, [], "told dies on None"), (OLD, [], "told dies on None twice"),
     True), ((OLD, [], "a"), (FAR, [], "a"), False)],
    ids=["the same lines", "another spec line", "words that differ",
         "words alike", "another code line"])
def test_two_items_are_one_finding_by_their_lines(one, other, same):
    a, b = (fate.records([go("w", [item("1.1", BUILT, at_, spec=spec)],
                             words=words)])[0]
            for at_, spec, words in (one, other))
    assert fate.same(a, b) is same


CALC = "def add(a, b):" + NL + "    return a + b" + NL + NL + NL + (
    "def show(said):" + NL + "    return said + chr(10)" + NL)


def place(tmp_path):
    for rel, text in (("calc.py", CALC), ("far.py", "x = 1" + NL + "y = 2"
                                          + NL), ("TASK.md", tl.SPEC)):
        (tmp_path / rel).write_text(text, encoding="utf-8")
    tl.git(tmp_path, "init", "-q")
    tl.git(tmp_path, "add", ".")
    tl.git(tmp_path, "commit", "-q", "-m", "start")
    return types.SimpleNamespace(workdir=str(tmp_path),
                                 start=snapshot.Snapshot(tmp_path))


def placed(run, seq, *said):
    out = types.SimpleNamespace(block={"state": asking.PRESENT,
                                       "adjacent": list(said)})
    return asking.placed_findings(run, "worker.md", out, seq)


def test_an_item_and_a_ruling_hold_how_the_code_stood(tmp_path):
    run = place(tmp_path)
    [early] = placed(run, 1, "a, at far.py:2, and calc.py:6")
    assert early["at"]["code"] == "" and sorted(early["at"]["files"]) == [
        "calc.py", "far.py"]
    assert all(early["at"]["lines"].values())
    (tmp_path / "calc.py").write_text("import os  " + NL + CALC,
                                      encoding="utf-8")
    now = asking.reader(run)(early["cites"], early["at"])
    assert now["lines"] == early["at"]["lines"] and now["code"]
    assert now["files"]["far.py"] == early["at"]["files"]["far.py"]
    assert now["files"]["calc.py"] != early["at"]["files"]["calc.py"]
    assert now["found"]["calc.py"] == early["at"]["files"]["calc.py"]
    asking.rule_found(run, "1.1", fate.BESIDE_IT, "far off")
    asking.stamp_rulings(run)
    assert run.found_ruled[0]["at"]["code"] == now["code"]
    assert "found" not in run.found_ruled[0]["at"]


@pytest.mark.parametrize("text, same", [
    (CALC.replace(NL, "\r\n"), True), (CALC.replace("a + b", "a + b  "), True),
    (CALC + NL + NL, True), (CALC.replace("a + b", "a  + b"), False)],
    ids=["line ends", "trailing blanks", "blank lines at its end",
         "a blank inside a line"])
def test_what_no_reader_of_the_code_sees_is_no_change(tmp_path, text, same):
    run = place(tmp_path)
    [f] = placed(run, 1, "a, at calc.py:2")
    (tmp_path / "calc.py").write_bytes(text.encode("utf-8"))
    now = asking.reader(run)(f["cites"], f["at"])
    assert (now["files"] == f["at"]["files"]) is same
    assert (now["lines"] == f["at"]["lines"]) is same


def test_a_line_that_cannot_be_read_is_held_as_not_read(tmp_path):
    run = place(tmp_path)
    [f] = placed(run, 1, "a, at far.py:9, gone.py:3 and calc.py:2")
    assert f["at"]["files"]["gone.py"] is None
    assert [f["at"]["lines"][k] == "" for k in (
        "far.py:9", "gone.py:3", "calc.py:2")] == [True, True, False]


def test_a_file_whose_name_has_no_dot_is_cited_when_the_place_holds_it(
        tmp_path):
    (tmp_path / "Makefile").write_text("all:" + NL + "\techo" + NL,
                                       encoding="utf-8")
    run = place(tmp_path)
    [f] = placed(run, 1, "it takes ages: 2, or x:3, at Makefile:2.")
    assert [c["as"] for c in f["cites"]] == ["Makefile:2"]
    assert f["at"]["lines"]["Makefile:2"]


def test_a_line_the_run_wrote_is_followed_by_what_it_reads(tmp_path):
    run = place(tmp_path)
    told = CALC + NL + "def told(a):" + NL + "    return show(a)" + NL
    (tmp_path / "calc.py").write_text(told, encoding="utf-8")
    [f] = placed(run, 1, "a, at calc.py:9")
    (tmp_path / "calc.py").write_text("import os" + NL + told,
                                      encoding="utf-8")
    read = asking.reader(run)
    assert read(f["cites"], f["at"])["lines"] == f["at"]["lines"]
    (tmp_path / "calc.py").write_text(told.replace("show(a)", "a"),
                                      encoding="utf-8")
    assert asking.reader(run)(f["cites"], f["at"])["lines"] == {
        "calc.py:9": ""}


def test_a_ruling_that_sends_back_holds_the_lines_the_lead_named(tmp_path):
    run = place(tmp_path)
    placed(run, 1, "told ends in a second line")
    mark = 'spec: breaks TASK.md:3, already at calc.py:6 "return said + chr(10)"'
    run.adjacent = {mark: {"spec": "TASK.md:3", "at": "calc.py:6",
                           "test": None, "route": asking.FINDING,
                           "ids": ["1.1"]}}
    assert asking.own_fixes(run, True, "tester.md") == [mark]
    [r] = run.found_ruled
    assert (r["how"], r["to"], list(r["at"]["lines"])) == (
        fate.SENT, "tester.md", ["calc.py:6"])

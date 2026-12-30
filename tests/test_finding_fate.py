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


def tree(code="", calc="c0", far="f0", found="c0", place=None, **lines):
    """how the code stands: `code` the run's product, "" for none yet,
    `place` every product file of any kind."""
    return {"code": code, "place": place or "p" + str(code),
            "files": {"calc.py": calc, "far.py": far},
            "found": {"calc.py": found, "far.py": "f0"},
            "lines": dict({OLD: "shared", NEW: "own", FAR: "far"}, **lines)}


def at(now, *cites):
    files = set(c.rpartition(":")[0] for c in cites)
    return {"code": now["code"], "place": now["place"],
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
    all_ = [words] * len(found) if isinstance(words, str) else words
    return (step, {"adjacent": [
        said + NL + "  fixed: " + fixed + NL + "  test: " + test + (
            "" if mark is None else NL + "  on the request's path: " + mark)
        for said in all_]}, list(found), list(ruled))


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


def end(goes, now, n=0, green=(), builds=True):
    """`green` is the tests added after a ruling that are green at the
    end."""
    every = fate.records(goes, "planner.md")
    return fate.fate(every[n], every, reader(now),
                     lambda had: dict((t, t) for t in green), builds)


def seen(red, *ids):
    """the test writer's go of a round: `red` failed on an assertion on the
    code as it was sent back."""
    return go("tester.md", ruled=[{"id": i, "how": fate.SEEN_RED,
                                   "tests": list(red)} for i in ids])


START = tree()
BUILT = tree("x1", calc="c1")
AGAIN = tree("x2", calc="c2")
MENDED = tree("x2", calc="c2", **{OLD: "put right"})
SENT_ = [go("reviewer.md", [item("4.1", BUILT, OLD)], "yes", [
    ruled("4.1", fate.SENT, BUILT, OLD, to="tester.md")])]
ROUND = SENT_ + [seen(["t::new"], "4.1")]
CLAIMED = [go("reviewer.md", [item("4.1", BUILT, OLD)], "yes", fixed="yes",
              test="tests/test_mul.py::test_mul")]


def unread(**kw):
    """one sent back whose line nobody could read, and not a byte changed."""
    now = tree("x1", calc="c1", **{OLD: ""})
    return [go("reviewer.md", [item("4.1", now, OLD)], "yes", [ruled(
        "4.1", fate.SENT, now, OLD, to="tester.md")] if kw["ruled"] else [])]


@pytest.mark.parametrize("goes, now, kw, state, why", [
    (SENT_, BUILT, {"builds": False}, fate.FOUND, ""),
    (ROUND, MENDED, {"green": ["t::new"]}, fate.FIXED, "round"),
    (SENT_, BUILT, {}, fate.OWN, fate.SENT),
    ([go("reviewer.md", [item("4.1", BUILT, OLD)], "yes", [
        ruled("4.1", fate.NOWHERE, BUILT, OLD)])], BUILT, {}, fate.OWN,
     fate.NOWHERE),
    ([go("reviewer.md", [item("4.1", BUILT, OLD)], "yes")], BUILT, {},
     fate.OWN, fate.OPEN),
    (SENT_, tree("x1", calc="c1", place="told.txt changed"), {},
     fate.UNSETTLED, fate.CHANGED_SINCE),
    ([go("reviewer.md", [item("4.1", BUILT, OLD)], "yes")],
     tree("x1", calc="c1", place="told.txt changed"), {}, fate.UNSETTLED,
     fate.OPEN),
    (unread(ruled=True), tree("x1", calc="c1"), {}, fate.UNSETTLED,
     fate.NO_WORD),
    (unread(ruled=False), tree("x1", calc="c1"), {}, fate.UNSETTLED,
     fate.NO_WORD),
    ([go("reviewer.md", [item("4.1", BUILT)], "yes")], BUILT, {},
     fate.UNSETTLED, fate.NO_WORD),
    ([go("reviewer.md", [item("4.1", tree(None), OLD)], "yes")], tree(None),
     {}, fate.UNSETTLED, fate.NO_HASHES),
    (SENT_, tree(None), {}, fate.UNSETTLED, fate.CHANGED_SINCE),
    (ROUND, AGAIN, {"green": ["t::new"]}, fate.UNSETTLED,
     fate.CHANGED_SINCE),
    (ROUND, MENDED, {}, fate.UNSETTLED, fate.CHANGED_SINCE),
    (SENT_, MENDED, {"green": ["t::new"]}, fate.UNSETTLED,
     fate.CHANGED_SINCE),
    ([go("reviewer.md", [item("4.1", BUILT, OLD)], "yes", [
        ruled("4.1", fate.NOWHERE, BUILT, OLD)])], MENDED, {},
     fate.UNSETTLED, fate.CHANGED_SINCE),
    (CLAIMED, BUILT, {}, fate.UNSETTLED, fate.SAID),
    ([go("planner.md", [item("5.1", BUILT, OLD)])], BUILT, {},
     fate.UNSETTLED, fate.RUNS_FILE),
    ([go("planner.md", [item("5.1", tree("x1", **{OLD: ""}), OLD)])], BUILT,
     {}, fate.UNSETTLED, fate.NO_WORD),
    ([go("worker.md", [item("3.1", tree("x1", **{OLD: ""}), OLD)], None, [
        ruled("3.1", fate.BESIDE_IT, tree("x1", **{OLD: ""}), OLD)])],
     tree("x1"), {}, fate.UNSETTLED, fate.NO_WORD),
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
         "fixed: its line changed and a test failing before is green",
         "own: sent back, not a byte changed",
         "own: no step for it", "own: yes, and nobody ruled",
         "not settled: sent back, and a text file changed",
         "not settled: yes, and a text file changed",
         "not settled: sent back, its line was not read",
         "not settled: yes, its line was not read",
         "not settled: yes, and it cites no line",
         "not settled: yes, in a run whose start is not known",
         "not settled: sent back, then carried on with no start",
         "not settled: the caller fixed in place of the shared line",
         "not settled: its test is not green at the end",
         "not settled: its test was never seen failing before the fix",
         "not settled: no step for it, and the code changed",
         "not settled: said fixed, no proof",
         "not settled: the lead's own no in a file the run changed",
         "not settled: the lead's own no on a line it could not read",
         "not settled: ruled beside on a line nobody could read",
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
                     lambda n: "worker.md")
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
            "ruled on by planner.md, and reviewer.md marks it on the path"
            " after that")


def test_a_ruling_that_no_longer_holds_is_taken_by_nobody():
    goes = [go("tester.md", [item("2.1", START, OLD)], None, [
        ruled("2.1", fate.BESIDE_IT, START, OLD)]),
            go("reviewer.md", [item("4.1", BUILT, OLD)], None)]
    assert end(goes, BUILT, 1)["why"] == fate.NO_WORD


@pytest.mark.parametrize("mark, now, at_", [
    ("yes", MENDED, OLD), (None, MENDED, OLD), ("no", MENDED, OLD),
    ("yes", MENDED, NEW)],
    ids=["yes", "no mark", "no", "yes, at another line of the file"])
def test_a_finding_named_again_after_the_change_is_not_settled(mark, now,
                                                               at_):
    """its line changed since it was sent back and its test went green, but
    the reader who looked after the change names it still: one word against a
    proof is neither fixed nor left."""
    goes = ROUND + [go("reviewer.md", [item("7.1", now, at_)], mark)]
    got = end(goes, now, green=["t::new"])
    assert got["state"] == fate.UNSETTLED and fate.STILL in got["what"]
    if at_ == OLD:
        late = end(goes, now, 1, green=["t::new"])
        assert late["state"] == fate.UNSETTLED


@pytest.mark.parametrize("step, now, fixed", [
    ("worker.md", MENDED, "yes"), ("tester.md", BUILT, "no")],
    ids=["the step that put it right says so",
         "the test writer names what it writes for"])
def test_a_round_that_reports_what_it_works_on_names_nothing_again(
        step, now, fixed):
    goes = ROUND + [go(step, [item("6.1", now, OLD)], "yes", fixed=fixed,
                       test="t::new" if fixed == "yes" else "none")]
    for n in (0, 1):
        assert end(goes, MENDED, n, green=["t::new"])["state"] == fate.FIXED


def test_a_test_shows_one_finding_put_right_and_no_second():
    """two sent back in one round, one test: nothing says which it is for."""
    now = tree("x2", calc="c2", far="f1", **{OLD: "put right", FAR: "other"})
    goes = [go("reviewer.md", [item("4.1", BUILT, OLD),
                               item("4.2", BUILT, FAR)], "yes", [
        ruled("4.1", fate.SENT, BUILT, OLD, to="tester.md"),
        ruled("4.2", fate.SENT, BUILT, FAR, to="tester.md")],
        words=["told is two lines", "count is off by one"]),
        seen(["t::new"], "4.1", "4.2")]
    for n in (0, 1):
        assert end(goes, now, n, green=["t::new"])["state"] == fate.UNSETTLED


def test_two_items_of_one_page_are_one_finding_only_in_words_alike():
    two = [item("4.1", BUILT, OLD), item("4.2", BUILT, OLD)]
    page = go("reviewer.md", two, "yes", [
        ruled("4.1", fate.SENT, BUILT, OLD, to="tester.md")],
        words=["told ends in a second line", "told drops the sign"])
    goes = [page, seen(["t::new"], "4.1")]
    assert end(goes, MENDED, 0, green=["t::new"])["state"] == fate.FIXED
    assert end(goes, MENDED, 1, green=["t::new"])["state"] == fate.UNSETTLED

    def left(fid, words):
        return ({"defect": words, "fixed": False, "rules": ["TASK.md:4"],
                 "placed": [(OLD, OLD)], "ids": [fid], "state": fate.UNSETTLED,
                 "why": ""}, ["reviewer"])
    assert len(besides.merged([left("4.1", "told ends in a second line"),
                               left("4.2", "told drops the sign")])) == 2
    assert len(besides.merged([left("4.1", "told ends in a second line"),
                               left("5.1", "it is wrong")])) == 1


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
    now = asking.reader(run)(f["cites"], f["at"])
    assert (now["lines"] != f["at"]["lines"]) is changed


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
     True), ((OLD, [], "a"), (FAR, [], "a"), False),
    ((OLD, ["TASK.md:4"], "told is two lines long"),
     (OLD, ["TASK.md:4", "TASK.md:3"], "told is two lines long"), True),
    ((OLD, ["TASK.md:4"], "told is two lines long"),
     (OLD, ["TASK.md:4", "TASK.md:3"], "its sign is dropped"), False)],
    ids=["the same lines", "another spec line", "words that differ",
         "words alike", "another code line", "one spec line more",
         "one spec line more, and other words"])
def test_two_steps_items_are_one_finding_by_their_lines(one, other, same):
    a, b = (fate.records([go("w", [item(k, BUILT, at_, spec=spec)],
                             words=words)])[0]
            for k, (at_, spec, words) in (("1.1", one), ("2.1", other)))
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


def test_a_run_whose_start_was_not_kept_is_sure_of_nothing(tmp_path):
    run = place(tmp_path)
    run.start = snapshot.Snapshot(tmp_path, why="its start was not kept")
    [f] = placed(run, 1, "a, at calc.py:6")
    assert f["at"]["code"] is None and fate.at_of(f["at"]) is None


@pytest.mark.parametrize("rel", ["told.txt", "told.md", "told.rst"])
def test_a_change_of_a_text_file_is_a_change_of_the_place(tmp_path, rel):
    (tmp_path / rel).write_text("{said}" + NL + NL, encoding="utf-8")
    run = place(tmp_path)
    [f] = placed(run, 1, "a, at calc.py:6")
    (tmp_path / rel).write_text("{said}" + NL, encoding="utf-8")
    now = asking.reader(run)(f["cites"], f["at"])
    assert now["code"] == f["at"]["code"] == ""
    assert now["place"] != f["at"]["place"]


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


def test_a_place_that_could_not_be_listed_is_not_read_as_unchanged(
        tmp_path, monkeypatch):
    """git failing twice gives the same empty list twice."""
    run = place(tmp_path)
    real = snapshot._git
    monkeypatch.setattr(snapshot, "_git", lambda where, *a, **kw: None
                        if "ls-files" in a else real(where, *a, **kw))
    [f] = placed(run, 1, "a, at calc.py:6")
    now = asking.reader(run)(f["cites"], f["at"])
    assert fate.stands(f["at"], now)[0] == fate.CHANGED_SINCE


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

"""what a step found beside the change, after the run built, goes to the lead
and comes back as the lead answered it, read in the tree the step saw.

the finder cites the files as they are now, so its lines are read there and
printed saying so; the lead's marks under a FIX are each read and held at the
line the breach was on when the run started, whichever line of the file the
lead names; an answer the runner cannot take is observed only, never a park,
and only the lead's own escalation parks. each shape is one small place of
this file whose change moved the lines the breach sits on.
"""
import subprocess
import sys
import types

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import snapshot
from agentweft.runner import asking, handoff

NL = chr(10)
LF = "chr(10)"
TASK = ["# a", "",
        "every command exits 0 on success and 2 on any error, with one line"
        " on stderr.",
        "--limit takes a whole number.", "--width takes a whole number."]
CHECK = ["def check(args):",
         "    if args.limit is not None:",
         "        if not args.limit.isdigit():",
         '            raise ValueError(f"invalid --limit: {args.limit}")',
         "        args.limit = int(args.limit)",
         "    if args.width is not None:",
         "        if not args.width.isdigit():",
         '            raise ValueError(f"invalid --width: {args.width}")',
         "        args.width = int(args.width)",
         "    return args"]
MAIN = ["", "", "def main(args):", "    try:", "        check(args)",
        "    except ValueError as e:", '        _stderr(f"error: {e}")',
        "        return 2", "    if args.dry:", "        return 2",
        "    return 0", "", "", "def _stderr(text):",
        "    sys.stderr.write(text + chr(10))"]
START = ["import sys", "", ""] + CHECK + MAIN
SEP = ["    if args.sep is not None and len(args.sep) != 1:",
       '        raise ValueError("invalid --sep: " + args.sep.replace(chr(10),'
       ' "?"))']
NOW = START[:4] + SEP + START[4:]
LIMIT = 'raise ValueError(f"invalid --limit: {args.limit}")'
WIDTH = 'raise ValueError(f"invalid --width: {args.width}")'
ROOT = '_stderr(f"error: {e}")'
ADDED = 'raise ValueError("invalid --sep: "'
ACCENT = "caf" + chr(0xE9) + ".py"


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false",
                    "-c", "core.quotepath=false"] + list(args),
                   check=True, capture_output=True)


def at(lines, text):
    """-> the line number of `lines` that holds `text`."""
    [n] = [i for i, l in enumerate(lines, 1) if text in l]
    return n


@pytest.fixture
def place(tmp_path):
    where = tmp_path / "place"
    (where / "tests").mkdir(parents=True)
    (where / "pkg").mkdir()
    (where / "TASK.md").write_text(NL.join(TASK) + NL, encoding="utf-8")
    (where / "a.py").write_text(NL.join(START) + NL, encoding="utf-8")
    (where / "pkg" / ACCENT).write_text(
        "def size(v):" + NL + '    raise ValueError(f"invalid size: {v}")'
        + NL, encoding="utf-8")
    (where / "tests" / "test_a.py").write_text(
        "def test_one():" + NL + "    assert True" + NL, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    start = snapshot.take(where)
    (where / "a.py").write_text(NL.join(NOW) + NL, encoding="utf-8")
    (where / "pkg" / ACCENT).write_text(
        "import sys" + NL + NL + "def size(v):" + NL
        + '    raise ValueError(f"invalid size: {v}")' + NL, encoding="utf-8")
    return where, start


class Out(object):
    def __init__(self, output):
        self.output = output
        self.block = handoff.parse(output)
        self.meta = {}


def run_of(place, answer=None):
    where, start = place
    run = types.SimpleNamespace(
        lead="planner.md", workdir=str(where), start=start, kept=None,
        led={}, cut={}, produced={}, task_text="add --sep",
        budget=types.SimpleNamespace(ahead=lambda n: None))
    run.ruled = []
    run.rule = lambda *a, **k: run.ruled.append(a)
    return run


def found_by(*items):
    return ("reviewed" + NL + "HANDOFF" + NL + "DID:" + NL + "- ran it" + NL
            + "ADJACENT:" + NL + "".join(items) + "END HANDOFF" + NL)


def item(cites):
    return ("- `invalid --limit` and `invalid --width` print a value holding"
            " LF as is, against TASK.md:3, at " + cites + NL + "  fixed: no"
            + NL + "  test: none" + NL)


def mark(where, quote, spec="TASK.md:3"):
    return "spec: breaks " + spec + ", already at " + where + ' "' + quote \
        + '"'


def lead_answers(run, monkeypatch, page, found=None):
    monkeypatch.setattr(asking, "lead_go", lambda run, head, given, last,
                        folder, asker=None: (Out(page), ""))
    found = found or [("a finding", [("TASK.md:3", "a.py:" + str(at(
        NOW, LIMIT)))])]
    return asking.finding_pass(run, "reviewer-runs.md", found, {}, "r", None)


def held(run):
    return sorted((m, h["at"]) for m, h in (getattr(run, "adjacent", None)
                                            or {}).items())


def test_a_findings_cites_are_read_as_the_file_is_now(place):
    run = run_of(place)
    now = "a.py:" + str(at(NOW, LIMIT)) + " and a.py:" + str(at(NOW, WIDTH))
    found = asking.findings(run, "reviewer-runs.md", Out(found_by(item(now))))
    assert [p for _, ps in found for p in ps] == [
        ("TASK.md:3", "a.py:" + str(at(NOW, LIMIT))),
        ("TASK.md:3", "a.py:" + str(at(NOW, WIDTH)))]
    asked = asking.finding_question(run, found).split(NL)
    assert "- a.py:" + str(at(NOW, LIMIT)) + ' "' + LIMIT + '" (' \
        + asking.NOW + ")" in asked
    assert "- a.py:" + str(at(NOW, WIDTH)) + ' "' + WIDTH + '" (' \
        + asking.NOW + ")" in asked


def test_a_cite_only_the_start_commit_has_is_read_there(place):
    where, _ = place
    run = run_of(place)
    (where / "a.py").write_text("import sys" + NL, encoding="utf-8")
    cite = "a.py:" + str(at(START, LIMIT))
    found = asking.findings(run, "reviewer-runs.md", Out(found_by(item(cite))))
    asked = asking.finding_question(run, found).split(NL)
    assert "- " + cite + ' "' + LIMIT + '" (' + asking.FOUND + ")" in asked


def test_a_lead_fix_on_the_moved_lines_is_held_where_the_breach_was(
        place, monkeypatch):
    run = run_of(place)
    page = ("FIX 1: TASK.md:3 for `--limit` and `--width` values that hold LF"
            + NL + mark("a.py:" + str(at(NOW, LIMIT)), LIMIT) + NL
            + mark("a.py:" + str(at(NOW, WIDTH)), WIDTH) + NL + NL
            + "DEPARTS: the escape covers both now" + NL)
    head, how, asked = lead_answers(run, monkeypatch, page)
    assert (how, asked) == ("fix", "")
    assert sorted(h for _, h in held(run)) == sorted([
        "a.py:" + str(at(START, LIMIT)), "a.py:" + str(at(START, WIDTH))])
    assert all(h["route"] == asking.FINDING for h in run.adjacent.values())
    assert not getattr(run, "finding_seen", None)
    assert "passed" not in head.meta


def test_a_mark_held_as_it_is_now_reaches_its_line_on_the_start_commit(
        place):
    """the sibling test runs on the start commit, where the breach sat two
    lines higher than the lead's mark names."""
    where, start = place
    (where / "tests" / "test_width.py").write_text(NL.join([
        "import sys", "from argparse import Namespace", "from pathlib import"
        " Path", "", "sys.path.insert(0, str(Path(__file__).resolve().parent"
        ".parent))", "", "from a import check", "", "",
        "def test_width_with_lf_is_one_line():", "    try:",
        "        check(Namespace(sep=None, limit=None, width='1' + " + LF
        + " + 'x'))", "    except ValueError as e:",
        "        assert " + LF + " not in str(e)"]) + NL, encoding="utf-8")
    run = run_of(place)
    run.fm = types.SimpleNamespace(steps=[{"gates": [
        {"gate": "red-test",
         "command": [sys.executable, "-m", "pytest", "-q", "{test}"]}]}])
    test = "tests/test_width.py::test_width_with_lf_is_one_line"
    named = "a.py:" + str(at(NOW, WIDTH))
    placed, why = asking.placed_at(mark(named, WIDTH), str(where), start)
    assert placed == ("TASK.md:3", "a.py:" + str(at(START, WIDTH))), why
    assert asking.red_reached(run, test, [placed[1]]) == ("assertion", "", {})
    how, _, left = asking.red_reached(run, test, [named])
    assert how == "assertion" and left == {named: ("missed", "")}


SHAPES = [
    ("the line as found", [mark("a.py:" + str(at(START, LIMIT)), LIMIT)],
     "fix", ["a.py:" + str(at(START, LIMIT))], []),
    ("the line as now, moved", [mark("a.py:" + str(at(NOW, LIMIT)), LIMIT)],
     "fix", ["a.py:" + str(at(START, LIMIT))], []),
    ("the root print site", [mark("a.py:" + str(at(NOW, ROOT)), ROOT)],
     "fix", ["a.py:" + str(at(START, ROOT))], []),
    ("two marks", [mark("a.py:" + str(at(NOW, LIMIT)), LIMIT),
                   mark("a.py:" + str(at(NOW, WIDTH)), WIDTH)],
     "fix", ["a.py:" + str(at(START, LIMIT)), "a.py:" + str(at(START, WIDTH))],
     []),
    ("two marks the other way", [mark("a.py:" + str(at(NOW, WIDTH)), WIDTH),
                                 mark("a.py:" + str(at(NOW, LIMIT)), LIMIT)],
     "fix", ["a.py:" + str(at(START, LIMIT)), "a.py:" + str(at(START, WIDTH))],
     []),
    ("three marks", [mark("a.py:" + str(at(NOW, LIMIT)), LIMIT),
                     mark("a.py:" + str(at(NOW, WIDTH)), WIDTH),
                     mark("a.py:" + str(at(NOW, ROOT)), ROOT)],
     "fix", ["a.py:" + str(at(START, LIMIT)), "a.py:" + str(at(START, WIDTH)),
             "a.py:" + str(at(START, ROOT))], []),
    ("a moved line whose quote is on two start lines",
     [mark("a.py:" + str(at(NOW, "if args.dry") + 1), "return 2")],
     "fix", ["a.py:" + str(at(START, "if args.dry") + 1)], []),
    ("a quote only on a line the run added",
     [mark("a.py:" + str(at(NOW, ADDED)), ADDED)],
     "fix", [], []),
    ("a mark in a test file", [mark("tests/test_a.py:2", "assert True")],
     "", [], ["is a test, spec or runner's file"]),
    ("a mark in the spec file", [mark("TASK.md:4",
                                      "--limit takes a whole number.")],
     "", [], ["is a test, spec or runner's file"]),
    ("a cite past the file's end", [mark("a.py:99", LIMIT)],
     "", [], ["its quote is not on a.py:99"]),
    ("a plain breaks", ["spec: breaks TASK.md:3"], "", [],
     ["it is a plain `spec: breaks`"]),
    ("a Windows separator and a non-ASCII path",
     [mark("pkg" + chr(92) + ACCENT + ":4",
           'raise ValueError(f"invalid size: {v}")')],
     "fix", ["pkg/" + ACCENT + ":2"], []),
]


@pytest.mark.parametrize("name, marks, how, ats, seen", SHAPES,
                         ids=[s[0] for s in SHAPES])
def test_every_mark_under_a_fix_is_read_and_placed_or_observed(
        place, monkeypatch, name, marks, how, ats, seen):
    run = run_of(place)
    page = ("FIX 1: TASK.md:3 for `--limit` values that hold LF" + NL
            + NL.join(marks) + NL)
    _, said, asked = lead_answers(run, monkeypatch, page)
    assert (said, asked) == (how, "")
    assert sorted(h for _, h in held(run)) == sorted(ats)
    observed = getattr(run, "finding_seen", None) or []
    assert len(observed) == len(seen)
    for line, part in zip(observed, seen):
        assert line.startswith("the runner could not take planner.md's answer"
                               " to what reviewer-runs.md found: 1 is marked")
        assert part in line and "lines are not the finding's" not in line


ESCAPED = 'raise ValueError(f"invalid --width: {esc(args.width)}")'
BESIDE = 'raise ValueError(f"invalid --sep: {args.sep}")'


@pytest.mark.parametrize("quote, placed", [
    (ESCAPED, "a.py:" + str(at(START, WIDTH))), (BESIDE, None)],
    ids=["the line changed in place", "a line added beside it"])
def test_a_line_the_run_added_beside_a_changed_line_is_not_placed(
        place, quote, placed):
    """the change rewrites the --width raise and adds a --sep raise under
    it: one block of changed lines, where the added line is the one most
    like the old raise yet was never that line."""
    where, start = place
    n = at(START, WIDTH)
    now = START[:n - 1] + ["        " + ESCAPED, "    if args.sep:",
                           "        " + BESIDE] + START[n:]
    (where / "a.py").write_text(NL.join(now) + NL, encoding="utf-8")
    got, why = asking.placed_at(mark("a.py:" + str(at(now, quote)), quote),
                                str(where), start)
    if placed:
        assert got == ("TASK.md:3", placed), why
    else:
        assert got is None and "no breach the run started with" in why, got


RAISE = '    raise ValueError(f"invalid status: {text}")'
STATUS = ["def status(text):", "    if not text:", RAISE,
          "    if text not in ('ok', 'bad'):", RAISE, "    return text",
          "", "", "def code(text):", "    if not text.isdigit():", RAISE,
          "    return int(text)"]
GUARD = ["    if '\\n' in text:", "        text = text.replace('\\n', '?')"]


def moved(lines, n, *added):
    """-> `lines` with `added` put in before line `n`."""
    return lines[:n - 1] + list(added) + lines[n - 1:]


TWO = STATUS[:6]
ONCE = ["def status(text):", "    pass", "", "", "def code(text):", RAISE]
OLD = '    raise ValueError(f"invalid status: {text!r}")'
TAIL = ["    return text", "", "", "def code(text):", "    if not text:",
        RAISE, "    if text == 'x':", RAISE]
PLACING = [
    ("the line in an unchanged block, its text on two start lines",
     TWO, moved(TWO, 1, "import re", ""), 7, "5"),
    ("the line in an unchanged block, its text on three start lines",
     STATUS, moved(STATUS, 2, *GUARD), 7, "5"),
    ("the line added by the run, its text on one start line",
     ONCE, moved(ONCE, 2, "    if not text:", RAISE), 3, "6"),
    ("the line added by the run, its text on two start lines",
     TWO, moved(TWO, 1, "import re", RAISE), 2, "cannot tell which"),
    ("the line rewritten in place beside a copy, no mutual best",
     ["def status(text):", OLD] + TAIL, ["def status(text):", RAISE, RAISE]
     + TAIL, 2, "cannot tell which"),
]


@pytest.mark.parametrize("was, now, n, placed", [p[1:] for p in PLACING],
                         ids=[p[0] for p in PLACING])
def test_a_mark_on_a_line_the_change_moved_is_placed_by_the_line_map(
        tmp_path, was, now, n, placed):
    """the file's own line map places the marked line first; the quote is
    searched only where the map gives no line (the run added it), and there
    one start line holding it places the mark and several do not."""
    where = tmp_path / "place"
    where.mkdir()
    (where / "TASK.md").write_text(NL.join(TASK) + NL, encoding="utf-8")
    (where / "b.py").write_text(NL.join(was) + NL, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    start = snapshot.take(where)
    (where / "b.py").write_text(NL.join(now) + NL, encoding="utf-8")
    got, why = asking.placed_at(mark("b.py:" + str(n), RAISE.strip()),
                                str(where), start)
    if placed.isdigit():
        assert got == ("TASK.md:3", "b.py:" + placed), why
    else:
        assert got is None and placed in why, got


@pytest.mark.parametrize("eol_was, eol_now", [("\r\n", "\r\n"),
                                              ("\r\n", NL)],
                         ids=["a CRLF file", "a CRLF file saved with LF"])
def test_a_crlf_file_is_placed_by_its_line_map(tmp_path, eol_was, eol_now):
    where = tmp_path / "place"
    where.mkdir()
    (where / "TASK.md").write_text(NL.join(TASK) + NL, encoding="utf-8")
    (where / "b.py").write_bytes((eol_was.join(STATUS) + eol_was).encode())
    git(where, "-c", "core.autocrlf=false", "init", "-q")
    git(where, "config", "core.autocrlf", "false")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    start = snapshot.take(where)
    now = moved(STATUS, 2, *GUARD)
    (where / "b.py").write_bytes((eol_now.join(now) + eol_now).encode())
    got, why = asking.placed_at(mark("b.py:7", RAISE.strip()), str(where),
                                start)
    assert got == ("TASK.md:3", "b.py:5"), why


def test_a_renamed_file_is_no_breach_the_run_started_with(place):
    where, start = place
    (where / "c.py").write_text((where / "a.py").read_text(encoding="utf-8"),
                                encoding="utf-8")
    (where / "a.py").unlink()
    got, why = asking.placed_at(mark("c.py:" + str(at(NOW, LIMIT)), LIMIT),
                                str(where), start)
    assert got is None and "no breach the run started with" in why, got


BOTH =[("a finding", [("TASK.md:3", "a.py:" + str(at(NOW, LIMIT))),
                       ("TASK.md:3", "a.py:" + str(at(NOW, WIDTH)))])]
NOW_LIMIT, NOW_WIDTH = "a.py:" + str(at(NOW, LIMIT)), "a.py:" + str(
    at(NOW, WIDTH))


BOTH_NOW = [NOW_LIMIT, NOW_WIDTH]


MARKS = [[ROOT], [LIMIT], [LIMIT, WIDTH], [LIMIT, ROOT]]
MARK_IDS = ["one mark where the breach starts", "one mark on a cited line",
            "a mark on each cited line", "a cited line and the root"]


@pytest.mark.parametrize("quotes", MARKS, ids=MARK_IDS)
def test_every_held_mark_carries_only_the_lead_s_fix_line(
        place, monkeypatch, quotes):
    run = run_of(place)
    page = ("FIX 1: TASK.md:3 for `--limit` and `--width`" + NL + NL.join(
        mark("a.py:" + str(at(NOW, q)), q) for q in quotes) + NL)
    _, said, _ = lead_answers(run, monkeypatch, page, found=BOTH)
    assert said == "fix"
    for h in run.adjacent.values():
        assert h["led"] == BOTH_NOW and "answers" not in h \
            and "note" not in h
        assert asking.noted(h) == NL + "  " + asking.LED + ", ".join(BOTH_NOW)


def test_a_cited_line_that_reads_as_the_marks_is_not_it_when_two_lines_do(
        place, monkeypatch):
    """`return 2` is on two lines of a.py: a mark on the one under `if
    args.dry` is no fix of a finding at the one under `except`."""
    run = run_of(place)
    dry = "a.py:" + str(at(START, "if args.dry") + 1)
    caught = "a.py:" + str(at(NOW, "except ValueError") + 2)
    page = ("FIX 1: TASK.md:3 for the exit code" + NL + mark(dry, "return 2")
            + NL)
    _, said, _ = lead_answers(run, monkeypatch, page,
                              found=[("a finding", [("TASK.md:3", caught)])])
    assert said == "fix"
    [h] = run.adjacent.values()
    assert (h["at"], h.get("answers"), h["led"]) == (dry, None, [caught])


def runner_line(h, test="tests/test_a.py::test_x"):
    return (test + " red on the start commit (assertion), green on the code"
            " as the run leaves it: " + h["spec"] + " already broken at "
            + h["at"] + asking.noted(h) + NL + "    assert x")


def finding(text, cites):
    return {"defect": text + ", against TASK.md:3, at " + cites,
            "fixed": False, "test": ""}


@pytest.mark.parametrize("quotes", MARKS, ids=MARK_IDS)
def test_no_mark_held_after_a_finding_moves_a_finding_off_not_done(
        place, monkeypatch, quotes):
    """two steps cite one `path:line` string, each as it saw the file, and a
    third cites both lines: every finding stays as its step left it, whatever
    the lead marked and the run fixed."""
    from agentweft.runner import summary
    run = run_of(place)
    page = ("FIX 1: TASK.md:3 for `--limit` and `--width`" + NL + NL.join(
        mark("a.py:" + str(at(NOW, q)), q) for q in quotes) + NL)
    _, said, _ = lead_answers(run, monkeypatch, page,
                              found=[BOTH[0] + ("5.1",)])
    assert said == "fix"
    passes = [{"gates": [{"gate": "already-broken", "ok": True,
                          "detail": NL.join(runner_line(h) for h in
                                            run.adjacent.values())}]}]
    fixed = summary.already_broken(passes)
    assert [f["at"] for f, _ in fixed] == [h["at"] for h in
                                           run.adjacent.values()]
    assert all(f["defect"].endswith("; the test asserts: assert x")
               for f, _ in fixed)
    found = [(dict(finding("raw LF in --limit", NOW_LIMIT), ids=["5.1"]),
              ["reviewer"]),
             (dict(finding("LF in the limit error", NOW_LIMIT), ids=["5.1"]),
              ["reviewer-runs"]),
             (dict(finding("raw LF", NOW_LIMIT + " and " + NOW_WIDTH),
                   ids=["5.1"]), ["worker"])]
    got = summary.reconciled(fixed + [(dict(f), list(r)) for f, r in found])
    assert [roles for f, roles in got if f["fixed"]] == [["runner"]] * len(
        fixed)
    assert [(f["defect"], roles) for f, roles in got if not f["fixed"]] == [
        (f["defect"], r) for f, r in found]
    assert all(not f.get("shown") and summary.marked(f) for f, _ in got
               if not f["fixed"])


def test_a_mark_held_after_a_finding_that_cites_no_code_line_moves_nothing():
    from agentweft.runner import summary
    h = {"spec": "TASK.md:3", "at": "a.py:30", "route": asking.FINDING,
         "led": []}
    assert asking.noted(h) == NL + "  " + asking.LED + asking.NO_CODE_LINE
    fixed = summary.already_broken([{"gates": [{
        "gate": "already-broken", "ok": True, "detail": runner_line(h)}]}])
    assert fixed[0][0]["led"] == []
    got = summary.reconciled(fixed + [(finding("raw LF", "a.py:30"),
                                       ["reviewer-runs"])])
    assert [roles for _, roles in got] == [["runner"], ["reviewer-runs"]]
    assert not summary.marked(got[1][0])


def test_the_head_gives_a_finding_its_marks_fate_never_its_fix():
    """a finding-route mark is held at its line as the run found it, the
    finder cites the tree it saw: a line number they share is no match, and
    the lead's word that its mark is the fix is shown beside the finding,
    never as the finding fixed."""
    from agentweft.runner import summary

    def head(led, *found):
        h = {"spec": "TASK.md:3", "at": "a.py:30", "route": asking.FINDING,
             "led": led, "ids": ["5.1"]}
        passes = [{"gates": [{"gate": "already-broken", "ok": True,
                              "detail": runner_line(h)}]}]
        return summary.reconciled(summary.already_broken(passes) + [
            (dict(f), ["reviewer-runs"]) for f in found])

    got = head(["a.py:33"], dict(finding("raw LF in --sep", "a.py:30"),
                                 ids=["6.1"]))
    assert [roles for _, roles in got] == [["runner"], ["reviewer-runs"]]
    assert not summary.marked(got[1][0]) and not got[1][0].get("shown")
    got = head(["a.py:7", "a.py:11"], dict(
        finding("raw LF", "a.py:7 and a.py:11"), ids=["5.1"]))
    assert got[1][1] == ["reviewer-runs"] and not summary.in_part(got[1][0])
    assert summary.marked(got[1][0]) == (
        "the runner's check shows TASK.md:3 fixed at a.py:30 as the run found"
        " the file (tests/test_a.py::test_x); it does not place the lines"
        " cited here on that file, so it does not say this is fixed")
    assert summary.beside_said(got[1][0]).startswith("not fixed; the runner's")


ANSWERS = [
    ("a FIX with no mark", "FIX 1: TASK.md:3 for `--limit`" + NL + NL
     + "the plan follows" + NL, "", "1 is answered FIX with no mark under it"),
    ("a DECIDED", "DECIDED 1: leave it" + NL + "why: not this task" + NL, "",
     ""),
    ("a STALE that does not hold", 'STALE 1: TASK.md:3 "no such words" ->'
     ' "other words"' + NL, "", "1 is called stale, but TASK.md:3"),
    ("no taught form", "it is fine, I think" + NL, "",
     "1 was answered in no form the lead is taught"),
    ("a FIX line naming another spec line",
     "FIX 1: TASK.md:4 for `--limit`" + NL + mark(
         "a.py:" + str(at(NOW, LIMIT)), LIMIT) + NL, "",
     "1 is marked on TASK.md:3, and its FIX line names TASK.md:4"),
]


@pytest.mark.parametrize("name, page, how, seen", ANSWERS,
                         ids=[a[0] for a in ANSWERS])
def test_an_answer_the_runner_cannot_take_is_observed_never_a_stop(
        place, monkeypatch, name, page, how, seen):
    run = run_of(place)
    head, said, asked = lead_answers(run, monkeypatch, page)
    assert (said, asked) == (how, "")
    assert not held(run)
    observed = getattr(run, "finding_seen", None) or []
    assert [seen in o for o in observed] == ([True] if seen else [])
    assert observed == (getattr(run, "sibling_seen", None) or [])
    assert "passed" not in head.meta


MARK_LIMIT = mark("a.py:" + str(at(NOW, LIMIT)), LIMIT)
MARK_WIDTH = mark("a.py:" + str(at(NOW, WIDTH)), WIDTH)
AT_LIMIT = "a.py:" + str(at(START, LIMIT))
AT_WIDTH = "a.py:" + str(at(START, WIDTH))
PLAN_AFTER = (NL + "DEPARTS: keep TASK.md:3; both raises are fixed here" + NL
              + NL + "- behaviour: fix: TASK.md:3 for `--limit`" + NL
              + "  file: a.py" + NL + "  " + MARK_LIMIT + NL)
REPEATED = [
    ("a FIX block per mark, a blank between",
     "FIX 1: TASK.md:3 for `--limit`" + NL + MARK_LIMIT + NL + NL
     + "FIX 1: TASK.md:3 for `--width`" + NL + MARK_WIDTH + NL + PLAN_AFTER,
     [AT_LIMIT, AT_WIDTH], []),
    ("a FIX block per mark, no blank between",
     "FIX 1: TASK.md:3 for `--limit`" + NL + MARK_LIMIT + NL
     + "FIX 1: TASK.md:3 for `--width`" + NL + MARK_WIDTH + NL,
     [AT_LIMIT, AT_WIDTH], []),
    ("the same mark in both blocks",
     "FIX 1: TASK.md:3 for `--limit`" + NL + MARK_LIMIT + NL + NL
     + "FIX 1: TASK.md:3 for `--limit` again" + NL + MARK_LIMIT + NL,
     [AT_LIMIT], []),
    ("a second block with a mark the runner cannot take",
     "FIX 1: TASK.md:3 for `--limit`" + NL + MARK_LIMIT + NL + NL
     + "FIX 1: TASK.md:3 for `--sep`" + NL
     + mark("tests/test_a.py:2", "assert True") + NL,
     [AT_LIMIT], ["is a test, spec or runner's file"]),
    ("a second block naming another spec line",
     "FIX 1: TASK.md:3 for `--limit`" + NL + MARK_LIMIT + NL + NL
     + "FIX 1: TASK.md:4 for `--width`" + NL
     + mark("a.py:" + str(at(NOW, WIDTH)), WIDTH, spec="TASK.md:4") + NL,
     [AT_LIMIT], ["1 is marked on TASK.md:4, and its FIX line names"
                  " TASK.md:3"]),
]


@pytest.mark.parametrize("name, page, ats, seen", REPEATED,
                         ids=[r[0] for r in REPEATED])
def test_every_fix_block_for_one_finding_is_read(place, monkeypatch, name,
                                                 page, ats, seen):
    run = run_of(place)
    _, said, asked = lead_answers(run, monkeypatch, page)
    assert (said, asked) == ("fix", "")
    assert sorted(h for _, h in held(run)) == sorted(ats)
    observed = getattr(run, "finding_seen", None) or []
    assert len(observed) == len(seen), observed
    for line, part in zip(observed, seen):
        assert part in line


def test_a_plan_written_straight_under_a_fix_reads_its_marks_as_the_fixs():
    page = ("FIX 1: TASK.md:3 for `--limit`" + NL + MARK_LIMIT + NL
            + "- behaviour: fix: TASK.md:3 for `--width`" + NL
            + "  file: a.py" + NL + "  " + MARK_WIDTH + NL + NL
            + "- behaviour: an unrelated line" + NL + "  " + MARK_LIMIT + NL)
    assert asking.lead_fixes(page, [1]) == {
        1: ("TASK.md:3 for `--limit`", [MARK_LIMIT, MARK_WIDTH])}


DISPUTE = ("I would round", [("dispute", "needs: may mul round?")], "5.d1")
ITEM = ("a finding", [("TASK.md:3", "a.py:" + str(at(NOW, LIMIT)))], "5.1",
        "why", {("id", "5.1", "")})


def test_the_lead_s_escalation_parks_a_dispute_and_no_finding(place,
                                                              monkeypatch):
    page = "ESCALATE 1: the operator's call" + NL
    run = run_of(place)
    head, said, asked = lead_answers(run, monkeypatch, page, found=[ITEM])
    assert (said, asked) == ("", "") and "passed" not in head.meta
    assert run.found_ruled == [{"id": "5.1", "how": asking.LEFT_TO,
                                "why": "the operator's call"}]
    run = run_of(place)
    head, said, asked = lead_answers(run, monkeypatch, page, found=[DISPUTE])
    assert said == "park"
    assert "1 escalated: the operator's call" in head.meta["passed"]
    assert asked.startswith("NEEDS: ")


def test_a_finding_asked_with_a_dispute_that_parks_is_asked_again(
        place, monkeypatch):
    run = run_of(place)
    page = ("FIX 1: TASK.md:3 for `--limit`" + NL + mark(ITEM[1][0][1], LIMIT)
            + NL + "ESCALATE 2: ask" + NL)
    _, said, _ = lead_answers(run, monkeypatch, page, found=[ITEM, DISPUTE])
    assert said == "park" and run.found_ruled == []
    assert not held(run)
    assert run.found == {DISPUTE[1][0]}


def test_a_finding_on_lines_a_held_mark_names_is_not_asked_again(place):
    run = run_of(place)
    run.adjacent = {"m": {"spec": "TASK.md:3", "test": None,
                          "at": "a.py:" + str(at(START, LIMIT))}}
    cite = "a.py:" + str(at(NOW, LIMIT))
    assert asking.findings(run, "reviewer-runs.md",
                           Out(found_by(item(cite)))) == []


def test_a_finding_put_to_the_lead_is_known_by_its_lines_text(
        place, monkeypatch):
    where, _ = place
    run = run_of(place)
    lead_answers(run, monkeypatch, "DECIDED 1: leave it" + NL + "why: x" + NL)
    moved = ["# moved", ""] + NOW
    (where / "a.py").write_text(NL.join(moved) + NL, encoding="utf-8")
    cite = "a.py:" + str(at(moved, LIMIT))
    assert asking.findings(run, "reviewer-runs.md",
                           Out(found_by(item(cite)))) == []


def gates_passed(text):
    out = Out(text)
    out.meta["gates"] = [types.SimpleNamespace(gate="red-test", ok=True)]
    return out


@pytest.mark.parametrize("route, parks", [
    (asking.FINDING, False), (None, True)], ids=["after a finding",
                                                 "in the plan"])
def test_an_unproved_sibling_mark_parks_only_on_the_plans_route(
        place, route, parks):
    run = run_of(place)
    h = {"spec": "TASK.md:3", "at": "a.py:" + str(at(START, LIMIT)),
         "test": None}
    if route:
        h["route"] = route
    m = mark("a.py:" + str(at(START, LIMIT)), LIMIT)
    run.adjacent = {m: h}
    said = asking.sibling_proved(run, "tester.md", gates_passed("TEST: x"))
    assert m in run.not_broken and not run.adjacent
    if parks:
        assert said[0] is None and said[1].startswith("NEEDS: ")
        assert not getattr(run, "finding_seen", None)
    else:
        assert said is None
        [line] = run.finding_seen
        assert line.startswith(m + " is taken off as not shown broken:")


def test_an_untested_mark_after_a_finding_is_observed_at_the_end(place):
    run = run_of(place)
    m = mark("a.py:" + str(at(START, LIMIT)), LIMIT)
    run.adjacent = {m: {"spec": "TASK.md:3", "test": None,
                        "at": "a.py:" + str(at(START, LIMIT)),
                        "route": asking.FINDING}}
    run.finding_seen = ["seen before"]
    assert asking.sibling_unfixed(run) == (None, "")
    assert run.sibling_seen[0] == "seen before"
    assert run.sibling_seen[1].startswith(m + " is taken off")


PLACES = [
    ("a line the change moved", "a.py:" + str(at(NOW, LIMIT)),
     "a.py:" + str(at(START, LIMIT)), ""),
    ("a line above the change", "a.py:1", "a.py:1", ""),
    ("a line the run added", "a.py:" + str(at(NOW, ADDED)), None,
     asking.ADDED_HERE),
    ("past the end", "a.py:999", None, asking.PAST_NOW),
    ("a file the run did not start with", "new.py:1", None,
     asking.NOT_AT_START),
    ("a test file", "tests/test_a.py:1", None, asking.NOT_CODE),
    ("a non-ASCII path", "pkg/" + ACCENT + ":4", "pkg/" + ACCENT + ":2", ""),
    ("a Windows separator", "pkg\\" + ACCENT + ":4", "pkg/" + ACCENT + ":2",
     ""),
    ("a leading ./", "./a.py:1", "a.py:1", ""),
]


@pytest.mark.parametrize("cite, start, why", [p[1:] for p in PLACES],
                         ids=[p[0] for p in PLACES])
def test_each_code_line_a_step_found_is_placed_on_the_start_commit(
        place, cite, start, why):
    where, _ = place
    (where / "new.py").write_text("x = 1" + NL, encoding="utf-8")
    run = run_of(place)
    [entry] = asking.placed_findings(run, "reviewer.md", Out(found_by(
        "- a breach, against TASK.md:3, at " + cite + NL + "  fixed: no" + NL
        + "  test: none" + NL)), 7)
    assert entry["id"] == "7.1" and entry["spec"] == ["TASK.md:3"]
    [c] = entry["cites"]
    assert (c["start"], c["why"]) == (start, why)
    assert c["as"] == cite.replace("\\", "/").replace("./", "", 1)


def test_every_item_is_placed_by_its_number_and_absent_input_places_nothing(
        place):
    run = run_of(place)
    two = found_by(item("a.py:" + str(at(NOW, LIMIT))),
                   "- no line cited at all" + NL + "  fixed: no" + NL)
    got = asking.placed_findings(run, "reviewer.md", Out(two), 3)
    assert [(e["id"], len(e["cites"])) for e in got] == [("3.1", 1),
                                                         ("3.2", 0)]
    assert asking.placed_findings(run, "reviewer.md", Out("no block"), 3) == []
    assert asking.placed_findings(run, "reviewer.md", Out(two), None) == []


def test_a_finding_s_id_rides_the_mark_the_lead_held_for_it(place,
                                                            monkeypatch):
    run = run_of(place)
    page = ("FIX 1: TASK.md:3 for `--limit`" + NL
            + mark("a.py:" + str(at(NOW, LIMIT)), LIMIT) + NL)
    found = [("a finding", [("TASK.md:3", "a.py:" + str(at(NOW, LIMIT)))],
              "5.2")]
    _, said, _ = lead_answers(run, monkeypatch, page, found=found)
    assert said == "fix"
    [h] = run.adjacent.values()
    assert h["ids"] == ["5.2"]
    assert asking.noted(h).endswith(" (finding 5.2)")


def test_a_disputed_decision_s_mark_names_no_question_as_a_code_line():
    assert asking.answered([("dispute", "needs: may mul round?")]) == []
    assert asking.answered([("TASK.md:3", "a.py:5"), ("TASK.md:3",
                                                      "a.py:5")]) == ["a.py:5"]


def plan_fixed(at_start, test="tests/test_a.py::test_x"):
    h = {"spec": "TASK.md:3", "at": at_start}
    return {"gates": [{"gate": "already-broken", "ok": True,
                       "detail": runner_line(h, test)}]}


def placed_finding(cites, placed, unplaced=(), fid="9.1"):
    return dict(finding("raw LF", cites), ids=[fid], placed=list(placed),
                unplaced=list(unplaced))


JOINS = [
    ("the planner's mark at start :30, a later cite of present :30 placed at"
     " :27", placed_finding("a.py:30", [("a.py:30", "a.py:27")]), False, ""),
    ("the cite placed on the mark's start line", placed_finding(
        "a.py:33", [("a.py:33", "a.py:30")]), True, ""),
    ("one cite placed on it, one not placed", placed_finding(
        "a.py:33 and a.py:40", [("a.py:33", "a.py:30")],
        [("a.py:40", asking.ADDED_HERE)]), False,
     "fixed at a.py:33 (a.py:30 as the run found it) (shown by"
     " tests/test_a.py::test_x) by the runner's check; not shown fixed at"
     " a.py:40 (not placed: " + asking.ADDED_HERE + ")"),
    ("no placement on record", finding("raw LF", "a.py:30"), False, ""),
]


@pytest.mark.parametrize("found, absorbed, part", [j[1:] for j in JOINS],
                         ids=[j[0] for j in JOINS])
def test_a_finding_meets_a_mark_only_on_the_start_commit_s_numbering(
        found, absorbed, part):
    from agentweft.runner import summary
    got = summary.reconciled(summary.already_broken([plan_fixed("a.py:30")])
                             + [(dict(found), ["reviewer"])])
    assert got[0][1] == (["runner", "reviewer"] if absorbed else ["runner"])
    assert len(got) == (1 if absorbed else 2)
    if not absorbed:
        assert summary.in_part(got[1][0]) == part


def test_two_findings_one_cite_string_two_tree_states_only_the_placed_leaves():
    from agentweft.runner import summary
    one = placed_finding("a.py:30", [("a.py:30", "a.py:30")], fid="4.1")
    two = dict(placed_finding("a.py:30", [("a.py:30", "a.py:26")], fid="8.1"),
               defect="LF in the error, against TASK.md:3, at a.py:30")
    got = summary.reconciled(summary.already_broken([plan_fixed("a.py:30")])
                             + [(one, ["reviewer"]), (two, ["tester"])])
    assert [r for _, r in got] == [["runner", "reviewer"], ["tester"]]


def test_one_sentence_two_steps_wrote_of_two_tree_states_is_two_defects():
    from agentweft.runner import handoff, summary
    said = "raw LF in the error, against TASK.md:3, at a.py:30"
    blocks = [(role, {"state": handoff.PRESENT, "adjacent": [said]})
              for role in ("reviewer", "reviewer-runs")]

    def entry(fid, start):
        return [{"id": fid, "spec": ["TASK.md:3"],
                 "cites": [{"as": "a.py:30", "start": start, "why": ""}]}]

    found = summary.found_beside(blocks, [entry("4.1", "a.py:26"),
                                          entry("8.1", "a.py:30")])
    assert [r for _, r in found] == [["reviewer"], ["reviewer-runs"]]
    got = summary.reconciled(summary.already_broken([plan_fixed("a.py:30")])
                             + found)
    assert [r for _, r in got] == [["runner", "reviewer-runs"], ["reviewer"]]
    assert got[1][0]["placed"] == [("a.py:30", "a.py:26")]
    again = summary.found_beside(blocks, [entry("4.1", "a.py:26"),
                                          entry("8.1", "a.py:26")])
    assert [r for _, r in again] == [["reviewer", "reviewer-runs"]]


def test_a_cite_that_cannot_be_read_keeps_no_path_on_the_step_line(
        place, monkeypatch):
    def unreadable(run, rel, n):
        raise OSError("denied: " + str(place[0] / rel))

    monkeypatch.setattr(asking, "place_cite", unreadable)
    [found] = asking.placed_findings(run_of(place), "reviewer.md",
                                     Out(found_by(item("a.py:9"))), 4)
    assert [c["why"] for c in found["cites"]] == ["could not be read: OSError"]


def test_a_decided_finding_prints_as_found_never_numbered_or_asked(
        place, monkeypatch):
    import datetime

    from agentweft.orchestrate.decisions import Decision
    from agentweft.runner import summary, verbs
    run = run_of(place)
    lead_answers(run, monkeypatch, "DECIDED 1: leave it" + NL + "why: not this"
                 " task" + NL)
    [(decided, why)] = [a[:2] for a in run.ruled]
    d = Decision(decided, why, datetime.datetime(2026, 12, 4, 12, 0))
    found_it = {"step": "reviewer-runs.md", "run": "r", "asks": [],
                "verbs": verbs.parse(found_by(item("a.py:9")))}
    [(shown, option, _, _, rung, _, at, _, _)] = summary.decided_asks(
        [d], [found_it], "r")
    assert at == [] and option == "leave it"
    assert not shown.startswith("1. ")
    assert rung == ("reviewer-runs.md found it, then the lead, planner.md,"
                    " decided it")


def test_a_finding_route_mark_is_beside_the_finding_whose_id_it_carries():
    from agentweft.runner import summary
    h = {"spec": "TASK.md:3", "at": "a.py:30", "route": asking.FINDING,
         "led": ["a.py:33"], "ids": ["5.1"]}
    fixed = summary.already_broken([{"gates": [{
        "gate": "already-broken", "ok": True, "detail": runner_line(h)}]}])
    assert fixed[0][0]["ids"] == ["5.1"] and fixed[0][0]["led"] == ["a.py:33"]
    mine = placed_finding("a.py:33", [("a.py:33", "a.py:30")], fid="5.1")
    other = dict(placed_finding("a.py:33", [("a.py:33", "a.py:30")],
                                fid="6.1"), defect="another, at a.py:33")
    got = summary.reconciled(fixed + [(mine, ["reviewer"]),
                                      (other, ["tester"])])
    assert [r for _, r in got] == [["runner"], ["reviewer"], ["tester"]]
    assert summary.marked(got[1][0]) and not summary.marked(got[2][0])


def test_the_test_writer_is_asked_for_a_test_red_on_the_code_as_it_is():
    """the lead's mark is on the request's own path, which the start commit
    does not hold, so its test is red on the code as it is now."""
    from agentweft.runner import lead
    told = lead.sibling_wanted("planner.md", ["spec: breaks TASK.md:3"])
    assert "fails on the code as it is now" in told
    assert "the run asks" not in told


WIDTH_TEST = "tests/test_width.py::test_width_with_lf_is_one_line"


def width_test(where):
    (where / "tests" / "test_width.py").write_text(NL.join([
        "import sys", "from argparse import Namespace", "from pathlib import"
        " Path", "", "sys.path.insert(0, str(Path(__file__).resolve().parent"
        ".parent))", "", "from a import check", "", "",
        "def test_width_with_lf_is_one_line():", "    try:",
        "        check(Namespace(sep=None, limit=None, width='1' + " + LF
        + " + 'x'))", "    except ValueError as e:",
        "        assert " + LF + " not in str(e)"]) + NL, encoding="utf-8")


def cite(lines, text):
    return "a.py:" + str(at(lines, text))


@pytest.mark.parametrize("cited, reached, missed", [
    ([WIDTH], [WIDTH], []), ([WIDTH, LIMIT], [WIDTH], [LIMIT])],
    ids=["its every line reached", "one line not reached"])
def test_the_mark_s_test_is_read_for_the_finding_s_placed_lines(
        place, monkeypatch, cited, reached, missed):
    """the sibling probe runs the test that proves a mark held after a
    finding over the finding's placed start lines too, observing only: the
    lines it reaches and the ones it does not ride the mark."""
    where, _ = place
    width_test(where)
    run = run_of(place)
    run.fm = types.SimpleNamespace(steps=[{"gates": [
        {"gate": "red-test",
         "command": [sys.executable, "-m", "pytest", "-q", "{test}"]}]}])
    run.placed = {"5.1": {"id": "5.1", "spec": ["TASK.md:3"], "cites": [
        {"as": cite(NOW, q), "start": cite(START, q), "why": ""}
        for q in cited] + [{"as": "a.py:99", "start": None,
                            "why": asking.ADDED_HERE}]}}
    page = ("FIX 1: TASK.md:3 for `--width`" + NL
            + mark(cite(NOW, WIDTH), WIDTH) + NL)
    lead_answers(run, monkeypatch, page, found=[(
        "a finding", [("TASK.md:3", cite(NOW, q)) for q in cited], "5.1")])
    out = Out("tested" + NL + "SIBLING TEST: " + WIDTH_TEST + NL)
    out.meta["gates"] = [types.SimpleNamespace(gate="red-test", ok=True)]
    got = asking.sibling_proved(run, "tester.md", out)
    assert got and got[0].ok, got
    [h] = run.adjacent.values()
    assert h["test"] == WIDTH_TEST
    assert h["reached"] == [cite(START, q) for q in reached]
    assert h["missed"] == [cite(START, q) for q in missed]
    assert asking.REACHES.format(
        reached=", ".join(h["reached"]), missed=", ".join(h["missed"])
        or asking.NO_CODE_LINE) in asking.noted(h)


def reached_mark(reached, missed, ids=("5.1",)):
    h = {"spec": "TASK.md:3", "at": "a.py:30", "route": asking.FINDING,
         "led": ["a.py:33"], "ids": list(ids), "reached": list(reached),
         "missed": list(missed)}
    return summary_of().already_broken([{"gates": [{
        "gate": "already-broken", "ok": True, "detail": runner_line(h)}]}])


def summary_of():
    from agentweft.runner import summary
    return summary


REACHED = [
    ("every placed line reached", ["a.py:30", "a.py:31"], [], (),
     ("5.1",), True, ""),
    ("one placed line not reached", ["a.py:30"], ["a.py:31"], (), ("5.1",),
     False, "a.py:34 (a.py:31 as the run found it) not reached"),
    ("a cite not placed", ["a.py:30", "a.py:31"], [],
     [("a.py:40", asking.ADDED_HERE)], ("5.1",), False,
     "a.py:40 not placed: " + asking.ADDED_HERE),
    ("the mark held for another finding", ["a.py:30", "a.py:31"], [], (),
     ("6.1",), False, ""),
]


@pytest.mark.parametrize("reached, missed, unplaced, ids, absorbed, fate",
                         [r[1:] for r in REACHED], ids=[r[0] for r in REACHED])
def test_a_finding_is_shown_fixed_by_what_its_mark_s_test_reaches(
        reached, missed, unplaced, ids, absorbed, fate):
    summary = summary_of()
    fixed = reached_mark(reached, missed, ids)
    assert fixed[0][0]["reached"] == reached
    found = placed_finding("a.py:33 and a.py:34", [("a.py:33", "a.py:30"),
                                                 ("a.py:34", "a.py:31")],
                           unplaced, fid="5.1")
    got = summary.reconciled(fixed + [(found, ["reviewer"])])
    assert [r for _, r in got][0] == (["runner", "reviewer"] if absorbed
                                      else ["runner"])
    assert len(got) == (1 if absorbed else 2)
    if fate:
        assert fate in summary.marked(got[1][0]), summary.marked(got[1][0])


def test_each_mark_s_fate_is_printed_under_the_lead_s_fix():
    """held and fixed, held and not shown broken, not placed: each read off
    the runner's own lines for the finding's id, under the lead's fix, first
    under the one decision."""
    from agentweft.runner import front
    summary = summary_of()
    fixed = reached_mark(["a.py:30"], ["a.py:31"])
    found = [(placed_finding("a.py:33 and a.py:34", [
        ("a.py:33", "a.py:30"), ("a.py:34", "a.py:31")], fid="5.1"),
        ["reviewer"])]
    off = mark("a.py:12", LIMIT)
    seen = [asking.NOT_SHOWN.format(mark=off, why="no test of the run showed"
                                    " it broken there") + " "
            + asking.IDS_SAID.format("5.1"),
            asking.UNTAKEN.format(lead="planner.md", step="reviewer.md",
                                  why="1 is marked " + mark("a.py:99", WIDTH)
                                  + ": past the file's end") + " "
            + asking.IDS_SAID.format("5.1"),
            asking.UNTAKEN.format(lead="planner.md", step="reviewer.md",
                                  why="1 is marked on b.py") + " "
            + asking.IDS_SAID.format("7.1")]
    fates = summary.mark_fates(fixed + found, seen)
    assert fates == [(
        "raw LF, against TASK.md:3, at a.py:33 and a.py:34 (reviewer)", [
            front.HELD_FIXED + "TASK.md:3 already broken at a.py:30 (shown by"
            " tests/test_a.py::test_x)",
            front.HELD_UNSHOWN + off + ": no test of the run showed it"
            " broken there",
            front.UNPLACED + mark("a.py:99", WIDTH) + ": past the file's"
            " end"])]
    lines = front._decision([], 3, 200, fates=fates)
    assert lines[1] == front.LEAD_FIXED + fates[0][0]
    assert lines[2:5] == fates[0][1]
    assert front.NOTHING_WAITS not in lines


RED_AT_END = {"red": [["tests/test_a.py::test_x", "assert x"]]}


def test_an_absorbed_finding_whose_mark_test_is_red_at_the_end_is_not_fixed():
    summary = summary_of()
    fixed = reached_mark(["a.py:30", "a.py:31"], [])
    found = placed_finding("a.py:33 and a.py:34", [("a.py:33", "a.py:30"),
                                                 ("a.py:34", "a.py:31")],
                           fid="5.1")
    got = summary.reconciled(fixed + [(dict(found), ["reviewer"])],
                             summary.End([], RED_AT_END))
    assert not [r for f, r in got if f["fixed"] and "reviewer" in r], got
    assert [f for f, r in got if r == ["reviewer"]], got
    fates = summary.mark_fates(fixed + [(dict(found), ["reviewer"])], [],
                               summary.End([], RED_AT_END))
    assert fates[0][1] == [
        "  held, shown by tests/test_a.py::test_x, which is red at the end of"
        " the run: TASK.md:3 already broken at a.py:30"]


def head_of_a_reached_mark(left):
    from agentweft.runner import summary
    h = {"spec": "TASK.md:3", "at": "a.py:30", "route": asking.FINDING,
         "led": ["a.py:33"], "ids": ["5.1"], "reached": ["a.py:30", "a.py:31"],
         "missed": []}
    block = {"state": "present", "did": ["read a.py"], "because": [],
             "verified": [], "not_verified": [], "assumed": [], "doubts": [],
             "adjacent": ["raw LF, against TASK.md:3, at a.py:33 and a.py:34"
                          + NL + "fixed: no"],
             "must_not_miss": [], "tried": [], "read": [], "questions": [],
             "other": {}}
    found = [{"id": "5.1", "spec": ["TASK.md:3"], "cites": [
        {"as": "a.py:33", "start": "a.py:30"},
        {"as": "a.py:34", "start": "a.py:31"}]}]
    passes = [summary.a_pass("reviewer.md", "reviewer", 1.0, block, [],
                             False, "ok", "", facts={"found": found}),
              summary.a_pass("runner", "runner", 0.0, {"state": "absent"}, [
                  {"gate": "already-broken", "ok": True,
                   "detail": runner_line(h), "command": ""}], False, "ok",
                  "")]
    lines = summary.build("f-1", "f", "t", passes, {"git": False}, [],
                          "1 call", left=left)
    return lines[:lines.index("## full record")]


def test_a_step_after_the_tester_breaking_the_mark_s_test_leaves_the_finding():
    """the mark's test proved the mark and reached every line the finding
    cites, then the run left that test red: the finding is not shown fixed,
    it stays under not done, and its fate says the test is red at the end."""
    from agentweft.runner import front
    view = head_of_a_reached_mark(None)
    why = view[view.index("## why"):view.index("## not done")]
    assert [l for l in why if "(runner, reviewer)" in l], why
    view = head_of_a_reached_mark(RED_AT_END)
    why = view[view.index("## why"):view.index("## not done")]
    left = view[view.index("## not done"):]
    assert not [l for l in why if l.startswith("- ") and "a.py:30" in l], why
    assert [l for l in left if l.startswith("- raw LF, against TASK.md:3")
            and l.endswith("(reviewer)")], left
    assert ("  held, shown by tests/test_a.py::test_x, which is red at the end"
            " of the run: TASK.md:3 already broken at a.py:30") in view
    assert not [l for l in view if l.startswith(front.HELD_FIXED)], view
    assert [l for l in front.open_items(view) if "raw LF" in l], view


def test_a_second_finish_that_could_not_show_the_mark_fixed_leaves_the_finding(
        ):
    """a run finished, held the mark green, stopped on a later question and
    a resumed leg changed the product again: its second finish could not show
    the mark fixed, so the head reads that newer check and neither the mark
    nor the finding it reached reads fixed."""
    from agentweft.runner import front, summary
    h = {"spec": "TASK.md:3", "at": "a.py:30", "route": asking.FINDING,
         "led": ["a.py:33"], "ids": ["5.1"], "reached": ["a.py:30", "a.py:31"],
         "missed": []}
    block = {"state": "present", "did": ["read a.py"], "because": [],
             "verified": [], "not_verified": [], "assumed": [], "doubts": [],
             "adjacent": ["raw LF, against TASK.md:3, at a.py:33 and a.py:34"
                          + NL + "fixed: no"],
             "must_not_miss": [], "tried": [], "read": [], "questions": [],
             "other": {}}
    found = [{"id": "5.1", "spec": ["TASK.md:3"], "cites": [
        {"as": "a.py:33", "start": "a.py:30"},
        {"as": "a.py:34", "start": "a.py:31"}]}]

    def runner(detail):
        return summary.a_pass("runner", "runner", 0.0, {"state": "absent"}, [
            {"gate": "already-broken", "ok": True, "detail": detail,
             "command": ""}], False, "ok", "")

    passes = [summary.a_pass("reviewer.md", "reviewer", 1.0, block, [],
                             False, "ok", "", facts={"found": found}),
              runner(runner_line(h)),
              summary.a_pass("worker.md", "worker", 1.0, {"state": "absent"},
                             [], False, "ok", "", writes="product"),
              runner(asking.WOULD + asking.UNSHOWN.format(
                  mark="TASK.md:3 already broken at a.py:30",
                  why="tests/test_a.py::test_x does not pass"))]
    lines = summary.build("f-1", "f", "t", passes, {"git": False}, [],
                          "1 call")
    view = lines[:lines.index("## full record")]
    why = view[view.index("## why"):view.index("## not done")]
    left = view[view.index("## not done"):]
    assert not [l for l in why if "a.py:30" in l or "raw LF" in l], why
    assert [l for l in left if l.startswith("- raw LF, against TASK.md:3")
            and l.endswith("(reviewer)")], left
    assert not [l for l in view if l.startswith(front.HELD_FIXED)], view
    assert [l for l in front.open_items(view) if "raw LF" in l], view


def test_a_decided_finding_with_no_mark_keeps_its_place_and_no_fate():
    """shape 18: a finding the lead DECIDED takes no mark, so no fate prints;
    the finding stays as its step left it."""
    summary = summary_of()
    found = [(placed_finding("a.py:33", [("a.py:33", "a.py:30")], fid="5.1"),
              ["reviewer"])]
    assert summary.mark_fates(found, []) == []
    assert summary.reconciled(found) == found

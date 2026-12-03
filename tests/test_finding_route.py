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
                        folder: (Out(page), ""))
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
     "", [], ["no breach the run started with"]),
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
    _, said, _ = lead_answers(run, monkeypatch, page, found=BOTH)
    assert said == "fix"
    passes = [{"gates": [{"gate": "already-broken", "ok": True,
                          "detail": runner_line(h)}]}
              for h in run.adjacent.values()]
    fixed = summary.already_broken(passes)
    assert [f["at"] for f, _ in fixed] == [h["at"] for h in
                                           run.adjacent.values()]
    assert all(f["defect"].endswith("; the test asserts: assert x")
               for f, _ in fixed)
    found = [(finding("raw LF in --limit", NOW_LIMIT), ["reviewer"]),
             (finding("LF in the limit error", NOW_LIMIT), ["reviewer-runs"]),
             (finding("raw LF", NOW_LIMIT + " and " + NOW_WIDTH), ["worker"])]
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
             "led": led}
        passes = [{"gates": [{"gate": "already-broken", "ok": True,
                              "detail": runner_line(h)}]}]
        return summary.reconciled(summary.already_broken(passes) + [
            (dict(f), ["reviewer-runs"]) for f in found])

    got = head(["a.py:33"], finding("raw LF in --sep", "a.py:30"))
    assert [roles for _, roles in got] == [["runner"], ["reviewer-runs"]]
    assert not summary.marked(got[1][0]) and not got[1][0].get("shown")
    got = head(["a.py:7", "a.py:11"], finding("raw LF", "a.py:7 and a.py:11"))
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
     + mark("a.py:" + str(at(NOW, ADDED)), ADDED) + NL,
     [AT_LIMIT], ["no breach the run started with"]),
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


def test_the_leads_escalation_still_parks(place, monkeypatch):
    run = run_of(place)
    head, said, asked = lead_answers(run, monkeypatch,
                                     "ESCALATE 1: the operator's call" + NL)
    assert said == "park"
    assert "1 escalated: the operator's call" in head.meta["passed"]
    assert asked.startswith("NEEDS: ")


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


def test_the_test_writer_is_told_a_green_sibling_test_goes_on():
    """a mark held after a finding that no test shows broken is taken off
    and observed, never parked: the brief says what the run does."""
    from agentweft.runner import lead
    told = lead.sibling_wanted("planner.md", ["spec: breaks TASK.md:3"])
    assert "the run says so and goes on" in told
    assert "the run asks" not in told

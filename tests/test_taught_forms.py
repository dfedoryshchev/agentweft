"""every line form a fragment, a flow's prompt or a role teaches goes through
every reader that can take, refuse or park it, and comes out as the teaching
intends: decided, sent to the operator for the risk it types, taken as a
conflict with each
line's quote checked, read as a test id, and so on. each case is one typed
line shape on one small place of this file, its quotes rebuilt from that
place, so a reader and the prompt that teaches its input cannot drift apart
unseen. the shapes include the natural variants steps were seen to write (a
spec line left open with a cite, a recommendation opening with an option, a
conflict cite over two lines, a split written with colons, a doubt opening
with the word QUESTION, a split under its question outside the block).
"""
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import snapshot
from agentweft.guardrails.gates import redtest_gate
from agentweft.runner import asking, handoff, lead, ruling, stops, wrongtest

import test_lead as tl

NL = chr(10)
TASK = ["# calc", "amounts are separated by commas.", "an amount is never 0.",
        "errors go to stderr as exactly one line.",
        "a label has no spaces, otherwise free."]
CODE = ["import sys", "", "def check(v):",
        '    raise ValueError(f"invalid --limit: {v}")', "",
        "def _stderr(msg):", "    sys.stderr.write(msg)"]
REQUEST = ("add `--sep C`: `--reverse` reverses the order, and amounts use C"
           " instead of the comma.")
PLANNER = "flows/build-feature/planner.md"


class Run(object):
    def __init__(self, **kw):
        self.led = {}
        self.kept = None
        self.__dict__.update(kw)


class Out(object):
    def __init__(self, output):
        self.output = output
        self.block = handoff.parse(output)
        self.meta = {}


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    where = tmp_path_factory.mktemp("place")
    (where / "TASK.md").write_text(NL.join(TASK) + NL, encoding="utf-8")
    (where / "calc.py").write_text(NL.join(CODE) + NL, encoding="utf-8")
    (where / "tests").mkdir()
    (where / "tests" / "test_calc.py").write_text(
        "def test_one():" + NL + "    assert True" + NL, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    return where, snapshot.take(where)


def lead_run(place):
    where, start = place
    return Run(lead="planner.md", start=start, workdir=str(where),
               task_text=REQUEST)


def block(question="", doubts="none" + NL, extra=""):
    return ("HANDOFF" + NL + "DID:" + NL + "- planned" + NL + "BECAUSE:" + NL
            + "- a reason" + NL + "  from: own read" + NL
            + "  led to: nothing" + NL + "VERIFIED:" + NL + "none" + NL
            + "NOT VERIFIED:" + NL + "- suite not run: a plan" + NL
            + "ASSUMED:" + NL + "none" + NL + "DOUBTS:" + NL + doubts
            + "ADJACENT:" + NL + "none" + NL + question + "MUST NOT MISS:"
            + NL + "none" + NL + "TRIED:" + NL + "none" + NL + "READ:" + NL
            + "- TASK.md:1-5 - the spec" + NL + extra + "END HANDOFF" + NL)


def plan(spec_line, more=""):
    return ("- behaviour: an input and what comes back" + NL
            + "  file: calc.py" + NL + "  " + spec_line + NL + more)


ASKED = "which error comes first when two are invalid, citing calc.py:4?"
REC = "keep the code's order, check then stderr"
Q = ("QUESTION: " + ASKED + NL + "SETTLED BY: none" + NL + "RECOMMEND: " + REC
     + NL + "SIZE: one line" + NL)
NOTHING = "spec: nothing in the spec"
REVERSE = ('the request "`--reverse` reverses the order" reads as smallest'
           ' first, or as the largest reversed')
REVERSE_COLONS = ('the request "`--reverse` reverses the order" reads as:'
                  ' smallest first. Or as: the largest reversed')

DECIDED, ASKS_UP = "decided", "asks the operator"
LEAD_PAGES = [
    ("spec: allows", plan("spec: allows TASK.md:2") + block(Q), DECIDED, ""),
    ("spec: adds to", plan("spec: adds to TASK.md:2") + block(Q), DECIDED, ""),
    ("spec: nothing in the spec", plan(NOTHING) + block(Q), DECIDED, ""),
    ("spec: breaks, plain", plan("spec: breaks TASK.md:4") + block(Q), ASKS_UP,
     "spec: breaks TASK.md:4"),
    ("spec: breaks, already at, with its fix: behaviour",
     plan('spec: breaks TASK.md:4, already at calc.py:4 "raise ValueError(f'
          '"invalid --limit: {v}")"', "- behaviour: fix: TASK.md:4 for the"
          " --limit path" + NL + "  file: calc.py" + NL
          + "  spec: allows TASK.md:4" + NL) + block(Q), DECIDED, ""),
    ("the spec leaves open, its own line",
     plan(NOTHING) + "- spec leaves open: the order of two errors" + NL
     + block(Q), DECIDED, ""),
    ("the spec leaves open, its own line, citing the nearest line",
     plan(NOTHING) + "- spec leaves open: the order of two errors; the"
     " nearest like line is TASK.md:4" + NL + block(Q), DECIDED, ""),
    ("spec open, under a behaviour, citing the nearest line",
     plan(NOTHING) + "  spec open: the order of two errors, near TASK.md:4"
     + NL + block(Q), DECIDED, ""),
    ("open, its own line", plan(NOTHING) + "- open: the order of two errors"
     + NL + block(Q), DECIDED, ""),
    ("a spec line in no taught form still parks unread",
     plan(NOTHING) + "- spec breaks the order at TASK.md:4" + NL + block(Q),
     ASKS_UP, "- " + asking.UNREAD_SPEC
     + "spec breaks the order at TASK.md:4"),
    ("QUESTION, SETTLED BY none, RECOMMEND, SIZE", plan(NOTHING) + block(Q),
     DECIDED, ""),
    ("SETTLED BY a line of the place", plan(NOTHING) + block(Q.replace(
        "SETTLED BY: none",
        'SETTLED BY: TASK.md:4 "errors go to stderr as exactly one line."')),
     DECIDED, ""),
    ("SETTLED BY the request", plan(NOTHING) + block(Q.replace(
        "SETTLED BY: none",
        'SETTLED BY: the request "amounts use C instead of the comma"')),
     DECIDED, ""),
    ("RECOMMEND: none", plan(NOTHING) + block(Q.replace(
        "RECOMMEND: " + REC, "RECOMMEND: none")), ASKS_UP, "NEEDS: " + ASKED),
    ("RECOMMEND that opens with a command line option", plan(NOTHING)
     + block(Q.replace("RECOMMEND: " + REC, "RECOMMEND: `--limit`'s value,"
                       " since the request names it first")), DECIDED, ""),
    ("SPLIT on the request, in the block",
     plan(NOTHING) + block(Q + "SPLIT: " + REVERSE + NL), ASKS_UP,
     "(the quote is in the request)"),
    ("SPLIT on a spec line, in the block",
     plan(NOTHING) + block(Q + 'SPLIT: TASK.md:2 "amounts are separated by'
                           ' commas." reads as one comma, or as any run of'
                           ' commas' + NL), ASKS_UP,
     "(the quote is on TASK.md:2)"),
    ("SPLIT written with colons, in the block",
     plan(NOTHING) + block(Q + "SPLIT: " + REVERSE_COLONS + NL), ASKS_UP,
     "(the quote is in the request)"),
    ("SPLIT under its question, outside the HANDOFF block",
     plan(NOTHING) + "QUESTION 1: what does `--reverse` print?" + NL
     + "SPLIT: " + REVERSE + NL + "RECOMMEND: smallest first" + NL + NL
     + block(Q.replace(ASKED, "what does `--reverse` print?")), ASKS_UP,
     "SPLIT: " + REVERSE + " (the quote is in the request)"),
    ("two SPLITs outside the HANDOFF block, both kept",
     plan(NOTHING) + "SPLIT: " + REVERSE + NL + 'SPLIT: TASK.md:2 "amounts'
     ' are separated by commas." reads as one comma, or as any run of'
     ' commas' + NL + block(Q), ASKS_UP, "(the quote is on TASK.md:2)"),
    ("a DOUBTS bullet opening with the word QUESTION",
     plan(NOTHING) + block(Q, doubts="- QUESTION wording aside, the code's"
                           " order is the one to keep" + NL), DECIDED, ""),
    ("a DOUBTS bullet naming a question the page does not have",
     plan(NOTHING) + block(Q, doubts="- QUESTION 4 of the last run is gone"
                           + NL), DECIDED, ""),
    # a doubt is no typed risk: the question is decided and the doubt is
    # shown on the head with the others
    ("a DOUBTS bullet doubting the page's own question by its number",
     plan(NOTHING) + block(Q, doubts="- QUESTION 1 being settled by the code"
                           "'s order is a stretch, the spec says nothing" + NL),
     DECIDED, ""),
    ("a QUESTION in no taught form still parks unread",
     plan(NOTHING) + block("QUESTION - " + ASKED + NL + "RECOMMEND: " + REC
                           + NL), ASKS_UP, asking.UNREAD_SAID.strip(" ()")),
    ("CONSULT", plan(NOTHING) + block(
        Q + "CONSULT: architect where the order is decided" + NL), DECIDED,
     ""),
    ("coverage", plan(NOTHING) + "coverage: calc.py - the stderr path" + NL
     + block(Q), DECIDED, ""),
]


@pytest.mark.parametrize("name, page, intent, said", LEAD_PAGES,
                         ids=[c[0] for c in LEAD_PAGES])
def test_a_lead_page_is_read_as_taught(place, name, page, intent, said):
    asked, _ = asking.lead_parks(lead_run(place), "planner.md", Out(page))
    assert (ASKS_UP if asked else DECIDED) == intent, asked
    assert said in asked


CONFLICTS = [
    ("CONFLICT with request on the next line",
     'CONFLICT: TASK.md:3 "an amount is never 0."' + NL + "request: allow 0"
     + NL, ["TASK.md:3"]),
    ("CONFLICT indented, as the patcher's block",
     '      CONFLICT: TASK.md:3 "an amount is never 0."' + NL
     + "      request: allow 0" + NL, ["TASK.md:3"]),
    ("CONFLICT with a range cite",
     'CONFLICT: TASK.md:2-3 "amounts are separated by commas. an amount is'
     ' never 0."' + NL + "request: allow 0" + NL, ["TASK.md:2-3"]),
    ("CONFLICT over two lines, (continues at ...)",
     'CONFLICT: TASK.md:2 "amounts are separated by commas." (continues at'
     ' TASK.md:3 "an amount is never 0.")' + NL + "request: allow 0" + NL,
     ["TASK.md:2", "TASK.md:3"]),
    ("CONFLICT over two lines, a slash between the cites",
     'CONFLICT: TASK.md:2 "amounts are separated by commas." / TASK.md:3'
     ' "an amount is never 0."' + NL + "request: allow 0" + NL,
     ["TASK.md:2", "TASK.md:3"]),
    ("spec: contradicts with its CONFLICT line",
     plan("spec: contradicts TASK.md:3") + 'CONFLICT: TASK.md:3 "an amount is'
     ' never 0."' + NL + "request: allow 0" + NL, ["TASK.md:3"]),
]


@pytest.mark.parametrize("name, said, cites", CONFLICTS,
                         ids=[c[0] for c in CONFLICTS])
def test_a_conflict_line_is_taken_with_each_line_quote_checked(
        place, name, said, cites):
    where, start = place
    question, wrong = ruling.conflict_of(said, str(where), start)
    assert wrong == ""
    for cite in cites:
        assert cite in question
    assert "allow 0" in question


@pytest.mark.parametrize("said", [
    'CONFLICT: TASK.md:2 "amounts are separated by commas." (continues at'
    ' TASK.md:3 "an amount is never 1.")' + NL + "request: allow 0" + NL,
    'CONFLICT: TASK.md:2 "amounts are separated by tabs." / TASK.md:3'
    ' "an amount is never 0."' + NL + "request: allow 0" + NL,
], ids=["the continued line misquoted", "the first of two lines misquoted"])
def test_a_two_line_conflict_with_either_quote_off_is_refused(place, said):
    where, start = place
    question, wrong = ruling.conflict_of(said, str(where), start)
    assert question == ""
    assert "which is not at" in wrong


def test_a_conflict_cite_of_one_line_whose_quote_runs_on_is_refused(place):
    """the floor, held as it is: a CONFLICT that cites one line and says in
    words after its quote that the sentence runs across two lines is not one
    of the taught forms, so it is refused and the step is told the form that
    is read."""
    where, start = place
    said = ('CONFLICT: TASK.md:2 "amounts are separated by commas. an amount'
            ' is never 0." (the sentence runs across lines 2-3)' + NL
            + "request: allow 0" + NL)
    question, wrong = ruling.conflict_of(said, str(where), start)
    assert question == ""
    assert wrong.startswith('the CONFLICT line is not <file>:<line> "<the'
                            ' line>", with request: ')
    assert wrong.endswith("(the sentence runs across lines 2-3)")


def test_a_contradicts_mark_with_no_conflict_line_is_refused(place):
    where, start = place
    question, wrong = ruling.conflict_of(plan("spec: contradicts TASK.md:3"),
                                         str(where), start)
    assert question == "" and wrong


@pytest.mark.parametrize("said", [
    "NEEDS: the case, and what the spec leaves open" + NL
    + "RECOMMEND: one answer, because" + NL + "SIZE: one line" + NL,
    "NEEDS: the tests cannot all go green without breaking TASK.md:4" + NL,
], ids=["fragments/tests.md", "build-feature/worker.md"])
def test_a_needs_line_is_asked(place, said):
    where, start = place
    asked = ruling.asked_of(said, str(where), None, None, start)
    assert asked and asked[0] == ruling.ASKED


@pytest.mark.parametrize("said, named", [
    ("FAILS: x" + NL + "TEST: tests/test_calc.py" + NL, "tests/test_calc.py"),
    ("FAILS: x" + NL + "TEST: tests/test_calc.py::test_one" + NL,
     "tests/test_calc.py::test_one"),
    ("TEST: tests/test_calc.py::test_one tests/test_calc.py::test_two" + NL,
     "tests/test_calc.py::test_one"),
], ids=["a file", "file::name", "several ids of one file"])
def test_a_test_line_is_read(said, named):
    got, _, why = redtest_gate.read_test(said)
    assert why == ""
    assert named in got


def test_a_test_line_naming_several_files_names_each():
    """fix-with-test/worker.md teaches several files apart by commas; each
    is a test the gate runs red alone."""
    got, _, why = redtest_gate.read_test(
        "TEST: tests/test_calc.py, tests/test_more.py" + NL)
    assert why == ""
    assert got.split() == ["tests/test_calc.py", "tests/test_more.py"]


@pytest.mark.parametrize("said, named", [
    ("SIBLING TEST: tests/test_calc.py::test_one" + NL,
     ["tests/test_calc.py::test_one"]),
    ("SIBLING TEST: tests/test_calc.py::test_one" + NL
     + "SIBLING TEST: tests/test_calc.py::test_two" + NL,
     ["tests/test_calc.py::test_one", "tests/test_calc.py::test_two"]),
], ids=["one mark", "one line per mark"])
def test_every_sibling_test_line_is_read(said, named):
    assert asking.sibling_named(said) == named


def test_a_wrong_test_claim_is_read():
    assert wrongtest.claims(
        "WRONG TEST: tests/test_calc.py::test_one" + NL
        + "why: the spec gives another value" + NL
        + 'spec: TASK.md:4 "errors go to stderr as exactly one line."' + NL)


@pytest.mark.parametrize("said, want", [
    ("DECIDED: keep the order" + NL + "why: TASK.md:4 says one line" + NL,
     ("keep the order", "TASK.md:4 says one line", None)),
    ("ESCALATE: only the operator can say" + NL,
     (None, "", "only the operator can say")),
], ids=["DECIDED with why", "ESCALATE"])
def test_a_lead_answer_to_a_question_is_read(said, want):
    assert lead.read(said) == want


def test_every_answer_the_retro_edits_page_teaches_is_read_as_taught():
    """each form read as the page prints it, list marker and backticks
    on, and with the decoration a lead adds when it mirrors the page."""
    page = lead.edits_page([{"path": "README.md", "class": "doc"}], {})
    taught = [line.split("`")[1] for line in page.split(NL)
              if line.startswith("- `EDIT <n>:")]
    filled = dict((form, form.replace("<n>", "1").replace(
        "<why>", "it names the old flag on purpose").replace(
        "<what is wrong>", "name both spellings")) for form in taught)
    want = {"EDIT <n>: confirm": (lead.CONFIRMED, ""),
            "EDIT <n>: reject - <why>": (
                lead.REJECTED, "it names the old flag on purpose"),
            "EDIT <n>: reject - later": (lead.LATER_EDIT, ""),
            "EDIT <n>: push back - <what is wrong>": (
                lead.PUSHED, "name both spellings")}
    assert sorted(taught) == sorted(want)
    for form, line in filled.items():
        assert lead.edits_read(line + NL, 1) == {1: want[form]}, form
        for shape in ("- `" + line + "`", "`" + line + "`",
                      "**" + line + "**", "  " + line, line + ".",
                      line.replace("EDIT", "Edit").replace(
                          "confirm", "Confirm")):
            assert lead.edits_read(shape + NL, 1) == {1: want[form]}, shape


def test_numbered_lead_answers_are_read():
    decided, escalated, whole = lead.each(
        "DECIDED 1: keep" + NL + "why: TASK.md:4" + NL + "DECIDED 2: drop"
        + NL + "why: TASK.md:2" + NL, [1, 2])
    assert sorted(decided) == [1, 2] and not escalated and whole is None


MARK = ('spec: breaks TASK.md:4, already at calc.py:4 "raise ValueError(f'
        '"invalid --limit: {v}")"')


def test_a_finding_mark_quoting_the_line_as_found_holds(place):
    where, start = place
    assert asking.placed_at(MARK, str(where), start) == (
        ("TASK.md:4", "calc.py:4"), "")


def test_a_finding_mark_quoting_the_line_as_the_run_leaves_it_holds(
        place, tmp_path):
    where, start = place
    calc = where / "calc.py"
    code = list(CODE)
    code[3] = '    raise ValueError(f"invalid --limit: {v!r}")'
    try:
        calc.write_text(NL.join(code) + NL, encoding="utf-8")
        left = MARK.replace("{v}", "{v!r}")
        assert asking.placed_at(left, str(where), start) == (
            ("TASK.md:4", "calc.py:4"), "")
        assert asking.placed_at(MARK.replace("--limit", "--other"),
                                str(where), start)[0] is None
    finally:
        calc.write_text(NL.join(CODE) + NL, encoding="utf-8")


def test_a_stale_line_is_read():
    stale = ('STALE 1: TASK.md:5 "a label has no spaces, otherwise free." ->'
             ' "a label has no spaces."')
    assert asking.lead_stales(stale, [1]) == {1: (
        "TASK.md", 5, "a label has no spaces, otherwise free.",
        "a label has no spaces.")}


@pytest.mark.parametrize("rec, none", [
    ("`--limit`'s value, since the request names it first", False),
    ("--limit 10, the smaller one", False),
    ("-", True), ("--", True), ("---", True), ("none", True),
    ("`-`", True), ("- ", True), ("tbd", True),
], ids=["an option in backquotes", "a bare option",
        "one dash", "two dashes", "three dashes", "none", "a quoted dash",
        "a dash and a space", "tbd"])
def test_a_recommendation_opening_with_an_option_is_a_choice(rec, none):
    assert asking.no_recommendation(rec) is none


def test_the_whole_handoff_template_is_read():
    full = ("HANDOFF" + NL + "DID:" + NL + "- the outcome" + NL
            + "- calc.py: what changed" + NL + "BECAUSE:" + NL + "- a reason"
            + NL + "  from: TASK.md:4" + NL + "  led to: nothing" + NL
            + "VERIFIED:" + NL + "- a claim" + NL
            + "  cmd: python -m pytest -q" + NL + "  saw: 1 passed" + NL
            + "NOT VERIFIED:" + NL + "- suite not run: only one test ran" + NL
            + "ASSUMED:" + NL + "- a choice" + NL + "  why: a reason" + NL
            + "  if wrong: what breaks" + NL + "DOUBTS:" + NL
            + "- a doubt, with options" + NL + "ADJACENT:" + NL
            + "- a crash at calc.py:4" + NL + "  fixed: no" + NL
            + "  test: none" + NL + Q + "MUST NOT MISS:" + NL
            + "- TASK.md:4 - one line" + NL + "TRIED:" + NL + "- x - y" + NL
            + "READ:" + NL + "- calc.py:1-7 - the code" + NL + "END HANDOFF"
            + NL)
    b = handoff.parse(full)
    assert b["state"] == handoff.PRESENT
    assert len(b["questions"]) == 1 and len(b["adjacent"]) == 1
    assert len(b["assumed"]) == 1
    assert asking.unread_asking(full) == []


SAMPLE = ["a 1", "b 2", "c 3"]
FEED = "printf '%s' \"$L\" | python -m calc"


@pytest.mark.parametrize("ran, cited, backed", [
    ("L='" + NL.join(SAMPLE) + "'; " + FEED,
     "L='" + "; ".join(SAMPLE) + "'; " + FEED, "backed"),
    ('L="' + NL.join(SAMPLE) + '"; ' + FEED,
     'L="' + "; ".join(SAMPLE) + '"; ' + FEED, "backed"),
    ("L=$'" + NL.join(SAMPLE) + "'; " + FEED,
     "L=$'" + "; ".join(SAMPLE) + "'; " + FEED, "backed"),
    ("L='" + ("\r" + NL).join(SAMPLE) + "'; " + FEED,
     "L='" + "; ".join(SAMPLE) + "'; " + FEED, "backed"),
    ("L='a 1" + NL + NL + "b 2'; " + FEED, "L='a 1; ; b 2'; " + FEED,
     "backed"),
    ("cd calc" + NL + FEED, "cd calc; " + FEED, "backed"),
    ("L='" + NL.join(SAMPLE) + NL + "'; " + FEED,
     "L='" + "; ".join(SAMPLE) + "; '; " + FEED, "backed"),
    ('L="' + NL.join(SAMPLE) + NL + '"; ' + FEED,
     'L="' + "; ".join(SAMPLE) + '; "; ' + FEED, "backed"),
], ids=["a sample in single quotes", "in double quotes", "in $'...'",
        "with crlf breaks", "with a blank line", "a break between commands",
        "single quotes, a break before the close written as ; ",
        "double quotes, a break before the close written as ; "])
def test_a_verified_command_with_its_line_breaks_written_out_is_read(
        ran, cited, backed):
    """a VERIFIED `cmd:` writes each line break of the command that ran as
    `; `, a break just before a quote's close too."""
    page = ("HANDOFF" + NL + "DID:" + NL + "- ran it" + NL + "VERIFIED:" + NL
            + "- the sample is read" + NL + "  cmd: " + cited + NL
            + "  saw: a 1" + NL + "END HANDOFF" + NL)
    block = handoff.back(handoff.parse(page), [(ran, "a 1" + NL)])
    [item] = block["verified"]
    assert item["backed"] == backed, item.get("why")


@pytest.mark.parametrize("split, where", [
    (REVERSE, ruling.THE_REQUEST),
    (REVERSE_COLONS, ruling.THE_REQUEST),
    ('TASK.md:2 "amounts are separated by commas." reads as: one comma. Or'
     ' as: any run of commas', "TASK.md:2"),
], ids=["the taught form", "with colons", "a spec line, with colons"])
def test_a_split_quote_is_checked_in_either_written_form(place, split, where):
    assert asking.split_checked(lead_run(place), split) == where


def shipped(tmp_path, monkeypatch, plan_page):
    """-> (steps asked, exit code, run folder) of the shipped build-feature
    flow whose planner hands over `plan_page`."""
    answers = {"planner.md": [plan_page], "tester.md": [tl.TESTER],
               "worker.md": [tl.WORKER], "reviewer.md": [tl.OK],
               "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py", tl.TEST)],
              "worker.md": [("calc.py", tl.AFTER)]}
    asked, _, code, folder, _ = tl.run_it(tmp_path, monkeypatch,
                                          "build-feature", answers, writes)
    return asked, code, folder


ON_SHIPPED = ("QUESTION: does mul round a float product, citing calc.py:2?"
              + NL + "SETTLED BY: none" + NL + "RECOMMEND: {rec}" + NL
              + "SIZE: one line" + NL)


@pytest.mark.parametrize("extra, rec", [
    ("- spec leaves open: the rounding of a product; nearest TASK.md:3" + NL,
     "return the product as it is"),
    ("", "`--round`'s default, off, since TASK.md:3 says nothing of it"),
], ids=["a cited spec-leaves-open line", "a recommendation opening with an"
        " option"])
def test_the_shipped_flow_decides_a_taught_form_and_builds(
        tmp_path, monkeypatch, extra, rec):
    asked, code, folder = shipped(
        tmp_path, monkeypatch, tl.PLAN + extra + block(ON_SHIPPED.format(
            rec=rec)))
    assert code == stops.EXIT_OK, (folder / "question.md").read_text(
        encoding="utf-8")
    assert asked == ["planner.md", "tester.md", "worker.md", "reviewer.md",
                     "reviewer-runs.md", tl.ACCEPT, tl.RETRO]


def test_the_shipped_flow_parks_on_a_split_outside_the_block(tmp_path,
                                                             monkeypatch):
    page = (tl.PLAN + 'SPLIT: TASK.md:3 "mul(a, b) returns a times b" reads as'
            " the exact product, or as the product rounded" + NL
            + block(ON_SHIPPED.format(rec="return the product as it is")))
    asked, code, folder = shipped(tmp_path, monkeypatch, page)
    assert asked == ["planner.md"]
    assert code == stops.EXIT_STOP
    question = (folder / "question.md").read_text(encoding="utf-8")
    assert 'SPLIT: TASK.md:3 "mul(a, b) returns a times b"' in question
    assert "(the quote is on TASK.md:3)" in question


def test_a_split_quoting_neither_the_request_nor_a_spec_line_is_not_checked(
        place):
    assert asking.split_checked(
        lead_run(place), 'the request "sorts by name" reads as: one. Or as:'
        ' the other') == ""

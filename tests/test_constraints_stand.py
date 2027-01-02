"""a constraint a step handed on (MUST NOT MISS) is handed to the next step and
carried to the end as it stands, not as it was: one whose spec line changed
where the operator's answer lets it says how each cited line reads now, and one
whose code line changed or moved says so. only the cited lines are read, never
the constraint's own words, so it is never said to bind no more: the line may
still say the same.

the lines are the ones of a recorded run on the late fee: after the operator
ruled the 14 days old, the next step was still handed "no late fee up to 14
days late" as a constraint in force, and the end carried forward that
billing.py:10 "still holds the old 14-day rule" when it no longer did.
"""
import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import brief, handoff

import test_spec_conflict as sc

NL = chr(10)
BILLING = NL.join([
    "def total(lines):",
    "    return round(sum(qty * price for qty, price in lines), 2)", "", "",
    "def average_line(lines):",
    "    return round(total(lines) / len(lines), 2)", "", "",
    "def late_fee(amount, days_late):", "    if days_late <= 14:",
    "        return 0.0", "    return round(amount * 0.02, 2)", ""])
OLD_TEST = NL.join([
    "from billing import average_line, late_fee, total", "", "",
    "def test_late_fee_after_a_month():",
    "    assert late_fee(200, 30) == 4.0", ""])
NEW_TEST = OLD_TEST + NL.join([
    "", "", "def test_late_fee_ten_days_late():",
    "    assert late_fee(200, 10) == 4.0", ""])
TEN = "test_billing.py::test_late_fee_ten_days_late"
FROM_NOW = "- From the first day late the late fee is 2% of the amount."
RULED = sc.FEES.replace(sc.FREE, sc.FREE_NOW).replace(sc.FROM, FROM_NOW)
RED = "FAILS: assert 0.0 == 4.0" + NL + "TEST: " + TEN + NL
UPDATE = ("override: the 14 day rule is old, the fee applies from the first day"
          " late. update SPEC.md to say so.")

NO_FEE = "no late fee up to 14 days late; it binds the work unless the" \
    " operator says it is out of date"
AT_15 = "the 2% fee starts at day 15; it has to change together with" \
    " SPEC.md:4 and billing.py:10 if the start day moves"
FIRST_DAY = "SPEC.md:5 - the 2% fee starts on the first day late, so the fix" \
    " must cover day 1, not only day 10"
LIMIT = "billing.py:10 - the limit to change; it still holds the old 14-day" \
    " rule, so code and spec disagree until it is fixed"
MONTH = "late_fee(200, 30) must stay 4.0"


def page(top, *keep):
    return (top + NL + "HANDOFF" + NL + "DID:" + NL + "- the step's work" + NL
            + "MUST NOT MISS:" + NL + "".join("- " + k + NL for k in keep)
            + "END HANDOFF" + NL)


ASKED = page(sc.LATE_CONFLICT, "SPEC.md:4 - " + NO_FEE, "SPEC.md:5 - " + AT_15,
             "test_billing.py:5 - " + MONTH)
WORKED = page(RED, FIRST_DAY, LIMIT, "test_billing.py:5 - " + MONTH)


def leg(tmp_path, monkeypatch, said, *args, spec=None):
    place = tmp_path / "project"

    def put(name, text):
        (place / name).write_text(text, encoding="utf-8", newline=NL)

    def edits(step, n):
        if step == "worker.md" and "CONFLICT" not in said[step]:
            put("test_billing.py", NEW_TEST)
            put("SPEC.md", spec or RULED)
        if step == "patcher.md":
            put("billing.py", BILLING.replace("<= 14", "<= 0"))
            put("test_billing.py", "import pytest" + NL + NL + NEW_TEST)

    asked, sent, code = sc.go(tmp_path, monkeypatch, "fix-with-test",
                              lambda step, n, prompt: said.get(step, ""),
                              edits, *args)
    return dict(zip(asked, sent)), code


@pytest.fixture
def ruled(tmp_path, monkeypatch):
    """-> (the prompts of the leg that took the answer, its handoff, his
    answer's stamp)."""
    sc.a_place(tmp_path / "project", {
        "SPEC.md": sc.FEES, "billing.py": BILLING, "conftest.py": "",
        "test_billing.py": OLD_TEST})
    leg(tmp_path, monkeypatch, {"worker.md": ASKED}, "--task", sc.LATE_ASK)
    sent, code = leg(tmp_path, monkeypatch, {
        "worker.md": WORKED,
        "patcher.md": page("TEST: " + TEN + NL,
                           "SPEC.md:4 - an invoice that is not late carries no"
                           " fee")},
        "--resume", sc.folders(tmp_path)[-1].name, "--answer", UPDATE)
    assert code == 0
    last = sc.folders(tmp_path)[-1]
    at = json.loads((last / "rulings.json").read_text(encoding="utf-8"))[
        "written"][0]["at"]
    return sent, (last / "handoff.md").read_text(encoding="utf-8"), at


def under(page, head):
    """-> the `- ` lines right under the line `head` of `page`."""
    out = []
    for line in page.partition(head + NL)[2].split(NL):
        if not line.startswith("- "):
            break
        out.append(line[2:])
    return out


def changed(at, cite, now, before, by):
    return (cite + " - the operator's answer of " + at + " lets it change. it"
            ' now reads "' + now + '"; what binds is what the file says now. a'
            " step wrote of it before the change: " + before + by)


def test_the_next_step_is_handed_the_new_words_not_the_old_ones(ruled):
    sent, _, at = ruled
    assert under(sent["patcher.md"],
                 "constraints in force, keep every one:") == [
        changed(at, "SPEC.md:4", sc.FREE_NOW, NO_FEE, " (from worker)"),
        changed(at, "SPEC.md:5", FROM_NOW, AT_15, " (from worker)"),
        "test_billing.py:5 - " + MONTH + " (from worker)",
        FIRST_DAY + " (from worker)", LIMIT + " (from worker)"]


def test_the_end_carries_each_constraint_as_it_stands(ruled):
    _, page, at = ruled
    kept = [l[len("- keep: "):] for l in page.split(NL)
            if l.startswith("- keep: ")]
    assert kept == [
        changed(at, "SPEC.md:4", sc.FREE_NOW, NO_FEE, " (worker)"),
        changed(at, "SPEC.md:5", FROM_NOW, AT_15, " (worker)"),
        "test_billing.py:7 - " + MONTH + " (at line 5 when it was kept)"
        " (worker)",
        FIRST_DAY + " (worker)",
        LIMIT + " (the cited line has changed since) (worker)",
        "SPEC.md:4 - an invoice that is not late carries no fee (patcher)"]


def test_a_leg_after_the_change_still_knows_the_old_line_was_changed(
        tmp_path, monkeypatch):
    """the third leg starts on the spec as ruled, so only what the runner kept
    says that the first leg's constraint was on the old words."""
    sc.a_place(tmp_path / "project", {
        "SPEC.md": sc.FEES, "billing.py": BILLING, "conftest.py": "",
        "test_billing.py": OLD_TEST})
    leg(tmp_path, monkeypatch, {"worker.md": ASKED}, "--task", sc.LATE_ASK)
    leg(tmp_path, monkeypatch, {"worker.md": page(
        RED + "NEEDS: may billing.py round up?" + NL + "OPTIONS:" + NL
        + "- yes" + NL + "- no" + NL + "RECOMMEND: no" + NL + "SIZE: one line"
        + NL, FIRST_DAY), "architect.md": "ESCALATE: the operator's" + NL},
        "--resume", sc.folders(tmp_path)[-1].name, "--answer", UPDATE)
    assert sc.end(tmp_path).cause == "parked"
    sent, _ = leg(tmp_path, monkeypatch, {
        "worker.md": WORKED, "patcher.md": page("TEST: " + TEN + NL)},
        "--resume", sc.folders(tmp_path)[-1].name, "--answer", "no")
    first = under(sent["patcher.md"], "constraints in force, keep every one:")
    assert first[0].startswith("SPEC.md:4 - the operator's answer of ")
    assert FIRST_DAY + " (from worker)" in first


def stands():
    from agentweft.runner import stands as module

    return module


class Run(object):
    """a run no operator answered, on a place with no snapshot."""

    start, fm = None, {}

    def __init__(self, workdir):
        self.workdir = str(workdir)
        self.seen_at = {}
        self.brief = brief.Brief(None)
        self.brief.where = workdir

    def spec_opened(self):
        return {}

    def spec_paths(self):
        return {"SPEC.md"} if self.start else set()

    def spec_line_covered(self, rel, line):
        return self.ruling

    def keep(self, line):
        self.seen_at[line] = stands().seen(self.workdir, line)
        return self


def said(run, line):
    """-> the constraint `line` as it stands. none is ever left out."""
    [(now, more)] = stands().said(run, [(line, "x")])
    assert more == "x"
    return now


def test_only_the_cited_lines_are_read(tmp_path):
    (tmp_path / "a.py").write_text("one" + NL + "two" + NL + "three" + NL)
    run = Run(tmp_path)
    for line in ("a.py:2 - two is old and must go", "a.py:1-2 - both",
                 "no cite in it", "a.py:9 - past the end", "gone.py:1 - x"):
        assert said(run.keep(line), line) == line
    (tmp_path / "a.py").write_text("one" + NL + "two" + NL + "3" + NL)
    assert said(run, "a.py:2 - two is old and must go") \
        == "a.py:2 - two is old and must go"
    (tmp_path / "a.py").unlink()
    assert said(run, "a.py:1-2 - both") \
        == "a.py:1-2 - both (the cited file is not there now)"


TOP = ["# billing", "", "- total adds up every line.",
       "- up to 14 days late carries no fee.",
       "- From day 15 the late fee is 2% of the amount.",
       "- every fee is rounded half up to cents.", ""]
A_RANGE = "SPEC.md:4-6 - none early, 2% after, rounded half up"


@pytest.fixture
def ruled_on(tmp_path):
    """-> what gives the constraint `line`, kept on the spec as the run found
    it, once an `answer` of the operator's let its lines be the ones of
    `now`, as it stands."""
    from agentweft.guardrails import snapshot
    from agentweft.orchestrate import decisions
    from agentweft.runner import ruling

    place = tmp_path / "project"
    sc.a_place(place, {"SPEC.md": NL.join(TOP)})

    def stood(line, now, answer="override: as said"):
        run = Run(place).keep(line)
        run.start = snapshot.take(place)
        decisions.record(tmp_path, ruling.decided("worker.md", answer),
                         ruling.why("worker.md", "r-1", "NEEDS: which?",
                                    answer, "someone"))
        run.ruling = decisions.read(tmp_path)[-1]
        (place / "SPEC.md").write_text(NL.join(now), encoding="utf-8")
        return said(run, line).replace(
            run.ruling.at.strftime("%Y-%m-%d %H:%M"), "<then>")
    return stood


LETS = "the operator's answer of <then> lets "
BINDS = "; what binds is what the file says now"
NO_LINE = '", is no line of SPEC.md now; ' + LETS + "it change" + BINDS + ")"
FOLDED = TOP[2][:-1] + ", each fee rounded half up."


def reads(cite, now, before):
    return (cite + " - " + LETS + 'it change. it now reads "' + now + '"'
            + BINDS + ". a step wrote of it before the change: " + before)


@pytest.mark.parametrize("line, now, stands_as", [
    # one line of three was ruled, the other two bind as they did
    (A_RANGE, TOP[:3] + ["- not late carries no fee."] + TOP[4:],
     "SPEC.md:4-6 - " + LETS + 'a line there change. they now read "- not late'
     " carries no fee. / " + TOP[4] + " / " + TOP[5] + '"' + BINDS + ". a step"
     " wrote of them before the change: none early, 2% after, rounded half up"),
    # the line still says the 2%, and only the line can say so
    ("SPEC.md:5 - 2%, never a fixed sum",
     TOP[:4] + [TOP[4].replace("day 15", "day 1")] + TOP[5:],
     reads("SPEC.md:5", TOP[4].replace("day 15", "day 1"),
           "2%, never a fixed sum")),
    # its rule is in line 3 now, so line 6 is not said to be what binds
    ("SPEC.md:6 - half up", TOP[:2] + [FOLDED] + TOP[3:5] + ["- in euros.", ""],
     reads("SPEC.md:6", "- in euros.", "half up")),
    (A_RANGE, TOP[:3] + [""], A_RANGE + ' (the lines it cites, "'
     + " / ".join(TOP[3:6]) + '", are no lines of SPEC.md now; ' + LETS
     + "them change" + BINDS + ")"),
    (A_RANGE, TOP[:3] + TOP[4:],
     A_RANGE + ' (a line it cites, "' + TOP[3] + NO_LINE),
    # one line for two, or two for one: which is which is not known
    ("SPEC.md:5 - 2%", TOP[:3] + ["- 2% from day 1."] + TOP[5:],
     'SPEC.md:5 - 2% (the line it cites, "' + TOP[4] + NO_LINE),
    ("SPEC.md:4 - none early", TOP[:3] + ["- a fee", "- is due."] + TOP[4:],
     'SPEC.md:4 - none early (the line it cites, "' + TOP[3] + NO_LINE)]
    # taken out, its rule in another line or in none: never said to be gone
    + [("SPEC.md:6 - half up", now, 'SPEC.md:6 - half up (the line it cites, "'
        + TOP[5] + NO_LINE) for now in (
        TOP[:2] + [FOLDED] + TOP[3:5] + [""],
        TOP[:2] + ["- a fee is rounded half up."] + TOP[2:5] + [""],
        TOP[:5] + [""])]
    + [("SPEC.md:6 - half up", TOP[:2] + [TOP[5]] + TOP[2:5] + [""],
        "SPEC.md:3 - half up (at line 6 when it was kept)")],
    ids=["a range", "reworded in part", "folded, another in its place",
         "a range taken out", "one of a range taken out", "two in one",
         "one in two", "folded", "moved and reworded", "taken out", "moved"])
def test_a_constraint_on_a_line_an_answer_changed_names_what_binds(
        ruled_on, line, now, stands_as):
    assert ruled_on(line, now) == stands_as


def test_what_the_lead_ruled_under_a_hand_back_is_not_the_operator_s(ruled_on):
    line = "SPEC.md:4 - no early fee"
    assert ruled_on(line, TOP[:3] + ["- none."] + TOP[4:], "you decide") == (
        line + " (the cited line has changed since)")


def test_a_spec_line_that_holds_a_token_is_not_quoted(ruled_on, tmp_path):
    key = "sk-ant-api03-" + "a1B2" * 12
    held = TOP[:3] + ["- use " + key] + TOP[4:]
    was = tmp_path / "project" / "SPEC.md"
    for start, now in ((TOP, held), (held, TOP[:3] + TOP[4:])):
        was.write_text(NL.join(start), encoding="utf-8")
        got = ruled_on("SPEC.md:4 - x", now)
        assert key not in got and "not quoted: it may hold a secret" in got


def test_a_page_of_constraints_maps_no_code_file_and_reads_the_place_once(
        ruled_on, tmp_path, monkeypatch):
    """a whole-file line map of a long file took minutes a constraint."""
    from agentweft.guardrails import snapshot, specfiles

    line = "SPEC.md:4 - no early fee"
    ruled_on(line, TOP)
    place = tmp_path / "project"
    (place / "a.py").write_text("one" + NL + "two" + NL, encoding="utf-8")
    run = Run(place).keep(line).keep("SPEC.md:5 - 2%").keep("a.py:2 - two")
    run.start = snapshot.take(place)
    run.ruling = None
    (place / "a.py").write_text("one" + NL + "2" + NL, encoding="utf-8")
    seen, was = [], specfiles.changes
    monkeypatch.setattr(specfiles, "changes",
                        lambda start: seen.append(1) or was(start))
    assert [l for l, _ in stands().said(run, [("a.py:2 - two", 0)])] == [
        "a.py:2 - two (the cited line has changed since)"] and not seen
    (place / "SPEC.md").write_text(NL.join(TOP[:3] + ["- a", "- b", ""]),
                                   encoding="utf-8")
    assert len(stands().said(run, [(l, 0) for l in run.seen_at])) == 3
    assert seen == [1]


@pytest.mark.parametrize("now, now_said", [
    ("zero|one|two|three", "a.py:3 - keep it (at line 2 when it was kept)"),
    ("one|2|three", "a.py:2 - keep it (the cited line has changed since)"),
    ("one|two|two", "a.py:2 - keep it"),
    ("two|x|two", "a.py:2 - keep it (the cited line has changed since)")],
    ids=["moved", "rewritten", "still there", "in two places now"])
def test_a_line_that_moved_and_one_that_changed_are_told_apart(tmp_path, now,
                                                               now_said):
    (tmp_path / "a.py").write_text("one" + NL + "two" + NL + "three" + NL)
    run = Run(tmp_path).keep("a.py:2 - keep it")
    (tmp_path / "a.py").write_text(now.replace("|", NL) + NL)
    assert stands().said(run, [("a.py:2 - keep it", 0)]) == [(now_said, 0)]


def test_a_windows_path_and_a_range_are_read(tmp_path):
    (tmp_path / "docs").mkdir()
    spec = tmp_path / "docs" / "spec.md"
    spec.write_text("- caf\u00e9" + NL + "- b" + NL + "- c" + NL,
                    encoding="utf-8")
    run = Run(tmp_path).keep("docs\\spec.md:1-2 - both hold")
    spec.write_text("# t" + NL + "- caf\u00e9" + NL + "- b" + NL,
                    encoding="utf-8")
    assert said(run, "docs\\spec.md:1-2 - both hold") \
        == "docs\\spec.md:2-3 - both hold (at line 1 when it was kept)"


@pytest.mark.parametrize("at", [None, [], ["a.py", 1], ["a.py", 0, ["x"]],
                                ["a.py", True, ["x"]], ["a.py", 1, []],
                                ["a.py", 1, [2]]])
def test_what_is_read_back_from_disk_has_to_be_in_form(at):
    assert not stands().in_form(at)
    assert stands().in_form(["a.py", 1, ["x"]])


def test_a_handoff_with_nothing_to_ask_hands_each_line_as_written():
    h = handoff.Handoff("worker", ASKED)
    assert "- SPEC.md:4 - " + NO_FEE + " (from worker)" in handoff.brief(h)

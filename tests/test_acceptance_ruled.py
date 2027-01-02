"""the acceptance step of a run the operator answered works from the answer: it
is sent the answers given in this run beside the request, and each spec line
changed where an answer lets it as it reads now, with the words before. a run
with no such answer sends what it always sent. what is counted stays the
request's own items.

the run replayed is the shipped fix flow on the late fee: SPEC.md gives 14 free
days, the request wants the fee at day 10, and the operator let the request
win. before, the step was sent the old spec and the request alone and wrote
"The operator still has to settle which is right".
"""
import re
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import specfiles
from agentweft.runner import acceptance, prompts, ruling

import test_spec_addition as sa
import test_spec_conflict as sc

NL = chr(10)
WHOLE = ("override: the 14 day rule is old, the fee applies from the first day"
         " late. update SPEC.md to say so.")


def sent_to_acceptance(sent):
    page = [p for step, p in sent if step == acceptance.STEP][-1]
    # a place written on windows holds its spec in CRLF
    return page.replace("\r", "")


def parts(page, rel="SPEC.md"):
    """-> (the spec as sent, each answer's stamp as <then>, the request and
    what follows it)."""
    spec, _, rest = page.partition(acceptance.REQUEST_HEAD)
    return re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d", "<then>", spec.partition(
        "--- " + rel + NL)[2]).strip().split(NL), rest


LETS = "the operator's answer of <then> lets it change; what binds is what the" \
    " file says now)"


def before(line):
    """-> what is said under the line that stands where `line` did."""
    return '  (in its place before: "' + line + '". ' + LETS


def test_the_step_is_sent_the_ruling_and_the_spec_as_ruled(tmp_path,
                                                           monkeypatch):
    sent, code = sc.late_ruled(tmp_path, monkeypatch, {"worker.md": [sc.BOTH]},
                               answer=WHOLE)
    assert code == 0
    spec, rest = parts(sent_to_acceptance(sent))
    assert spec == [
        "# billing", "", sc.TOTAL, sc.FREE_NOW, before(sc.FREE),
        "- From day 1 the late fee is 2% of the amount.", before(sc.FROM)]
    request, _, answers = rest.partition(acceptance.ANSWERS_HEAD)
    assert request.strip() == sc.LATE_ASK
    assert answers.strip().split(NL) == [
        "- asked: NEEDS: the request contradicts SPEC.md:4. which one holds?",
        "  answered: " + WHOLE]


def test_a_ruled_line_taken_out_is_said_as_no_line_of_the_file(tmp_path,
                                                               monkeypatch):
    """its rule may be in another line now: nothing says it is gone."""
    sent, _ = sc.late_ruled(tmp_path, monkeypatch, {
        "worker.md": [sc.FEES.replace(sc.FREE + NL, "")]})
    spec, _ = parts(sent_to_acceptance(sent))
    assert spec[2:] == [
        sc.TOTAL, '  (the line "' + sc.FREE + '" is no line of SPEC.md now;'
        " " + LETS, sc.FROM]


def test_a_line_the_operator_changed_by_hand_is_not_said_to_be_a_step_s(
        tmp_path, monkeypatch):
    sc.late_place(tmp_path)
    sc.late_leg(tmp_path, monkeypatch, {"worker.md": [sc.LATE_CONFLICT]}, {},
                "--task", sc.LATE_ASK)
    (tmp_path / "project" / "SPEC.md").write_text(sc.FOUR, encoding="utf-8")
    sent, code = sc.late_leg(tmp_path, monkeypatch, {}, {}, "--resume",
                             sc.folders(tmp_path)[-1].name, "--answer", sc.TOO)
    assert code == 0
    assert parts(sent_to_acceptance(sent))[0][2:] == [
        sc.TOTAL, sc.FREE_NOW, before(sc.FREE), sc.FROM]


def test_a_line_changed_before_the_answer_is_not_said_to_follow_from_it(
        tmp_path, monkeypatch):
    """the shipped build-feature flow stops on the change and the answer lets
    it stand: no step touches the line again."""
    sa.roster_place(tmp_path)
    said = sc.plain({
        "planner.md": [sa.PLAN + NL + "HANDOFF" + NL + "DID:" + NL
                       + "- planned" + NL + "MUST NOT MISS:" + NL
                       + "- TASK.md:3 - commas only" + NL + "END HANDOFF" + NL],
        "tester.md": [sa.TESTER], "worker.md": [sa.BUILT],
        "reviewer.md": [sa.REVIEWED], "reviewer-runs.md": [sa.REVIEWED]})
    sc.go(tmp_path, monkeypatch, "build-feature", said,
          sa.described(tmp_path / "project", rewrite=True), "--task",
          sa.ADDS + ". describe it in TASK.md")
    asked, sent, code = sc.go(
        tmp_path, monkeypatch, "build-feature", said, lambda step, n: None,
        "--resume", sc.folders(tmp_path)[-1].name, "--answer",
        "override: the new line is right")
    assert code == 0
    now, was = (t.split(NL)[2] for t in (sa.REWRITTEN, sa.SPEC))
    assert parts(sent_to_acceptance(list(zip(asked, sent))), "TASK.md")[0][
        2:] == [now, before(was)]
    handed = re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d", "<then>",
                    dict(zip(asked, sent))["reviewer.md"])
    assert NL + "- TASK.md:3 - " + LETS.partition(";")[0] + '. it now reads "' \
        + now + '"; what binds is what the file says now. a step wrote of it' \
        " before the change: commas only (from planner)" + NL in handed


def test_a_run_nobody_answered_is_sent_what_it_always_was(tmp_path,
                                                          monkeypatch):
    sc.late_place(tmp_path)
    sent, code = sc.late_leg(tmp_path, monkeypatch, {}, {}, "--task",
                             sc.LATE_ASK)
    assert code == 0
    text = (sc.FLOWS / "fix-with-test" / acceptance.STEP).read_text(
        encoding="utf-8").replace(prompts.SPEC_AT_START, "--- SPEC.md" + NL
                                  + sc.FEES.rstrip(NL))
    assert sent_to_acceptance(sent) == (
        text.rstrip(NL) + NL + NL + acceptance.REQUEST_HEAD + NL + NL
        + sc.LATE_ASK + NL)


def test_each_answer_of_the_run_is_sent_oldest_first(tmp_path, monkeypatch):
    sc.late_ruled(tmp_path, monkeypatch, {"worker.md": [sc.FOUR]},
                  {"worker.md": [sc.MAY_FIVE]})
    sent, _ = sc.late_leg(tmp_path, monkeypatch, {}, {}, "--resume",
                          sc.folders(tmp_path)[-1].name, "--answer",
                          "yes, 2% from day 1")
    said = [l for l in sent_to_acceptance(sent).split(NL)
            if l.startswith("  answered: ")]
    assert said == ["  answered: " + sc.TOO, "  answered: yes, 2% from day 1"]


def test_words_already_added_to_the_request_are_not_sent_twice(tmp_path,
                                                               monkeypatch):
    sent, _ = sc.late_ruled(tmp_path, monkeypatch, {},
                            answer="request: say that day 10 is free")
    page = sent_to_acceptance(sent)
    assert page.count("say that day 10 is free") == 1
    assert acceptance.ANSWERS_HEAD not in page


class Run(object):
    def __init__(self, folder, decided):
        self.record = type("Record", (), {"folder": folder})()
        self.held = decided

    def decided(self):
        return self.held


def entry(tmp_path, answer, by, run="r-1"):
    from agentweft.orchestrate import decisions

    decisions.record(tmp_path, ruling.decided("worker.md", answer), ruling.why(
        "worker.md", run, "NEEDS: which one?", answer, by))
    return decisions.read(tmp_path)[-1]


@pytest.mark.parametrize("answer, by, run, sent", [
    ("0.0", "relayed:claude-code", "r-1", True),
    ("you decide", "someone", "r-1", False),
    ("override: x", ruling.picked_by("architect.md", "someone"), "r-1", False),
    ("0.0", "someone", "r-0", False)],
    ids=["relayed", "handed back", "the lead's pick", "another run's"])
def test_only_what_the_operator_answered_in_this_run_is_sent(
        tmp_path, answer, by, run, sent):
    (tmp_path / "r-1").mkdir()
    got = acceptance.answers(Run(tmp_path / "r-1",
                                 [entry(tmp_path, answer, by, run)]))
    assert [a for _, a, _ in got] == ([answer] if sent else [])


@pytest.mark.parametrize("now, answer, by, said", [
    (sc.FOUR, sc.TOO, "someone", {("SPEC.md", 4)}),
    # cut here and pasted there, as a flow that lets a ruled line move may
    (sc.FEES.replace(sc.FREE + NL, "").replace(NL + sc.TOTAL, NL + sc.FREE
                                               + NL + sc.TOTAL),
     sc.TOO, "someone", set()),
    (sc.FOUR, "you decide", "someone", set()),
    (sc.FOUR, sc.TOO, ruling.picked_by("architect.md", "someone"), set())],
    ids=["reworded", "moved", "handed back", "the lead's pick"])
def test_only_a_line_the_operator_s_answer_changed_is_sent_as_replaced(
        tmp_path, now, answer, by, said):
    from agentweft.guardrails import snapshot
    from agentweft.runner import ruledspec

    sc.late_place(tmp_path)
    (tmp_path / "r-1").mkdir()
    run = Run(tmp_path / "r-1", [])
    run.start = snapshot.take(tmp_path / "project")
    run.spec_opened = dict
    d = entry(tmp_path, answer, by)
    run.spec_line_covered = lambda rel, line: d
    (tmp_path / "project" / "SPEC.md").write_text(now, encoding="utf-8")
    assert set(ruledspec.as_ruled(run)) == said


def test_an_item_quoted_from_an_answer_is_still_no_requested_item():
    page = 'ITEM: "the fee applies from the first day late"' + NL + "```" \
        + NL + "def test_x(): pass" + NL + "```" + NL
    assert acceptance.count(page, sc.LATE_ASK)[0] == []
    assert "never an answer" in acceptance.ANSWERS_HEAD


def test_a_spec_with_nothing_replaced_reads_as_before(tmp_path):
    from agentweft.guardrails import snapshot

    sc.late_place(tmp_path)
    start = snapshot.take(tmp_path / "project")
    assert specfiles.at_start(start, {}) == specfiles.at_start(start)
    assert specfiles.at_start(start).replace("\r", "") \
        == "--- SPEC.md" + NL + sc.FEES.rstrip(NL)

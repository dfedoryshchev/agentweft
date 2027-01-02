"""a question that cites a line shows the operator the words of that line:
the picker, the question asked in words and the one line a waiting run is
named by hold the data, the file and line after it, never in its place."""
import json
import re

import pytest

from agentweft.clients import schema
from agentweft.clients.claude_code import ClaudeCode
from agentweft.mcp import server
from agentweft.runner import question, ruling, stops

SPEC = ("# billing\n\n- total(lines) adds up quantity times price for every"
        " line.\n- An invoice up to 14 days late carries no late fee.\n"
        "- From day 15 the late fee is 2% of the amount.\n")
SAID = ("An invoice that is 10 days late should be charged the 2% fee, so it"
        " should return 4.0.")
CONFLICT = ruling.question_of_conflict(
    ["SPEC.md:4"], ["- An invoice up to 14 days late carries no late fee."],
    SAID)


@pytest.fixture(autouse=True)
def runs(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "operator_mcp", lambda: {})
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    (tmp_path / "SPEC.md").write_text(SPEC, encoding="utf-8")


def stopped(text, cause=stops.PARKED, leads=True, **more):
    return question.of_stop(dict({"cause": cause, "step": "worker.md"},
                                 **more), "f-1", role="worker", leads=leads,
                            question=text)


def asked(q, place):
    """-> the `ask` block Claude Code's session is handed for `q`."""
    meta = {server.META_CAPS: {}, server.META_CLIENT: {
        "name": "claude-code", "version": "1"}}
    found = {"run": "f-1", "leg": "f-1", "status": "input_required",
             "questions": [q], "flow": "fix-with-test", "place": str(place)}
    assert schema.check("asking", server.asking_of(found, q)) == []
    return server.unfolded(server.parked(found, {"_meta": meta}, False))[
        "ask"]


def test_the_contradiction_holds_the_words_of_both_sides(tmp_path):
    picker = asked(stopped(CONFLICT, stops.CONFLICT), tmp_path)["picker"]
    assert picker["question"].split("\n") == [
        "the request contradicts the spec. which one holds?",
        'the spec: "An invoice up to 14 days late carries no late fee."'
        " (SPEC.md:4)",
        'the request says: "' + SAID + '"']
    assert [o["label"] for o in picker["options"]] == [
        "let the request win", "keep the spec", "the lead decides"]


def test_a_second_spec_line_is_there_in_its_own_words(tmp_path):
    q = stopped(ruling.question_of_conflict(
        ["SPEC.md:4", "SPEC.md:5"],
        ["- An invoice up to 14 days late carries no late fee.",
         "- From day 15 the late fee is 2% of the amount."], SAID),
        stops.CONFLICT)
    said = asked(q, tmp_path)["picker"]["question"].split("\n")
    assert said[1:3] == [
        'the spec: "An invoice up to 14 days late carries no late fee."'
        " (SPEC.md:4)",
        'the spec: "From day 15 the late fee is 2% of the amount."'
        " (SPEC.md:5)"]


PAGE = """CONFLICT: SPEC.md:4 "- An invoice up to 14 days late"

HANDOFF
DID:
- No test was written.
BECAUSE:
- The spec starts the 2% fee at day 15, so the report contradicts it too
  from: SPEC.md:5
  led to: QUESTION
- The code follows the spec
  from: billing.py:10
  led to: nothing
MUST NOT MISS:
- SPEC.md:4 - no late fee up to 14 days late
- SPEC.md:5 - the 2% fee starts at day 15
READ:
- SPEC.md:1-5 - the late-fee rules
END HANDOFF
"""


LATE = "late_fee(200, 10) returns 0.0, it should return 4.0."


def leg_of(tmp_path, request=LATE, flow="fix-with-test", **more):
    """the leg f-1 as its run leaves it: its record, the request, the spec
    files it started with and the asking step's answer."""
    from agentweft.guardrails import snapshot
    from agentweft.runner import task

    leg = tmp_path / "runs" / "f-1"
    task.save(leg, request)
    (leg / "manifest.json").write_text(json.dumps(dict({
        "run": "f-1", "origin": "f-1", "resumes": None, "flow": flow,
        "steps": []}, **more)), encoding="utf-8")
    (leg / "worker.md").write_text(PAGE, encoding="utf-8")
    snapshot.take(tmp_path).save(leg)


ALSO = 'also in the spec: "From day 15 the late fee is 2% of the amount."' \
    " (SPEC.md:5)"


@pytest.mark.parametrize("request_, more, stays", [
    (LATE, {}, True),
    (LATE + " do not change SPEC.md.", {}, True),
    (LATE + " SPEC.md says 14 days.", {}, True),
    (LATE + " update SPEC.md to match.", {}, False),
    (LATE + " docs/spec.md and SPEC.md must change.", {}, False),
    # an earlier answer of the run may have opened the file
    (LATE, {"origin": "f-0", "resumes": "f-0"}, False),
    # such a flow lets a ruled line's replacement go on to other lines
    (LATE, {"flow": "build-feature"}, False),
    (LATE, {"flow": "no-such-flow"}, False)])
def test_a_spec_line_is_said_to_stay_only_where_no_answer_has_opened_it(
        tmp_path, request_, more, stays):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "spec.md").write_text("# more\n", encoding="utf-8")
    leg_of(tmp_path, request_, **more)
    picker = asked(stopped(CONFLICT, stops.CONFLICT), tmp_path)["picker"]
    assert picker["question"].split("\n")[3:] == [ALSO + (
        "; it stays as it is unless the answer holds the sentence"
        ' "update SPEC.md."' if stays else "")]
    assert picker["then_words"]["let the request win"].split("\n")[2] == (
        "the first sentence opens every line of SPEC.md" + (
            "; without it only SPEC.md:4 may change" if stays else ""))


def test_a_line_the_step_cites_beside_the_conflict_is_shown_too(tmp_path):
    leg = tmp_path / "runs" / "f-1"
    leg.mkdir(parents=True)
    (leg / "worker.md").write_text(PAGE, encoding="utf-8")
    q = stopped(CONFLICT, stops.CONFLICT)
    said = asked(q, tmp_path)["picker"]["question"].split("\n")
    # with no record of the run, what its request opens is not known
    assert said[3:] == [ALSO]
    assert ruling.authorised(q["text"]) == ["SPEC.md:4"]
    # the numbers of a spec edited while the run waits are another text's
    (tmp_path / "SPEC.md").write_text("owner: a\n\n" + SPEC, encoding="utf-8")
    said = asked(q, tmp_path)["picker"]["question"].split("\n")
    assert len(said) == 3 and "(SPEC.md:4)" in said[1], said


def test_a_request_the_step_did_not_quote_is_not_made_up(tmp_path):
    leg = tmp_path / "runs" / "f-1"
    leg.mkdir(parents=True)
    (leg / "task.md").write_text("use password=hunter2hunter2\n",
                                 encoding="utf-8")
    q = stopped(ruling.question_of_conflict(["SPEC.md:4"], ["- An invoice"],
                                            ""), stops.CONFLICT)
    ask = asked(q, tmp_path)
    assert len(ask["picker"]["question"].split("\n")) == 2, ask
    assert "hunter2" not in json.dumps(ask)


@pytest.mark.parametrize("asks", [
    "should it call api.example.com:8080 or 127.0.0.1:5000?",
    "is the cut-off at 10.30:15 local time?", "does rules.md:2 still hold?",
    "should it bind to http://app.internal:443/x?", "is ../SPEC.md:1 it?"])
def test_a_name_in_the_question_that_is_no_file_there_gets_no_line(tmp_path,
                                                                   asks):
    ask = asked(stopped("NEEDS: " + asks, leads=False), tmp_path)
    assert ask["words"]["say"].split("\n") == [asks, WAITING]


def test_each_changed_test_is_named_whatever_happened_to_it(tmp_path):
    q = stopped(ruling.question_of_test_edits("patcher.md", [
        ("t.py::test_a", "changed"), ("t.py::test_b", "removed")]))
    ask = asked(q, tmp_path)
    assert ask["picker"]["question"].split("\n")[1:] == [
        "changed (t.py::test_a)", "removed (t.py::test_b)"]


def test_no_control_character_and_no_secret_reaches_the_picker(tmp_path):
    key = "sk-ant-api03-" + "a1B2" * 12
    turn = " \x1b[2J" + chr(0x202e)
    leg = tmp_path / "runs" / "f-1"
    leg.mkdir(parents=True)
    (leg / "worker.md").write_text(PAGE, encoding="utf-8")
    (tmp_path / "SPEC.md").write_text(SPEC.replace(
        "amount.", "amount." + turn + key), encoding="utf-8")
    ask = asked(stopped(CONFLICT + turn, stops.CONFLICT), tmp_path)
    said = ask["picker"]["question"]
    assert "also in the spec: " in said and "\\x1b[2J\\u202e" in said
    assert "\x1b" not in said and chr(0x202e) not in said and key not in said
    q = stopped("NEEDS: which?\nOPTIONS:\n- a" + turn + "\n- b", leads=False)
    asking = server.asking_of({"run": "f-1", "place": str(tmp_path)}, q)
    label = asked(q, tmp_path)["picker"]["options"][0]["label"]
    assert label == "a \\x1b[2J\\u202e"
    assert ClaudeCode().answer_of(asking, {"picked": label}) == (
        question.ANSWER, label)


def test_a_long_line_is_cut_and_the_place_of_the_whole_is_named(tmp_path):
    long = "- " + "an invoice is late " * 30 + "end"
    q = stopped(ruling.question_of_conflict(["SPEC.md:4"], [long], SAID),
                stops.CONFLICT)
    said = asked(q, tmp_path)["picker"]["question"].split("\n")
    assert len(said[1]) < 240 and said[1].endswith('..." (SPEC.md:4)')
    assert said[-1] == "cut short above, whole in: agentweft questions f-1"
    assert long in q["text"]


def test_a_cut_line_read_in_the_folder_is_not_said_to_be_in_the_record(
        tmp_path):
    (tmp_path / "SPEC.md").write_text("# s\n" + "the fee " * 60 + "end\n",
                                      encoding="utf-8")
    ask = asked(stopped("NEEDS: does SPEC.md:2 hold?"), tmp_path)
    said = ask["words"]["say"].split("\n")
    assert said[1].endswith('..." (SPEC.md:2)') and len(said) == 3, said


def test_spec_lines_past_the_count_are_named_where_they_are(tmp_path):
    leg = tmp_path / "runs" / "f-1"
    leg.mkdir(parents=True)
    (leg / "worker.md").write_text(PAGE.replace(
        "MUST NOT MISS:", "MUST NOT MISS:\n- SPEC.md:1 - a\n- SPEC.md:3 - b"),
        encoding="utf-8")
    said = asked(stopped(CONFLICT, stops.CONFLICT), tmp_path)["picker"][
        "question"].split("\n")
    assert len(said) == 6 and said[3] == ALSO and "(SPEC.md:1)" in said[4]
    assert said[5] == "the step cites too: SPEC.md:3"


@pytest.mark.parametrize("text, line", [
    ("NEEDS: does SPEC.md:5 hold for an invoice of 0?\nRECOMMEND: yes",
     '"From day 15 the late fee is 2% of the amount." (SPEC.md:5)'),
    ("NEEDS: which day?\nCITES: SPEC.md:4 \"up to 14 days late\"",
     '"up to 14 days late" (SPEC.md:4)'),
    ("NEEDS: which day?\nCITES:\n- SPEC.md:4",
     '"An invoice up to 14 days late carries no late fee." (SPEC.md:4)'),
    ("NEEDS: does decisions.md:3 still hold?",
     '"## ruling: the fee starts on day 1" (decisions.md:3)'),
    ("NEEDS: does SPEC.md:9 still hold?",
     "SPEC.md:9 could not be read: the file has 5 lines"),
    ("NEEDS: which?\nCITES:\n- rules.md:2",
     "rules.md:2 could not be read: there is no such file in the run's"
     " folder"),
    ("NEEDS: which?\nCITES:\n- ../SPEC.md:1",
     "../SPEC.md:1 could not be read: there is no such file in the run's"
     " folder"),
    ("NEEDS: does conf/.env:1 still hold?",
     "conf/.env:1 could not be read: that file may hold a secret")])
def test_a_line_any_question_names_is_there_or_said_unread(tmp_path, text,
                                                           line):
    (tmp_path / "decisions.md").write_text(
        "# decisions\n\n## ruling: the fee starts on day 1\n",
        encoding="utf-8")
    (tmp_path / "conf").mkdir()
    (tmp_path / "conf" / ".env").write_text("KEY=hunter2hunter2\n",
                                            encoding="utf-8")
    ask = asked(stopped(text), tmp_path)
    assert ask["words"]["say"].split("\n")[1] == line
    assert "hunter2" not in json.dumps(ask)


def test_a_start_test_and_a_changed_spec_line_are_there(tmp_path):
    q = stopped(ruling.question_of_start_tests(
        "patcher.md", [("test_billing.py::test_late", "assert 4.0 == 0.0")]),
        stops.CONFLICT)
    assert asked(q, tmp_path)["picker"]["question"].split("\n")[1] == (
        '"assert 4.0 == 0.0" (test_billing.py::test_late)')
    q = stopped(ruling.question_of_spec_lines(
        "worker.md", [("SPEC.md", 4, "- no fee", "- a fee")]),
        runner={"id": ruling.SPEC_LINES, "lines": ["SPEC.md:4"]})
    assert asked(q, tmp_path)["picker"]["question"].split("\n")[1] == (
        'was "- no fee", now "- a fee" (SPEC.md:4)')


def test_words_the_question_already_says_are_not_said_twice(tmp_path):
    text = ('NEEDS: SPEC.md:4 says "An invoice up to 14 days late carries no'
            ' late fee." does it hold?')
    said = asked(stopped(text, leads=False), tmp_path)["words"]["say"]
    assert said.split("\n")[:-1] == [text[len("NEEDS: "):]]


def test_each_part_of_a_question_holds_its_own_line(tmp_path):
    text = ("NEEDS: 1. does SPEC.md:4 hold?\nOPTIONS:\n- yes\n- no\n"
            "NEEDS: 2. does SPEC.md:5 hold?\nOPTIONS:\n- yes\n- no")
    said = [p["question"].split("\n") for p in asked(
        stopped(text, leads=False), tmp_path)["pickers"]]
    assert said == [
        ["1. does SPEC.md:4 hold?",
         '"An invoice up to 14 days late carries no late fee." (SPEC.md:4)'],
        ["2. does SPEC.md:5 hold?",
         '"From day 15 the late fee is 2% of the amount." (SPEC.md:5)']]


def test_a_question_that_cites_many_lines_counts_the_rest(tmp_path):
    text = "NEEDS: which?\nCITES:\n" + "\n".join(
        '- a.md:%d "line %d"' % (n, n) for n in range(1, 8))
    said = asked(stopped(text), tmp_path)["words"]["say"].split("\n")
    assert said[1:6] == ['"line %d" (a.md:%d)' % (n, n) for n in range(1, 5)] \
        + ["and 3 more, in: agentweft questions f-1"]


def test_the_one_line_of_a_waiting_run_holds_the_spec_s_words():
    q = stopped(CONFLICT, stops.CONFLICT)
    line = server.line_of({"run": "f-1", "status": "input_required",
                           "questions": [q]})
    assert line == ("run f-1 waits on the operator: NEEDS: the request"
                    ' contradicts the spec: "An invoice up to 14 days late'
                    ' carries no late fee." (SPEC.md:4). which one holds?')


WAITING = "the run is waiting for it: type it here and press Enter"


def test_after_a_pick_that_needs_words_the_last_line_says_who_waits(tmp_path):
    then = asked(stopped(CONFLICT, stops.CONFLICT), tmp_path)["picker"][
        "then_words"]
    assert then["let the request win"].split("\n") == [
        "type the ruling: what changes, and why",
        'for example: "update SPEC.md. <the new rule>"',
        "the first sentence opens every line of SPEC.md",
        WAITING]
    assert then["keep the spec"].split("\n") == [
        "type how the request is narrowed",
        'for example: "the spec is right: <what is left to do>"',
        WAITING]


@pytest.mark.parametrize("rule", [
    "the fee starts on day 1", "no fee before day 1, and never on a draft"])
def test_each_printed_example_does_what_it_says(tmp_path, rule):
    then = asked(stopped(CONFLICT, stops.CONFLICT), tmp_path)["picker"][
        "then_words"]
    typed = dict((label, re.sub("<.*>", rule, re.search(
        '^for example: "(.*)"$', said, re.M).group(1)))
        for label, said in then.items())
    assert ruling.named_to_change(typed["let the request win"],
                                  ["SPEC.md"]) == {"SPEC.md"}
    assert not ruling.specs_named("request: " + typed["keep the spec"],
                                  CONFLICT)


@pytest.mark.parametrize("answer", [
    "{}", "no fee before day 1. {}", "{} no fee before day 1",
    "the fee starts on day 1; {} that is not a draft"])
def test_the_sentence_the_question_names_opens_the_file_by_its_reader(
        tmp_path, answer):
    leg_of(tmp_path)
    picker = asked(stopped(CONFLICT, stops.CONFLICT), tmp_path)["picker"]
    said = re.search('holds the sentence "(.*)"$', picker["question"]).group(1)
    assert said == ruling.OPENS_FILE.format(file="SPEC.md")
    assert '"' + said + " <" in picker["then_words"]["let the request win"]
    assert ruling.named_to_change("override: " + answer.format(said), [
        "SPEC.md", "docs/a-b.md"]) == {"SPEC.md"}


def test_a_cited_code_file_is_no_spec_file_to_open(tmp_path):
    q = stopped(ruling.question_of_conflict(["billing.py:10"], ["x"], SAID),
                stops.CONFLICT)
    then = asked(q, tmp_path)["picker"]["then_words"]["let the request win"]
    assert then.split("\n") == ["type the ruling: what changes, and why",
                                WAITING]


@pytest.mark.parametrize("text, more", [
    ("NEEDS: which colour?", {}),
    ("spent 40 of max_calls 40", {"cause": stops.BUDGET})])
def test_a_question_asked_in_words_ends_on_the_run_waiting(tmp_path, text,
                                                           more):
    q = question.of_stop({"cause": more.get("cause", stops.PARKED),
                          "step": "b.md", "why": text}, "f-1", role="b",
                         leads=False,
                         question=text if not more else None)
    assert asked(q, tmp_path)["words"]["say"].split("\n")[-1] == WAITING


def test_an_answer_still_maps_back_from_the_picker(tmp_path):
    q = stopped(CONFLICT, stops.CONFLICT)
    asking = server.asking_of({"run": "f-1", "place": str(tmp_path)}, q)
    assert ClaudeCode().answer_of(asking, {
        "picked": "let the request win", "words": "the rule is old"}) == (
        question.OVERRIDE, "the rule is old")

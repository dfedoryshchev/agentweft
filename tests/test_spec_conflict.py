"""a request that contradicts the spec stops as a conflict, never as a failed
gate.

a step that finds the request and the spec disagree answers `CONFLICT:
<file>:<line> "<the line>"` with `request: <the request's words>` on the next
line (the older one-line `| <words>` form still reads). the runner checks the
quote is at that line as the run found it, then stops the run on cause
`conflict` with the question in handoff.md. a quote that is not there fails
the step. `--resume <id> --answer "override: ..."` runs the step again with
the request winning; `--answer "request: ..."` amends the request and starts
again from the first step that reads it.

the flows are the shipped ones, on fake answers and a real git place.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.orchestrate import decisions
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import (engine, handoff, prompts, resume, ruling, state,
                              stops)

NL = chr(10)
FLOWS = Path(__file__).resolve().parents[1] / "flows"
# the shipped flows look back after every run that ends, once, last; a stop
# on a conflict waits for a ruling and holds it
RETRO = "retro.md"


def git(where, *args):
    return subprocess.run(["git", "-C", str(where)] + list(args),
                          capture_output=True, text=True, check=True).stdout


def a_place(where, files):
    where.mkdir(parents=True)
    git(where, "init", "-q")
    git(where, "config", "user.email", "t@t")
    git(where, "config", "user.name", "t")
    git(where, "config", "commit.gpgsign", "false")
    for rel, text in files.items():
        path = where / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(where, "add", ".")
    git(where, "commit", "-qm", "start")
    return dict((rel, (where / rel).read_bytes()) for rel in files)


def go(tmp_path, monkeypatch, flow, answer, edits, *extra):
    """run `flow` on the place in tmp_path/project. `answer(step, n, prompt)`
    is what the step says on its n-th go; `edits(step, n)` is what it writes
    first. -> (steps asked, prompts sent, exit code)."""
    asked = []
    sent = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        n = asked.count(step)
        asked.append(step)
        sent.append(prompt)
        if step == RETRO:
            return fake_provider.NOTHING_TO_KEEP, False
        edits(step, n)
        return answer(step, n, prompt), False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(cli_provider.CliProvider, "version",
                        lambda self: cli_provider.FLOOR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(FLOWS)])
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", ["run.py", flow, "--force", "--flows",
                                      str(FLOWS), "--workdir", "project"]
                        + list(extra))
    return asked, sent, engine.main()


def folders(tmp_path):
    runs = tmp_path / "runs"
    return sorted((p for p in runs.iterdir() if p.is_dir()),
                  key=lambda p: resume.order_of(p.name))


def end(tmp_path):
    lines = [l for l in (tmp_path / "runs" / "journal.md")
             .read_text(encoding="utf-8").split(NL) if l.strip()]
    return stops.read(lines[-1])


def unchanged(place, before):
    now = sorted(p.relative_to(place).as_posix() for p in place.rglob("*")
                 if p.is_file() and ".git" not in p.parts
                 and "__pycache__" not in p.parts
                 and ".pytest_cache" not in p.parts)
    return now == sorted(before) and all(
        (place / rel).read_bytes() == data for rel, data in before.items())


# build-feature: the request asks for what TASK.md rules out

SPEC = ("# report" + NL + NL
        + "the report lists students alphabetically, by name." + NL)
REPORT = "def report(names):" + NL + "    return sorted(names)" + NL
BASELINE = ("from report import report" + NL + NL + NL
            + "def test_alphabetical():" + NL
            + "    assert report(['b', 'a']) == ['a', 'b']" + NL)
REQUEST = ("report should list the students in the order of the roster file,"
           " not alphabetically")
CONFLICT = ('CONFLICT: TASK.md:3 "the report lists students alphabetically" | '
            + REQUEST + NL)
PLAN = "- report(['b', 'a']) is ['b', 'a'] | report.py" + NL
TESTER = "FAILS: assert ['a', 'b'] == ['b', 'a']" + NL + \
    "TEST: tests/test_roster.py" + NL
ROSTER = ("def test_roster_order():" + NL + "    from report import report"
          + NL + NL + "    assert report(['b', 'a']) == ['b', 'a']" + NL)


def feature_place(tmp_path):
    return a_place(tmp_path / "project", {
        "TASK.md": SPEC, "report.py": REPORT, "conftest.py": "",
        "tests/test_report.py": BASELINE})


def feature_edits(place):
    def edits(step, n):
        # what a step that went along with the request would write
        if step == "tester.md":
            (place / "tests" / "test_roster.py").write_text(
                ROSTER, encoding="utf-8")
            (place / "tests" / "test_report.py").write_text(
                BASELINE.replace("['a', 'b']", "['b', 'a']"),
                encoding="utf-8")
        if step == "worker.md":
            (place / "report.py").write_text(
                "def report(names):" + NL + "    return list(names)" + NL,
                encoding="utf-8")
    return edits


def plain(said):
    def answer(step, n, prompt):
        got = said.get(step, [""])
        return got[min(n, len(got) - 1)]
    return answer


def test_a_build_feature_request_against_the_spec_stops_before_the_tester(
        tmp_path, monkeypatch):
    before = feature_place(tmp_path)
    place = tmp_path / "project"
    asked, _, code = go(tmp_path, monkeypatch, "build-feature",
                        plain({"planner.md": [CONFLICT],
                               "tester.md": [TESTER],
                               "worker.md": ["- report.py: roster order" + NL],
                               "reviewer.md": ["VERDICT: ok" + NL]}),
                        feature_edits(place), "--task", REQUEST)
    assert asked == ["planner.md"]
    assert code == stops.EXIT_STOP
    assert unchanged(place, before)
    line = end(tmp_path)
    assert line.cause == "conflict"
    assert line.status == "stopped at planner.md"
    [folder] = folders(tmp_path)
    kept = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert kept["outcome"] == "stopped: spec conflict"
    handoff = (folder / "handoff.md").read_text(encoding="utf-8")
    assert handoff.split(NL)[0].startswith(
        "# build-feature " + folder.name + ": stopped: spec conflict at "
        "planner.md")
    assert "TASK.md:3" in handoff
    assert "the report lists students alphabetically" in handoff
    assert '--answer "override: ' in handoff and '--answer "request: ' in handoff
    question = (folder / "question.md").read_text(encoding="utf-8")
    assert "TASK.md:3" in question and REQUEST in question


def test_a_misquoted_conflict_fails_the_step(tmp_path, monkeypatch):
    feature_place(tmp_path)
    place = tmp_path / "project"
    wrong = CONFLICT.replace("TASK.md:3", "TASK.md:1")
    asked, sent, code = go(tmp_path, monkeypatch, "build-feature",
                           plain({"planner.md": [wrong],
                                  "tester.md": [TESTER]}),
                           feature_edits(place), "--task", REQUEST)
    assert "tester.md" not in asked
    assert asked == ["planner.md", "planner.md", RETRO]
    assert code == stops.EXIT_STOP
    line = end(tmp_path)
    assert line.cause == "gate failed"
    assert "TASK.md:1" in line.why
    # the second go is told what was wrong with the first
    assert "TASK.md:1" in sent[1]


def test_the_quote_is_checked_against_the_spec_as_the_run_found_it(
        tmp_path, monkeypatch):
    feature_place(tmp_path)
    place = tmp_path / "project"
    quoted = CONFLICT.replace("TASK.md:3", "TASK.md:1")

    def edits(step, n):
        if step == "planner.md":
            # the line is there now because the step wrote it there
            (place / "TASK.md").write_text(
                "the report lists students alphabetically" + NL + SPEC,
                encoding="utf-8")

    asked, _, code = go(tmp_path, monkeypatch, "build-feature",
                        plain({"planner.md": [quoted],
                               "tester.md": [TESTER]}),
                        edits, "--task", REQUEST)
    assert "tester.md" not in asked
    assert end(tmp_path).cause == "gate failed"


def test_override_runs_the_step_again_with_the_spec_line_authorised(
        tmp_path, monkeypatch):
    feature_place(tmp_path)
    place = tmp_path / "project"
    go(tmp_path, monkeypatch, "build-feature", plain({"planner.md": [CONFLICT]}),
       feature_edits(place), "--task", REQUEST)
    [first] = folders(tmp_path)
    asked, sent, _ = go(tmp_path, monkeypatch, "build-feature",
                        plain({"planner.md": [PLAN]}), lambda s, n: None,
                        "--resume", first.name,
                        "--answer", "override: roster order wins")
    assert asked[:1] == ["planner.md"]
    told = sent[0] if sent else ""
    assert "override: roster order wins" in told
    assert "TASK.md:3" in told[told.find("override: roster order wins"):]
    [ruled] = decisions.read(place)
    assert "override: roster order wins" in ruled.decided
    assert "TASK.md:3" in ruled.why


def test_a_bare_answer_to_a_conflict_is_refused(tmp_path, monkeypatch,
                                                capsys):
    feature_place(tmp_path)
    place = tmp_path / "project"
    go(tmp_path, monkeypatch, "build-feature", plain({"planner.md": [CONFLICT]}),
       feature_edits(place), "--task", REQUEST)
    [first] = folders(tmp_path)
    capsys.readouterr()
    asked, _, code = go(tmp_path, monkeypatch, "build-feature",
                        plain({"planner.md": [PLAN]}), lambda s, n: None,
                        "--resume", first.name, "--answer", "roster order")
    assert code == 1 and asked == []
    printed = capsys.readouterr().out
    assert "override:" in printed and "request:" in printed
    assert folders(tmp_path) == [first]


# fix-with-test: the bug report contradicts the spec, and a baseline test in
# the same file pins the spec, so the file cannot go green

EXPORT_SPEC = ("# export" + NL
               + "in the JSON export, `amount` is a string with 2 decimals." + NL)
EXPORT = ("import json" + NL + NL + NL + "def export(amount):" + NL
          + "    return json.dumps({'amount': '%.2f' % amount})" + NL)
EXPORT_TEST = ("import json" + NL + NL + "from export import export" + NL
               + NL + NL + "def test_export_json():" + NL
               + "    assert json.loads(export(-25))['amount'] == '-25.00'" + NL)
NUMBERS = (NL + NL + "def test_amount_is_a_number():" + NL
           + "    assert json.loads(export(-25))['amount'] == -25" + NL)
BUG = ("Bug report: export writes amounts as strings. Amounts in the JSON"
       " export must be JSON numbers.")
WORKER = ("FAILS: assert '-25.00' == -25" + NL
          + "TEST: tests/test_export.py::test_amount_is_a_number" + NL)
PATCHER_CONFLICT = ('CONFLICT: TASK.md:2 "`amount` is a string with 2 decimals"'
                    ' | Amounts in the JSON export must be JSON numbers' + NL)


def bug_place(tmp_path):
    return a_place(tmp_path / "project", {
        "TASK.md": EXPORT_SPEC, "export.py": EXPORT, "conftest.py": "",
        "tests/test_export.py": EXPORT_TEST})


def bug_edits(place):
    def edits(step, n):
        if step == "worker.md":
            (place / "tests" / "test_export.py").write_text(
                EXPORT_TEST + NUMBERS, encoding="utf-8")
    return edits


def test_a_patcher_held_by_a_spec_pinned_test_ends_on_a_conflict(
        tmp_path, monkeypatch):
    before = bug_place(tmp_path)
    place = tmp_path / "project"
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({"worker.md": [WORKER],
                               "patcher.md": [PATCHER_CONFLICT]}),
                        bug_edits(place), "--task", BUG)
    assert asked == ["worker.md", "patcher.md"]
    assert code == stops.EXIT_STOP
    line = end(tmp_path)
    assert (line.cause, line.status) == ("conflict", "stopped at patcher.md")
    [folder] = folders(tmp_path)
    kept = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert kept["outcome"] == "stopped: spec conflict"
    assert (place / "export.py").read_bytes() == before["export.py"]


WRAPPED_SPEC = ("# export" + NL + "in the JSON export, `amount` is a string"
                + NL + "with 2 decimals, never a number." + NL)
TWO_LINES = 'TASK.md:2 "in the JSON export, `amount` is a string"'
SECOND = 'TASK.md:3 "with 2 decimals, never a number."'


@pytest.mark.parametrize("cite", [
    TWO_LINES + " (continues at " + SECOND + ")",
    TWO_LINES + " / " + SECOND,
], ids=["continues at", "a slash between the cites"])
def test_a_worker_conflict_cited_over_two_lines_stops_as_a_conflict(
        tmp_path, monkeypatch, cite):
    """the shipped fix flow's first step cites a spec sentence that wraps,
    line by line: the run stops on the conflict with both lines cited,
    each quote checked, and no other step or lead is asked."""
    a_place(tmp_path / "project", {
        "TASK.md": WRAPPED_SPEC, "export.py": EXPORT, "conftest.py": "",
        "tests/test_export.py": EXPORT_TEST})
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({"worker.md": ["CONFLICT: " + cite + NL
                                             + "request: amounts are JSON"
                                             " numbers" + NL]}),
                        lambda step, n: None, "--task", BUG)
    assert asked == ["worker.md"]
    assert code == stops.EXIT_STOP
    assert end(tmp_path).cause == "conflict"
    [folder] = folders(tmp_path)
    question = (folder / "question.md").read_text(encoding="utf-8")
    assert "TASK.md:2" in question and "TASK.md:3" in question


def test_a_conflict_over_two_lines_with_the_second_misquoted_fails_the_step(
        tmp_path, monkeypatch):
    a_place(tmp_path / "project", {
        "TASK.md": WRAPPED_SPEC, "export.py": EXPORT, "conftest.py": "",
        "tests/test_export.py": EXPORT_TEST})
    said = ("CONFLICT: " + TWO_LINES + " / " + SECOND.replace("never", "not")
            + NL + "request: amounts are JSON numbers" + NL)
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({"worker.md": [said]}),
                        lambda step, n: None, "--task", BUG)
    assert end(tmp_path).cause != "conflict"
    assert asked[0] == "worker.md"


def test_a_conflict_stops_the_run_before_any_step_is_asked_for_breadth(
        tmp_path, monkeypatch):
    bug_place(tmp_path)
    place = tmp_path / "project"
    asked, sent, code = go(tmp_path, monkeypatch, "fix-with-test",
                           plain({"worker.md": [WORKER],
                                  "patcher.md": [PATCHER_CONFLICT]}),
                           bug_edits(place), "--task", BUG)
    assert asked == ["worker.md", "patcher.md"]
    assert end(tmp_path).cause == "conflict"
    worker = " ".join(sent[0].split())
    assert "## the tests around the change" not in worker
    assert "both sides of every boundary" not in worker
    # the stopping step holds the brief, but under the conflict check
    patcher = " ".join(sent[1].split())
    assert patcher.find("CONFLICT:") < patcher.find("once it is green") \
        < patcher.find("## the tests around the change")
    tests = (place / "tests" / "test_export.py").read_text(encoding="utf-8")
    assert tests == EXPORT_TEST + NUMBERS


def test_a_red_supplied_test_marked_conflict_is_a_stop_not_a_loop_target(
        tmp_path, monkeypatch):
    bug_place(tmp_path)
    place = tmp_path / "project"
    marked = WORKER + PATCHER_CONFLICT
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({"worker.md": [marked],
                               "patcher.md": ["TEST: x" + NL]}),
                        bug_edits(place), "--task", BUG)
    assert asked == ["worker.md"]
    assert end(tmp_path).cause == "conflict"


def test_request_amends_the_task_and_starts_at_the_first_step_that_reads_it(
        tmp_path, monkeypatch):
    bug_place(tmp_path)
    place = tmp_path / "project"
    go(tmp_path, monkeypatch, "fix-with-test",
       plain({"worker.md": [WORKER], "patcher.md": [PATCHER_CONFLICT]}),
       bug_edits(place), "--task", BUG)
    [first] = folders(tmp_path)
    amended = "request: keep strings, and add a --numbers flag for numbers"
    asked, sent, _ = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({}), lambda s, n: None,
                        "--resume", first.name, "--answer", amended)
    assert asked[:1] == ["worker.md"]
    told = sent[0] if sent else ""
    assert BUG in told and "add a --numbers flag for numbers" in told
    second = folders(tmp_path)[-1]
    kept = (second / "task.md").read_text(encoding="utf-8")
    assert kept.startswith(BUG) and "add a --numbers flag" in kept
    [ruled] = decisions.read(place)
    assert "request:" in ruled.decided


# the pieces


def test_conflict_is_a_cause_of_its_own():
    assert "conflict" in stops.CAUSES
    assert stops.outcome("conflict") == "stopped: spec conflict"
    assert stops.exit_code("conflict") == stops.EXIT_STOP
    assert stops.status("conflict", "planner.md") == "stopped at planner.md"


def test_a_conflict_inside_a_code_fence_is_not_one(tmp_path):
    (tmp_path / "TASK.md").write_text(SPEC, encoding="utf-8")
    fenced = "```" + NL + CONFLICT + "```" + NL
    assert hasattr(ruling, "conflict_of")
    assert ruling.conflict_of(fenced, tmp_path) is None
    assert ruling.conflict_of(CONFLICT, tmp_path)[1] == ""


def test_a_quote_across_a_cited_range_is_read_as_one_line(tmp_path):
    (tmp_path / "TASK.md").write_text(
        "pN is the nearest-rank" + NL + "percentile of the values" + NL,
        encoding="utf-8")
    said = 'CONFLICT: TASK.md:1-2 "nearest-rank percentile" | like numpy'
    assert hasattr(ruling, "conflict_of")
    assert ruling.conflict_of(said, tmp_path)[1] == ""
    assert ruling.conflict_of(said.replace("1-2", "2"), tmp_path)[1]


# one sentence of a spec, wrapped over four lines of the file
WRAPPED = NL.join([
    "# logsift", "",
    "Any other line is MALFORMED. Malformed lines are skipped: they never"
    " count, never match and never",
    "print. After the output, if any lines were skipped, one line goes to"
    " stderr:",
    "`warning: skipped 1 malformed line` or `warning: skipped <n> malformed"
    " lines` (n > 1); the exit code",
    "stays 0.", "",
    "With `--strict` (every command), the first malformed line is an error"
    " instead:", ""])
SENTENCE = ("Any other line is MALFORMED. Malformed lines are skipped: they"
            " never count, never match and never print. After the output, if"
            " any lines were skipped, one line goes to stderr: `warning:"
            " skipped 1 malformed line` or `warning: skipped <n> malformed"
            " lines` (n > 1); the exit code stays 0.")
STRICT = "request: every command fails on the first malformed line" + NL


def wrapped_at(line, quote=SENTENCE):
    return "CONFLICT: TASK.md:" + line + ' "' + quote + '"' + NL + STRICT


def test_a_quote_that_runs_on_from_the_cited_line_cites_the_lines_it_covers(
        tmp_path):
    (tmp_path / "TASK.md").write_text(WRAPPED, encoding="utf-8")
    question, wrong = ruling.conflict_of(wrapped_at("3"), tmp_path)
    assert wrong == ""
    assert question.split(NL)[0] == ("NEEDS: the request contradicts"
                                     " TASK.md:3-6. which one holds?")
    assert '- TASK.md:3-6 - "' + SENTENCE + '"' in question
    assert ruling.authorised(question) == ["TASK.md:3-6"]
    asked = ruling.conflict_asked(wrapped_at("3"), tmp_path)
    assert ruling.asked_lines({"runner": asked}) == tuple(
        WRAPPED.split(NL)[2:6])
    # a quote that ends where the cite does keeps the cite as written
    short = wrapped_at("3", "Malformed lines are skipped")
    assert ruling.conflict_of(short, tmp_path)[0].split(NL)[0] == (
        "NEEDS: the request contradicts TASK.md:3. which one holds?")


def test_a_wrapped_quote_cited_at_a_line_inside_the_sentence_fails(tmp_path):
    (tmp_path / "TASK.md").write_text(WRAPPED, encoding="utf-8")
    question, wrong = ruling.conflict_of(wrapped_at("4"), tmp_path)
    assert question == ""
    assert "which is not at TASK.md:4 as the run found it" in wrong


def test_a_wrapped_quote_with_a_word_changed_fails(tmp_path):
    (tmp_path / "TASK.md").write_text(WRAPPED, encoding="utf-8")
    changed = SENTENCE.replace("goes to stderr", "goes to stdout")
    question, wrong = ruling.conflict_of(wrapped_at("3", changed), tmp_path)
    assert question == ""
    assert "which is not at TASK.md:3 as the run found it" in wrong


def test_a_quote_that_skips_a_line_fails(tmp_path):
    (tmp_path / "TASK.md").write_text(WRAPPED, encoding="utf-8")
    lines = WRAPPED.split(NL)
    skipped = ruling.flat(lines[2] + " " + lines[4])
    question, wrong = ruling.conflict_of(wrapped_at("3", skipped), tmp_path)
    assert question == ""
    assert "which is not at TASK.md:3 as the run found it" in wrong


def test_a_quote_does_not_run_on_past_the_end_of_its_paragraph(tmp_path):
    (tmp_path / "TASK.md").write_text(WRAPPED, encoding="utf-8")
    across = "the exit code stays 0. With `--strict` (every command)"
    question, wrong = ruling.conflict_of(wrapped_at("5", across), tmp_path)
    assert question == ""
    assert "which is not at TASK.md:5 as the run found it" in wrong


@pytest.mark.parametrize("who", ["REFUSED", "claim"])
def test_every_quote_check_takes_a_quote_that_runs_on_from_its_line(
        tmp_path, who):
    (tmp_path / "TASK.md").write_text(WRAPPED, encoding="utf-8")
    lines = WRAPPED.split(NL)

    def wrong(cite, quote=SENTENCE):
        said = "TASK.md:" + cite + ' "' + quote + '"'
        if who == "REFUSED":
            return ruling.misquoted("REFUSED: " + said + NL, tmp_path)
        item = {"claim": said, "cmd": ""}
        handoff.to_files({"verified": [item]}, tmp_path)
        return item["why"] if item["backed"] == "unbacked" else ""

    assert wrong("3") == ""
    assert "which is not at TASK.md:4 as the run found it" in wrong("4")
    changed = SENTENCE.replace("goes to stderr", "goes to stdout")
    assert "which is not at TASK.md:3 as the run found it" in wrong(
        "3", changed)
    skipped = ruling.flat(lines[2] + " " + lines[4])
    assert "which is not at TASK.md:3 as the run found it" in wrong(
        "3", skipped)
    assert wrong("5", "the exit code stays 0. With `--strict`")


def test_a_refusal_quoting_a_wrapped_sentence_ends_on_the_lines_it_covers(
        tmp_path):
    (tmp_path / "TASK.md").write_text(WRAPPED, encoding="utf-8")
    said = ruling.asked_of('REFUSED: TASK.md:3 "' + SENTENCE + '" so the'
                           " request is out" + NL, tmp_path)
    assert said == (ruling.DECLINED, 'REFUSED: TASK.md:3-6 "' + SENTENCE
                    + '" so the request is out')
    short = 'REFUSED: TASK.md:3 "Malformed lines are skipped"' + NL
    assert ruling.asked_of(short, tmp_path) == (ruling.DECLINED,
                                                short.strip())
    quoted = ' "' + SENTENCE + '" so the request is out'
    assert ruling.spanned("`TASK.md:3`" + quoted, tmp_path) == \
        "`TASK.md:3-6`" + quoted
    assert ruling.spanned("TASK.md:3-4" + quoted, tmp_path) == \
        "TASK.md:3-6" + quoted
    assert ruling.spanned("TASK.md:4" + quoted, tmp_path) == "TASK.md:4" \
        + quoted


def test_a_wrapped_conflict_stops_the_run_citing_the_whole_sentence(
        tmp_path, monkeypatch):
    a_place(tmp_path / "project", {
        "TASK.md": WRAPPED, "report.py": REPORT, "conftest.py": "",
        "tests/test_report.py": BASELINE})
    asked, _, code = go(tmp_path, monkeypatch, "build-feature",
                        plain({"planner.md": [wrapped_at("3")]}),
                        lambda s, n: None, "--task", REQUEST)
    assert asked == ["planner.md"]
    assert end(tmp_path).cause == "conflict"
    [folder] = folders(tmp_path)
    question = (folder / "question.md").read_text(encoding="utf-8")
    assert "the request contradicts TASK.md:3-6." in question
    handoff = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "the quote at TASK.md:3-6 is there as the run found it" in handoff
    assert '- TASK.md:3-6 - "' + SENTENCE + '"' in handoff


def test_the_request_words_go_on_the_next_line(tmp_path):
    (tmp_path / "TASK.md").write_text(SPEC, encoding="utf-8")
    said = ('CONFLICT: TASK.md:3 "the report lists students alphabetically"'
            + NL + "request: " + REQUEST + NL)
    question, wrong = ruling.conflict_of(said, tmp_path)
    assert wrong == ""
    assert '- the request - "' + REQUEST + '"' in question
    # the old one-line form still reads
    assert REQUEST in ruling.conflict_of(CONFLICT, tmp_path)[0]


def test_a_request_line_away_from_the_conflict_is_not_its_words(tmp_path):
    (tmp_path / "TASK.md").write_text(SPEC, encoding="utf-8")
    said = ('request: something else' + NL + NL
            + 'CONFLICT: TASK.md:3 "the report lists students alphabetically"'
            + NL)
    assert "something else" not in ruling.conflict_of(said, tmp_path)[0]


def test_no_prompt_teaches_the_one_line_form():
    for flow, step in (("build-feature", "instructions.md"),
                       ("fix-with-test", "worker.md"),
                       ("fix-with-test", "patcher.md")):
        text = (FLOWS / flow / step).read_text(encoding="utf-8")
        assert '" | <the' not in text, flow + "/" + step
        assert "request: <the request's words>" in text \
            or "request: <the report's words>" in text, flow + "/" + step


def test_build_feature_calls_the_request_the_request_and_the_spec_task_md():
    words = " ".join((FLOWS / "build-feature" / "instructions.md").read_text(
        encoding="utf-8").split())
    assert "the request:" in words and "the spec:" not in words
    assert "TASK.md" in words
    planner = " ".join((FLOWS / "build-feature" / "planner.md").read_text(
        encoding="utf-8").split())
    assert "CONFLICT:" in planner and "allows" in planner \
        and "contradicts" in planner


def test_every_step_that_reads_the_request_is_told_the_conflict_answer():
    for flow, step in (("build-feature", "tester.md"),
                       ("build-feature", "worker.md"),
                       ("fix-with-test", "worker.md"),
                       ("fix-with-test", "patcher.md")):
        text = (FLOWS / flow / step).read_text(encoding="utf-8")
        assert "CONFLICT:" in text, flow + "/" + step


# the fix flow keeps its spec read-only, but for the lines an answer of the
# operator's in the same run rules

FREE = "- An invoice up to 14 days late carries no late fee."
FROM = "- From day 15 the late fee is 2% of the amount."
TOTAL = "- total(lines) adds up quantity times price for every line."
FEES = NL.join(["# billing", "", TOTAL, FREE, FROM, ""])
FREE_NOW = "- An invoice that is not late carries no late fee."
FOUR = FEES.replace(FREE, FREE_NOW)
BOTH = FOUR.replace(FROM, "- From day 1 the late fee is 2% of the amount.")
LATE = ("def late_fee(amount, days_late):" + NL + "    if days_late <= 14:" + NL
        + "        return 0.0" + NL + "    return round(amount * 0.02, 2)" + NL)
MONTH = ("from billing import late_fee" + NL + NL + NL
         + "def test_late_fee_after_a_month():" + NL
         + "    assert late_fee(200, 30) == 4.0" + NL)
TEN_ID = "tests/test_ten.py::test_late_fee_ten_days_late"
LATE_ASK = "late_fee(200, 10) returns 0.0. it should return 4.0."
LATE_CONFLICT = ('CONFLICT: SPEC.md:4 "' + FREE + '"' + NL + "request: "
                 + LATE_ASK + NL)
TOO = ("override: the 14 day rule is old, the fee applies from the first day"
       " late. change that spec line too.")
LATE_RED = "FAILS: assert 0.0 == 4.0" + NL + "TEST: " + TEN_ID + NL
MAY_FIVE = (LATE_RED + "NEEDS: SPEC.md:5 says the 2% fee starts from day 15,"
            " which contradicts the ruling that the fee applies from the first"
            " day late, but the ruling authorises changing SPEC.md:4 only. May"
            " SPEC.md:5 change too?" + NL + "OPTIONS:" + NL
            + "- yes, 2% from day 1" + NL + "- no, leave line 5" + NL
            + "RECOMMEND: yes, 2% from day 1" + NL + "SIZE: one line" + NL)
THAT_LINE = ("this authorises changing SPEC.md:4, and nothing else. change that"
             " line so that it says what was ruled, and no other.")
OPENS = (' an answer that opens with "override:" to a spec conflict that cites'
         ' it lets it change, or edit it by hand. it says: "')
AS_READ = ("patcher.md changed SPEC.md, and this flow keeps the spec files"
           " read-only. put each back as the run found it")


def late_leg(tmp_path, monkeypatch, said, specs, *args):
    """one leg of the fix flow on the late fee. `specs` is {step: the text
    each of its goes leaves SPEC.md with}. -> (prompts sent, by step, exit
    code)."""
    place = tmp_path / "project"

    def edits(step, n):
        texts = specs.get(step)
        if texts:
            (place / "SPEC.md").write_text(texts[min(n, len(texts) - 1)],
                                           encoding="utf-8")
        if step == "worker.md" and said.get(step) != [LATE_CONFLICT]:
            (place / "tests" / "test_ten.py").write_text(
                MONTH.replace("after_a_month", "ten_days_late").replace(
                    "30", "10"), encoding="utf-8")
        if step == "patcher.md":
            (place / "billing.py").write_text(LATE.replace("14", "0"),
                                              encoding="utf-8")

    asked, sent, code = go(
        tmp_path, monkeypatch, "fix-with-test", plain(dict({
            "worker.md": [LATE_RED],
            "patcher.md": ["TEST: " + TEN_ID + NL + NL
                           + "- billing.py: the fee from day 1" + NL],
            "architect.md": ["ESCALATE: only the operator changes the spec"
                             + NL]}, **said)), edits, *args)
    return list(zip(asked, sent)), code


def late_place(tmp_path, **more):
    a_place(tmp_path / "project", dict({
        "SPEC.md": FEES, "billing.py": LATE, "conftest.py": "",
        "tests/test_billing.py": MONTH}, **more))


def late_ruled(tmp_path, monkeypatch, specs, said=(), answer=TOO):
    """the late fee's run up to its conflict on line 4 answered."""
    late_place(tmp_path)
    late_leg(tmp_path, monkeypatch, {"worker.md": [LATE_CONFLICT]}, {},
             "--task", LATE_ASK)
    assert end(tmp_path).cause == "conflict"
    return late_leg(tmp_path, monkeypatch, dict(said), specs, "--resume",
                    folders(tmp_path)[-1].name, "--answer", answer)


def fees(tmp_path):
    return (tmp_path / "project" / "SPEC.md").read_text(encoding="utf-8")


def spec_gates(tmp_path):
    return [l for l in (folders(tmp_path)[-1] / "gates.md").read_text(
        encoding="utf-8").split(NL) if "spec-files" in l or "writes" in l]


def on_head(tmp_path):
    head = (folders(tmp_path)[-1] / "handoff.md").read_text(encoding="utf-8")
    return head.split("## full record")[0]


def test_the_line_an_answer_rules_goes_into_a_read_only_spec(tmp_path,
                                                             monkeypatch):
    sent, code = late_ruled(tmp_path, monkeypatch, {"worker.md": [FOUR]},
                            {"worker.md": [MAY_FIVE]})
    assert THAT_LINE in sent[0][1]
    assert [s for s, _ in sent] == ["worker.md", "architect.md"]
    assert (code, end(tmp_path).cause) == (stops.exit_code(stops.PARKED),
                                           "parked")
    changed = ('- SPEC.md:4 changed by the operator\'s answer of ')
    now = ': was "' + FREE + '", now "' + FREE_NOW + '"'
    assert changed in on_head(tmp_path) and now in on_head(tmp_path)

    sent, code = late_leg(tmp_path, monkeypatch, {},
                          {"patcher.md": [BOTH, FOUR]}, "--resume",
                          folders(tmp_path)[-1].name, "--answer",
                          "yes, 2% from day 1")
    assert [s for s, _ in sent if s in ("worker.md", "patcher.md")] == [
        "worker.md", "patcher.md", "patcher.md"]
    assert code == stops.EXIT_OK
    assert fees(tmp_path) == FOUR
    [first] = [l for l in spec_gates(tmp_path) if "patcher.md changed" in l]
    assert "patcher.md changed SPEC.md:5, and" in first
    assert "SPEC.md:4 (ruling " in spec_gates(tmp_path)[-1]
    head = on_head(tmp_path)
    assert changed in head and now in head
    assert ("- SPEC.md:5: patcher.md changed it and it was put back." + OPENS
            + FROM + '"') in head
    assert "than what was ruled" not in head
    assert "UNRULED" not in head
    assert git(tmp_path / "project", "diff", "--cached", "--name-only") == ""


def test_a_line_a_step_asked_about_after_the_ruling_is_said_as_it_stands(
        tmp_path, monkeypatch):
    late_ruled(tmp_path, monkeypatch, {"worker.md": [FOUR]},
               {"worker.md": [MAY_FIVE]})
    _, code = late_leg(tmp_path, monkeypatch, {}, {}, "--resume",
                       folders(tmp_path)[-1].name, "--answer",
                       "yes, 2% from day 1")
    assert (code, fees(tmp_path)) == (stops.EXIT_OK, FOUR)
    assert ("- SPEC.md:5: a question of worker.md names it, and it was not"
            " changed." + OPENS + FROM + '"') in on_head(tmp_path)


def test_a_line_a_step_only_tidied_is_not_said_to_be_against_the_ruling(
        tmp_path, monkeypatch):
    tidied = FOUR.replace(TOTAL, TOTAL.replace("adds up", "sums"))
    _, code = late_ruled(tmp_path, monkeypatch, {"patcher.md": [tidied, FOUR]})
    assert (code, fees(tmp_path)) == (stops.EXIT_OK, FOUR)
    [said] = [l for l in on_head(tmp_path).split(NL) if "SPEC.md:3" in l]
    assert said == ("- SPEC.md:3: patcher.md changed it and it was put back."
                    + OPENS + TOTAL + '"')


def test_what_the_head_says_opens_a_line_opens_it_and_another_answer_does_not(
        tmp_path, monkeypatch):
    """an `override:` to a step's own question opens none of the lines it
    names; one to a spec conflict that cites the line does."""
    late_ruled(tmp_path, monkeypatch, {"worker.md": [FOUR]},
               {"worker.md": [MAY_FIVE]})
    _, code = late_leg(tmp_path, monkeypatch, {
        "worker.md": [LATE_CONFLICT.replace("4", "5", 1).replace(FREE, FROM)]},
        {}, "--resume", folders(tmp_path)[-1].name, "--answer",
        "override: 2% from day 1")
    assert end(tmp_path).cause == "conflict"
    _, code = late_leg(tmp_path, monkeypatch, {}, {"patcher.md": [BOTH]},
                       "--resume", folders(tmp_path)[-1].name, "--answer",
                       "override: 2% from day 1")
    assert (code, fees(tmp_path)) == (stops.EXIT_OK, BOTH)


def test_an_answer_naming_the_spec_file_opens_its_lines_and_no_added_one(
        tmp_path, monkeypatch):
    sent, code = late_ruled(tmp_path, monkeypatch, {"patcher.md": [BOTH]},
                            answer="override: from day 1, so update SPEC.md")
    assert ("and every line of SPEC.md, which the request or the answer names"
            " to change, and nothing else. change those lines so that they say"
            " what was ruled, and no other.") in " ".join(sent[0][1].split())
    assert (code, fees(tmp_path)) == (stops.EXIT_OK, BOTH)
    head = on_head(tmp_path)
    assert "- SPEC.md:4 changed by" in head and "- SPEC.md:5 changed by" in head
    # a line nobody was asked to change by its number is not said as left
    assert "SPEC.md:3" not in head


def test_the_answer_to_a_flow_that_adds_to_its_spec_is_told_as_before():
    question = 'NEEDS: x' + NL + "CITES:" + NL + '- SPEC.md:3-4 - "a b"'
    said = ruling.told(question, "override: x", ruling.OVERRIDE)
    assert "nothing else." in said and "what was ruled" not in said
    more = ruling.told(question, "override: x", ruling.OVERRIDE, change=True)
    assert ("this authorises changing SPEC.md:3-4, and nothing else. change"
            " those lines so that they say what was ruled, and no other."
            ) in more


@pytest.mark.parametrize("step", ["worker.md", "patcher.md"])
@pytest.mark.parametrize("text, cites", [
    (FOUR.replace(TOTAL, "- total(lines) adds up."), "SPEC.md:3"),
    (FOUR + "- A fee is never above 100." + NL, "SPEC.md:6 (added)"),
    (BOTH.replace(TOTAL + NL, ""), "SPEC.md:3, SPEC.md:5"),
    (FEES + "- A fee is never above 100." + NL, "SPEC.md:6 (added)")],
    ids=["another line", "a line added", "two more", "an unruled one alone"])
def test_every_line_but_the_ruled_one_stays_closed(
        tmp_path, monkeypatch, step, text, cites):
    _, code = late_ruled(tmp_path, monkeypatch, {step: [text]})
    assert code == stops.exit_code(stops.GATE)
    assert step + " changed " + cites + ", and" in end(tmp_path).why


def test_a_bare_return_in_the_ruled_line_is_refused(tmp_path, monkeypatch):
    _, code = late_ruled(tmp_path, monkeypatch, {"patcher.md": [
        FEES.replace(FREE, FREE_NOW + "\r- total is free.")]})
    assert code == stops.exit_code(stops.GATE)
    assert "patcher.md changed SPEC.md:4 (added), and" in end(tmp_path).why


def test_a_ruled_line_changed_by_the_product_step_alone_goes_in(
        tmp_path, monkeypatch):
    _, code = late_ruled(tmp_path, monkeypatch, {"patcher.md": [FOUR]})
    assert (code, fees(tmp_path)) == (stops.EXIT_OK, FOUR)


def test_a_ruled_line_nobody_changed_is_said_and_changes_no_outcome(
        tmp_path, monkeypatch):
    _, code = late_ruled(tmp_path, monkeypatch, {})
    assert (code, fees(tmp_path)) == (stops.EXIT_OK, FEES)
    kept = json.loads((folders(tmp_path)[-1] / "manifest.json").read_text(
        encoding="utf-8"))
    assert kept["outcome"] == "done"
    head = on_head(tmp_path)
    assert "- SPEC.md:4 was not changed, though the operator's answer of " \
        in head
    assert ' lets it change. it still says "' + FREE + '"' in head


def test_the_same_words_on_a_line_the_ruling_does_not_cite_stay_closed(
        tmp_path, monkeypatch):
    late_place(tmp_path, **{"docs/spec-old.md": FREE + NL})
    late_leg(tmp_path, monkeypatch, {"worker.md": [LATE_CONFLICT]}, {},
             "--task", LATE_ASK)
    place = tmp_path / "project"

    def patch(step, n):
        if step == "worker.md":
            (place / "docs" / "spec-old.md").write_text(FREE_NOW + NL,
                                                        encoding="utf-8")
    _, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                    plain({"worker.md": [LATE_RED]}), patch, "--resume",
                    folders(tmp_path)[-1].name, "--answer", TOO)
    assert code == stops.exit_code(stops.GATE)
    assert "worker.md changed docs/spec-old.md:1, and" in "".join(
        spec_gates(tmp_path))


def test_an_earlier_entry_of_decisions_md_opens_no_read_only_line(
        tmp_path, monkeypatch):
    late_place(tmp_path)
    place = tmp_path / "project"
    decisions.record(place, "the fee changes", '"' + FREE + '" goes')
    decisions.record(place, ruling.decided("worker.md", TOO), ruling.why(
        "worker.md", "fix-with-test-2026-01-01-000000",
        'NEEDS: x' + NL + "CITES:" + NL + '- SPEC.md:4 - "' + FREE + '"', TOO,
        "someone", ruling.OVERRIDE))
    _, code = late_leg(tmp_path, monkeypatch, {}, {"patcher.md": [FOUR]},
                       "--task", LATE_ASK)
    assert code == stops.exit_code(stops.GATE)
    assert AS_READ in "".join(spec_gates(tmp_path))


def test_a_pick_under_you_decide_opens_no_read_only_line(tmp_path,
                                                         monkeypatch):
    sent, code = late_ruled(
        tmp_path, monkeypatch, {"patcher.md": [FOUR]},
        {"architect.md": ["DECIDED: the request holds" + NL + "why: the rule"
                          " is old" + NL]}, answer="you decide")
    assert "patcher.md" in [s for s, _ in sent]
    assert code == stops.exit_code(stops.GATE)
    assert AS_READ in "".join(spec_gates(tmp_path))
    assert not any("change that line so that" in p for _, p in sent)
    [d] = decisions.read(tmp_path / "project")
    told = next(p for s, p in sent if s == "worker.md")
    for said in (d.why, told):
        assert "this authorises changing" not in said
        assert NOT_OPEN in said
    # the runner's sentence is no part of the answer
    from agentweft.runner import summary
    lines = ("## " + d.decided + NL + NL + d.why).split(NL)
    first, last = ruling.answer_part(lines)
    assert lines[first - 1:last] == ["override: the rule is old"]
    given = summary.answers_given([d], [], ruling.settled(d)[0])
    assert [a for _, a, _ in given] == ["override: the rule is old"]


NOT_OPEN = ("the flow's lead decided it, and no spec line is open for it: a"
            " change to SPEC.md:4 is refused.")


@pytest.mark.parametrize("shut", [False, True])
def test_a_hand_back_on_marked_lines_says_only_what_it_opens(shut):
    asked = {"step": "a.md", "cause": stops.PARKED, "runner": {
        "id": ruling.SPEC_MARKS, "lines": [FREE], "cites": ["SPEC.md:4"]}}
    assert ruling.handed_scope(asked, "a.md", shut) == (
        NOT_OPEN if shut else
        "this authorises changing SPEC.md:4, and nothing else.")
    # a test it names is open whatever the flow says of its spec
    tests = dict(asked, runner=ruling.edits_asked([TEN_ID]))
    assert ruling.handed_scope(tests, "a.md", shut) == (
        "this authorises changing " + TEN_ID + ", and nothing else.")


def test_what_opens_a_line_is_the_runner_s_record_of_its_question():
    def entry(answer, by="someone"):
        import datetime
        return decisions.Decision(
            ruling.decided("worker.md", answer), ruling.why(
                "worker.md", "fix-1", 'NEEDS: x' + NL + "CITES:" + NL
                + '- docs\\spec\\fee.md:2-3 - "a b"', answer, by),
            datetime.datetime(2026, 1, 1))

    asked = {"fix-1": ("a", "b")}
    cites, files = ruling.opened(entry("override: x"), asked, {}, "", ())
    assert files == {}
    assert [ruling.cited_at(cites, "docs/spec/fee.md", n)
            for n in (1, 2, 3, 4)] == [False, True, True, False]
    assert not ruling.cited_at(cites, "fee.md", 2)
    for d, kept in ((entry("override: x"), {}),
                    (entry("override: x"), {"fix-1": ()}),
                    (entry("override: x"), {"fix-2": ("a",)}),
                    (entry("request: x"), asked), (entry("yes"), asked),
                    (entry("you decide"), asked),
                    (entry("override: x", ruling.picked_by("a.md", "op")),
                     asked),
                    (decisions.Decision("override: x", "", None), asked)):
        assert ruling.opened(d, kept, {}, "", ()) == ((), {})
    assert not ruling.cited_at(["tests/test_a.py::test_b", ""], "SPEC.md", 1)

"""a run that waits is headed "needs the operator", and a record written before
that still reads and carries on.

every park the runner writes names the operator: the outcome word, the
handoff's section, the line on who the run waits for and the console. a run
folder headed `needs you`, with a `## needs you` section and `waiting for
user`, is read as the same park: the console prints its section, the bench
reads its head word as a park, and `--resume` with an answer carries it on.
"""
import json
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.bench import ladder
from agentweft.orchestrate import park
from agentweft.runner import engine, stops, summary

import test_fix_lead as fl

NL = chr(10)
OLD = (("needs the operator: ruling", "needs you: ruling"),
       ("## needs the operator", "## needs you"),
       ("waiting for    the operator", "waiting for    user"),
       ("waiting for the operator", "waiting for user"),
       ("under needs the operator", "under needs you"))


def test_no_outcome_word_calls_the_operator_you():
    assert stops.outcome(stops.PARKED) == "needs the operator: ruling"
    assert stops.outcome(stops.BUDGET) == "needs the operator: budget"
    assert not [w for w in stops.OUTCOMES if "you" in w.split()]


def waiting_run(tmp_path, monkeypatch):
    asked, _, code, folder, _ = fl.fix(tmp_path, monkeypatch, {
        "worker.md": [fl.NO_RED_ASKS, fl.NOTHING_TO_TEST]})
    assert code == stops.EXIT_STOP
    return folder


def test_a_park_is_headed_needs_the_operator(tmp_path, monkeypatch, capsys):
    folder = waiting_run(tmp_path, monkeypatch)
    note = (folder / "handoff.md").read_text(encoding="utf-8")
    printed = capsys.readouterr().out
    assert note.split(NL)[0].startswith(
        "# fix-with-test " + folder.name + ": needs the operator: ruling at"
        " worker.md")
    for said in (note, printed):
        assert "## needs the operator" + NL + "waiting for    the operator" \
            in said
        assert "needs you" not in said
        assert "waiting for    user" not in said
    manifest = json.loads((folder / "manifest.json").read_text(
        encoding="utf-8"))
    assert manifest["outcome"] == "needs the operator: ruling"


def aged(folder, journal):
    """write the park's own files back in the words an older record used."""
    for path in [folder / "handoff.md", folder / "manifest.json",
                 folder / "why.md", journal]:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for new, old in OLD:
            text = text.replace(new, old)
        path.write_text(text, encoding="utf-8")


def test_an_older_record_headed_needs_you_still_resumes(tmp_path, monkeypatch,
                                                         capsys):
    folder = waiting_run(tmp_path, monkeypatch)
    journal = tmp_path / "runs" / "journal.md"
    aged(folder, journal)
    assert "## needs you" in (folder / "handoff.md").read_text(
        encoding="utf-8")
    capsys.readouterr()
    monkeypatch.setattr(sys, "argv", [
        "run.py", "fix-with-test", "--force", "--flows", str(fl.FLOWS),
        "--resume", folder.name, "--answer",
        "close: the request already holds, add already adds on this code"])
    assert engine.main() == stops.EXIT_OK
    [second] = [p for p in (tmp_path / "runs").iterdir() if p.is_dir()
                and p != folder]
    assert json.loads((second / "manifest.json").read_text(
        encoding="utf-8"))["outcome"] == stops.outcome(stops.NO_CHANGE)


def test_the_console_prints_an_older_handoffs_section():
    lines = ["# f f-1: needs you: ruling at worker.md", "", "## the one decision",
             "- q?", "", "## full record", "every line", "", "## needs you",
             "waiting for    user", "stopped at     worker.md", "",
             "## assumed - tell me if wrong", "- none"]
    top = summary.top(lines)
    assert top[-3:] == ["## needs you", "waiting for    user",
                        "stopped at     worker.md"]


def test_the_bench_reads_an_older_head_as_a_park():
    for word in ("needs you: ruling", "needs the operator: ruling",
                 "needs you: budget"):
        found, _ = ladder.outcome_of(["# f f-1: " + word + " at worker.md"])
        assert found == word
        assert ladder.path_of(found) == ladder.PARKED


def test_the_section_names_the_runners_user_as_the_operator():
    said = park.lines("worker.md", "user", [("worker.md", 1)], [], "run it")
    assert said[0] == "waiting for    the operator"
    assert "asks for the operator here, so the rest of it has not run." \
        in said

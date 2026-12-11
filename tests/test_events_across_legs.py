"""a run whose first leg writes events keeps one stream across its legs,
whichever face answers it: a leg that resumes one with events writes its
own. and the head's "decided for you" list is null, not empty, when any leg
of the run wrote no events."""
import sys

sys.path.insert(0, ".")
from agentweft.runner import engine, events, result, state
from test_budget_pause import a_flow

NL = chr(10)


def legs(tmp_path, monkeypatch):
    a_flow(tmp_path, monkeypatch, "f", [("a", []), ("b", [])])
    asked = {"b.md": ["NEEDS: which colour?" + NL, "done b" + NL]}

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        said = asked.get(step)
        return (said.pop(0) if said else "done " + step + NL), False

    monkeypatch.setattr(engine, "call", fake_call)
    events._KNOWN.clear()


def first(monkeypatch):
    monkeypatch.setenv(events.ON, "1")
    monkeypatch.setattr(sys, "argv", ["run.py", "f", "--force"])
    engine.main()
    run = [p for p in state.RUNS.iterdir() if p.is_dir()
           and not p.name.startswith(".")][0].name
    assert result.of_run(run)["status"] == "input_required"
    return run


def answer(monkeypatch, run, text, by=None):
    monkeypatch.delenv(events.ON, raising=False)
    if by:
        monkeypatch.setenv(events.ANSWER_BY, by)
    monkeypatch.setattr(sys, "argv", ["run.py", "f", "--force", "--resume",
                                      run, "--answer", text])
    engine.main()


def test_a_terminal_answer_to_a_verb_s_run_keeps_its_events(tmp_path,
                                                            monkeypatch):
    legs(tmp_path, monkeypatch)
    run = first(monkeypatch)
    answer(monkeypatch, run, "blue", by="relayed:codex")
    found = result.of_run(run)
    assert found["status"] == "completed"
    kinds = [e["type"] for e in events.of_run(run)]
    assert events.QUESTION_ANSWERED in kinds and kinds[-1] == "run.ended"
    assert [d["by"] for d in found["relayed"]] == ["relayed:codex"]


def test_a_run_with_a_leg_that_wrote_no_events_lists_nothing_as_decided(
        tmp_path, monkeypatch):
    legs(tmp_path, monkeypatch)
    run = first(monkeypatch)
    answer(monkeypatch, run, "blue")
    found = result.of_run(run)
    newest = state.RUNS / found["leg"]
    (newest / events.FILE).unlink()
    assert result.of_run(run)["decided_for_you"] is None
    assert result.of_run(run)["relayed"] is None

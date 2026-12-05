"""start tests a step changes after the operator answered the run's test
question with an `override:` or a hand-back are asked once: the build goes on
to its last gate and the run ends on ONE park naming every such test with its
diff, first on the head. `test_stops: mid-build` keeps the stop at each
change; an answer that puts the tests back, a `request:`, or a run whose test
question was never answered keeps it too.
"""
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.flow import spec as flowspec
from agentweft.runner import engine, manifest, ruling, stops

import test_lead_own_question as own

NL = chr(10)
CACHE = ["def test_the_list_is_cached():", "    assert 'cached'", ""]
OTHER = ["def test_the_list_is_sorted():", "    assert 'sorted'", ""]
CACHE_ID = "tests/test_cache.py::test_the_list_is_cached"
OTHER_ID = "tests/test_other.py::test_the_list_is_sorted"


def first_leg(tmp_path, monkeypatch, key=None):
    own.a_flow(tmp_path, monkeypatch)
    flow = tmp_path / "flows" / "led" / "flow.yaml"
    flow.write_text(flow.read_text(encoding="utf-8")
                    + "spec_files: additions" + NL
                    + ("test_stops: " + key + NL if key else ""),
                    encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_cache.py").write_text(NL.join(CACHE),
                                                      encoding="utf-8")
    (tmp_path / "tests" / "test_other.py").write_text(NL.join(OTHER),
                                                      encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                  "-m", "start"]):
        subprocess.run(["git"] + args, cwd=str(tmp_path), check=True,
                       capture_output=True)
    ask ="may tests/test_cache.py:2 change to say the list is cleared?"
    own.answering(monkeypatch, own.block(ask, "yes, change it"))
    assert own.run(monkeypatch) == stops.EXIT_STOP
    return own.folder(tmp_path)


def second_leg(tmp_path, monkeypatch, folder, answer):
    calls = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        calls.append(step)
        if step == "worker.md":
            (tmp_path / "tests" / "test_cache.py").write_text(
                NL.join(CACHE).replace("cached'", "cleared'"),
                encoding="utf-8")
            (tmp_path / "tests" / "test_other.py").write_text(
                NL.join(OTHER).replace("sorted'", "kept'"),
                encoding="utf-8")
        return (own.block("none") if step == "planner.md"
                else "done" + NL), False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(sys, "argv", [
        "run.py", "led", "--force", "--resume", folder.name, "--answer",
        answer])
    return engine.main(), calls


def test_a_start_test_changed_after_an_override_is_asked_once_at_the_end(
        tmp_path, monkeypatch):
    folder = first_leg(tmp_path, monkeypatch)
    code, calls = second_leg(tmp_path, monkeypatch, folder,
                             "override: the list is cleared on a write now")
    assert code == stops.EXIT_STOP
    assert calls.count("worker.md") == 1
    leg = own.folder(tmp_path)
    stopped = manifest.load(leg).data["stopped"]
    assert stopped["runner"] == dict(
        ruling.edits_asked([OTHER_ID], held=True), closing=True)
    question = (leg / "question.md").read_text(encoding="utf-8")
    assert OTHER_ID in question
    assert CACHE_ID not in question
    assert "+    assert 'kept'" in question
    assert "-    assert 'sorted'" in question
    assert "after the operator's answer" in question
    head = (leg / "handoff.md").read_text(encoding="utf-8").split(
        "## the one decision")[1].split(NL + "## ")[0]
    assert OTHER_ID in head


def test_its_override_carries_the_run_to_the_end(tmp_path, monkeypatch):
    folder = first_leg(tmp_path, monkeypatch)
    second_leg(tmp_path, monkeypatch, folder,
               "override: the list is cleared on a write now")
    leg = own.folder(tmp_path)
    code, calls = second_leg(tmp_path, monkeypatch, leg,
                             "override: " + OTHER_ID + " keeps the list now")
    assert code == stops.EXIT_OK


def test_the_closing_override_runs_no_step_again(tmp_path, monkeypatch):
    folder = first_leg(tmp_path, monkeypatch)
    second_leg(tmp_path, monkeypatch, folder,
               "override: the list is cleared on a write now")
    leg = own.folder(tmp_path)
    code, calls = second_leg(tmp_path, monkeypatch, leg,
                             "override: " + OTHER_ID + " keeps the list now")
    assert code == stops.EXIT_OK
    assert calls == []
    last = own.folder(tmp_path)
    kept = manifest.load(last)
    assert kept.state == manifest.FINISHED
    assert "keeps the list now" in (tmp_path / "decisions.md").read_text(
        encoding="utf-8")


def test_a_closing_override_on_a_place_changed_during_the_park_runs_the_step(
        tmp_path, monkeypatch, capsys):
    folder = first_leg(tmp_path, monkeypatch)
    second_leg(tmp_path, monkeypatch, folder,
               "override: the list is cleared on a write now")
    leg = own.folder(tmp_path)
    (tmp_path / "broken.py").write_text("def f(:" + NL, encoding="utf-8")
    (tmp_path / "tests" / "test_cache.py").write_text(
        "def test_the_list_is_cached():" + NL + "    assert False" + NL,
        encoding="utf-8")
    capsys.readouterr()
    code, calls = second_leg(tmp_path, monkeypatch, leg,
                             "override: " + OTHER_ID + " keeps the list now")
    out = capsys.readouterr().out
    assert "worker.md" in calls
    assert "the place has changed since " + leg.name + " stopped" in out
    assert "is not as it was when " + leg.name + " stopped" in out
    assert "the override closes it" not in out
    assert not (code == stops.EXIT_OK and manifest.load(
        own.folder(tmp_path)).state == manifest.FINISHED and calls == [])


def test_a_closing_override_on_a_place_it_cannot_read_runs_the_step(
        tmp_path, monkeypatch, capsys):
    folder = first_leg(tmp_path, monkeypatch)
    second_leg(tmp_path, monkeypatch, folder,
               "override: the list is cleared on a write now")
    leg = own.folder(tmp_path)
    monkeypatch.setattr(manifest, "tree",
                        lambda place, own=None: {"head": None, "dirty": {}})
    capsys.readouterr()
    code, calls = second_leg(tmp_path, monkeypatch, leg,
                             "override: " + OTHER_ID + " keeps the list now")
    out = capsys.readouterr().out
    assert "worker.md" in calls
    assert "could not be read" in out
    assert "is not as it was" not in out


def test_a_kept_tree_that_could_not_be_read_is_not_called_a_change(
        tmp_path, monkeypatch, capsys):
    folder = first_leg(tmp_path, monkeypatch)
    second_leg(tmp_path, monkeypatch, folder,
               "override: the list is cleared on a write now")
    leg = own.folder(tmp_path)
    monkeypatch.setattr(manifest.Manifest, "last_tree",
                        lambda self: ({"head": None, "dirty": {}}, None))
    capsys.readouterr()
    code, calls = second_leg(tmp_path, monkeypatch, leg,
                             "override: " + OTHER_ID + " keeps the list now")
    out = capsys.readouterr().out
    assert "worker.md" in calls
    assert "HEAD None" not in out
    assert "could not be read" in out


def test_put_them_back_at_the_closing_park_runs_the_step_again(
        tmp_path, monkeypatch):
    folder = first_leg(tmp_path, monkeypatch)
    second_leg(tmp_path, monkeypatch, folder,
               "override: the list is cleared on a write now")
    leg = own.folder(tmp_path)
    code, calls = second_leg(tmp_path, monkeypatch, leg,
                             "put them back as they were")
    assert "worker.md" in calls


def test_mid_build_keeps_the_stop_at_the_change(tmp_path, monkeypatch):
    folder = first_leg(tmp_path, monkeypatch, key="mid-build")
    code, calls = second_leg(tmp_path, monkeypatch, folder,
                             "override: the list is cleared on a write now")
    assert code == stops.EXIT_STOP
    assert calls.count("worker.md") == 2
    question = (own.folder(tmp_path) / "question.md").read_text(
        encoding="utf-8")
    assert "after the operator's answer" not in question


def test_a_request_answer_keeps_the_stop_at_the_change(tmp_path, monkeypatch):
    folder = first_leg(tmp_path, monkeypatch)
    code, calls = second_leg(tmp_path, monkeypatch, folder,
                             "request: keep the tests as they are")
    question = own.folder(tmp_path) / "question.md"
    assert not question.is_file() or "after the operator's answer" not in \
        question.read_text(encoding="utf-8")


class Claims:
    lead = "planner.md"

    def __init__(self, answered):
        self.answered = answered

    def claims_tests(self):
        return self.answered


@pytest.mark.parametrize("answered", [True, False])
def test_a_needs_naming_a_start_test_after_the_answer_goes_to_the_lead(
        monkeypatch, answered):
    from agentweft.runner import asking

    monkeypatch.setattr(asking, "start_tests",
                        lambda run, texts, dropped: (["tests/test_other.py"],
                                                     [OTHER_ID]))
    question = ("NEEDS: may " + OTHER_ID + " change?" + NL + "CITES:" + NL
                + "- " + OTHER_ID + NL)
    said, record = asking.needs_risk(Claims(answered), "worker.md", question,
                                     question)
    assert (said == "") == answered
    assert (record is None) == answered
    said, record = asking.decided_risk(Claims(answered), "worker.md",
                                       question, "DECIDED: change it",
                                       "the spec says so")
    assert (said == "") == answered


def test_the_lead_s_own_test_question_is_still_asked(monkeypatch):
    from agentweft.runner import asking

    monkeypatch.setattr(asking, "start_tests",
                        lambda run, texts, dropped: (["tests/test_other.py"],
                                                     [OTHER_ID]))
    said, record = asking.risk_of(Claims(True), "planner.md", "NEEDS: x",
                                  [], "", "", ["x"], "")
    assert OTHER_ID in said and record == ruling.edits_asked(
        [OTHER_ID, "tests/test_other.py"])


@pytest.mark.parametrize("value, ok", [("end", True), ("mid-build", True),
                                       ("never", False), (True, False),
                                       (None, False), ("End", False)])
def test_a_flow_names_only_end_or_mid_build(value, ok):
    raw = {"name": "f", "steps": [{"role": "worker", "prompt": "worker.md"}],
           "test_stops": value}
    said = [b for b in flowspec.check(raw) if "test_stops" in b]
    assert (said == []) == ok, said

import datetime
import json
import os
import shutil
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft.evals import __main__ as evals_main
from agentweft.evals import harness, recording
from agentweft.providers import Provider, Reply, fake_provider
from agentweft.providers.base import Usage
from agentweft.runner import engine, prompts

REPO = Path(__file__).resolve().parent.parent
FLOW = "weekly-digest"
DIGEST = ("VERDICT: ok\n\n## what changed\n- a.md | changed | x\n\n"
          "## needs me\n- b.md | needs-me | y\n")
PLAN = ("TASK: a.md\nLIST: changed\nWHY: x\nFILES:\n- a.md\n\n"
        "TASK: b.md\nLIST: needs-me\nWHY: y\nFILES:\n- b.md\n")


def nothing_is_called(monkeypatch):
    def ask(self, prompt, timeout=None):
        raise AssertionError("a replayed case called its provider")
    monkeypatch.setattr(fake_provider.FakeProvider, "ask", ask)


@pytest.fixture
def evals_root(tmp_path, monkeypatch):
    """a copy of the digest flow and an evals folder with one case of it, so a
    test can edit a prompt file and write a recording without touching the
    repo's own."""
    flows = tmp_path / "flows"
    shutil.copytree(REPO / "flows" / FLOW, flows / FLOW)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(flows)])
    # a flow with no workdir works in the cwd: left at the repo, the fan's
    # overlap check reads any file a parallel test writes there as a task's
    place = tmp_path / "place"
    place.mkdir()
    monkeypatch.chdir(place)
    root = tmp_path / "evals"
    case = root / FLOW / "cases" / "two-files"
    shutil.copytree(REPO / "evals" / FLOW / "cases" / "busy-week" / "inbox",
                    case / "inbox")
    (case / "case.yaml").write_text(yaml.safe_dump(
        {"inbox": "inbox", "provider": {"provider": "fake", "reply": DIGEST,
                                        "replies": {"planner.md": PLAN}},
         "expect": {"invariants": "all"}}), encoding="utf-8")
    monkeypatch.setattr(harness, "ROOT", root)
    monkeypatch.setattr(harness, "LAST", root / ".last.json")
    return case


def recorded(case):
    out = harness.run_flow_for(FLOW, harness.load_case(case), record=True)
    assert out[2] == ""
    return out


def entries(case):
    return json.loads((case / recording.FILE).read_text(encoding="utf-8"))


def rewrite(case, blob):
    (case / recording.FILE).write_text(json.dumps(blob), encoding="utf-8")


def test_a_recorded_case_replays_without_calling_anything(evals_root,
                                                          monkeypatch):
    live_out, live_budget, _ = recorded(evals_root)
    case = harness.load_case(evals_root)
    assert case["recording"] == evals_root / recording.FILE
    nothing_is_called(monkeypatch)
    out, budget, stopped = harness.run_flow_for(FLOW, case)
    assert stopped == ""
    assert out == live_out
    assert budget.calls == live_budget.calls == 6


def test_a_case_with_no_recording_runs_its_provider(evals_root):
    case = harness.load_case(evals_root)
    assert case["recording"] is None
    out, budget, stopped = harness.run_flow_for(FLOW, case)
    assert stopped == "" and budget.calls == 6


def test_a_recording_is_keyed_by_step_task_and_go_and_holds_the_prompt_hash(
        evals_root):
    before = datetime.datetime.now().replace(microsecond=0)
    recorded(evals_root)
    blob = entries(evals_root)
    stamp = datetime.datetime.fromisoformat(blob["recorded"])
    assert before <= stamp <= datetime.datetime.now()
    assert blob["provider"] == "fake"
    keys = [(c["step"], c["task"], c["go"]) for c in blob["calls"]]
    assert keys == [("merge.md", None, 1), ("planner.md", None, 1),
                    ("retro.md", None, 1), ("reviewer.md", None, 1),
                    ("worker.md", 1, 1), ("worker.md", 2, 1)]
    said = {"planner.md": PLAN, "retro.md": fake_provider.NOTHING_TO_KEEP}
    for c in blob["calls"]:
        assert len(c["prompt"]) == 64
        assert c["say"] == said.get(c["step"], DIGEST)
    assert "modified in the last 7 days" not in json.dumps(blob)


def test_an_edited_prompt_makes_the_replay_stale_not_a_pass(evals_root,
                                                            monkeypatch,
                                                            tmp_path):
    recorded(evals_root)
    planner = tmp_path / "flows" / FLOW / "planner.md"
    planner.write_text(planner.read_text(encoding="utf-8")
                       + "\nkeep it short.\n", encoding="utf-8")
    nothing_is_called(monkeypatch)
    out, budget, stopped = harness.run_flow_for(FLOW,
                                                harness.load_case(evals_root))
    assert stopped == "recording is stale: planner.md prompt changed"
    assert out == ""


def test_a_call_the_recording_does_not_have_is_an_error(evals_root,
                                                        monkeypatch):
    recorded(evals_root)
    blob = entries(evals_root)
    blob["calls"] = [c for c in blob["calls"] if c["step"] != "reviewer.md"]
    rewrite(evals_root, blob)
    nothing_is_called(monkeypatch)
    _, _, stopped = harness.run_flow_for(FLOW, harness.load_case(evals_root))
    assert stopped == "recording has no answer for reviewer.md go 1"


def test_an_answer_the_run_never_asked_for_is_an_error(evals_root, monkeypatch):
    recorded(evals_root)
    blob = entries(evals_root)
    extra = dict(blob["calls"][-1], go=2)
    blob["calls"].append(extra)
    rewrite(evals_root, blob)
    nothing_is_called(monkeypatch)
    _, _, stopped = harness.run_flow_for(FLOW, harness.load_case(evals_root))
    assert stopped == ("recording has answers the run never asked for: "
                       "worker.md task 2 go 2")


def test_line_endings_do_not_change_a_prompt_hash():
    assert recording.digest("a\r\nb\r\n") == recording.digest("a\nb\n")
    assert recording.digest("a\nb\n") != recording.digest("a\nc\n")


class Flaky(Provider):
    """times out once on the first step, then answers like the fake."""

    name = "flaky"

    def __init__(self, **opts):
        Provider.__init__(self, **opts)
        self.goes = 0
        self.step = None

    def at(self, step, task):
        self.step = step

    def ask(self, prompt, timeout=None):
        self.goes += 1
        if self.goes == 1:
            return Reply("", detail="timed out", retryable=True)
        said = PLAN if self.step == "planner.md" else DIGEST
        return Reply(said, model="flaky-1", cost=0.02,
                     usage=Usage({"input_tokens": 10, "output_tokens": 3}))


def test_a_failed_go_is_recorded_and_replayed_as_one(evals_root, monkeypatch):
    real = engine.retry
    monkeypatch.setattr(engine, "retry",
                        lambda f, cap=3: real(f, cap, sleep=lambda s: None))
    live = recording.Recorder(Flaky())
    live_out, live_budget, _ = engine.run_once(FLOW, provider=live)
    blob = live.blob()
    first = [c for c in blob["calls"] if c["step"] == "planner.md"]
    assert [(c["go"], c["say"], c["detail"]) for c in first] == [
        (1, "", "timed out"), (2, PLAN, "")]
    again = recording.Replay(json.loads(json.dumps(blob)))
    out, budget, _ = engine.run_once(FLOW, provider=again)
    assert again.unused() == []
    assert out == live_out
    assert budget.calls == live_budget.calls == 7
    assert budget.spent() == live_budget.spent()


def test_a_file_another_test_writes_in_the_repo_is_not_the_run_s_place(
        evals_root, monkeypatch):
    real = engine.retry
    monkeypatch.setattr(engine, "retry",
                        lambda f, cap=3: real(f, cap, sleep=lambda s: None))
    stray = REPO / ("tmp-replay-stray-" + str(os.getpid()) + ".txt")

    class Beside(Flaky):
        def ask(self, prompt, timeout=None):
            if self.step == "worker.md":
                stray.write_text(str(self.goes), encoding="utf-8")
            return Flaky.ask(self, prompt, timeout)

    try:
        out, budget, stopped = engine.run_once(FLOW, provider=Beside())
    finally:
        if stray.exists():
            stray.unlink()
    assert stopped == ""
    assert budget.calls == 7


def test_record_with_no_case_named_writes_no_recording_a_case_never_had(
        evals_root, monkeypatch, capsys):
    other = evals_root.parent / "another"
    shutil.copytree(evals_root, other)
    recorded(other)
    was = (other / recording.FILE).read_text(encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["evals", FLOW, "--record", "--no-save"])
    assert evals_main.main() == 0
    assert not (evals_root / recording.FILE).exists()
    assert json.loads((other / recording.FILE).read_text(
        encoding="utf-8"))["recorded"] >= json.loads(was)["recorded"]
    assert ("two-files has no recording, so none was made: --case two-files"
            " --record makes one") in capsys.readouterr().out


def test_the_command_replays_and_a_stale_one_fails_and_keeps_the_baseline(
        evals_root, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sys, "argv", ["evals", FLOW, "--case", "two-files",
                                      "--record"])
    assert evals_main.main() == 0
    assert (evals_root / recording.FILE).exists()
    baseline = harness.LAST.read_text(encoding="utf-8")
    capsys.readouterr()

    nothing_is_called(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["evals", FLOW])
    assert evals_main.main() == 0
    line = [l for l in capsys.readouterr().out.split("\n")
            if l.strip().startswith("two-files")][0]
    assert line.endswith(", replayed")

    reviewer = tmp_path / "flows" / FLOW / "reviewer.md"
    reviewer.write_text(reviewer.read_text(encoding="utf-8") + "\nbe brief.\n",
                        encoding="utf-8")
    assert evals_main.main() == 1
    printed = capsys.readouterr().out
    assert "recording is stale: reviewer.md prompt changed" in printed
    assert "not saved" in printed
    assert harness.LAST.read_text(encoding="utf-8") == baseline


def test_one_case_can_be_recorded_on_its_own(evals_root, monkeypatch, capsys):
    other = evals_root.parent / "another"
    shutil.copytree(evals_root, other)
    monkeypatch.setattr(sys, "argv", ["evals", FLOW])
    assert evals_main.main() == 0
    monkeypatch.setattr(sys, "argv", ["evals", FLOW, "--case", "another",
                                      "--record"])
    assert evals_main.main() == 0
    assert (other / recording.FILE).exists()
    assert not (evals_root / recording.FILE).exists()
    kept = json.loads(harness.LAST.read_text(encoding="utf-8"))[FLOW]
    assert sorted(kept) == ["another", "two-files"]
    monkeypatch.setattr(sys, "argv", ["evals", FLOW, "--case", "nope"])
    assert evals_main.main() == 1
    assert "no case called nope" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["busy-week", "quiet-week"])
def test_the_shipped_recorded_case_replays_what_it_does_live(name,
                                                             monkeypatch):
    path = [p for p in harness.cases_for(FLOW) if p.name == name][0]
    case = harness.load_case(path)
    assert case["recording"] is not None
    live = dict(case, recording=None)
    spec = engine.config(FLOW)
    was = harness.run_flow_for(FLOW, live)
    want = harness.score(spec, *was, steps=was.steps, expect=case["expect"])
    nothing_is_called(monkeypatch)
    now = harness.run_flow_for(FLOW, case)
    got = harness.score(spec, *now, steps=now.steps, expect=case["expect"])
    assert got["rows"] == want["rows"]
    assert (got["calls"], got["tokens"]) == (want["calls"], want["tokens"])


@pytest.mark.parametrize("how, said", [
    ("gone", "recording has no answer for retro.md go 1"),
    ("stale", "recording is stale: retro.md prompt changed")])
def test_a_retro_the_recording_cannot_answer_is_a_mismatch(
        evals_root, monkeypatch, capsys, how, said):
    monkeypatch.setattr(sys, "argv", ["evals", FLOW, "--case", "two-files",
                                      "--record"])
    assert evals_main.main() == 0
    baseline = harness.LAST.read_text(encoding="utf-8")
    blob = entries(evals_root)
    assert [c for c in blob["calls"] if c["step"] == "retro.md"]
    if how == "gone":
        blob["calls"] = [c for c in blob["calls"] if c["step"] != "retro.md"]
    else:
        for c in blob["calls"]:
            if c["step"] == "retro.md":
                c["prompt"] = "0" * 64
    rewrite(evals_root, blob)
    out = harness.run_flow_for(FLOW, harness.load_case(evals_root))
    assert out[2] == said
    monkeypatch.setattr(sys, "argv", ["evals", FLOW])
    assert evals_main.main() == 1
    assert "not saved" in capsys.readouterr().out
    assert harness.LAST.read_text(encoding="utf-8") == baseline


@pytest.mark.parametrize("text", [
    '{"weekly-digest": {"two-fi', "[]", "", '{"weekly-digest": [1]}',
    '{"weekly-digest": null}', '{"weekly-digest": {"two-files": 3}}'])
def test_last_scores_that_do_not_read_are_said_before_any_case_runs(
        evals_root, monkeypatch, capsys, text):
    ran = []
    real = harness.run_flow_for
    monkeypatch.setattr(harness, "run_flow_for", lambda *a, **k:
                        ran.append(1) or real(*a, **k))
    harness.LAST.write_text(text, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["evals", FLOW])
    assert evals_main.main() == 1
    assert ran == []
    assert harness.LAST.name in capsys.readouterr().out
    assert harness.LAST.read_text(encoding="utf-8") == text


def test_a_folder_with_nothing_of_a_case_in_it_is_no_case(
        evals_root, monkeypatch, capsys):
    # git takes a case away and leaves what it does not track
    left = evals_root.parent / "renamed" / "place" / "__pycache__"
    left.mkdir(parents=True)
    (left / "calc.pyc").write_bytes(b"")
    asked = evals_root.parent / "by-task"
    asked.mkdir()
    (asked / "task.md").write_text("do it\n", encoding="utf-8")
    assert [p.name for p in harness.cases_for(FLOW)] == ["by-task",
                                                         "two-files"]
    shutil.rmtree(asked)
    monkeypatch.setattr(sys, "argv", ["evals", FLOW])
    assert evals_main.main() == 0
    out = capsys.readouterr().out
    assert [l for l in out.split("\n") if l.startswith("renamed ")
            and "no case" in l], out
    assert list(json.loads(harness.LAST.read_text(encoding="utf-8"))[
        FLOW]) == ["two-files"]
    # asked for by name it runs, and its recording makes it a case
    monkeypatch.setattr(sys, "argv", ["evals", FLOW, "--case", "renamed",
                                      "--record"])
    ran = []
    monkeypatch.setattr(harness, "run_flow_for", lambda flow, case, record:
                        ran.append(case["name"]) or harness.Ran(
                            [], None, recording.PREFIX + "not run", []))
    monkeypatch.setattr(harness, "score", lambda *a, **k: {})
    monkeypatch.setattr(harness, "produced_by", lambda *a: "")
    monkeypatch.setattr(harness, "table", lambda *a: "")
    evals_main.main()
    assert ran == ["renamed"]
    (left.parents[1] / recording.FILE).write_text("{}", encoding="utf-8")
    assert [p.name for p in harness.cases_for(FLOW)] == ["renamed",
                                                         "two-files"]


@pytest.mark.parametrize("text", [
    "task: [unclosed", "- a list", "provider: {provider: no-such-provider}",
    "provider: {provider: fake}\nexpect: {calls: six}",
    "provider: {provider: fake}\nexpect: {calls: ''}",
    "provider: {provider: fake}\nexpect: {calls: .inf}",
    "provider: {provider: fake}\nexpect: {steps: [worker.md]}"])
def test_a_case_that_cannot_be_run_is_said_before_any_case_runs(
        evals_root, monkeypatch, capsys, text):
    bad = evals_root.parent / "z-bad"
    (bad / "inbox").mkdir(parents=True)
    (bad / "case.yaml").write_text(text + "\n", encoding="utf-8")
    ran = []
    real = harness.run_flow_for
    monkeypatch.setattr(harness, "run_flow_for", lambda *a, **k:
                        ran.append(1) or real(*a, **k))
    monkeypatch.setattr(sys, "argv", ["evals", FLOW])
    assert evals_main.main() == 1
    assert ran == []
    assert "z-bad" in capsys.readouterr().out
    # the others still run by name
    monkeypatch.setattr(sys, "argv", ["evals", FLOW, "--case", "two-files"])
    assert evals_main.main() == 0


@pytest.mark.parametrize("text", ['{"calls": [{"step": "pla', "[]",
                                  '{"calls": [{"go": 1}]}'])
def test_a_recording_cut_short_fails_its_case_and_no_other(
        evals_root, monkeypatch, capsys, text):
    other = evals_root.parent / "another"
    shutil.copytree(evals_root, other)
    (other / recording.FILE).write_text(text, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["evals", FLOW])
    assert evals_main.main() == 1
    out = capsys.readouterr().out
    assert "another: the recording does not match this run" in out
    # the case after it was scored all the same
    [line] = [l for l in out.split("\n") if l.startswith("  two-files ")
              and "promises" in l]
    assert "7 calls" in line or "6 calls" in line, line
    assert not harness.LAST.exists()

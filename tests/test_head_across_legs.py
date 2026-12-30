"""a run answered and carried on is one run on its head: the head is titled
with the run's id, not the leg's; and the step output the runner handed on
is the one a later leg reads back, so no hand edit is reported where none
was made."""
import sys

sys.path.insert(0, ".")
import front1205
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import engine, prompts, resume, state, summary
from test_fix_with_test_flow import BROKEN, FIXED, FLOWS, NL, RETRO
from test_golden import a_repo

STARTED = ("from calc import add, sub" + NL + NL + NL
           + "def test_sub():" + NL + "    assert sub(3, 1) == 2" + NL)
ADDED = STARTED + (NL + NL + "def test_add():" + NL
                   + "    assert add(1, 2) == 3" + NL)
SUB = "def sub(a, b):" + NL + "    return a - b" + NL
WORKER = "FAILS: assert -1 == 3" + NL + "TEST: tests/test_calc.py" + NL
ASKED = "should `add` take strings as well as numbers?"
PARKS = ("TEST: tests/test_calc.py::test_add" + NL + NL
         + "NEEDS: should `add` round a float sum, or keep it as it is?" + NL
         + "RECOMMEND: round it to two places in calc.py" + NL + NL
         + "HANDOFF" + NL + "DID:" + NL + "- `add` now adds." + NL
         + "QUESTION: " + ASKED + NL
         + "RECOMMEND: numbers only, until someone asks" + NL
         + "SIZE: one test" + NL + "END HANDOFF")
DONE = "TEST: tests/test_calc.py::test_add" + NL + "return a + b"


def answered_run(tmp_path, monkeypatch, capsys):
    project = tmp_path / "project"
    (project / "tests").mkdir(parents=True)
    (project / "conftest.py").write_text("", encoding="utf-8")
    (project / "calc.py").write_text(BROKEN + SUB, encoding="utf-8")
    (project / "tests" / "test_calc.py").write_text(STARTED,
                                                    encoding="utf-8")
    a_repo(project)
    patched = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        if step == "worker.md":
            (project / "tests" / "test_calc.py").write_text(ADDED,
                                                            encoding="utf-8")
            return WORKER, False
        if step == "patcher.md":
            (project / "calc.py").write_text(FIXED + SUB, encoding="utf-8")
            patched.append(step)
            return (PARKS if len(patched) == 1 else DONE), False
        if step == RETRO:
            return fake_provider.NOTHING_TO_KEEP, False
        return "", False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(cli_provider.CliProvider, "version",
                        lambda self: cli_provider.FLOOR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(FLOWS)])
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    base = ["run.py", "fix-with-test", "--force", "--flows", str(FLOWS),
            "--workdir", "project"]
    monkeypatch.setattr(sys, "argv", base + ["--task", "add(1, 2) is -1"])
    engine.main()
    [first] = [p for p in (tmp_path / "runs").iterdir() if p.is_dir()]
    capsys.readouterr()
    monkeypatch.setattr(sys, "argv", base + ["--resume", first.name,
                                             "--answer", "keep it as it is"])
    engine.main()
    printed = capsys.readouterr().out
    later = [p for p in (tmp_path / "runs").iterdir()
             if p.is_dir() and p != first]
    assert len(later) == 1, printed
    second = later[0]
    return first, second, printed, project


def test_the_windows_second_leg_was_titled_with_its_own_id(tmp_path):
    at = front1205.load(tmp_path)
    head = (at.run(front1205.FIX_LEG) / "handoff.md").read_text(
        encoding="utf-8").split(NL)[0]
    assert head.startswith("# fix-with-test " + front1205.FIX_LEG + ":")


def test_a_carried_on_head_is_titled_with_the_run(tmp_path, monkeypatch,
                                                  capsys):
    first, second, _, _ = answered_run(tmp_path, monkeypatch, capsys)
    head = (second / "handoff.md").read_text(encoding="utf-8").split(NL)[0]
    assert head.startswith("# fix-with-test " + first.name + ": done"), head


def test_a_carried_on_title_has_the_minutes_of_every_leg(tmp_path, monkeypatch,
                                                         capsys):
    real = summary.wall_before
    monkeypatch.setattr(summary, "wall_before",
                        lambda legs: real(legs) + 3600.0)
    first, second, _, _ = answered_run(tmp_path, monkeypatch, capsys)
    head = (second / "handoff.md").read_text(encoding="utf-8").split(NL)[0]
    took = int(summary.COST.search(head).group(0).split(" min")[0])
    assert 60 <= took < 90, head
    assert "leg" not in head


def test_no_hand_edit_is_reported_when_none_was_made(tmp_path, monkeypatch,
                                                     capsys):
    first, second, printed, project = answered_run(tmp_path, monkeypatch,
                                                   capsys)
    assert "was edited after" not in printed
    for kept in (project / "decisions.md", second / "decisions.md"):
        if kept.is_file():
            assert "edited by hand" not in kept.read_text(encoding="utf-8")
    handed = (first / "worker.md").read_text(encoding="utf-8")
    assert "TEST: tests/test_calc.py::test_add" in handed

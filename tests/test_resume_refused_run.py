"""a run that paused for the operator's go, or stopped at its cap, is read
from its own record by `agentweft resume`, which refuses to stand in for the
answer and starts no leg; `answer` starts one."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import door, engine, prompts, question, stops

NL = chr(10)


def a_flow(tmp_path, monkeypatch, name, steps, tail=""):
    d = tmp_path / "flows" / name
    d.mkdir(parents=True)
    body = "name: " + name + NL + "steps:" + NL
    for role, extra in steps:
        body = body + "  - role: " + role + NL + "    prompt: " + role + ".md" \
            + NL
        for line in extra:
            body = body + "    " + line + NL
        (d / (role + ".md")).write_text("you are the " + role + "." + NL,
                                        encoding="utf-8")
    (d / "flow.yaml").write_text(body + tail, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(engine, "call", lambda prompt, timeout=None, cap=3,
                        step="?", provider=None: ("done by " + step + NL,
                                                  False))


def ran(monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["run.py"] + list(argv))
    return engine.main()


def first_run(tmp_path):
    [first] = sorted(p for p in (tmp_path / "runs").iterdir() if p.is_dir())
    return first.name


@pytest.fixture
def started(monkeypatch):
    legs = []

    def spawn(argv, run_id, env, detached):
        legs.append(list(argv))
        return 0
    monkeypatch.setattr(door, "spawn", spawn)
    return legs


def test_a_paused_run_is_not_carried_on_by_a_resume(tmp_path, monkeypatch,
                                                    started):
    a_flow(tmp_path, monkeypatch, "paused",
           [("a", ["pause: user"]), ("b", [])])
    assert ran(monkeypatch, "paused", "--force") == stops.exit_code(
        stops.PARKED)
    run = first_run(tmp_path)
    [q] = door.questions(run)
    assert q["kind"] == question.PAUSE
    with pytest.raises(ValueError) as e:
        door.resume(run, [])
    assert "agentweft answer " + run + " --option go" in str(e.value)
    assert started == []
    door.answer(run, question.GO)
    assert len(started) == 1 and "--resume" in started[0]


@pytest.mark.parametrize("args", [[], ["--max-calls", "3"]])
def test_a_run_at_its_cap_is_not_lifted_by_a_resume(tmp_path, monkeypatch,
                                                    started, args):
    a_flow(tmp_path, monkeypatch, "capped", [("a", []), ("b", []), ("c", [])],
           tail="max_calls: 2" + NL)
    assert ran(monkeypatch, "capped", "--force") == stops.EXIT_STOP
    run = first_run(tmp_path)
    [q] = door.questions(run)
    assert q["kind"] == question.BUDGET
    with pytest.raises(ValueError) as e:
        door.resume(run, args)
    said = str(e.value)
    assert "agentweft answer " + run + " --option raise" in said
    assert "operator:cli" in said
    assert started == []

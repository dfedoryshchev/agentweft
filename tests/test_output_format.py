"""`--output-format json | stream-json`: one result object on every ending,
validated against its schema, the exit code it carries, and nothing on stdout
but JSON."""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import cli, errors, engine, events, result, stops
from test_budget_pause import a_flow

NL = chr(10)
GATED = [("a", ["gates:", "  - gate: length", "    max_lines: 1"]), ("b", [])]
TWO = [("a", []), ("b", [])]

TYPES = {"string": str, "integer": int, "array": list, "object": dict,
         "boolean": bool, "null": type(None)}


def fits(value, node, at="result"):
    """-> what in `value` does not fit the JSON Schema `node`, for the
    keywords the result's schema uses."""
    out = []
    if "const" in node and value != node["const"]:
        out.append(at + " is not " + repr(node["const"]))
    if "enum" in node and value not in node["enum"]:
        out.append(at + " is not one of " + repr(node["enum"]))
    if "type" in node:
        names = node["type"] if isinstance(node["type"], list) \
            else [node["type"]]
        if not any(isinstance(value, TYPES[n]) and not (
                n == "integer" and isinstance(value, bool)) for n in names):
            out.append(at + " is not " + "/".join(names))
            return out
    if isinstance(value, dict):
        for key in node.get("required", ()):
            if key not in value:
                out.append(at + "." + key + " is missing")
        for key, item in value.items():
            if key in node.get("properties", {}):
                out.extend(fits(item, node["properties"][key],
                                at + "." + key))
            elif node.get("additionalProperties") is False:
                out.append(at + "." + key + " is not in the schema")
    if isinstance(value, list) and "items" in node:
        for i, item in enumerate(value):
            out.extend(fits(item, node["items"], at + "[" + str(i) + "]"))
    return out


def ran(tmp_path, monkeypatch, capsys, steps, answer=None, fmt="json",
        name="f", argv=()):
    a_flow(tmp_path, monkeypatch, name, steps)

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        said = answer(step) if answer else "done by " + step + NL
        if isinstance(said, BaseException):
            raise said
        return said, False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.delenv(events.ON, raising=False)
    events._KNOWN.clear()
    monkeypatch.setattr(sys, "argv", ["agentweft"] + list(argv or [name])
                        + ["--force", "--output-format", fmt])
    code = cli.entrypoint()
    got = capsys.readouterr()
    lines = [l for l in got.out.split(NL) if l.strip()]
    said = [json.loads(l) for l in lines]
    assert said and said[-1]["type"] == "result"
    assert fits(said[-1], result.SCHEMA) == []
    assert said[-1]["exit"] == code
    return code, said, got.err


def test_a_run_that_finished_exits_0_with_one_result(tmp_path, monkeypatch,
                                                     capsys):
    code, said, err = ran(tmp_path, monkeypatch, capsys, TWO)
    assert code == 0 and len(said) == 1
    assert (said[0]["status"], said[0]["reason"]) == ("completed", None)
    assert said[0]["run"] == said[0]["leg"]
    assert said[0]["handoff"]["md"].endswith("handoff.md")
    assert said[0]["head"].startswith("# f ")
    assert said[0]["decided_for_you"] == []
    assert "saved " in err


def test_a_flow_that_is_not_there_exits_1(tmp_path, monkeypatch, capsys):
    code, said, err = ran(tmp_path, monkeypatch, capsys, TWO,
                          argv=["nothere"])
    assert code == 1
    assert (said[0]["status"], said[0]["reason"]) == ("failed",
                                                      "could_not_start")
    assert said[0]["run"] is None
    assert "no flow called nothere" in said[0]["head"]


def test_a_gate_that_failed_exits_2(tmp_path, monkeypatch, capsys):
    code, said, _ = ran(tmp_path, monkeypatch, capsys, GATED,
                        answer=lambda s: "one" + NL + "two" + NL + "three"
                        + NL)
    assert code == 2
    assert (said[0]["status"], said[0]["reason"]) == ("failed", "gate")


def test_a_run_waiting_for_the_operator_carries_its_question(
        tmp_path, monkeypatch, capsys):
    code, said, _ = ran(tmp_path, monkeypatch, capsys, TWO,
                        answer=lambda s: ("NEEDS: which colour?" + NL)
                        if s == "a.md" else "done" + NL)
    assert code == 5
    assert said[0]["status"] == "input_required"
    [q] = said[0]["questions"]
    assert (q["kind"], q["step"], q["id"]) == ("needs", "a.md",
                                               said[0]["leg"])


def test_a_route_that_failed_exits_4(tmp_path, monkeypatch, capsys):
    code, said, _ = ran(tmp_path, monkeypatch, capsys, TWO,
                        answer=lambda s: errors.Outage("hit your limit",
                                                       "7pm"))
    assert code == stops.EXIT_ROUTE == 4
    assert (said[0]["status"], said[0]["reason"]) == ("failed", "route")


def test_an_interrupted_run_exits_130(tmp_path, monkeypatch, capsys):
    code, said, _ = ran(tmp_path, monkeypatch, capsys, TWO,
                        answer=lambda s: KeyboardInterrupt())
    assert code == 130
    assert (said[0]["status"], said[0]["reason"]) == ("cancelled",
                                                      "interrupted")


def test_stream_json_prints_the_events_then_the_result(tmp_path, monkeypatch,
                                                       capsys):
    code, said, _ = ran(tmp_path, monkeypatch, capsys, TWO, fmt="stream-json")
    assert code == 0
    kinds = [e["type"] for e in said]
    assert kinds[:2] == ["run.started", "leg.started"]
    assert kinds[-3:] == ["leg.ended", "run.ended", "result"]
    assert kinds.count("step.finished") == 2
    seqs = [e["seq"] for e in said[:-1]]
    assert seqs == list(range(1, len(seqs) + 1))
    assert said[0]["data"]["task_by"] == "operator:cli"


def test_the_text_face_prints_no_json(tmp_path, monkeypatch, capsys):
    a_flow(tmp_path, monkeypatch, "f", TWO)
    monkeypatch.setattr(engine, "call", lambda *a, **k: ("done" + NL, False))
    monkeypatch.setattr(sys, "argv", ["agentweft", "f", "--force"])
    assert cli.entrypoint() == 0
    assert '"type": "result"' not in capsys.readouterr().out


@pytest.mark.parametrize("argv, said", [
    (["f", "--output-format"], "takes one of"),
    (["f", "--output-format", "yaml"], "takes one of"),
    (["f", "--output-format", "json", "--output-format", "json"], "twice")])
def test_a_wrong_format_is_refused(monkeypatch, capsys, argv, said):
    monkeypatch.setattr(sys, "argv", ["agentweft"] + argv)
    assert cli.entrypoint() == 1
    assert said in capsys.readouterr().out


def test_a_task_by_off_its_list_is_refused_before_anything_runs(
        tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(events.TASK_BY, "the-model")
    code, said, _ = ran(tmp_path, monkeypatch, capsys, TWO)
    assert code == 1 and said[0]["reason"] == "could_not_start"
    assert not (tmp_path / "runs").exists() or not [
        p for p in (tmp_path / "runs").iterdir() if p.is_dir()]


@pytest.mark.parametrize("argv, status", [
    (["nothere", "--output-format", "json"], 1),
    (["nothere", "--output-format", "yaml"], 1)])
def test_run_py_takes_the_output_format_as_agentweft_does(tmp_path, argv,
                                                          status):
    import os
    import subprocess
    from pathlib import Path
    top = Path(__file__).resolve().parent.parent
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("AGENTWEFT_")}
    env["AGENTWEFT_HOME"] = str(tmp_path / "home")
    proc = subprocess.run([sys.executable, str(top / "run.py")] + argv,
                          cwd=tmp_path, env=env, capture_output=True,
                          text=True, timeout=120)
    assert proc.returncode == status, proc.stdout + proc.stderr
    if argv[-1] == "json":
        said = json.loads(proc.stdout.strip().splitlines()[-1])
        assert (said["status"], said["reason"]) == ("failed",
                                                    "could_not_start")
    else:
        assert "takes one of" in proc.stdout


@pytest.mark.parametrize("fmt", ["json", "stream-json"])
def test_a_question_in_any_script_reaches_a_pipe_of_another_code_page(
        tmp_path, monkeypatch, fmt):
    import io

    asked = "which db, " + chr(0x6f22) + chr(0x5b57) + "?"
    a_flow(tmp_path, monkeypatch, "f", TWO)
    monkeypatch.setattr(engine, "call",
                        lambda *a, **k: ("NEEDS: " + asked + NL, False))
    monkeypatch.delenv(events.ON, raising=False)
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    events._KNOWN.clear()
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout",
                        io.TextIOWrapper(raw, encoding="cp1252"))
    monkeypatch.setattr(sys, "argv", ["agentweft", "f", "--force",
                                      "--output-format", fmt])
    assert cli.entrypoint() == 5
    said = json.loads(raw.getvalue().decode("utf-8").splitlines()[-1])
    assert asked in said["questions"][0]["text"]

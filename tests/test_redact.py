"""a provider key that reaches an answer, a gate's output or an error is
never written into a recording or the run's record."""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft import providers
from agentweft.evals import recording
from agentweft.guardrails import redact
from agentweft.providers import connectors
from agentweft.providers.base import Provider, Reply
from agentweft.runner import engine, prompts, resume, state

# built from pieces so no whole key sits in the source
KEY = "sk" + "-ant-" + "fake-" + "x" * 20
SAID = "the value is " + KEY + " and nothing else\n"


class Says(Provider):
    name = "says"

    def ask(self, prompt, timeout=None):
        return Reply(SAID, detail="failed with " + KEY)


def test_a_key_is_redacted_whatever_surrounds_it():
    assert redact.redact(SAID) == "the value is sk-ant-REDACTED and nothing" \
        " else\n"
    assert redact.redact('{"k": "' + KEY + '"}') == \
        '{"k": "sk-ant-REDACTED"}'
    assert redact.redact("x" + KEY) == "xsk-ant-REDACTED"


def test_text_with_no_key_is_left_as_it_is():
    for text in ("", "sk-ant-", "a sk-ant- b", "task-ant-x", None):
        assert redact.redact(text) == text


def handing(tmp_path, monkeypatch, value):
    path = tmp_path / "keys" / "k.txt"
    path.parent.mkdir()
    path.write_text(value + "\n", encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_KEY_FILE", str(path))
    p = providers.build("claude-api")
    assert connectors.key_of(p) == value


def test_the_value_a_key_file_handed_is_redacted_whatever_its_shape(
        tmp_path, monkeypatch):
    handed = "decoy-gateway-bearer-0001"
    assert redact.redact("x " + handed + " y") == "x " + handed + " y"
    handing(tmp_path, monkeypatch, handed)
    assert redact.redact("x " + handed + " y") == "x sk-ant-REDACTED y"
    assert redact.redact(SAID) == "the value is sk-ant-REDACTED and nothing" \
        " else\n"
    left = "nothing in here\n"
    assert redact.redact(left) is left


def test_a_key_file_too_short_to_be_a_key_is_never_handed(tmp_path,
                                                          monkeypatch):
    path = tmp_path / "keys" / "k.txt"
    path.parent.mkdir()
    path.write_text("password1-is-19char\n", encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_KEY_FILE", str(path))
    p = providers.build("claude-api")
    assert p.refuses() == (str(path) + " holds 19 characters, and a key is"
                           " 20 or more: claude-api reads its key from it")
    with pytest.raises(connectors.NoKey):
        connectors.key_of(p)
    assert redact.redact("password1-is-19char") == "password1-is-19char"
    path.write_text("password1-is-20chars\n", encoding="utf-8")
    assert connectors.key_of(p) == "password1-is-20chars"
    assert redact.redact("x password1-is-20chars") == "x sk-ant-REDACTED"


def test_a_recording_keeps_no_key(tmp_path):
    rec = recording.Recorder(Says())
    rec.at("worker.md", None)
    assert rec.ask("go").text == SAID
    path = tmp_path / recording.FILE
    rec.save(path)
    text = path.read_text(encoding="utf-8")
    assert KEY not in text
    [call] = json.loads(text)["calls"]
    assert call["say"] == redact.redact(SAID)
    assert call["detail"] == "failed with sk-ant-REDACTED"


def test_the_run_s_record_keeps_no_key(tmp_path, monkeypatch):
    d = tmp_path / "flows" / "leaky"
    d.mkdir(parents=True)
    (d / "worker.md").write_text("# worker\n\ndo it.\n", encoding="utf-8")
    (d / "instructions.md").write_text("the flow.\n", encoding="utf-8")
    (d / "flow.yaml").write_text(
        "name: leaky\nsteps:\n  - role: worker\n    prompt: worker.md\n"
        "provider:\n  provider: fake\n  reply: " + json.dumps(SAID) + "\n",
        encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(sys, "argv", ["run.py", "leaky", "--force"])
    monkeypatch.setattr(resume, "JOURNAL", None)
    assert engine.main() == 0
    written = [p for p in state.RUNS.rglob("*") if p.is_file()]
    seen = "".join(p.read_text(encoding="utf-8") for p in written)
    assert "sk-ant-REDACTED" in seen
    for p in written:
        assert KEY not in p.read_text(encoding="utf-8"), p


@pytest.mark.parametrize("brk", ["\n", "\r\n", "\n    ", "\r\n\t", "\\n",
                                 "\\r\\n  "])
def test_a_handed_key_broken_over_lines_at_any_place_is_redacted(
        brk, monkeypatch):
    for key in ("decoy-gateway-bearer-0002", KEY):
        monkeypatch.setattr(redact, "HANDED", {key})
        for at in range(1, len(key)):
            text = "401 for " + key[:at] + brk + key[at:] + " today"
            assert redact.redact(text) == \
                "401 for sk-ant-REDACTED today", (key, at)
        thrice = key[:4] + brk + key[4:12] + brk + key[12:]
        assert redact.redact("a " + thrice + "\n") == "a sk-ant-REDACTED\n"


def test_a_line_break_in_ordinary_text_is_left_beside_a_handed_key(
        monkeypatch):
    key = "decoy-gateway-bearer-0003"
    monkeypatch.setattr(redact, "HANDED", {key})
    for text in ("decoy-gateway\nbearer-0003", "decoy-gateway-\n\nthen",
                 "decoy-gateway- bearer-0003", key[:-1] + "\n"):
        assert redact.redact(text) is text

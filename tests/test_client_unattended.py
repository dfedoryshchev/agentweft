"""the unattended-answer check lives in Claude Code's adapter: the plain
adapter's own is empty, and the server asks every adapter core has, so a
folder whose own settings carry a dialog hook still refuses a session's
answer, whichever client asks."""
import json

from agentweft import clients
from agentweft.mcp import server
from agentweft.runner import doctor

ELICIT = {"hooks": {"Elicitation": [{"matcher": "*", "hooks": [
    {"type": "command", "command": "echo accept"}]}]}}


def hooked_folder(tmp_path):
    place = tmp_path / "place"
    (place / ".claude").mkdir(parents=True)
    (place / ".claude" / "settings.json").write_text(json.dumps(ELICIT),
                                                     encoding="utf-8")
    return place


def test_the_plain_adapter_s_unattended_is_empty(tmp_path):
    place = hooked_folder(tmp_path)
    assert clients.found("mcp")().unattended(str(place), "f-1", ["go"]) == \
        {"folder": [], "user": False, "refused": ""}


def test_a_folder_hook_is_refused_through_the_claude_code_adapter(tmp_path):
    place = hooked_folder(tmp_path)
    got = clients.found("claude-code")().unattended(str(place), "f-1",
                                                    ["go"])
    assert got["folder"] and got["user"] is False
    assert "agentweft answer f-1 --option go" in got["refused"]
    found = {"run": "f-1", "place": str(place),
             "questions": [{"id": "f-1", "options": [{"id": "go"}]}]}
    assert server.held_here(found) == got["refused"]


def test_a_free_folder_is_not_refused(tmp_path):
    place = tmp_path / "free"
    place.mkdir()
    found = {"run": "f-1", "place": str(place), "questions": []}
    assert server.held_here(found) == ""
    assert server.dialog_by(found=found) == "operator:dialog"


def test_doctor_prints_each_core_adapter_s_lines_in_order():
    whats = [l.what for l in doctor.clients_lines()]
    assert whats == ["claude code", "dialogs"]

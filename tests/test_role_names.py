"""what the operator reads names a role by its name, never its id: `list
--brief` said "lead ba" for summarise-and-check (his aw-try9 item 8). the
ids stay in data: `list --json`, the flow files and the record."""
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import pytest

from test_supervisor_skill import REPO, listed, ran

from agentweft.clients.claude_code import render
from agentweft.roles import names


def test_list_brief_names_each_lead_by_its_role_s_name(monkeypatch):
    code, out = ran(["agentweft", "list", "--brief", "--flows",
                     str(REPO / "flows")], monkeypatch)
    assert code == 0, out
    line = [l for l in out.split("\n")
            if l.startswith("summarise-and-check: ")][0]
    assert "; lead business analyst;" in line + ";", line
    for l in out.split("\n"):
        assert "lead ba" not in l.replace("lead business analyst", ""), l


def test_list_json_keeps_the_lead_s_id(monkeypatch):
    whole = listed(monkeypatch, "--flows", str(REPO / "flows"))
    lead = [f["lead"] for f in whole["flows"]
            if f["name"] == "summarise-and-check"]
    assert lead == ["ba"]


@pytest.mark.parametrize("role, name", [
    ("ba", "business analyst"), ("ba.md", "business analyst"),
    ("architect", "architect"), ("planner", "planner"),
    ("worker", "worker"), ("someone", "someone"), ("", "")])
def test_a_role_s_name(role, name):
    assert names.name_of(role) == name


@pytest.mark.parametrize("line, want", [
    ("- a doubt (ba)", "- a doubt (business analyst)"),
    ("  raised by ba, planner", "  raised by business analyst, planner"),
    ("  settled by ba: the spec", "  settled by business analyst: the spec"),
    ("- stopped at ba.md", "- stopped at ba.md"),
    ("- see runs/ba/x and docs/ba-notes", "- see runs/ba/x and docs/ba-notes"),
    ("- a banana and a babel", "- a banana and a babel"),
    ("- should ba run first? (ba, 2 times)",
     "- should ba run first? (business analyst, 2 times)"),
    ("- the run's own words (ba is a step)", "- the run's own words (ba is a"
     " step)"),
])
def test_a_line_says_a_role_by_its_name_and_keeps_file_names(line, want):
    assert names.named(line) == want


def test_the_end_view_names_a_role_by_its_name():
    head = "\n".join(["# f f-1: done", "", "## the one decision",
                      "- which date counts?", "  raised by ba", "",
                      "## not done", "doubts, left as they are:",
                      "- the spec names no zone (ba)"])
    seen = render.view(head)
    assert seen == [["waits on you:", "- which date counts?",
                     "  raised by business analyst"],
                    ["to know:", "- the spec names no zone (business"
                     " analyst)"]], seen

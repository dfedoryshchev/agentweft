"""no page a step is sent teaches it to fix what it found beside the request.

the planners, the tester, the lead's page on a disputed decision and the
handoff page every step ends on teach the rule the runner holds: such a
defect is reported with its line, the spec line it breaks and what right
looks like, and nobody plans, tests or fixes it in the run.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.runner import handoff, lead

ROOT = Path(__file__).resolve().parent.parent
PAGES = sorted(p.relative_to(ROOT).as_posix() for d in (
    "flows", "agentweft/fragments", "agentweft/roles")
    for p in (ROOT / d).rglob("*.md"))
OLD = ("already at", "SIBLING TEST", "fixes that breach", "`fix: ",
       "behaviour: fix:", "whether you fixed it or not", "sibling path")


def flat(rel):
    return " ".join((ROOT / rel).read_text(encoding="utf-8").split())


def test_there_are_pages_to_read():
    assert "flows/build-feature/planner.md" in PAGES
    assert "agentweft/fragments/handoff.md" in PAGES


@pytest.mark.parametrize("rel", PAGES)
def test_no_page_teaches_fixing_an_old_breach(rel):
    said = flat(rel)
    assert [w for w in OLD if w in said] == []


@pytest.mark.parametrize("rel", ["flows/build-feature/planner.md",
                                 "flows/_preset/planner.md"])
def test_the_planner_is_taught_to_report_it_and_not_to_plan_it(rel):
    said = flat(rel)
    assert "is an ADJACENT item of your handoff" in said
    assert "do not plan it" in said
    assert "what right looks like" in said


def test_every_step_is_taught_to_leave_it_and_what_to_say_of_it():
    said = flat("agentweft/fragments/handoff.md")
    assert "do not plan, test or fix it" in said
    assert "what right looks like" in said


def test_the_mark_taught_is_the_one_the_runner_reads():
    lines = (ROOT / "agentweft/fragments/handoff.md").read_text(
        encoding="utf-8").split("\n")
    [taught] = [l.strip() for l in lines
                if l.strip().startswith("on the request's path:")]
    assert taught == "on the request's path: <yes or no>"
    for word in ("yes", "no"):
        assert handoff.on_path(taught.replace("<yes or no>", word)) == word
    assert handoff.on_path(taught) == "unread"
    said = flat("agentweft/fragments/handoff.md")
    assert "whoever wrote the line: that is put right in the run" in said
    assert "`no` when only another path does: the operator decides" in said


def test_the_lead_may_mark_only_the_request_s_own_path_to_be_put_right():
    page = lead.finding_brief("worker.md", "NEEDS: 1. a doubt")
    assert "the request's own path breaks that spec line" in page
    assert "`DECIDED <n>: beside the request`" in page
    assert "was there before the run breaks the line" in page
    assert "`ESCALATE <n>: <why>`, for a question you decided" in page
    told = lead.sibling_wanted("planner.md", ["a mark"])
    assert "what was there before the run stays as it is" in told
    assert "SIBLING TEST" not in told

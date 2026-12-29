"""under `retro_edits: observe` a test the retro adds stays when the lead
confirms it and the flow's whole test run is green on the tree the retro
leaves; a red one, a changed test, one the lead did not confirm and every
doc edit are put back and kept as proposed."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import retrofence
from agentweft.orchestrate import decisions
from agentweft.runner import lead, retro, stops
from test_commit_modes import CASES, TESTER, WORKER, a_place, git, head
from test_red_order import a_flow
from test_retro_changes import folders, run_build
from test_retro_fence import explain
from test_retro_lead_page import PLANNER, Goes, edit_entries, handoff
from test_retro_test_gate import (LETTER, LETTERS, NOTHING, REPORT_CITE,
                                  START_TEST_CHANGED)

NL = chr(10)
NEW = "tests/test_added.py"
ADDED = LETTER.replace("test_letter", "test_added")
README = "report sorts the names." + NL
REASON = ("The test pins the order the task asks for, and it passes on the"
          " current code. One small slip: its evidence cites report.py:1, the"
          " rule is on line 2.")
CONFIRMS = "EDIT 1: confirm" + NL + REASON + NL


def ran(tmp_path, monkeypatch, writes, says=CONFIRMS, mode="", with_lead=True):
    """a planner (the lead when `with_lead`), a tester and a worker who also
    writes tests/test_letter.py; the retro writes `writes`, and the lead's
    page is answered with `says`. -> the place."""
    place = a_place(tmp_path / "repo")
    a_flow(tmp_path, "build", PLANNER + TESTER + WORKER + "retro: true" + NL
           + "retro_edits: observe" + NL
           + ("lead: planner" + NL if with_lead else "")
           + ("commits: " + mode + NL if mode else ""))
    (tmp_path / "flows" / "build" / "planner.md").write_text(
        "# planner" + NL + NL + "plan it." + NL, encoding="utf-8")
    does = Goes(CASES["red first, then the fix"][1])
    worker_writes, worker_said = does["worker.md"]
    does["worker.md"] = (dict(worker_writes, **{
        "tests/test_letter.py": LETTER}), worker_said)
    does["planner.md"] = [({}, "## plan" + NL + "- count the names" + NL),
                          ({}, says)]
    does["retro.md"] = (writes, explain(sorted(writes), REPORT_CITE) + NOTHING)
    assert run_build(tmp_path, monkeypatch, place, "", does) == stops.EXIT_OK
    return place


def gates():
    return dict((e["path"], (e["gate"], e.get("why", "")))
                for e in edit_entries())


def test_an_added_test_the_lead_confirms_is_kept_and_said_on_the_head(
        tmp_path, monkeypatch):
    place = ran(tmp_path, monkeypatch, {NEW: ADDED})
    assert (place / NEW).read_text(encoding="utf-8") == ADDED
    [entry] = edit_entries()
    assert (entry["gate"], entry["lead"]) == (retrofence.KEPT, lead.CONFIRMED)
    assert "- " + NEW + " (+6 -0): " in handoff()
    assert "; lead: " + lead.CONFIRMED in handoff()
    ruled = decisions.read(place)[-1]
    assert "EDIT 1 " + NEW + ": " + lead.CONFIRMED in ruled.decided
    assert REASON in ruled.decided
    assert retro.OBSERVED_NOTE not in ruled.decided
    patch = (folders()[-1] / retrofence.PATCH).read_text(encoding="utf-8")
    assert "+++ b/" + NEW in patch and "# proposed" not in patch


def test_what_the_lead_says_under_its_confirm_is_on_the_head_beside_the_test(
        tmp_path, monkeypatch):
    """words that take the confirm back are not told from a reason by a
    program, so the person who reads the head sees all of them."""
    ran(tmp_path, monkeypatch, {NEW: ADDED}, "EDIT 1: confirm" + NL
        + "It pins the order the names come in." + NL
        + "- This test is wrong: the spec asks for the input order." + NL + NL
        + "That was the page." + NL)
    said = ("the lead kept it, saying: It pins the order the names come in."
            " This test is wrong: the spec asks for the input order.")
    top, _, rest = handoff().partition(NL + "## ")
    assert "retro: changed " + NEW + "; " + said in top.split(NL)
    [line] = [l for l in rest.split(NL) if l.startswith("- " + NEW + " (+6")]
    assert line.endswith("; lead: " + lead.CONFIRMED + "; " + said)


def test_a_confirm_with_no_reason_puts_no_line_of_the_lead_s_on_the_head(
        tmp_path, monkeypatch):
    place = ran(tmp_path, monkeypatch, {NEW: ADDED}, "EDIT 1: confirm" + NL)
    assert (place / NEW).is_file()
    assert "saying:" not in handoff()


def test_a_kept_added_test_is_in_the_retros_own_commit(tmp_path, monkeypatch):
    place = ran(tmp_path, monkeypatch, {NEW: ADDED}, mode="wip")
    assert git(place, "show", head(place) + ":" + NEW) == ADDED
    assert git(place, "log", "-1", "--format=%s").startswith(
        "retro: kept " + NEW)


def test_a_test_added_to_a_module_the_run_started_with_is_kept(tmp_path,
                                                              monkeypatch):
    place = tmp_path / "repo"
    more = START_TEST_CHANGED.replace("['c', 'b', 'a']", "['b', 'a']").replace(
        "['a', 'b', 'c']", "['a', 'b']")
    more += NL + NL + "def test_one():" + NL + "    assert report(['a']) == [" \
        "'a']" + NL
    ran(tmp_path, monkeypatch, {"tests/test_report.py": more})
    assert (place / "tests/test_report.py").read_text(encoding="utf-8") == more


@pytest.mark.parametrize("rel, text, why", [
    (NEW, ADDED.replace("== ['q']", "== ['r']"), retrofence.NOT_GREEN),
    ("tests/test_report.py", START_TEST_CHANGED,
     "it changes a test the run started with"),
    ("tests/test_letter.py", LETTERS, retro.OBSERVING),
    (NEW, None, retro.OBSERVING),
    ("README.md", README, retro.OBSERVING)],
    ids=["a red test", "a changed start test", "a changed test of the run's",
         "a module with no test", "a doc"])
def test_what_is_no_green_added_test_is_put_back(tmp_path, monkeypatch, rel,
                                                 text, why):
    place = tmp_path / "repo"
    text = text or "import report" + NL
    ran(tmp_path, monkeypatch, {rel: text})
    gate, said = gates()[rel]
    assert gate == retrofence.RESTORED and (
        said.startswith(why) or said.startswith(retrofence.NOT_GREEN)), said
    path = place / rel
    assert not path.exists() or path.read_text(encoding="utf-8") != text


@pytest.mark.parametrize("says", [
    "looks fine to me" + NL, "EDIT 1: confirm - only if it is needed" + NL,
    "EDIT 1: confirm. But only once the operator agrees." + NL,
    "EDIT 1: confirm. This test is wrong: the spec asks for the input order."
    + NL, "EDIT 1: confirm. " + REASON + NL,
    "EDIT 1: reject - the order is tested already" + NL])
def test_an_added_test_the_lead_did_not_confirm_is_put_back(
        tmp_path, monkeypatch, says):
    place = ran(tmp_path, monkeypatch, {NEW: ADDED}, says)
    assert not (place / NEW).exists()
    assert gates()[NEW][0] == retrofence.RESTORED


def test_with_no_lead_an_added_test_is_put_back(tmp_path, monkeypatch):
    place = ran(tmp_path, monkeypatch, {NEW: ADDED}, with_lead=False)
    assert not (place / NEW).exists()
    assert gates()[NEW] == (retrofence.RESTORED, retro.OBSERVING)


BOTH = "EDIT 1: confirm" + NL + "EDIT 2: confirm" + NL


def test_a_doc_goes_back_and_the_added_test_beside_it_stays_when_still_green(
        tmp_path, monkeypatch):
    place = ran(tmp_path, monkeypatch, {"README.md": README, NEW: ADDED},
                BOTH)
    assert not (place / "README.md").exists()
    assert (place / NEW).is_file()
    assert gates() == {"README.md": (retrofence.RESTORED, retro.OBSERVING),
                       NEW: (retrofence.KEPT, "")}


def test_an_added_test_that_is_red_once_the_doc_is_back_goes_back_too(
        tmp_path, monkeypatch):
    reads = ("from pathlib import Path" + NL + NL + NL
             + "def test_the_readme_says_it():" + NL
             + "    assert Path('README.md').exists()" + NL)
    place = ran(tmp_path, monkeypatch, {"README.md": README, NEW: reads},
                BOTH)
    assert not (place / "README.md").exists()
    assert not (place / NEW).exists()
    gate, why = gates()[NEW]
    assert gate == retrofence.RESTORED
    assert why.startswith(retrofence.NOT_GREEN)
    ruled = decisions.read(place)[-1].decided
    assert "EDIT 1 README.md: " + lead.CONFIRMED + ", " \
        + retro.OBSERVED_NOTE + ";" in ruled
    assert "EDIT 2 " + NEW + ": " + lead.CONFIRMED + ", put back since: " \
        + retrofence.NOT_GREEN.strip() in ruled


def test_a_decision_that_cannot_be_recorded_is_said_and_ends_no_run(
        tmp_path, monkeypatch):
    def refused(*args):
        raise ValueError("decisions.md is a link")
    monkeypatch.setattr(retro, "page_ruled", refused)
    place = ran(tmp_path, monkeypatch, {NEW: ADDED})
    assert (place / NEW).is_file()
    assert retro.PAGE_UNRULED + "ValueError: decisions.md is a link" in \
        handoff()

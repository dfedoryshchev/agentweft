"""the retro's call is granted edits only on a run that finished, in a place
with a start commit, in a flow with a step that writes tests or product,
through the edit tools' hook, and where the fence could read the place;
anywhere else it keeps `read`. `retro_edits:` says on, off or observe, and
a flow that names none observes: every edit the gates and the lead keep is
put back after them and kept as proposed."""
import sys
import textwrap
import types
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft import providers, runner
from agentweft.flow import spec
from agentweft.guardrails import retrofence, writes
from agentweft.providers import cli_provider
from agentweft.roles import resolver
from agentweft.runner import retro, stops, upkeep
from agentweft.runner.engine import Run
from test_commit_modes import a_place, head
from test_retro_fence import (explain, fixed_readme, folders, last_line,
                              recorded, renamed_place, retro_page, the_run)

NL = chr(10)
WORKS = [{"role": "worker", "prompt": "worker.md", "writes": "product"}]


def claude(grant, where):
    return providers.build({"provider": "cli", "command": "claude"},
                           grant=grant, where=str(where))


def a_run(place, steps=WORKS, mode=None, start=True):
    fm = {"name": "build", "retro": True, "steps": steps}
    if mode is not None:
        fm["retro_edits"] = mode
    return types.SimpleNamespace(
        fm=fm, workdir=place, start=types.SimpleNamespace(
            start=head(place) if start else None, root=place, loose={}))


@pytest.mark.parametrize("said, want", [
    (None, retro.OBSERVE), ("on", retro.ON), (True, retro.ON),
    ("off", retro.OFF), (False, retro.OFF), ("observe", retro.OBSERVE)])
def test_retro_edits_is_on_off_or_observe_and_observe_when_unsaid(said,
                                                                   want):
    assert retro.edits_mode({} if said is None else {"retro_edits": said}) \
        == want


def test_a_word_retro_edits_does_not_know_is_refused(monkeypatch):
    with pytest.raises(ValueError, match="retro_edits"):
        retro.edits_mode({"retro_edits": "maybe"})
    base = {"name": "x", "steps": [{"role": "worker"}]}
    assert spec.check(dict(base, retro_edits="maybe")) != []
    assert spec.check(dict(base, retro_edits=1)) != []
    for said in ("on", "off", "observe", True, False):
        assert spec.check(dict(base, retro_edits=said)) == [], said


def test_the_environment_sets_it_for_a_flow_that_names_none(monkeypatch):
    monkeypatch.setenv("AGENTWEFT_RETRO_EDITS", "on")
    assert retro.edits_mode({}) == retro.ON
    assert retro.edits_mode({"retro_edits": "observe"}) == retro.OBSERVE


@pytest.mark.parametrize("said", ["none", "spec"])
def test_a_step_that_writes_nothing_or_the_spec_opens_no_edits(said):
    fm = spec.load({"name": "x", "steps": [{"role": "a", "writes": said}]})
    assert writes.declared(fm)
    assert not retro.writes_work(fm)


@pytest.mark.parametrize("said", ["tests", "product"])
def test_a_step_that_writes_tests_or_product_opens_them(said):
    assert retro.writes_work({"steps": [{"role": "a", "writes": "none"},
                                        {"role": "b", "writes": said}]})


def test_a_finished_run_grants_the_cli_retro_the_edit_tools_behind_its_hook(
        tmp_path):
    place = a_place(tmp_path / "repo")
    used = claude(list(retro.GRANT), place)
    why, before = retro.armed(a_run(place), used, stops.DONE)
    assert why == ""
    assert before is not None
    assert used.grant == retro.EDIT_GRANT
    assert "Write" in used.hooked()
    fenced = cli_provider.fence(used.grant)
    tools = fenced[fenced.index("--tools") + 1].split(",")
    assert "Write" in tools and "Edit" in tools and "Bash" not in tools
    assert "--restricted" not in fenced


@pytest.mark.parametrize("change, outcome, want", [
    ({"mode": "off"}, stops.DONE, retro.EDITS_OFF),
    ({}, stops.OUTCOME[stops.GATE], retro.NOT_DONE),
    ({"start": False}, stops.DONE, retro.NO_START_COMMIT),
    ({"steps": [{"role": "planner", "writes": "none"}]}, stops.DONE,
     retro.NO_WRITER),
    ({"steps": [{"role": "ba", "writes": "spec"}]}, stops.DONE,
     retro.NO_WRITER),
    # the run takes no start commit of a flow that writes nothing
    ({"steps": [{"role": "planner", "writes": "none"}], "start": False},
     stops.DONE, retro.NO_WRITER)])
def test_anywhere_else_the_cli_retro_keeps_read_and_is_not_fenced(
        tmp_path, change, outcome, want):
    place = a_place(tmp_path / "repo")
    used = claude(list(retro.GRANT), place)
    argv = used.argv("x")[0]
    why, before = retro.armed(a_run(place, **change), used, outcome)
    assert why == want
    assert before is None
    assert used.grant == retro.GRANT
    assert used.argv("x")[0] == argv
    assert "--restricted" in argv


def test_a_command_that_is_not_claude_keeps_read(tmp_path):
    place = a_place(tmp_path / "repo")
    used = providers.build({"provider": "cli", "command": "other"},
                           grant=list(retro.GRANT), where=str(place))
    why, before = retro.armed(a_run(place), used, stops.DONE)
    assert why == retro.NO_HOOK
    assert used.grant == retro.GRANT
    assert before is not None


def test_the_retro_is_told_whether_it_may_edit():
    asked = retro.prompt("r-1", "f", "done", Path("."), [],
                         edits=retro.edits_said("", retro.ON))
    assert "- outcome: done" + NL + "- you may edit: yes" + NL in asked
    assert retro.edits_said(retro.NOT_DONE, retro.ON) \
        == "no, " + retro.NOT_DONE
    assert retro.edits_said("", retro.OBSERVE) == (
        "yes, observed: a test you add stays when the lead confirms it and the"
        " flow's tests run green with it; every other edit the runner keeps is"
        " then put back and kept as proposed in retro.patch")


def test_the_role_and_skill_no_longer_say_the_retro_changes_no_file():
    role = " ".join(resolver.role_prompt(retro.STEP).split())
    skill = " ".join(resolver.skill("retro").split())
    assert "it changes no file of the tree for you" not in role
    assert "you change no file of the tree, and the runner makes no change" \
        not in skill
    assert "name each file you changed in an EDITS block" in role
    assert "`- <doc>: edited`" in skill
    assert ("what a later step needs when it opens a file is a fact; what a"
            " reader of the project's docs would be misled by is an edit") \
        in skill


def test_the_edits_block_the_skill_teaches_is_read_as_taught():
    skill = resolver.skill("retro")
    start = skill.index("    EDITS" + NL)
    block = textwrap.dedent(skill[start:skill.index("    END EDITS", start)]
                            + "    END EDITS")
    filled = (block.replace("<the file, from the place>", "README.md")
              .replace("<one of the three a fact's evidence is, below>",
                       'cli.py:3 "--output"'))
    got, why = upkeep.edits_of(filled)
    assert why == ""
    [entry] = got
    assert entry["path"] == "README.md"
    assert entry["why"] and entry["gap"] and entry["evidence"]
    assert "|" not in block


def test_with_retro_edits_on_the_edit_stays(tmp_path, monkeypatch):
    place = renamed_place(tmp_path)
    assert the_run(tmp_path, monkeypatch, place,
                   {"README.md": fixed_readme()}, explain(["README.md"])
                   + "## change first" + NL + "- none" + NL,
                   mode="retro_edits: on" + NL) == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") \
        == fixed_readme()
    [entry] = last_line()["facts"]["edits"]
    assert entry["gate"] == retrofence.KEPT


def test_a_flow_that_names_none_observes_the_edit_and_keeps_it_proposed(
        tmp_path, monkeypatch):
    place = renamed_place(tmp_path)
    readme = recorded("README.md")
    assert the_run(tmp_path, monkeypatch, place,
                   {"README.md": fixed_readme()}, explain(["README.md"])
                   + "## change first" + NL + "- none" + NL, mode="") \
        == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") == readme
    [entry] = last_line()["facts"]["edits"]
    assert (entry["gate"], entry["why"]) == (retrofence.RESTORED,
                                             retro.OBSERVING)
    patch = (folders()[-1] / retrofence.PATCH).read_text(encoding="utf-8")
    assert "# proposed, not applied: README.md" + NL in patch
    assert "# +" in patch and "--output" in patch
    assert "- put back README.md (+1 -1): " + retro.OBSERVING in retro_page()
    assert last_line()["facts"]["tickets"]


def test_retro_edits_off_puts_back_what_the_retro_wrote_anyway(
        tmp_path, monkeypatch):
    place = renamed_place(tmp_path)
    readme = recorded("README.md")
    assert the_run(tmp_path, monkeypatch, place,
                   {"README.md": fixed_readme()}, explain(["README.md"])
                   + "## change first" + NL + "- none" + NL,
                   mode="retro_edits: off" + NL) == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") == readme
    [entry] = last_line()["facts"]["edits"]
    assert entry["why"] == retro.NOT_GRANTED + retro.EDITS_OFF
    assert "tickets" not in last_line()["facts"] \
        or not last_line()["facts"]["tickets"]


def test_a_flow_whose_steps_write_no_work_puts_the_retros_edit_back(
        tmp_path, monkeypatch):
    from test_retro_changes import run_build

    place = renamed_place(tmp_path)
    readme = recorded("README.md")
    steps = ("  - role: worker" + NL + "    prompt: worker.md" + NL
             + "    writes: none" + NL + "retro: true" + NL
             + "retro_edits: on" + NL)
    does = {"worker.md": ({}, "- logcount/cli.py: nothing to change" + NL),
            "retro.md": ({"README.md": fixed_readme()},
                         explain(["README.md"]) + "## change first" + NL
                         + "- none" + NL)}
    assert run_build(tmp_path, monkeypatch, place, steps, does) \
        == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") == readme
    [entry] = last_line()["facts"]["edits"]
    assert entry["why"] == retro.NOT_GRANTED + retro.NO_WRITER


def test_a_flow_with_a_lead_and_an_editing_retro_keeps_a_call_for_its_page(
        tmp_path):
    place = a_place(tmp_path / "repo")
    built = Run("build-feature", runner.config("build-feature"), {},
                provider={"provider": "fake"}, workdir=str(place))
    assert built.budget.lead_page
    assert built.budget.max_calls == 14
    assert built.budget.kept() == 2
    fixed = Run("fix-with-test", runner.config("fix-with-test"), {},
                provider={"provider": "fake"}, workdir=str(place))
    assert not fixed.budget.lead_page
    assert (fixed.budget.max_calls, fixed.budget.kept()) == (10, 1)


@pytest.mark.parametrize("tail, page, cap", [
    ("retro: true" + NL, True, 27),
    ("retro: true" + NL + "retro_edits: off" + NL, False, 26),
    ("retro: false" + NL, False, 25)])
def test_an_unset_cap_gets_the_page_s_call_on_top_too(tmp_path, monkeypatch,
                                                      tail, page, cap):
    from agentweft.runner import prompts
    from test_red_order import a_flow

    place = a_place(tmp_path / "repo")
    a_flow(tmp_path, "build", "  - role: planner" + NL + "    writes: none"
           + NL + "  - role: worker" + NL + "    writes: product" + NL
           + "lead: planner" + NL + tail)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    built = Run("build", runner.config("build"), {},
                provider={"provider": "fake"}, workdir=str(place))
    assert (built.budget.lead_page, built.budget.max_calls) == (page, cap)


def capped(tmp_path, monkeypatch, cap, tail=""):
    from test_retro_changes import run_build

    place = a_place(tmp_path / "repo")
    steps = ("  - role: helper" + NL + "    prompt: tester.md" + NL
             + "    writes: none" + NL
             + "  - role: worker" + NL + "    prompt: worker.md" + NL
             + "    writes: product" + NL
             + "lead: worker" + NL + "retro: true" + NL
             + "max_calls: " + str(cap) + NL + tail)
    does = {"worker.md": ({"app.py": "x = 2" + NL}, "- app.py: done" + NL)}
    return run_build(tmp_path, monkeypatch, place, steps, does, None,
                     "--skip-tests", "a change")


@pytest.mark.parametrize("tail", ["", "retro_edits: off" + NL])
def test_a_flow_with_its_own_cap_loses_no_step_call_to_the_page(
        tmp_path, monkeypatch, tail):
    assert capped(tmp_path, monkeypatch, 3, tail) == stops.EXIT_OK


def test_an_operator_s_cap_flag_on_an_unset_flow_loses_no_step_call(
        tmp_path, monkeypatch):
    from test_retro_changes import run_build

    place = a_place(tmp_path / "repo")
    steps = ("  - role: helper" + NL + "    prompt: tester.md" + NL
             + "    writes: none" + NL
             + "  - role: worker" + NL + "    prompt: worker.md" + NL
             + "    writes: product" + NL
             + "lead: worker" + NL + "retro: true" + NL)
    does = {"worker.md": ({"app.py": "x = 2" + NL}, "- app.py: done" + NL)}
    assert run_build(tmp_path, monkeypatch, place, steps, does, None,
                     "--skip-tests", "a change", "--max-calls", "3") \
        == stops.EXIT_OK


def test_an_operator_s_cap_setting_on_an_unset_flow_gets_the_retro_s_call_only(
        tmp_path, monkeypatch):
    from agentweft.runner import prompts, settings
    from test_red_order import a_flow

    place = a_place(tmp_path / "repo")
    a_flow(tmp_path, "build", "  - role: planner" + NL + "    writes: none"
           + NL + "  - role: worker" + NL + "    writes: product" + NL
           + "lead: planner" + NL + "retro: true" + NL)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    monkeypatch.setenv(settings.env_name("max_calls"), "5")
    built = Run("build", runner.config("build"), {},
                provider={"provider": "fake"}, workdir=str(place))
    assert (built.budget.lead_page, built.budget.max_calls,
            built.budget.kept()) == (False, 6, 1)


@pytest.mark.parametrize("tail, page, kept", [
    ("", False, 1), ("retro_edits: observe" + NL, True, 2),
    ("retro_edits: on" + NL, True, 2), ("retro_edits: off" + NL, False, 1)])
def test_only_a_flow_that_names_retro_edits_keeps_the_page_s_call_in_its_cap(
        tmp_path, monkeypatch, tail, page, kept):
    from agentweft.runner import prompts
    from test_red_order import a_flow

    place = a_place(tmp_path / "repo")
    a_flow(tmp_path, "build", "  - role: planner" + NL + "    writes: none"
           + NL + "  - role: worker" + NL + "    writes: product" + NL
           + "lead: planner" + NL + "retro: true" + NL + "max_calls: 6" + NL
           + tail)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    built = Run("build", runner.config("build"), {},
                provider={"provider": "fake"}, workdir=str(place))
    assert (built.budget.lead_page, built.budget.max_calls,
            built.budget.kept()) == (page, 6, kept)


def test_a_place_over_the_fence_s_total_is_not_granted_edits(
        tmp_path, monkeypatch):
    place = a_place(tmp_path / "repo")
    monkeypatch.setattr(retrofence, "HOLD_TOTAL", 1)
    used = claude(list(retro.GRANT), place)
    why, before = retro.armed(a_run(place), used, stops.DONE)
    assert why == retro.PLACE_TOO_BIG
    assert used.grant == retro.GRANT


def test_a_pinned_provider_with_no_grant_gets_the_edit_tools_only(tmp_path):
    place = a_place(tmp_path / "repo")
    used = claude(None, place)
    why, before = retro.armed(a_run(place), used, stops.DONE)
    assert why == ""
    assert used.grant == retro.EDIT_GRANT


def test_the_edit_grant_is_put_back_right_after_the_retro_s_call(
        tmp_path, monkeypatch):
    from test_retro_lead_page import led

    seen = []
    real = retro.reviewed

    def paged(run, *rest):
        used = run.by_step.get(retro.STEP, run.provider)
        seen.append(list(used.grant or []))
        return real(run, *rest)
    monkeypatch.setattr(retro, "reviewed", paged)
    code, _ = led(tmp_path, monkeypatch, "EDIT 1: confirm" + NL)
    assert code == stops.EXIT_OK
    assert seen == [retro.GRANT]


def test_a_cap_of_two_keeps_the_retro_its_call_when_the_page_does_not_fit():
    from agentweft.guardrails import budget

    b = budget.Budget(max_calls=2)
    b.retro, b.lead_page = True, True
    assert b.kept() == 1
    b.max_calls = 1
    assert b.kept() == 0


def test_the_fence_s_shape_list_holds_every_line_the_grant_stands_on():
    import re

    from test_retro_fence_shapes import HOOK_LINES, NAMES

    numbers = set(int(re.match(r"^[a-g](\d+) ", n).group(1)) for n in NAMES)
    assert numbers | set(HOOK_LINES) == set(range(1, 55))


def test_the_docs_name_the_shipped_caps_with_the_page_call():
    text = " ".join(open("docs/writing-a-flow.md", encoding="utf-8").read()
                    .split())
    assert "build-feature 14" in text
    assert "retro_edits" in text

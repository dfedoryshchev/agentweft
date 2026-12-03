import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.flow import spec
from agentweft.orchestrate import project, workflow
from agentweft.providers import schema
from agentweft.runner import models

FOUR = ("light", "standard", "strong", "frontier")
NEW = {"high": "strong", "mid": "standard", "low": "light"}


def a_flow(**step):
    return {"name": "x", "steps": [dict({"role": "worker"}, **step)]}


def test_the_flow_words_are_the_four_the_connectors_map():
    assert spec.TIERS == FOUR
    assert spec.TIERS == schema.TIERS


@pytest.mark.parametrize("tier", FOUR)
def test_a_step_asks_a_tier_under_tier(tier):
    assert spec.check(a_flow(tier=tier)) == []
    assert spec.load(a_flow(tier=tier)).steps[0]["tier"] == tier


@pytest.mark.parametrize("old,new", sorted(NEW.items()))
def test_an_old_word_on_a_step_is_refused_with_the_new_one(old, new):
    assert spec.check(a_flow(tier=old)) == [
        "step 0: tier " + old + " is an old tier word; write " + new]


def test_a_word_that_is_no_tier_is_refused_with_the_four():
    assert spec.check(a_flow(tier="huge")) == [
        "step 0: tier should be one of light, standard, strong, frontier"]


def test_the_old_key_is_refused_with_the_new_one():
    assert spec.check(a_flow(model="high")) == [
        "step 0: model is now tier; write tier: strong"]
    assert spec.check(a_flow(model="opus")) == [
        "step 0: model is now tier, one of light, standard, strong,"
        " frontier; a model id goes on the operator's connector"]


def test_the_flows_tier_map_takes_the_four_and_names_the_new_word():
    raw = dict(a_flow(), tiers={"worker": "standard"})
    assert spec.check(raw) == []
    raw = dict(a_flow(), tiers={"worker": "mid"})
    assert spec.check(raw) == ["tiers: worker: mid is an old tier word;"
                               " write standard"]


def test_the_runner_reads_a_steps_tier():
    fm = spec.load(a_flow(tier="light"))
    assert models.choose(fm.steps[0], fm, {}) == ("light", "step")


@pytest.mark.parametrize("old, new", sorted(NEW.items()))
def test_the_run_flag_refuses_an_old_tier_word_naming_the_tier_to_write(
        old, new):
    assert all(models.is_tier(word) for word in FOUR)
    assert not models.is_tier(old)
    assert not models.is_tier("claude-opus-5-5")
    with pytest.raises(ValueError) as said:
        models.chosen(["run.py", "f", "--model-for", "reviewer=" + old])
    assert "--tier-for reviewer=" + new in str(said.value)


def test_every_shipped_seat_asks_a_tier_and_none_says_model():
    wf = workflow.load()
    files = [a.prompt() for p in wf.phases for a in p.agents]
    files.append(workflow.root() / (wf.lead + ".md"))
    assert files
    for path in files:
        said = workflow.frontmatter(path)
        assert "model" not in said, path
        assert said.get("tier") in FOUR, path


def test_a_seat_arrives_as_a_step_with_its_tier():
    assert workflow.Agent("architect").step() == {
        "role": "architect", "tier": "strong", "tools": ["read", "grep"]}
    assert workflow.Agent("doc-researcher").step()["tier"] == "standard"


def test_a_seat_file_still_saying_model_is_refused_at_load(tmp_path):
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "architect.md").write_text(
        "---\nname: architect\nmodel: high\n---\n", encoding="utf-8")
    was = workflow.ROOT[0]
    workflow.ROOT[0] = str(tmp_path)
    try:
        with pytest.raises(ValueError) as e:
            workflow.Workflow({"name": "x", "phases": [
                {"name": "p", "agents": ["architect"]}]})
    finally:
        workflow.ROOT[0] = was
    assert "model is now tier; write tier: strong" in str(e.value)


def test_a_project_role_asks_a_tier():
    base = {"project": {"name": "x"}}
    assert project.check(dict(base, roles={"architect": {"tier": "strong"}})) \
        == []
    assert project.check(dict(base, roles={"architect": {"tier": "high"}})) \
        == ["roles: architect: tier high is an old tier word; write strong"]
    assert project.check(dict(base, roles={"architect": {"model": "low"}})) \
        == ["roles: architect: model is now tier; write tier: light"]


def test_the_example_project_file_loads_on_the_new_words():
    p = project.read(project.example())
    assert p.role("architect")["tier"] == "strong"
    assert p.role("doc-researcher")["tier"] == "light"


TAUGHT_OLD = [
    re.compile(r"`model: (" + "|".join(sorted(NEW) + list(FOUR)) + r")`"),
    re.compile(r"ids live in the environment"),
    re.compile(r"\(its `model:`\)"),
    re.compile(r"`model` and `tools`"),
    re.compile(r"wins over a `model` named inside a `provider:` block;"),
    re.compile(r"says on stderr which connector serves it"),
    re.compile(r"then a connector the step or the flow names, then"),
]


def test_no_page_teaches_the_step_key_a_load_refuses():
    pages = [Path("README.md")] + sorted(Path("docs").glob("*.md"))
    hits = [str(page) + ":" + str(n) + ": " + line.strip()
            for page in pages
            for n, line in enumerate(
                page.read_text(encoding="utf-8").splitlines(), 1)
            if any(p.search(line) for p in TAUGHT_OLD)]
    assert hits == []

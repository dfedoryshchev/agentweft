import pathlib
import sys

sys.path.insert(0, ".")
from agentweft import runner
from agentweft.runner import prompts


def flows_in(root):
    return sorted(p.name for p in pathlib.Path(root).iterdir()
                  if p.is_dir() and not p.name.startswith("_"))


def test_every_shipped_flow_parses():
    for name in flows_in("flows"):
        spec = runner.config(name)
        assert spec.name
        assert spec.steps


def test_every_shipped_flow_is_named_as_its_folder():
    """the tier table keys a flow's defaults by its name, so a name that is
    not its folder's asks no default tier."""
    from agentweft import tiers

    for name in flows_in("flows"):
        named = runner.config(name).name
        assert tiers.default_of(named, "retro"), name
        assert named == name


def test_every_kept_flow_is_named_as_its_folder_and_has_its_defaults():
    """a flow kept beside the shipped ones (the preset) runs by its folder's
    name, so its retro and its seats ask the table's default as a shipped
    flow's do."""
    from agentweft import tiers

    assert "_preset" in tiers.KEPT
    for name in tiers.KEPT:
        named = runner.config(name).name
        assert named == name
        assert tiers.default_of(named, "retro") == {"tier": "frontier"}, name
        for role in tiers.roles_of("flows")[name]:
            assert tiers.default_of(named, role), (name, role)


def test_every_step_resolves_to_a_prompt():
    """from the flow's own file, or from the role library, or both.

    it used to be a file-exists check on the flow folder. a role the library
    writes for does not need a file there any more, so what has to hold is
    that the step ends up with something to send.
    """
    for name in flows_in("flows"):
        for step in runner.steps(name):
            assert prompts.read(name, step).strip(), (name, step)


def test_every_flow_declares_what_it_promises():
    for name in flows_in("flows"):
        spec = runner.config(name)
        assert spec.promises.invariants, name


def test_only_the_per_diff_flow_stays_out_of_the_journal():
    off = [name for name in flows_in("flows")
           if runner.config(name).get("journal", True) is False]
    assert off == ["code-review"]


def test_a_flow_that_builds_a_feature_ships():
    assert "build-feature" in flows_in("flows")
    spec = runner.config("build-feature")
    assert [s["role"] for s in spec.steps] == ["planner", "tester", "worker",
                                               "reviewer", "reviewer"]
    reviewers = [s for s in spec.steps if s["role"] == "reviewer"]
    assert [s["on_redo"] for s in reviewers] == ["worker", "worker"]


def test_the_examples_parse_too():
    prompts.FLOW_ROOT[0] = "examples"
    try:
        for name in flows_in("examples"):
            spec = runner.config(name)
            assert spec.steps
            for step in runner.steps(name):
                assert prompts.read(name, step).strip(), (name, step)
    finally:
        prompts.FLOW_ROOT[0] = "flows"


def test_the_examples_read_folders_that_are_in_here():
    # {INBOX} and friends are filled in from a .env, which a fresh clone does
    # not have, so an example asking for one asks for the empty string
    prompts.FLOW_ROOT[0] = "examples"
    try:
        for name in flows_in("examples"):
            for step in runner.steps(name):
                text = prompts.flow_path(name, step).read_text()
                for key in prompts.ENV_KEYS:
                    assert "{" + key + "}" not in text, (name, step, key)
    finally:
        prompts.FLOW_ROOT[0] = "flows"


def test_the_examples_need_no_key():
    prompts.FLOW_ROOT[0] = "examples"
    try:
        for name in flows_in("examples"):
            spec = runner.config(name)
            assert (spec.get("provider") or {}).get("provider") == "fake", name
    finally:
        prompts.FLOW_ROOT[0] = "flows"

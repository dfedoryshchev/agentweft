import sys

from conftest import answering, found

sys.path.insert(0, ".")
from agentweft import providers, runner
from agentweft.flow import spec
from agentweft.orchestrate import workflow
from agentweft.providers import base, cli_provider
from agentweft.roles import resolver
from agentweft.runner import doctor, prompts

TIERED = """name: tiered
steps:
  - role: planner
    prompt: planner.md
    tier: standard
  - role: reviewer
    prompt: reviewer.md
    tier: strong
provider:
  provider: api
"""
NAMED = TIERED.replace("provider: api\n", "provider: api\n  model: the-only-one\n")


def a_flow(tmp_path, text=TIERED):
    """a flow on disk, because Run reads the folder and not just the spec."""
    folder = tmp_path / "tiered"
    folder.mkdir()
    (folder / "flow.yaml").write_text(text, encoding="utf-8")
    (folder / "instructions.md").write_text("do the thing\n", encoding="utf-8")
    return folder


def a_run(tmp_path, provider=None, text=NAMED):
    a_flow(tmp_path, text)
    # FLOW_ROOT and ROOT are one-item lists, so monkeypatch cannot hold them
    # and the repo's own tests put them back by hand.
    was = prompts.FLOW_ROOT[0]
    prompts.FLOW_ROOT[0] = str(tmp_path)
    try:
        fm = runner.config("tiered")
        by_role = resolver.resolve(fm.raw, prompts.flow_path("tiered"))
        return runner.Run("tiered", fm, by_role, provider=provider)
    finally:
        prompts.FLOW_ROOT[0] = was


def test_a_step_may_declare_a_model_tier():
    s = spec.load({"name": "x", "steps": [{"role": "planner",
                                           "tier": "standard"}]})
    assert s.steps[0]["tier"] == "standard"


def test_a_model_name_where_a_tier_belongs_is_refused():
    """the point of a tier is that it is not a version string.

    `tier: opus` in a flow file is the thing the workflow header says was
    taken out of the prompts on the way over, arriving again by the back door.
    """
    bad = spec.check({"name": "x", "steps": [{"role": "planner", "tier": "opus"}]})
    assert bad == ["step 0: tier should be one of light, standard, strong,"
                   " frontier"]


def test_the_api_provider_reads_no_model_out_of_the_environment(monkeypatch):
    monkeypatch.setenv("MODEL_STRONG", "a-big-one")
    monkeypatch.setenv("MODEL", "the-only-one")
    monkeypatch.setenv("EFFORT", "max")
    p = providers.build({"provider": "api"})
    assert p._model() == ""
    assert p.own_effort() == ""


def test_a_model_named_in_the_flow_file_still_wins(monkeypatch):
    """same order as every other setting: the more specific source wins.

    `provider: {model: ...}` names one model. `tier: strong` asks for a class
    of model. saying both means you have already answered the question.
    """
    monkeypatch.setenv("MODEL_STRONG", "a-big-one")
    p = providers.build({"provider": "api", "model": "the-one-i-said"},
                        tier="strong")
    assert p._model() == "the-one-i-said"


def test_the_check_says_which_tier_it_could_not_resolve(monkeypatch):
    monkeypatch.setenv("API_KEY", "x")
    monkeypatch.delenv("MODEL", raising=False)
    ok, detail = providers.build({"provider": "api"}).check()
    assert not ok
    assert detail.startswith("no model: map one per tier under models: in"
                             " the operator's connectors file (")


def test_a_command_other_than_claude_is_handed_no_model(monkeypatch):
    """a tier is a model choice and the cli provider is given a command.

    claude's model flag is known (`test_reply_cost.py`). for any other command
    there is no flag here that is ours to add, so the tier is carried and not
    used, and that is written down rather than left to be discovered.
    """
    seen = []

    class Done(object):
        returncode = 0
        stdout = "ok"
        stderr = ""

    def fake_run(argv, **kw):
        seen.append(argv)
        return Done()

    monkeypatch.setattr(cli_provider, "call", answering(fake_run))
    p = providers.build({"provider": "cli", "command": "echo",
                         "model": "m-named"}, tier="strong")
    p.ask("hi")
    assert seen == [[found("echo"), "-p", "hi"]]
    assert p.opts["tier"] == "strong"


def test_the_agent_file_tier_arrives_as_a_flow_step():
    """the tier only. the grant rides along in the same dict now, and what
    the whole step looks like is pinned where the grant is tested."""
    seat = workflow.Agent("architect")
    assert seat.declared()["tier"] == "strong"
    assert seat.step()["tier"] == "strong"


def test_an_agent_with_no_file_declares_nothing():
    seat = workflow.Agent("nobody")
    assert seat.declared() == {}
    assert seat.step() == {"role": "nobody"}


def test_every_seat_carries_the_tier_its_own_file_declares():
    wf = workflow.load()
    for phase in wf.phases:
        for seat, step in zip(phase.agents, phase.spec.steps):
            assert step.get("tier") == seat.declared().get("tier"), seat.name
    tiers = sorted(set(s.get("tier") for p in wf.phases for s in p.spec.steps))
    assert tiers == ["standard", "strong"]


def test_the_vocabulary_walk_opens_the_agent_files_too():
    """the phase side is two files, and only one of them was ever read.

    `terms()` is a fact about the file, so it has to be a fact about both of
    them: the seat is named in workflow.yaml and everything about the seat is
    in the agent's own frontmatter.
    """
    words = workflow.terms()
    assert "agent.tier" in words
    assert "agent.tools" in words
    assert "agent.name" in words


def test_a_file_whose_frontmatter_names_someone_else_is_countable(tmp_path):
    """a copied agent file with a stale name reads the wrong seat's tier.

    countable rather than raised, same as `uncriteried()` - it is a gap in the
    files, not a failure of the loader.
    """
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "architect.md").write_text(
        "---\nname: builder\ntier: strong\ntools: [read]\n---\n", encoding="utf-8")
    was = workflow.ROOT[0]
    workflow.ROOT[0] = str(tmp_path)
    try:
        wf = workflow.Workflow({"name": "x",
                                "phases": [{"name": "p", "agents": ["architect"]}]})
        assert [a.name for a in workflow.misnamed(wf)] == ["architect"]
    finally:
        workflow.ROOT[0] = was


def test_every_shipped_agent_file_names_itself():
    assert workflow.misnamed() == []


def test_a_step_with_a_tier_gets_a_provider_that_knows_it(tmp_path):
    """the tier has to reach a provider or it is decoration again.

    the step names no provider of its own, so before this the step had no
    entry in `by_step` at all and the tier had nowhere to be read.
    """
    run = a_run(tmp_path)
    assert run.by_step["planner.md"].opts["tier"] == "standard"
    assert run.by_step["reviewer.md"].opts["tier"] == "strong"
    assert run.by_step["planner.md"].name == "api"


def test_a_step_tier_on_no_connector_and_no_model_is_refused(tmp_path):
    try:
        a_run(tmp_path, text=TIERED)
    except ValueError as e:
        said = str(e)
    else:
        said = ""
    assert said.startswith("tier standard is mapped by a connector, and this"
                           " step runs on none")


def doctor_lines(root):
    """-> the provider lines `agentweft doctor` makes for the flows in
    `root`, each as level, what and detail on one line."""
    was = prompts.FLOW_ROOT[0]
    prompts.FLOW_ROOT[0] = str(root)
    try:
        got = doctor.provider_lines(doctor.flows_in(root))
    finally:
        prompts.FLOW_ROOT[0] = was
    return ["  " + l.level.ljust(5) + l.what + "  " + l.detail for l in got]


def test_the_provider_check_asks_about_each_tier_it_finds(tmp_path, capsys, monkeypatch):
    """a tier is configuration, so `agentweft doctor` has to see it.

    each tier gets its own line, read off the block the step is built from.
    """
    a_flow(tmp_path, NAMED)
    monkeypatch.setenv("API_KEY", "x")
    for key in ("MODEL", "MODEL_HIGH", "MODEL_MID", "EFFORT", "EFFORT_MID",
                "EFFORT_HIGH"):
        monkeypatch.delenv(key, raising=False)
    lines = doctor_lines(tmp_path)
    from agentweft.guardrails import prices

    table = prices.load()
    model = base.model_said("the-only-one").replace(" (" + table.named + ")",
                                                    "")
    assert lines == ["  ok   api standard  " + model
                     + ", effort provider default, prices from "
                     + table.source + " (" + table.checked + ")",
                     "  ok   api strong  " + model + ", effort provider default"]


def test_a_tier_nothing_answers_for_fails_the_check_on_its_own_line(tmp_path, capsys,
                                                                    monkeypatch):
    a_flow(tmp_path)
    monkeypatch.setenv("API_KEY", "x")
    monkeypatch.delenv("MODEL", raising=False)
    monkeypatch.delenv("MODEL_HIGH", raising=False)
    monkeypatch.setenv("MODEL_MID", "a-small-one")
    for key in ("EFFORT", "EFFORT_MID"):
        monkeypatch.delenv(key, raising=False)
    lines = doctor_lines(tmp_path)
    tiered = [l for l in lines if l.startswith("  FAIL tiered  ")]
    assert len(tiered) == 2
    for line, tier in zip(tiered, ("standard", "strong")):
        steps, said = line[len("  FAIL tiered  "):].split(": ", 1)
        assert steps.endswith(".md")
        assert said.startswith("tier " + tier + " is mapped by a connector,"
                               " and this step runs on none")


def test_a_pinned_provider_still_replaces_the_tiered_one(tmp_path):
    """half a run on the pinned provider and half on the flow's own is not a
    comparison of anything - the tier does not buy an exception to that."""
    run = a_run(tmp_path, provider={"provider": "fake"})
    assert run.by_step["planner.md"].name == "fake"
    assert run.provider.name == "fake"

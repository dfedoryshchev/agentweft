"""every call of a run resolved once: who serves it, what it asks, checked
whole, written to selection.json, shown at $0, and what a route failure may
move it to."""
import json
import sys

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft.flow import spec
from agentweft.providers import connectors
from agentweft.runner import cli, engine, selection

from test_path_safety import Full
from test_trace import a_flow, answer, folders, lines

STUB = {"adapter": "stub", "auth": {"kind": "none"},
        "models": {"light": {"model": "m-light", "effort": "low"},
                   "strong": {"model": "m-strong", "effort": "high",
                              "efforts": ["low", "medium", "high"]}}}
OTHER = dict(STUB, models={"strong": {"model": "m-other"}})
SAME = dict(STUB, takeover="auto")


def operator_file(tmp_path, monkeypatch, body):
    path = tmp_path / "op" / "connectors.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(dict({"version": 1}, **body)),
                    encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))
    return path


def flow(**raw):
    base = {"name": "f", "retro": True,
            "steps": [{"role": "worker", "prompt": "worker.md"},
                                   {"role": "reviewer",
                                    "prompt": "reviewer.md"}]}
    return spec.load(dict(base, **raw))


def by_step(table):
    return dict((r["step"], r) for r in table)


def test_every_call_gets_an_entry_keyed_by_its_step_id(tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": STUB}})
    table, bad = selection.resolve(flow(), run_default="s1")
    assert bad == []
    assert [r["step"] for r in table] == ["worker.md", "reviewer.md",
                                         "retro.md"]
    assert all(r["connector"] == "s1" and r["connector_from"] == "run"
               for r in table)


def test_the_most_specific_operator_rule_serves_a_step(tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {
        "connectors": {"s1": STUB, "s2": STUB, "s3": STUB},
        "select": {"default": "s1", "roles": {"reviewer": "s2"},
                   "flows": {"f": {"roles": {"worker": ["s3", "s1"]}}}}})
    table = by_step(selection.resolve(flow())[0])
    assert table["worker.md"]["connector"] == "s3"
    assert table["worker.md"]["connector_from"] == \
        "operator rule (flow + role)"
    assert [s["connector"] for s in table["worker.md"]["standing_by"]] == \
        ["s1"]
    assert table["reviewer.md"]["connector"] == "s2"
    assert table["retro.md"]["connector"] == "s1"
    assert table["retro.md"]["connector_from"] == "operator rule (default)"


THREE = dict(STUB, models={"light": {"model": "m-light"},
                           "standard": {"model": "m-standard"},
                           "strong": {"model": "m-strong"}})


@pytest.mark.parametrize("new", ["strong", "standard", "light"])
@pytest.mark.parametrize("rules", ["tiers", "flows"])
def test_a_tier_rule_serves_a_step_s_tier_and_a_run_s_tier(
        tmp_path, monkeypatch, new, rules):
    rule = {new: "s2"}
    operator_file(tmp_path, monkeypatch, {
        "connectors": {"s1": THREE, "s2": THREE},
        "select": dict({"default": "s1"}, **(
            {"tiers": rule} if rules == "tiers"
            else {"flows": {"f": {"tiers": rule}}}))})
    steps = [{"role": "worker", "prompt": "worker.md", "tier": new},
             {"role": "reviewer", "prompt": "reviewer.md"}]
    for table in (selection.resolve(flow(steps=steps))[0],
                  selection.resolve(flow(), {"worker": new})[0]):
        worker = by_step(table)["worker.md"]
        assert worker["connector"] == "s2"
        assert worker["model"] == "m-" + new
        assert by_step(table)["reviewer.md"]["connector"] == "s1"


def test_a_step_s_named_connector_outranks_the_operator_default(
        tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {
        "connectors": {"s1": STUB, "s2": STUB}, "select": {"default": "s1"}})
    fm = flow(steps=[{"role": "worker", "prompt": "worker.md",
                      "provider": "s2"}])
    entry = by_step(selection.resolve(fm)[0])["worker.md"]
    assert (entry["connector"], entry["connector_from"]) == ("s2", "step")


def test_an_inline_block_outranks_the_operator_default(tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {
        "connectors": {"s1": STUB}, "select": {"default": "s1"}})
    fm = flow(provider={"provider": "fake"})
    table = by_step(selection.resolve(fm)[0])
    assert table["worker.md"]["connector"] is None
    assert table["worker.md"]["connector_from"] == "flow (inline block)"


def test_the_run_s_flags_outrank_every_rule(tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {
        "connectors": {"s1": STUB, "s2": STUB, "s3": STUB},
        "select": {"roles": {"worker": "s1"}}})
    table = by_step(selection.resolve(flow(), run_default="s2",
                                     per={"worker": "s3"})[0])
    assert table["worker.md"]["connector"] == "s3"
    assert table["reviewer.md"]["connector"] == "s2"


def test_a_tier_resolves_to_the_rung_with_its_effort_and_price(
        tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": STUB}})
    table = by_step(selection.resolve(flow(), chosen={"worker": "light"},
                                     run_default="s1")[0])
    w = table["worker.md"]
    assert (w["tier"], w["model"], w["effort"], w["effort_from"]) == \
        ("light", "m-light", "low", "connector")
    assert w["effort_sent_back"] == "medium"
    assert w["price"] == "unpriced"
    assert w["tier_from"] == "run"
    assert table["reviewer.md"]["model"] is None


def test_a_priced_model_carries_its_price_entry(tmp_path, monkeypatch):
    priced = dict(STUB, models={"strong": {"model": "claude-opus-5-5"}})
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": priced}})
    entry = by_step(selection.resolve(flow(), chosen={"worker": "strong"},
                                    run_default="s1")[0])["worker.md"]
    assert set(entry["price"]) == {"input", "output", "cache_read"}
    assert float(entry["price"]["input"]) > 0
    json.dumps(entry)


def test_a_pinned_id_is_said_to_be_one(tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": STUB}})
    entry = by_step(selection.resolve(flow(), chosen={"worker": "m-9"},
                                    run_default="s1")[0])["worker.md"]
    assert (entry["model"], entry["model_from"]) == ("m-9", "run (pinned id)")


def test_the_whole_table_is_checked_and_every_failure_listed(
        tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": STUB}})
    table, bad = selection.resolve(
        flow(), chosen={"worker": "frontier", "reviewer": "standard"},
        efforts={}, run_default="s1")
    assert [b.split(":")[0] for b in bad] == ["worker.md", "reviewer.md"]
    assert "s1 maps no frontier model" in bad[0]
    assert "s1 maps no standard model" in bad[1]


def test_an_effort_the_rung_does_not_take_is_refused(tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": STUB}})
    _, bad = selection.resolve(flow(), chosen={"worker": "strong"},
                               efforts={"worker": "max"}, run_default="s1")
    assert bad == ["worker.md: s1 strong (m-strong) takes effort low, medium,"
                   " high, not max: ask one of those, or map a rung that"
                   " takes it"]


def test_a_flag_naming_no_connector_is_refused_before_any_entry(
        tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": STUB}})
    table, bad = selection.resolve(flow(), run_default="nope")
    assert table == []
    assert bad[0].startswith("nope names no connector. there is: ")


def test_a_connector_entry_refuses_a_model_name_in_the_environment(
        tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": STUB}})
    monkeypatch.setenv("MODEL_HIGH", "x")
    _, bad = selection.resolve(flow(), run_default="s1")
    assert len(bad) == 3 and all("MODEL_HIGH is set" in b for b in bad)


def test_a_run_naming_no_connector_is_served_by_the_built_in_default(
        tmp_path, monkeypatch):
    table, bad = selection.resolve(flow())
    assert bad == []
    assert selection.selects(table)
    assert all((r["connector"], r["connector_from"]) == (
        "claude-sub", "built-in default") for r in table)


def test_a_tier_on_a_step_naming_no_connector_is_the_default_s_map(tmp_path):
    table, bad = selection.resolve(flow(), chosen={"worker": "strong"})
    assert bad == []
    worker = [r for r in table if r["step"] == "worker.md"][0]
    assert (worker["connector"], worker["model"]) == (
        "claude-sub", connectors.shipped("claude-sub")["strong"]["model"])


@pytest.mark.parametrize("argv, want", [
    (["--connector", "s1"], ("s1", {})),
    (["--connector-for", "worker=s2,reviewer=s1"],
     (None, {"worker": "s2", "reviewer": "s1"})),
    ([], (None, {})),
])
def test_the_connector_flags(argv, want):
    assert selection.flags(["run.py", "f"] + argv) == want


@pytest.mark.parametrize("argv, said", [
    (["--connector"], "--connector needs a connector's name"),
    (["--connector", "--force"], "--connector needs a connector's name"),
    (["--connector", "a", "--connector", "b"], "--connector is given twice"),
    (["--connector-for", "worker"], "worker is not role=connector"),
])
def test_a_connector_flag_that_says_nothing_usable_is_refused(argv, said):
    with pytest.raises(ValueError) as e:
        selection.flags(["run.py", "f"] + argv)
    assert said in str(e.value)


# a run


def stub_run(tmp_path, monkeypatch, args=(), body=None):
    path = operator_file(tmp_path, monkeypatch, body or
                         {"connectors": {"s1": STUB}})
    a_flow(tmp_path, monkeypatch, "sel", ["worker", "reviewer"],
           tail="provider: stub\n", args=list(args))
    return path


def test_a_run_writes_its_table_before_the_first_call_and_every_line_agrees(
        tmp_path, monkeypatch, capsys):
    stub_run(tmp_path, monkeypatch, ["--connector", "s1",
                                     "--tier-for", "worker=light"])
    assert engine.main() == 0
    folder = folders(tmp_path)[0]
    doc = json.loads((folder / "selection.json").read_text(encoding="utf-8"))
    assert doc["v"] == 1
    assert doc["flags"] == {"connector": "s1", "connector_for": {}}
    assert doc["connectors_file"]
    table = by_step(doc["table"])
    for line in lines(folder):
        entry = table[line["step"]]
        assert line["connector"] == entry["connector"] == "s1"
    assert table["worker.md"]["model"] == "m-light"
    out = capsys.readouterr().out
    assert "selection (runs/" in out
    assert "worker.md  worker  s1: tier light, model m-light" in out


@pytest.mark.parametrize("args", [["--tier-for", "worker=strong"],
                                  ["--model-for", "worker=claude-opus-4-7"]])
def test_a_run_on_a_priced_model_keeps_its_price_in_the_table(
        tmp_path, monkeypatch, fake_cli, args):
    operator_file(tmp_path, monkeypatch, {
        "connectors": {"claude-sub": {"models": {"strong": {
            "model": "claude-opus-4-7"}}}},
        "select": {"default": "claude-sub"}})
    a_flow(tmp_path, monkeypatch, "priced", ["worker"], tail="", args=args)
    fake_cli(answer("did it\n"))
    assert engine.main() == 0
    doc = json.loads((folders(tmp_path)[0] / "selection.json").read_text(
        encoding="utf-8"))
    worker = by_step(doc["table"])["worker.md"]
    assert worker["model"] == "claude-opus-4-7"
    assert set(worker["price"]) == {"input", "output", "cache_read"}
    assert all(isinstance(v, str) and float(v) > 0
               for v in worker["price"].values())


def test_an_operator_rule_reaches_the_step_it_names(tmp_path, monkeypatch):
    stub_run(tmp_path, monkeypatch, body={
        "connectors": {"s1": STUB, "s2": STUB},
        "select": {"roles": {"reviewer": "s2"}}})
    assert engine.main() == 0
    got = dict((l["step"], l["connector"]) for l in lines(folders(tmp_path)[0]))
    assert got["reviewer.md"] == "s2"


@pytest.mark.parametrize("args,rule", [
    ([], {"roles": {"reviewer": "s2"}}),
    (["--tier-for", "reviewer=strong"], {"tiers": {"strong": "s2"}}),
    (["--tier-for", "reviewer=strong"],
     {"flows": {"sel": {"roles": {"reviewer": "s2"}}}}),
    (["--connector", "s2"], {}),
    (["--connector-for", "reviewer=s2"], {"roles": {"reviewer": "s1"}})])
def test_the_step_verb_runs_a_step_on_the_connector_a_run_would(
        tmp_path, monkeypatch, capsys, args, rule):
    import io
    import types
    from agentweft.runner import run as running

    stub_run(tmp_path, monkeypatch, body={
        "connectors": {"s1": STUB, "s2": STUB},
        "select": dict({"default": "s1"}, **rule)})
    monkeypatch.setattr(sys, "argv", ["run.py", "step", "sel", "reviewer"]
                        + args)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    served = []

    def step(self, name, previous=None):
        served.append(self.by_step.get(name, self.provider).connector)
        return types.SimpleNamespace(output="")

    monkeypatch.setattr(running.Run, "step", step)
    assert cli.cmd_step() == 0
    assert served == ["s2"]
    said = capsys.readouterr()
    assert said.out == "\n"
    assert "reviewer.md  reviewer  s2: " in said.err
    assert "[connector from " + ("run" if args and args[0].startswith(
        "--connector") else "operator rule") in said.err


def test_the_step_verb_refuses_a_connector_flag_naming_none(
        tmp_path, monkeypatch, capsys):
    import io
    from agentweft.runner import run as running

    stub_run(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["run.py", "step", "sel", "reviewer",
                                      "--connector-for", "reviewer=nope"])
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    monkeypatch.setattr(running.Run, "step", lambda *a, **k: 1 / 0)
    assert cli.cmd_step() == 1
    assert "nope names no connector" in capsys.readouterr().out


def test_a_run_whose_table_does_not_hold_starts_nothing(tmp_path,
                                                       monkeypatch, capsys):
    stub_run(tmp_path, monkeypatch, ["--connector", "s1",
                                     "--tier-for", "worker=frontier"])
    assert engine.main() == 1
    assert "the run's connectors do not hold: worker.md: s1 maps no" \
        " frontier model" in capsys.readouterr().out
    assert not (tmp_path / "runs").exists() or folders(tmp_path) == []


def test_a_run_on_no_connector_still_writes_its_table(tmp_path, monkeypatch):
    a_flow(tmp_path, monkeypatch, "plain", ["worker"],
           tail="provider:\n  provider: fake\n")
    assert engine.main() == 0
    kept = selection.load(folders(tmp_path)[0])
    assert [r["connector"] for r in kept["table"]] == [None]


def test_a_resume_under_an_edited_connectors_file_needs_force(
        tmp_path, monkeypatch, capsys):
    path = stub_run(tmp_path, monkeypatch, ["--connector", "s1"])
    folder = tmp_path / "runs" / "sel-x"
    folder.mkdir(parents=True)
    selection.save(folder, selection.document([], "sel", "s1"))
    path.write_text(path.read_text(encoding="utf-8") + "# edited\n",
                    encoding="utf-8")
    assert selection.moved(selection.load(folder)).startswith(
        "the connectors file changed since the run started (" + str(path))
    assert selection.moved(None) == ""


def test_a_resume_keeps_the_connectors_it_started_with(tmp_path):
    doc = selection.document([], "f", "s1", {"worker": "s2"})
    assert doc["flags"] == {"connector": "s1",
                            "connector_for": {"worker": "s2"}}


# at $0


def test_show_resolved_prints_the_table_and_starts_nothing(
        tmp_path, monkeypatch, capsys):
    stub_run(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["run.py", "show", "sel", "--resolved",
                                      "--connector", "s1", "--tier-for",
                                      "reviewer=strong"])
    assert cli.cmd_show() == 0
    out = capsys.readouterr().out
    assert "  resolved:" in out
    assert "reviewer.md  reviewer  s1: tier strong, model m-strong, effort" \
        " high" in out
    assert not (tmp_path / "runs").exists()


def test_show_resolved_says_what_does_not_hold(tmp_path, monkeypatch,
                                              capsys):
    stub_run(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["run.py", "show", "sel", "--resolved",
                                      "--connector", "s9"])
    assert cli.cmd_show() == 1
    assert "s9 names no connector" in capsys.readouterr().out


# takeover


def entry_with(*standing, model="m-strong"):
    return {"step": "worker.md", "connector": "s1", "model": model,
            "standing_by": [dict(s) for s in standing]}


def test_an_outage_with_a_connector_asking_to_be_asked_parks_typed():
    entry = entry_with({"connector": "s2", "takeover": "ask",
                    "model": "m-strong"})
    got = selection.takeover(entry, "outage")
    assert (got["decision"], got["to"]) == ("ask", "s2")
    q = selection.question(entry, "outage", got)
    assert q["kind"] == "takeover"
    assert q["options"] == ["move", "wait", "stop"]
    assert q["recommended"] == "move"


def test_auto_onto_the_same_model_lands_observing():
    entry = entry_with({"connector": "s2", "takeover": "auto",
                    "model": "m-strong"})
    got = selection.takeover(entry, "outage")
    assert (got["decision"], got["observing"]) == ("ask", "would_move")


def test_auto_onto_another_model_asks_as_ask_does():
    entry = entry_with({"connector": "s2", "takeover": "auto", "model": "m-x"})
    got = selection.takeover(entry, "outage")
    assert got["decision"] == "ask" and "observing" not in got
    assert selection.question(entry, "outage", got)["recommended"] == "wait"


def test_never_does_not_move():
    entry = entry_with({"connector": "s2", "takeover": "never",
                    "model": "m-strong"})
    assert selection.takeover(entry, "credential")["decision"] == "stay"


def test_a_connector_outside_the_entry_is_refused():
    entry = entry_with({"connector": "s2", "takeover": "auto",
                    "model": "m-strong"})
    got = selection.takeover(entry, "outage", to="s9")
    assert got["decision"] == "refused"
    assert got["why"] == "s9 is outside this step's connectors (s1, s2)"


@pytest.mark.parametrize("cause", ["refusal", "blocked", "gate", "send-back",
                                   "slow", ""])
def test_a_cause_about_the_work_never_moves(cause):
    entry = entry_with({"connector": "s2", "takeover": "auto",
                    "model": "m-strong"})
    assert selection.takeover(entry, cause)["decision"] == "stay"


def test_no_connector_standing_by_stays():
    assert selection.takeover(entry_with(), "outage")["decision"] == "stay"


def an_outage_run(tmp_path, monkeypatch, body):
    from agentweft.runner import errors

    stub_run(tmp_path, monkeypatch, body=body)

    def limited(prompt, timeout=None, cap=3, step="?", provider=None):
        raise errors.Outage("limit reached")

    monkeypatch.setattr(engine, "call", limited)
    return engine.main()


def test_an_outage_with_a_connector_standing_by_records_the_takeover(
        tmp_path, monkeypatch, capsys):
    """the call site at a step's start: the outage park reads what the
    takeover would do and keeps it on the step's line, observing: the run
    still parks for the limit, and nothing moves."""
    code = an_outage_run(tmp_path, monkeypatch, {
        "connectors": {"s1": STUB, "s2": STUB},
        "select": {"roles": {"worker": ["s1", "s2"]}}})
    assert code == 2
    folder = folders(tmp_path)[0]
    [line] = lines(folder)
    assert (line["step"], line["cause"]) == ("worker.md", "provider outage")
    assert line["connector"] == "s1"
    assert line["takeover"] == {"cause": "outage", "decision": "ask",
                                "to": "s2", "why": "s2 says takeover: ask",
                                "observing": "would_ask"}
    out = capsys.readouterr().out
    assert ("worker.md: s2 stands by; takeover: ask would ask the operator to"
            " move it there (observing; the run waits for the limit)") in out
    doc = json.loads((folder / "selection.json").read_text(encoding="utf-8"))
    assert "revisions" not in doc


@pytest.mark.parametrize("bad", [ValueError("Expecting value"),
                                 KeyError("takeover"), TypeError("list")])
def test_an_unreadable_takeover_table_never_loses_the_outage_park(
        tmp_path, monkeypatch, capsys, bad):
    def broken(folder, step, cause):
        raise bad

    monkeypatch.setattr(selection, "at_step", broken)
    code = an_outage_run(tmp_path, monkeypatch, {
        "connectors": {"s1": STUB, "s2": STUB},
        "select": {"roles": {"worker": ["s1", "s2"]}}})
    assert code == 2
    folder = folders(tmp_path)[0]
    [line] = lines(folder)
    assert (line["cause"], line["outcome"]) == ("provider outage", "parked")
    assert "takeover" not in line
    assert (folder / "why.md").is_file()
    assert "takeover not read: " + type(bad).__name__ in \
        capsys.readouterr().out


def test_an_outage_with_no_connector_standing_by_records_no_takeover(
        tmp_path, monkeypatch):
    assert an_outage_run(tmp_path, monkeypatch,
                         {"connectors": {"s1": STUB},
                          "select": {"default": "s1"}}) == 2
    [line] = lines(folders(tmp_path)[0])
    assert line["cause"] == "provider outage"
    assert "takeover" not in line


def test_a_standing_connector_carries_its_takeover_and_model(tmp_path,
                                                            monkeypatch):
    operator_file(tmp_path, monkeypatch, {
        "connectors": {"s1": STUB, "s2": SAME, "s3": OTHER},
        "select": {"roles": {"worker": ["s1", "s2", "s3"]}}})
    entry = by_step(selection.resolve(flow(), chosen={"worker": "strong"})[0]
                  )["worker.md"]
    assert entry["standing_by"] == [
        {"connector": "s2", "takeover": "auto", "model": "m-strong"},
        {"connector": "s3", "takeover": "ask", "model": "m-other"}]
    assert selection.takeover(entry, "outage")["observing"] == "would_move"


def test_the_connector_table_is_kept_whole_when_the_disk_fills(tmp_path,
                                                               monkeypatch):
    folder = tmp_path / "run"
    folder.mkdir()
    was = selection.document([], "f", "s1", {"worker": "s2"})
    selection.save(folder, was)
    with monkeypatch.context() as m:
        Full(m)
        with pytest.raises(OSError):
            selection.save(folder, selection.document([], "f", "s2"))
    assert selection.load(folder) == was
    assert sorted(p.name for p in folder.iterdir()) == [selection.FILE]


@pytest.mark.parametrize("body", [b'{\n  "flags": {\n ', b"\xff\xfe{}\n"],
                         ids=["cut short", "not utf-8"])
def test_a_table_that_cannot_be_read_is_said_by_its_file(tmp_path, body):
    (tmp_path / selection.FILE).write_bytes(body)
    with pytest.raises(ValueError) as e:
        selection.load(tmp_path)
    assert str(tmp_path / selection.FILE) in str(e.value)

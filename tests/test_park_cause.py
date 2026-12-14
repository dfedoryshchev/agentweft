"""a park names the one predicate that held it: typed on the stopped step's
line under `held_by`, in why.md and on the head, from one closed list
(`stops.PARK_BY`), and every park site of the runner passes one."""
import ast
import json
from pathlib import Path

import pytest

import test_lead_asks_by_risk as risk
import test_lead_own_question as own
from agentweft.guardrails import snapshot
from agentweft.runner import asking, stops
from agentweft.runner.handoff import Handoff

NL = chr(10)
RUNNER = Path(__file__).resolve().parent.parent / "agentweft" / "runner"
# the two causes a park stops for: the waits that are not a limit or a cap
HELD = tuple(c for c in stops.WAITING if c not in stops.AGAIN)
WAITS = HELD[0]


def held_line(found):
    lines = [json.loads(l) for l in (found / "steps.jsonl").read_text(
        encoding="utf-8").splitlines() if l.strip()]
    return [l for l in lines if l.get("cause") in HELD][-1]


def three_readers(place, monkeypatch, planner):
    own.parks(place, monkeypatch, planner)
    found = own.folder(place)
    line = held_line(found)
    why = (found / "why.md").read_text(encoding="utf-8").split(NL)
    head = (found / "handoff.md").read_text(encoding="utf-8").split(NL)
    return stops.park_of(line), why, head


def held(run):
    return stops.park_of({stops.PARK: run.held_park})


def test_a_lead_question_with_no_recommendation_is_held_by_it(tmp_path,
                                                              monkeypatch):
    said, why, head = three_readers(tmp_path, monkeypatch,
                                    own.block(own.ASK, None, own.SETTLES))
    assert said == (stops.BY_NO_RECOMMENDATION, "")
    assert "held by    no recommendation" in why
    assert "- held by: no recommendation" in head


def test_a_plan_s_mark_holds_the_park_with_the_mark_it_names(tmp_path,
                                                            monkeypatch):
    said, why, head = three_readers(
        tmp_path, monkeypatch,
        own.block(own.ASK, own.REC, own.SETTLES, spec="breaks TASK.md:2"))
    assert said == (stops.BY_MARK, "spec: breaks TASK.md:2")
    assert "held by    a mark: spec: breaks TASK.md:2" in why
    assert "- held by: a mark: spec: breaks TASK.md:2" in head


def test_a_lead_question_on_a_start_test_is_held_by_the_test(tmp_path,
                                                            monkeypatch):
    own.a_flow(tmp_path, monkeypatch)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_cache.py").write_text(
        NL.join(risk.CACHE_TEST), encoding="utf-8")
    ask = "may tests/test_cache.py:2 change to say the list is cleared?"
    own.answering(monkeypatch, own.block(ask, "yes, change it"))
    assert own.run(monkeypatch) == stops.EXIT_STOP
    line = held_line(own.folder(tmp_path))
    assert stops.park_of(line) == (
        stops.BY_START_TEST, "tests/test_cache.py::test_the_list_is_cached")


def numbered_park(tmp_path, monkeypatch, answers):
    import test_every_needs as en
    import test_lead as tl

    _, _, code, folder, _ = tl.build(tmp_path, monkeypatch, answers,
                                     worker_says=(en.TWO, tl.WORKER))
    assert code == stops.EXIT_STOP
    lines = [json.loads(l) for l in (folder / "steps.jsonl").read_text(
        encoding="utf-8").splitlines() if l.strip()]
    return [stops.park_of(l) for l in lines if stops.park_of(l)][-1]


def test_a_number_the_lead_left_undecided_is_a_refusal_not_an_escalation(
        tmp_path, monkeypatch):
    import test_every_needs as en

    by, what = numbered_park(tmp_path, monkeypatch, [en.ONLY_ONE, en.ONLY_ONE])
    assert by == stops.BY_REFUSED
    assert "2" in what


def test_a_number_the_lead_escalated_beside_one_left_blank_is_the_escalation(
        tmp_path, monkeypatch):
    escalates = NL.join(["ESCALATE 1: TASK.md does not rank the two", ""])
    by, _ = numbered_park(tmp_path, monkeypatch, [escalates, escalates])
    assert by == stops.BY_ESCALATED


def test_a_split_on_the_lead_s_page_holds_the_park(tmp_path):
    place = risk.a_place(tmp_path)
    split = 'the request "reverses the ranking" reads as one, or as two'
    run, _ = risk.a_run(place)
    said, _ = asking.lead_parks(run, risk.LEAD, Handoff("planner", risk.page(
        *risk.asking_(risk.REVERSE, "none", "reverse it", split=split))))
    assert said.startswith("NEEDS: " + risk.REVERSE)
    assert held(run) == (stops.BY_SPLIT, split)


def test_an_unread_line_on_the_lead_s_page_holds_the_park(tmp_path):
    place = risk.a_place(tmp_path)
    text = risk.page(*risk.asking_("Which code?", "none", "the 400"))
    text = text.replace("  spec: nothing in the spec",
                        "  spec: breaks the error line")
    run, _ = risk.a_run(place)
    said, _ = asking.lead_parks(run, risk.LEAD, Handoff("planner", text))
    assert said.startswith("NEEDS: Which code?")
    by, what = held(run)
    assert by in (stops.BY_MARK, stops.BY_UNREAD)
    assert "breaks the error line" in what


def test_a_non_lead_needs_on_a_start_test_is_held_by_the_test(tmp_path):
    place = risk.a_place(tmp_path, git=True)
    start = snapshot.take(place)
    run, _ = risk.a_run(place, start=start)
    run.budget = None
    question = "NEEDS: " + risk.PIN_Q
    head, decided, said = asking.to_lead(run, "worker.md", question, {},
                                         "the-run", output="", risk=True)
    assert head is None and decided == ""
    assert "a test the run started with" in said
    assert held(run) == (stops.BY_START_TEST, risk.PIN_ID)


def test_a_flow_with_no_lead_holds_the_park_by_the_step_s_question(tmp_path):
    run, _ = risk.a_run(risk.a_place(tmp_path))
    run.lead = None
    asking.to_lead(run, "worker.md", "NEEDS: which one?", {}, "the-run")
    assert held(run) == (stops.BY_NO_LEAD, asking.NO_AUTOMATION)


@pytest.mark.parametrize("record", [
    None, {}, {stops.PARK: None}, {stops.PARK: "a split"},
    {stops.PARK: {"by": "a reason nobody listed"}},
    {stops.PARK: {"what": "x"}}, {"park": {"by": stops.BY_SPLIT}},
    stops.PARK])
def test_a_record_with_no_typed_predicate_claims_nothing(record):
    assert stops.park_of(record) is None
    assert stops.park_said(record) == ""


def test_a_what_that_is_not_words_is_read_as_none():
    assert stops.park_of({stops.PARK: {"by": stops.BY_SPLIT, "what": 3}}) == (
        stops.BY_SPLIT, "")


def test_a_predicate_off_the_list_fails_where_it_is_written():
    with pytest.raises(ValueError):
        stops.park_by("the model said so")
    assert stops.park_by(stops.BY_UNREAD, "docs\\api.md:3 caf"
                         + chr(0xE9) + "  x") == {
        "by": stops.BY_UNREAD, "what": "docs\\api.md:3 caf" + chr(0xE9)
        + " x"}


def _value(node):
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return node.id
    return None


def _waits(node):
    return any(isinstance(n, ast.Constant) and n.value == WAITS
               for n in ast.walk(node))


def park_sites(module):
    """-> (line, whether it names what held it) for each call in `module`
    that stops on a park: a `stop(...)` whose outcome may be the waiting one
    names it by `hold=`; a `note(...)` that writes one has the statement
    before it set `state[stops.PARK]`. the budget and outage waits are
    causes of their own and are left out."""
    tree = ast.parse((RUNNER / module).read_text(encoding="utf-8"))
    before = {}
    for node in ast.walk(tree):
        for field in ("body", "orelse", "finalbody"):
            block = getattr(node, field, None)
            if isinstance(block, list):
                for a, b in zip(block, block[1:]):
                    before[id(b)] = a
    out = []
    for node in ast.walk(tree):
        call = getattr(node, "value", None) if isinstance(
            node, (ast.Expr, ast.Return)) else None
        if not isinstance(call, ast.Call):
            continue
        name = _value(call.func)
        args = [_value(a) for a in call.args]
        keys = {k.arg for k in call.keywords}
        if name == "stop" and len(call.args) >= 3 and _waits(call.args[2]):
            if args[0] == "BUDGET" or "takeover" in keys:
                continue
            out.append((node.lineno, "hold" in keys))
        elif name == "note" and args and args[0] == WAITS:
            if (args[2] if len(args) > 2 else None) in ("BUDGET", "OUTAGE"):
                continue
            prior = before.get(id(node))
            out.append((node.lineno, prior is not None and "PARK" in [
                _value(n) for n in ast.walk(prior)]))
    return out


def test_a_park_the_lead_s_consult_raised_is_held_by_the_consult(tmp_path,
                                                                monkeypatch):
    import test_consult as tc

    _, _, code, folder, _ = tc.build(
        tmp_path, monkeypatch, [tc.ASKS, tc.DECIDES],
        ["FOUND: x" + NL + "RISK: person the date" + NL])
    assert code == stops.EXIT_STOP
    lines = tc.lines_of(folder)
    held = [stops.park_of(l) for l in lines if stops.park_of(l)][-1]
    assert held[0] == stops.BY_CONSULT, held


def test_a_consult_that_goes_up_with_no_question_keeps_the_consult_cause(
        tmp_path, monkeypatch):
    import test_consult as tc
    from agentweft.runner import consult, loop

    monkeypatch.setattr(consult, "goes_up", lambda *a, **kw: ("", None))
    monkeypatch.setattr(loop, "lead_parks", lambda *a, **kw: ("", None))
    _, _, code, folder, _ = tc.build(
        tmp_path, monkeypatch, [tc.ASKS, tc.DECIDES],
        ["FOUND: x" + NL + "RISK: person the date" + NL])
    assert code == stops.EXIT_STOP
    lines = tc.lines_of(folder)
    held = [stops.park_of(l) for l in lines if stops.park_of(l)][-1]
    assert held[0] == stops.BY_CONSULT, held


def test_every_consult_park_names_what_held_it():
    tree = ast.parse((RUNNER / "consult.py").read_text(encoding="utf-8"))
    rung = next(n for n in ast.walk(tree)
                if isinstance(n, ast.FunctionDef) and n.name == "rung")
    sites, before = [], {}
    for node in ast.walk(rung):
        block = getattr(node, "body", None)
        if isinstance(block, list):
            for a, b in zip(block, block[1:]):
                before[id(b)] = a
    for node in ast.walk(rung):
        if isinstance(node, ast.Return) and any(
                isinstance(c, ast.Call) and _value(c.func) in (
                    "goes_up", "asked_line") for c in ast.walk(node)):
            prior = before.get(id(node))
            sites.append((node.lineno, prior is not None and "held_for" in [
                _value(n) for n in ast.walk(prior)]))
    assert len(sites) >= 5, sites
    assert [n for n, has in sites if not has] == []


@pytest.mark.parametrize("module, least", [("loop.py", 16), ("once.py", 9)])
def test_every_park_site_names_what_held_it(module, least):
    sites = park_sites(module)
    assert len(sites) >= least, sites
    assert [n for n, has in sites if not has] == []

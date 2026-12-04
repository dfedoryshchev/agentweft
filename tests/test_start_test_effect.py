"""the start-test risk read by its effect, observed beside the identity
reading: a question held on start tests it names is the lead's by its effect
when every named test is green and unchanged on the tree as the asking step
left it. that is written once as an observed line (the head's not done and
the console); the question is still held. a test changed, red, one that
cannot be run alone, or a tree that cannot be read keeps the hold, and
writes nothing.
"""
import sys
import types

import pytest

sys.path.insert(0, ".")
from agentweft.runner import asking, front

ID = "tests/test_cache.py::test_the_list_is_cached"


class Edit:
    def __init__(self, path, items):
        self.path = path
        self.items = items


def a_run(changed=(), red=()):
    run = types.SimpleNamespace(start=object(), lead="planner.md")
    run.changed, run.red = list(changed), set(red)
    return run


@pytest.fixture
def effects(monkeypatch):
    from agentweft.guardrails import testedits

    def changes(start):
        return [Edit(p, items) for p, items in start_run[0].changed]

    start_run = [None]
    monkeypatch.setattr(testedits, "changes", changes)
    monkeypatch.setattr(asking, "greens_now",
                        lambda run, tests, timeout=120: dict(
                            (t, t + " does not pass" if t in run.red else "")
                            for t in tests))

    def use(run):
        start_run[0] = run
        return run
    return use


def test_green_and_unchanged_by_effect_goes_to_the_lead_observed(effects):
    run = effects(a_run())
    assert asking.by_effect(run, [ID], ["tests/test_cache.py"]) == []
    asking.effect_seen(run, "worker.md", [ID], ["tests/test_cache.py"])
    [line] = run.sibling_seen
    assert line.label == front.BY_EFFECT
    assert ID in line and "worker.md" in line
    assert line in run.held_seen


def test_the_line_is_written_once(effects):
    run = effects(a_run())
    for _ in range(2):
        asking.effect_seen(run, "worker.md", [ID], ["tests/test_cache.py"])
    assert len(run.sibling_seen) == 1


@pytest.mark.parametrize("changed", [
    [("tests/test_cache.py", [(ID, "changed")])],
    [("tests/test_cache.py", [("tests/test_cache.py",
                               "the code its tests share changed")])],
    [("tests/test_cache.py", [(ID, "removed")])],
])
def test_a_named_test_changed_keeps_the_hold_and_writes_nothing(effects,
                                                                changed):
    run = effects(a_run(changed=changed))
    assert asking.by_effect(run, [ID], ["tests/test_cache.py"])
    asking.effect_seen(run, "worker.md", [ID], ["tests/test_cache.py"])
    assert not getattr(run, "sibling_seen", None)


def test_a_named_test_red_now_keeps_the_hold(effects):
    run = effects(a_run(red=[ID]))
    [(test, why)] = asking.by_effect(run, [ID], ["tests/test_cache.py"])
    assert test == ID and "does not pass" in why


def test_a_module_named_whole_is_not_run_alone_and_keeps_the_hold(effects):
    run = effects(a_run())
    said = asking.by_effect(run, [], ["tests/test_cache.py"])
    assert said and said[0][0] == "tests/test_cache.py"


def test_a_tree_that_cannot_be_read_keeps_the_hold(monkeypatch):
    from agentweft.guardrails import testedits

    def broken(start):
        raise OSError("gone")
    monkeypatch.setattr(testedits, "changes", broken)
    run = a_run()
    assert asking.by_effect(run, [ID], ["tests/test_cache.py"])[0][1] \
        .startswith("the tests could not be read")


def test_no_start_snapshot_keeps_the_hold():
    run = types.SimpleNamespace(start=None)
    assert asking.by_effect(run, [ID], ["tests/test_cache.py"])


@pytest.mark.parametrize("test", [
    "tests/test_a.py::TestCache::test_hit",
    "tests/test_a.py::test_p[a b-1]",
    "tests/test_a.py::test_p[x - y]",
    "tests/test_caf" + chr(0xE9) + ".py::test_name",
    "tests/test_a.py::test_" + "n" * 200,
])
def test_each_id_shape_reaches_the_runner_whole(effects, monkeypatch, test):
    run = effects(a_run())
    seen = []
    monkeypatch.setattr(asking, "greens_now",
                        lambda run, ts, timeout=120: seen.extend(ts) or dict(
                            (t, "") for t in ts))
    assert asking.by_effect(run, [test], [test.split("::")[0]]) == []
    assert seen == [test]


def test_a_windows_separator_in_a_changed_file_is_the_same_file(effects):
    run = effects(a_run(changed=[("tests/test_cache.py", [(
        "tests/test_cache.py", "the code its tests share changed")])]))
    assert asking.by_effect(run, ["tests\\test_cache.py::test_x"],
                            ["tests\\test_cache.py"])


def a_counted_runner(monkeypatch, tmp_path):
    from agentweft.guardrails import redorder, starttests
    from agentweft.guardrails import testedits

    monkeypatch.setattr(testedits, "changes", lambda start: [])
    monkeypatch.setattr(redorder, "test_command",
                        lambda fm: "python -m pytest")
    spawned = []

    def run_tests(base, ids, where, timeout):
        spawned.append(list(ids))
        return dict((i, ("PASSED",)) for i in ids), ""

    monkeypatch.setattr(starttests, "run_tests", run_tests)
    run = types.SimpleNamespace(start=object(), lead="planner.md", fm={},
                                workdir=str(tmp_path))
    return run, spawned


THREE = ["tests/test_a.py::test_one", "tests/test_a.py::test_two",
         "tests/test_b.py::test_three[x]"]


def test_a_hold_naming_three_ids_runs_the_tests_once(monkeypatch, tmp_path):
    run, spawned = a_counted_runner(monkeypatch, tmp_path)
    assert asking.by_effect(run, THREE, ["tests/test_a.py"]) == []
    assert spawned == [THREE]


def test_the_same_hold_read_again_on_the_same_tree_runs_nothing(monkeypatch,
                                                                tmp_path):
    run, spawned = a_counted_runner(monkeypatch, tmp_path)
    for _ in range(3):
        asking.by_effect(run, THREE, ["tests/test_a.py"])
    assert len(spawned) == 1


def test_a_tree_that_moved_runs_the_tests_again(monkeypatch, tmp_path):
    run, spawned = a_counted_runner(monkeypatch, tmp_path)
    asking.by_effect(run, THREE, ["tests/test_a.py"])
    (tmp_path / "calc.py").write_text("x = 2" + chr(10), encoding="utf-8")
    asking.by_effect(run, THREE[:1], ["tests/test_a.py"])
    assert spawned == [THREE, THREE[:1]]


def test_a_red_id_in_the_batch_is_read_apart(monkeypatch, tmp_path):
    from agentweft.guardrails import starttests

    run, spawned = a_counted_runner(monkeypatch, tmp_path)
    monkeypatch.setattr(starttests, "run_tests", lambda base, ids, where, t: (
        dict((i, ("FAILED" if "two" in i else "PASSED",)) for i in ids), ""))
    said = asking.by_effect(run, THREE, ["tests/test_a.py"])
    assert [t for t, _ in said] == [THREE[1]]


def test_risk_of_still_holds_and_observes_beside(effects, monkeypatch):
    run = effects(a_run())
    monkeypatch.setattr(asking, "start_tests",
                        lambda run, texts, dropped: (["tests/test_cache.py"],
                                                     [ID]))
    said, record = asking.risk_of(run, "worker.md", "NEEDS: x", [], "", "",
                                  ["x"], "", "worker.md's question")
    assert ID in said and record is not None
    assert [l.label for l in run.sibling_seen] == [front.BY_EFFECT]

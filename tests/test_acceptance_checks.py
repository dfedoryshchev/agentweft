"""acceptance checks per requested item, a call the runner makes itself after
the last step of a run that got through, never a step of the route: the
runner counts the items (an ITEM whose quote is in the request, and each
listed request line no ITEM quotes, not claimed), runs each check on the start
commit (red) and on the place as it is now (green), and says n of m on its
own line. observed: an item not met changes no outcome and no exit code; a
count that could not be made, an empty answer and a failed call are said on
that line as not run, never as met, and never stop the run.
"""
import json
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.flow import reader, spec
from agentweft.guardrails import snapshot
from agentweft.runner import acceptance, front, selection, stops
from agentweft.runner.run import Run as RealRun

import test_lead as tl

NL = chr(10)
FENCE = "`" * 3
REQUEST = ("calc gets mul(a, b):" + NL + "- mul(2, 3) returns 6" + NL
           + "- a string argument is refused with TypeError" + NL)
CHECK = ("from calc import mul" + NL + NL + "def test_mul():" + NL
         + "    assert mul(2, 3) == 6" + NL)


def item(quote, body=CHECK):
    return ('ITEM: "' + quote + '"' + NL + FENCE + "python" + NL + body
            + FENCE + NL)


class Run(object):
    def __init__(self, **kw):
        self.__dict__.update(kw)


class Flow(object):
    def __init__(self, steps):
        self.steps = steps


FLOW = Flow([{"role": "tester", "gates": [
    {"gate": "red-test", "red": True,
     "command": [sys.executable, "-m", "pytest", "-q", "-p",
                 "no:cacheprovider", "{test}"]}]}])


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


@pytest.fixture
def place(tmp_path):
    where = tmp_path / "place"
    where.mkdir()
    (where / "calc.py").write_text(tl.BEFORE, encoding="utf-8")
    (where / "TASK.md").write_text(tl.SPEC, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    start = snapshot.take(where)
    (where / "calc.py").write_text(tl.AFTER, encoding="utf-8")
    return Run(workdir=str(where), start=start, task_text=REQUEST)


def test_the_items_are_counted_by_the_program():
    page = (item("mul(2, 3) returns 6") + item("mul of two floats")
            + item("returns", CHECK) + 'ITEM: "a string argument is refused'
            ' with TypeError"' + NL + "no check here" + NL
            + item("mul(2, 3) returns 6"))
    taken, left, refused = acceptance.count(page, REQUEST)
    assert [q for q, _ in taken] == ["mul(2, 3) returns 6"]
    assert left == ["a string argument is refused with TypeError"]
    assert [why for _, why in refused] == [
        "not in the request", "fewer than 3 words", "no check under it",
        "claimed twice"]


def test_a_check_red_at_the_start_and_green_now_meets_its_item(place):
    r = acceptance.check(place, FLOW, item("mul(2, 3) returns 6"))
    assert r.ok and not r.skipped
    assert r.detail.startswith("1 of 2 requested items met")
    assert "not claimed: a string argument is refused with TypeError" \
        in r.detail
    assert r.would == ["acceptance: " + acceptance.DONE_IN_PART
                       + "1 of 2 requested items met"]


def test_every_item_met_would_stop_nothing(place):
    refused = ("import pytest" + NL + "from calc import mul" + NL + NL
               + "def test_refused():" + NL + "    with pytest.raises("
               "TypeError):" + NL + "        mul('2', object())" + NL)
    r = acceptance.check(place, FLOW, item("mul(2, 3) returns 6")
                         + item("a string argument is refused with TypeError",
                                refused))
    assert r.detail.startswith("2 of 2 requested items met"), r.detail
    assert not r.would


@pytest.mark.parametrize("body, why", [
    ("def test_x():" + NL + "    assert True" + NL, "start green, now green"),
    ("def test_x(:" + NL, "start " + acceptance.COLLECT + ", now could not"
     " run (exit 2)"),
    ("x = 1" + NL, "start could not run (exit 5), now could not run (exit 5)"),
    ("def test_x():" + NL + "    assert False" + NL, "start red, now red"),
], ids=["a pin", "does not collect", "no test in it", "red both ways"])
def test_only_red_then_green_meets_an_item(place, body, why):
    r = acceptance.check(place, FLOW, item("mul(2, 3) returns 6", body))
    assert r.detail.startswith("0 of 2"), r.detail
    assert why in r.detail


@pytest.mark.parametrize("body, why", [
    ("def test_x():" + NL + "    assert True" + NL,
     "(start green, now green) the check did not separate the start from"
     " the end"),
    ("def test_x():" + NL + "    assert False" + NL,
     "(start red, now red) the check did not separate the start from the"
     " end"),
    ("x = 1" + NL, "the check could not run"),
], ids=["green on both", "red on both", "no test in it"])
def test_a_check_that_shows_nothing_is_not_shown_never_not_met(
        place, body, why):
    place.task_text = "- mul(2, 3) returns 6"
    r = acceptance.check(place, FLOW, item("mul(2, 3) returns 6", body))
    assert 'not shown: "mul(2, 3) returns 6" ' in r.detail
    assert why in r.detail
    assert "not met" not in r.detail
    assert not r.would
    assert r.issue


def test_a_check_green_at_the_start_and_red_now_is_not_met(place):
    place.task_text = "- mul(2, 3) returns 6"
    broke = ("import calc" + NL + NL + "def test_x():" + NL
             + "    assert not hasattr(calc, 'mul')" + NL)
    r = acceptance.check(place, FLOW, item("mul(2, 3) returns 6", broke))
    assert "not met: " in r.detail and "(start green, now red)" in r.detail
    assert r.would == ["acceptance: " + acceptance.DONE_IN_PART
                       + "0 of 1 requested items met"]


@pytest.mark.parametrize("module, said", [
    ("calc", "could not run (exit 1, it does not reach calc, which the"
     " project has)"),
    ("calc.extra", "red"), ("other", "red")])
def test_a_check_that_does_not_reach_a_module_the_project_has_could_not_run(
        tmp_path, module, said):
    (tmp_path / "calc.py").write_text("x = 1" + NL, encoding="utf-8")
    (tmp_path / "test_it.py").write_text(
        "def test_it():" + NL + "    raise AssertionError(\"No module named "
        + module + "\\n\")" + NL, encoding="utf-8")
    cmd = FLOW.steps[0]["gates"][0]["command"]
    assert acceptance.outcome(cmd, "test_it.py", tmp_path, 120) == said


TASK = ("# instructions" + NL + NL
        + "- the spec is TASK.md in the directory you are working in." + NL
        + "- standard library only; pytest for tests." + NL)


@pytest.mark.parametrize("rest, asks", [
    ("- the request: calc gets mul(a, b), and mul(2, 3) returns 6." + NL,
     ["the request: calc gets mul(a, b), and mul(2, 3) returns 6."]),
    ("- the request: 2 features are open; build both." + NL
     + "1. calc gets mul(a, b)" + NL + "2. calc gets sub(a, b)" + NL,
     ["calc gets mul(a, b)", "calc gets sub(a, b)"]),
    ("- calc gets both of these:" + NL + NL + "1. mul(a, b)" + NL
     + "2. sub(a, b)" + NL, ["mul(a, b)", "sub(a, b)"]),
    ("- calc gets mul(a, b)" + NL + NL + "1. calc gets sub(a, b)" + NL,
     ["calc gets mul(a, b)", "calc gets sub(a, b)"]),
    ("- no new dependencies" + NL + "- calc for the tests of the shop is"
     " kept" + NL, ["calc for the tests of the shop is kept"])])
def test_the_standing_lines_of_a_task_are_not_requested_items(rest, asks):
    _, left, _ = acceptance.count("", TASK + rest)
    assert left == asks


def test_an_item_that_quotes_a_standing_line_is_not_taken(place):
    place.task_text = TASK + "- mul(2, 3) returns 6" + NL
    r = acceptance.check(place, FLOW, item("mul(2, 3) returns 6")
                         + item("standard library only; pytest for tests."))
    assert r.detail.startswith("1 of 1 requested items met"), r.detail
    assert acceptance.STANDS in r.detail
    assert "standing lines, not counted: the spec is TASK.md" in r.detail
    assert not r.would and not r.issue


@pytest.mark.parametrize("line", [
    "the spec is wrong", "calc uses the standard library only for sums",
    "add no new dependencies page", "standard library only; mul(a, b) too",
    "CI for tests", "fixtures for the tests", "README.md for the tests", ""])
def test_a_line_that_asks_for_something_is_no_standing_line(line):
    assert not acceptance.stands(line)


GUARDED = tl.AFTER.replace("    return a * b", "    if a is None:" + NL
                           + "        raise TypeError" + NL
                           + "    return a * b")


def left_over(tmp_path, calc):
    where = tmp_path / "place"
    where.mkdir()
    (where / "calc.py").write_text(tl.BEFORE, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    (where / "calc.py").write_text(calc, encoding="utf-8")
    (where / "stray.py").write_text("x = 1" + NL, encoding="utf-8")
    start = snapshot.take(where)
    return Run(workdir=str(where), start=start, task_text=REQUEST)


@pytest.fixture
def leftover(tmp_path):
    return left_over(tmp_path, tl.AFTER)


@pytest.fixture
def unheld(tmp_path):
    return left_over(tmp_path, tl.BEFORE + NL + "SCALE = 1" + NL)


def test_a_correct_fix_over_a_leftover_that_did_not_hold_it_is_met(unheld):
    (unheld.start.place / "calc.py").write_text(GUARDED, encoding="utf-8")
    r = acceptance.check(unheld, FLOW, item("mul(2, 3) returns 6"))
    assert r.detail.startswith("1 of 2 requested items met"), r.detail


@pytest.mark.parametrize("calc", [GUARDED, tl.AFTER])
def test_an_item_the_leftover_already_held_is_never_met(leftover, calc):
    (leftover.start.place / "calc.py").write_text(calc, encoding="utf-8")
    r = acceptance.check(leftover, FLOW, item("mul(2, 3) returns 6"))
    assert r.detail.startswith("0 of 2 requested items met"), r.detail
    assert acceptance.HELD + ': "mul(2, 3) returns 6"' in r.detail


def test_a_wrong_fix_over_a_leftover_is_still_not_met(leftover):
    (leftover.start.place / "calc.py").write_text(
        tl.AFTER.replace("a * b", "a + b"), encoding="utf-8")
    r = acceptance.check(leftover, FLOW, item("mul(2, 3) returns 6"))
    assert r.detail.startswith("0 of 2"), r.detail
    assert "now red" in r.detail


def test_a_file_the_run_deleted_is_gone_where_the_check_runs_now(leftover):
    (leftover.start.place / "stray.py").unlink()
    gone = ("import os" + NL + NL + "def test_gone():" + NL
            + "    assert not os.path.exists('stray.py')" + NL)
    cmd = FLOW.steps[0]["gates"][0]["command"]
    assert acceptance.side(leftover.start, cmd, [("q", gone)], True,
                           120) == ["green"]


def test_nothing_counted_is_not_run_never_met(place):
    place.task_text = "calc gets mul(a, b)"
    r = acceptance.check(place, FLOW, "no items here")
    assert r.skipped and r.detail.startswith(acceptance.NOT_RUN)
    assert r.issue


def test_no_start_commit_is_not_run_and_costs_no_call(place):
    place.start = None
    assert "no start commit" in acceptance.unready(place, FLOW)
    r = acceptance.check(place, FLOW, item("mul(2, 3) returns 6"))
    assert r.skipped and "no start commit" in r.detail


def test_no_test_command_is_not_run_and_costs_no_call(place):
    assert "no red-test command" in acceptance.unready(place, Flow([]))
    r = acceptance.check(place, Flow([]), item("mul(2, 3) returns 6"))
    assert r.skipped and "no red-test command" in r.detail


@pytest.mark.parametrize("name", ["ANTHROPIC_API_KEY",
                                  "CLAUDE_CODE_OAUTH_TOKEN", "API_KEY"])
def test_a_check_never_sees_a_provider_credential(tmp_path, monkeypatch,
                                                   name):
    monkeypatch.setenv(name, "set-in-the-runner")
    (tmp_path / "test_env.py").write_text(
        "import os" + NL + NL + "def test_env():" + NL + "    assert "
        + repr(name) + " not in os.environ" + NL, encoding="utf-8")
    cmd = FLOW.steps[0]["gates"][0]["command"]
    assert acceptance.outcome(cmd, "test_env.py", tmp_path, 120) == "green"


@pytest.mark.parametrize("gate, label", [
    ({"detail": "2 of 2 requested items met"}, "held"),
    ({"detail": "1 of 2 requested items met",
      "would": ["acceptance: " + acceptance.DONE_IN_PART + "1 of 2"]}, "found"),
    ({"detail": acceptance.NOT_RUN + "no start commit", "skipped": True},
     "none"),
    ({"detail": "1 of 2 requested items met",
      "issue": "could not show 1 of 2 requested items"}, "none"),
], ids=["every item met", "an item not met", "not run", "an item not shown"])
def test_the_line_s_won_label_reads_the_count(gate, label):
    from agentweft.runner import trace
    line = dict({"gate": acceptance.GATE, "ok": True, "skipped": False}, **gate)
    assert trace.won("ok", gates=[line]) == label


def test_the_checks_never_land_in_the_place(place):
    from pathlib import Path
    acceptance.check(place, FLOW, item("mul(2, 3) returns 6"))
    assert not list(Path(place.workdir).glob("test_acceptance_item_*"))


def shipped(flow):
    from pathlib import Path
    return reader.read(Path("flows/" + flow + "/flow.yaml").read_text(
        encoding="utf-8"))


@pytest.mark.parametrize("value", ["yes", 1, "on"])
def test_the_flow_key_is_true_or_false(value):
    raw = dict(shipped("build-feature"), acceptance=value)
    assert any("acceptance should be true or false" in b
               for b in spec.check(raw)), spec.check(raw)


@pytest.mark.parametrize("key, value", [("role", "acceptance"),
                                        ("prompt", "acceptance.md")])
def test_no_step_is_the_runner_s_acceptance_call(key, value):
    raw = shipped("build-feature")
    raw["steps"][0][key] = value
    assert any("acceptance" in b and "runner" in b
               for b in spec.check(raw)), spec.check(raw)


@pytest.mark.parametrize("flow", ["build-feature", "fix-with-test"])
def test_both_shipped_flows_ask_for_it_and_add_no_step(flow):
    raw = shipped(flow)
    assert raw.get("acceptance") is True
    assert all(s["role"] != "acceptance" and "acceptance" not in s
               for s in raw["steps"])
    fm = spec.load(raw)
    assert (acceptance.STEP, acceptance.ROLE) in selection.calls(fm)
    assert acceptance.on(fm)


def test_a_flow_that_does_not_ask_makes_no_call():
    fm = spec.load(dict(shipped("build-feature"), acceptance=False))
    assert not acceptance.on(fm)
    assert acceptance.STEP not in [s for s, _ in selection.calls(fm)]


def run_shipped(tmp_path, monkeypatch, said, raises=False):
    answers = {"planner.md": [tl.PLAN], "tester.md": [tl.TESTER],
               "worker.md": [tl.WORKER], "reviewer.md": [tl.OK],
               "reviewer-runs.md": [tl.OK], acceptance.STEP: [said]}
    writes = {"tester.md": [("tests/test_mul.py", tl.TEST)],
              "worker.md": [("calc.py", tl.AFTER)]}
    if raises:
        real = RealRun.ask

        def ask(self, prompt, step, used):
            if step == acceptance.STEP:
                raise RuntimeError("the provider went away")
            return real(self, prompt, step, used)

        monkeypatch.setattr(RealRun, "ask", ask)
    return tl.run_it(tmp_path, monkeypatch, "build-feature", answers, writes,
                     task="calc gets mul(a, b), as TASK.md says:" + NL
                     + "- mul(2, 3) returns 6" + NL
                     + "- mul of two strings raises TypeError" + NL)


def lines_of(folder):
    return [json.loads(l) for l in (folder / "steps.jsonl").read_text(
        encoding="utf-8").splitlines() if l.strip()]


def own_line(folder):
    [line] = [l for l in lines_of(folder) if l["step"] == acceptance.STEP]
    return line


def outcome_of(folder):
    return json.loads((folder / "manifest.json").read_text(
        encoding="utf-8"))["outcome"]


def test_the_shipped_flow_counts_its_items_after_the_last_step(
        tmp_path, monkeypatch):
    asked, sent, code, folder, _ = run_shipped(
        tmp_path, monkeypatch, item("mul(2, 3) returns 6"))
    assert code == stops.EXIT_OK
    assert asked[-2:] == [acceptance.STEP, tl.RETRO]
    prompt = sent[asked.index(acceptance.STEP)]
    assert "mul(a, b) returns a times b" in prompt
    assert "- mul of two strings raises TypeError" in prompt
    assert tl.WORKER.strip() not in prompt
    assert "behaviour: mul(2, 3) is 6" not in prompt
    line = own_line(folder)
    assert line["outcome"] == "ok"
    assert "1 of 2 requested items met" in json.dumps(line)
    head, record = (folder / "handoff.md").read_text(
        encoding="utf-8").split(NL + "## full record" + NL)
    assert "requested items met" not in head
    assert front.LOST_SEEN not in head
    checks = record.split("## tests and checks" + NL)[1].split(NL + "## ")[0]
    assert "- acceptance.md: observed only - 1 of 2 requested items met" \
        in checks


@pytest.mark.parametrize("said, raises, why", [
    ("", False, "nothing came out of " + acceptance.STEP),
    ("no item here", False, "0 of 2 requested items met"),
    (item("mul(2, 3) returns 6"), True, "the provider went away"),
], ids=["empty answer", "no item claimed", "failed call"])
def test_an_empty_or_failed_answer_leaves_the_outcome_and_exit(
        tmp_path, monkeypatch, said, raises, why):
    asked, _, code, folder, _ = run_shipped(tmp_path, monkeypatch, said,
                                            raises)
    assert code == stops.EXIT_OK
    assert outcome_of(folder) == stops.DONE
    assert asked[-1] == tl.RETRO
    line = own_line(folder)
    assert why in json.dumps(line), line


def test_a_check_that_counted_nothing_is_in_the_head_s_count_of_gates(
        tmp_path, monkeypatch):
    why = "each check is written for pytest, and the project's tests run on" \
        " vitest"
    monkeypatch.setattr(acceptance, "unready", lambda run, fm: why)
    _, _, code, folder, _ = run_shipped(tmp_path, monkeypatch, "")
    assert code == stops.EXIT_OK
    [line] = [l for l in (folder / "handoff.md").read_text(
        encoding="utf-8").split(NL) if l.startswith("suite: ")]
    assert ", 1 counted nothing (acceptance: " + why + "); red first" in line
    passed, _, total = line[len("suite: "):].split(" gates")[0].partition(
        " of ")
    assert int(total) == int(passed) + 1


def test_a_run_that_parks_makes_no_acceptance_call(tmp_path, monkeypatch):
    answers = {"planner.md": [tl.PLAN, "ESCALATE: the operator's call" + NL],
               "tester.md": [tl.NEEDS],
               acceptance.STEP: [item("mul(2, 3) returns 6")]}
    writes = {"tester.md": [("", "")]}
    asked, _, code, folder, _ = tl.run_it(tmp_path, monkeypatch,
                                          "build-feature", answers, writes)
    assert code == stops.EXIT_STOP
    assert acceptance.STEP not in asked


def test_a_file_the_run_removed_and_committed_is_gone_where_the_check_runs(
        tmp_path):
    where = tmp_path / "place"
    where.mkdir()
    (where / "calc.py").write_text(
        "from _compat import fix" + NL + NL + NL + "def add(a, b):" + NL
        + "    return fix(a + b)" + NL, encoding="utf-8")
    (where / "_compat.py").write_text("def fix(x):" + NL + "    return x"
                                      + NL, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    start = snapshot.take(where)
    (where / "calc.py").write_text(
        (where / "calc.py").read_text(encoding="utf-8") + NL + NL
        + "def mul(a, b):" + NL + "    return fix(a * b)" + NL,
        encoding="utf-8")
    git(where, "rm", "-q", "_compat.py")
    git(where, "commit", "-q", "-m", "step")
    run = Run(workdir=str(where), start=start, task_text=REQUEST)
    r = acceptance.check(run, FLOW, item("mul(2, 3) returns 6"))
    assert r.detail.startswith("0 of 2 requested items met"), r.detail


def test_a_file_git_was_told_to_skip_is_not_read_as_removed(place):
    git(place.workdir, "rm", "-q", "--cached", "TASK.md")
    (acceptance.Path(place.workdir) / ".gitignore").write_text(
        "TASK.md" + NL, encoding="utf-8")
    git(place.workdir, "update-index", "--skip-worktree", "calc.py")
    (acceptance.Path(place.workdir) / "calc.py").unlink()
    from agentweft.guardrails import worktree

    with worktree.temporary(place.start.root, place.start.start) as tree:
        there = place.start.place_in(tree)
        acceptance.lay_now(place.workdir, there)
        assert (there / "calc.py").is_file()
        assert (there / "TASK.md").is_file()


def test_a_check_that_skips_every_test_now_meets_no_item(place):
    skipped = ("import pytest" + NL + "from calc import mul" + NL + NL
               + "def test_mul():" + NL
               + "    pytest.skip('no such module here')" + NL
               + "    assert mul(2, 3) == 6" + NL)
    r = acceptance.check(place, FLOW, item("mul(2, 3) returns 6", skipped))
    assert r.detail.startswith("0 of 2 requested items met"), r.detail
    assert "now could not run" in r.detail


def test_a_quote_in_two_requested_lines_claims_only_the_nearer_one(place):
    place.task_text = ("calc gets mul(a, b):" + NL + "- mul(2, 3) returns 6"
                       + NL + "- mul(2, 3) returns 6 when both are passed as"
                       " strings" + NL)
    r = acceptance.check(place, FLOW, item("mul(2, 3) returns 6"))
    assert r.detail.startswith("1 of 2 requested items met"), r.detail
    assert "not claimed: mul(2, 3) returns 6 when both are passed as" \
        " strings" in r.detail


def test_which_line_a_part_of_one_claims_does_not_hang_on_the_order(place):
    request = ("- mul(2, 3) returns 6" + NL + "- mul(2, 3) returns 6 when"
               " both are passed as strings" + NL)
    whole, part = item("mul(2, 3) returns 6"), item("mul(2, 3) returns")
    for page in (whole + part, part + whole):
        taken, left, refused = acceptance.count(page, request)
        assert (len(taken), left, refused) == (2, [], [])
    assert acceptance.count(part, request)[1] == [
        "mul(2, 3) returns 6 when both are passed as strings"]


def test_a_check_of_a_package_installed_from_the_repo_runs_the_start_s_copy(
        tmp_path, monkeypatch):
    place = tmp_path / "repo"
    lib = place / "packages" / "calc" / "src"
    lib.mkdir(parents=True)
    (lib / "calc.py").write_text("def add(a, b):\n    return a - b\n",
                                 encoding="utf-8")
    for args in (["init", "-q"], ["add", "."],
                 ["-c", "user.name=t", "-c", "user.email=t@t", "commit",
                  "-qm", "start"]):
        subprocess.run(["git", "-C", str(place)] + args, check=True)
    # what an editable install does: the folder itself is on the path
    monkeypatch.setenv("PYTHONPATH", str(lib))
    start = snapshot.take(place)
    (lib / "calc.py").write_text("def add(a, b):\n    return sum((a, b))\n",
                                 encoding="utf-8")
    taken = [("add adds", "from calc import add\n\n\ndef test_add():\n"
              "    assert add(1, 2) == 3\n")]
    cmd = [sys.executable, "-m", "pytest", "-q", "{test}"]
    assert acceptance.side(start, cmd, taken, False, 120) == ["red"]
    assert acceptance.side(start, cmd, taken, True, 120) == ["green"]

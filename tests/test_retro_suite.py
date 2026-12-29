"""a test the retro adds to a project on a declared suite is run by that
suite, and the whole of it after, as the gates run them."""
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import retrofence, starttests
from agentweft.runner import retro

from test_suite_gates import B, Bench, put

LOST = "src/lost.test.ts"


@pytest.fixture
def web(tmp_path, monkeypatch):
    def never(*a, **k):
        raise AssertionError("pytest was started on a declared suite")

    monkeypatch.setattr(starttests, "pytest_ran", never)
    return Bench(tmp_path / "my [web] (app)", tmp_path / "log.txt")


def held(web, files, **run_wrote):
    """-> {path: (gate, why)} of what the retro left in `files`."""
    for rel, text in run_wrote.items():
        put(web.place, rel, text)
    before = retrofence.keep(web.place, start=web.start)
    for rel, text in files.items():
        put(web.place, rel, text)
    run = SimpleNamespace(start=web.start, fm=SimpleNamespace(steps=[
        {"gates": [{"gate": "red-test", "command": web.suite.command(True)}]}
    ]), order=web.order)
    out = retrofence.hold(before, tests=retro.test_gate(run, ""))
    return dict((e["path"], (e["gate"], e["why"])) for e in out.entries)


def test_a_test_that_passes_there_is_kept(web):
    assert held(web, {LOST: "!pass"}) == {LOST: ("kept", "")}
    ran = web.ran().splitlines()
    assert len(ran) == 2 and "lost.test.ts" in ran[0]
    assert "lost.test.ts" not in ran[1]


@pytest.mark.parametrize("how, words", [
    ("!fail", "src/lost.test.ts: 1 of 2 tests failed"),
    ("!load gone", "src/lost.test.ts did not load"),
    ("!skip", "but no test ran: src/lost.test.ts has 1, all skipped"),
    ("!die", "no results file")])
def test_a_test_the_suite_does_not_pass_goes_back_with_its_words(
        web, how, words):
    gate, why = held(web, {LOST: how})[LOST]
    assert gate == "restored" and why.startswith(retrofence.NOT_GREEN)
    assert words in why and "pytest" not in why
    assert not (web.place / LOST).exists()


def test_one_beside_a_whole_that_is_red_goes_back(web):
    gate, why = held(web, {LOST: "!pass"}, **{B: "!fail"})[LOST]
    assert gate == "restored" and why.startswith(retrofence.NOT_GREEN)
    assert "src/b.test.ts" in why


TOKEN = "abcdefgh-secret"
PRINTS = "!fail expected 'Bearer " + TOKEN + "' to be 'Bearer none-at-all'"
HID = "expected 'Bearer <hidden>' to be 'Bearer <hidden 2>'"


@pytest.mark.parametrize("files, run_wrote", [
    ({LOST: PRINTS}, {}), ({LOST: "!pass"}, {B: PRINTS})])
def test_a_token_a_test_printed_is_hidden_in_what_the_retro_is_told(
        web, files, run_wrote):
    """the words go into the handoff, the retro's record and a ticket."""
    gate, why = held(web, files, **run_wrote)[LOST]
    assert gate == "restored" and HID in why and TOKEN not in why


def test_a_test_of_another_runner_goes_back(web):
    [(gate, why)] = held(web, {
        "tools/test_x.py": "def test_x():\n    pass"}).values()
    assert gate == "restored" and "the suite unit does not run it" in why
    assert not web.log.exists()

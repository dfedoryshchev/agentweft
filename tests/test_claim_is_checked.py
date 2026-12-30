"""a claim that a test is wrong, made once the code is there on a suite with no
replay, stands in for a red nobody can show again. so it counts only by a
line the run can read: quoted word for word, in a file that says what the
code must do.
"""
import json
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import redorder, suitegates
from agentweft.runner import errors, stops, wrongtest

from test_commit_modes import git, read
from test_suite_flows import (A, B, CODED, NL, OK, PLAN, SPEC, TESTER, WORKER,
                              Web, head_of)
from test_suite_gates import Bench, coded, put, said

LINE = "every list is in order."
SOUND = SPEC + ':3 "' + LINE + '"'
VERIFY = {"verify.md": ["VERDICT: ok" + NL]}


def claim(spec, test=A):
    return ("WRONG TEST: " + test + NL + "why: it pins another order" + NL
            + ("spec: " + spec + NL if spec else ""))


def commit(place, words):
    git(place, "add", ".")
    git(place, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm",
        words)


@pytest.fixture
def web(tmp_path, monkeypatch):
    out = Web(tmp_path, monkeypatch)
    put(out.place, SPEC, "# lists" + NL + NL + LINE)
    commit(out.place, "a spec")
    return out


def goes(web, *patcher, writes=CODED, **more):
    """the worker's test is red, the patcher writes the code and then says
    each of `patcher`. a test sent back is written so that it passes."""
    return web.run("fix-with-test", dict({
        "worker.md": [TESTER], "patcher.md": list(patcher)}, **VERIFY), dict({
            "worker.md": [[(A, "count")], [(A, "other")]],
            "patcher.md": [[writes]]}, **more))


def unseen(by):
    return (A + " was rewritten after the code was there and never seen red:"
            " patcher.md called it wrong by " + by
            + " (it pins another order)")


def first_line(web):
    return read(web.folder() / "handoff.md").split(NL)[2]


# (the spec: line, what the step is told is missing)
LOOSE = {
    "no spec line": ("", "cites no line of a file that is there"),
    "no such line": (SPEC + ':40 "' + LINE + '"', "cites no line"),
    "no such file": ('docs/gone.md:3 "' + LINE + '"', "cites no line"),
    "no quote": (SPEC + ":3", "quotes no line in double quotes"),
    "a paraphrase": (SPEC + ":3 lists may come in any order",
                     "quotes no line in double quotes"),
    "single marks": (SPEC + ":3 'lists may come in any order'",
                     "quotes no line in double quotes"),
    "an empty quote": (SPEC + ':3 " "', "quotes no line in double quotes"),
    "a mark for a quote": (SPEC + ':1 "#"', "quotes no line in double"),
    "a word of it": (SPEC + ':3 "order"', "quotes too little"),
    "a blank line": (SPEC + ":2", "quotes no line in double quotes"),
    "the code of the run": ("src/util.ts:1", "quotes no line in double"),
    "the code as it was": ('src/util.ts:1 "export const other = 1"',
                           "cites src/util.ts, which"),
    "code by another way": ('docs/../src/util.ts:1 "export const other = 1"',
                            "cites src/util.ts, which"),
    "the test itself": (A + ":1", "quotes no line in double quotes"),
    "a test as it was": ('src/old.test.ts:1 "!pass"',
                         "cites src/old.test.ts, which"),
    "a list of packages": ('requirements.txt:1 "a list of packages"',
                           "cites requirements.txt, which"),
}
# what the quote check itself says, on a claim at any time
MISQUOTED = {
    "a paraphrase in quotes": SPEC + ':3 "lists may come in any order"',
    "a line of another": SPEC + ':1 "' + LINE + '"',
    "a quote of a blank line": SPEC + ':2 "' + LINE + '"',
}


def a_run(web, tmp_path):
    """a run of `Bench`, its code written, with what a claim is held to."""
    put(web.place, SPEC, "# lists" + NL + NL + LINE)
    put(web.place, "requirements.txt", "a list of packages")
    put(web.place, "README.md", "a count is never below nought")
    commit(web.place, "a spec")
    web.begin()
    coded(web)
    return SimpleNamespace(workdir=str(web.place), start=web.start,
                           order=web.order)


@pytest.fixture
def bench(tmp_path):
    return Bench(tmp_path / "my [web] (app)", tmp_path / "log.txt")


@pytest.mark.parametrize("how", sorted(LOOSE))
def test_a_claim_with_no_checked_quote_is_no_ruling(bench, tmp_path, how):
    run = a_run(bench, tmp_path)
    spec, missing = LOOSE[how]
    told = wrongtest.unchecked(claim(spec), run)
    assert missing in told and "WRONG TEST" in told and NL not in told
    # the line it is told to write is the taught one
    assert 'spec: <file>:<line> "<the line>"' in told
    # while the red can be shown again nothing new is asked
    git(bench.place, "checkout", "--", "src/util.ts")
    assert wrongtest.unchecked(claim(spec), run) == ""


@pytest.mark.parametrize("spec", [
    SOUND, SPEC.replace("/", "\\") + ':3 "' + LINE + '"',
    "./" + SOUND, "`" + SPEC + ':3` "' + LINE + '"',
    SPEC + ':3 "list is in order"', SPEC + ':1 "# lists"',
    SOUND + " and the test wants none",
    'README.md:1 "a count is never below nought"'])
def test_a_checked_quote_of_a_line_that_says_what_the_code_must_do_counts(
        bench, tmp_path, spec):
    run = a_run(bench, tmp_path)
    assert wrongtest.unchecked(claim(spec), run) == ""
    assert wrongtest.misquoted(claim(spec), run.workdir, run.start) == ""


@pytest.mark.parametrize("rel", [
    "spec/orders.md", "spec/orders.rst", "test/orders.adoc",
    "tests/README.md", "tests/unit/readme", "src/__tests__/README.txt",
    "docs/tests/orders.md", "docs/spec/orders.txt", "docs/orders.txt"])
def test_a_doc_counts_whatever_folder_it_is_in(bench, tmp_path, rel):
    put(bench.place, rel, "# orders" + NL + "a list keeps its order")
    run = a_run(bench, tmp_path)
    spec = rel + ':2 "a list keeps its order"'
    assert wrongtest.unchecked(claim(spec), run) == ""
    assert wrongtest.misquoted(claim(spec), run.workdir, run.start) == ""
    # one the run wrote there says nothing
    put(bench.place, rel, "# orders" + NL + "a list keeps its order" + NL
        + "a list comes in any order")
    spec = rel + ':3 "a list comes in any order"'
    assert "a list comes in any order" in wrongtest.misquoted(
        claim(spec), run.workdir, run.start)


@pytest.mark.parametrize("rel, why", [
    ("tests/orders.txt", "may be a fixture"),
    ("spec/orders.txt", "may be a fixture"),
    ("src/__tests__/orders.markdown", "may be a fixture"),
    ("tests/orders.yaml", "is a test"), ("spec/orders_spec.rb", "is a test"),
    ("tests/readme.py", "is a test"), ("src/orders.yaml", "is no spec")])
def test_what_is_no_doc_there_is_refused_by_its_reason(bench, tmp_path, rel,
                                                       why):
    put(bench.place, rel, "a list keeps its order")
    run = a_run(bench, tmp_path)
    told = wrongtest.unchecked(claim(rel + ':1 "a list keeps its order"'),
                               run)
    assert "cites " + rel + ", which " + why in told
    # what would count there is said too
    assert ("a .md, .rst, .adoc or README file" in told) is ("fixture" in why)


def test_a_short_line_is_quoted_whole_with_its_dash(bench, tmp_path):
    put(bench.place, "docs/max.md", "- max 5")
    run = a_run(bench, tmp_path)
    told = wrongtest.unchecked(claim('docs/max.md:1 "max 5"'), run)
    assert "quotes too little of its line" in told
    assert "or the whole line, a dash or a mark in it too" in told
    assert wrongtest.unchecked(claim('docs/max.md:1 "- max 5"'), run) == ""


def test_a_spec_in_a_folder_named_spec_ends_the_run_done(web):
    put(web.place, "spec/orders.md", "# orders" + NL + NL + LINE)
    commit(web.place, "orders")
    cite = 'spec/orders.md:3 "' + LINE + '"'
    code, asked = goes(web, claim(cite), WORKER)
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert asked[:4] == ["worker.md", "patcher.md"] * 2
    assert first_line(web) == unseen(cite)


@pytest.mark.parametrize("word", ["g\u00f6lden", "\u0437\u0430\u043c\u043e\u0432\u043b\u0435\u043d\u043d\u044f"])
def test_a_spec_in_any_letters_is_quoted_the_same(bench, tmp_path, word):
    line = "each " + word + " is in order"
    put(bench.place, "docs/spec-" + word + ".md", line)
    run = a_run(bench, tmp_path)
    spec = "docs/spec-" + word + '.md:1 "' + line + '"'
    assert wrongtest.unchecked(claim(spec), run) == ""
    assert wrongtest.misquoted(claim(spec), run.workdir, run.start) == ""


def test_a_claim_on_a_test_the_run_was_given_still_asks_the_person(
        bench, tmp_path):
    run = a_run(bench, tmp_path)
    assert wrongtest.unchecked(claim("", "src/old.test.ts"), run) == ""


@pytest.mark.parametrize("how", ["no spec line", "no quote", "a paraphrase",
                                 "single marks", "a blank line",
                                 "the code of the run", "the code as it was",
                                 "the test itself"])
def test_such_a_claim_goes_back_and_a_sound_one_then_ends_the_run_done(
        web, how):
    spec, missing = LOOSE[how]
    code, asked = goes(web, claim(spec), claim(SOUND), WORKER)
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert asked == ["worker.md", "patcher.md", "patcher.md", "worker.md",
                     "patcher.md", "verify.md"][:len(asked)]
    assert asked[2] == "patcher.md"
    assert missing in web.sent[2].split("the gate said:")[1]
    assert first_line(web) == unseen(SOUND)
    assert ": 0 written first and red; 1 more, not shown red" in head_of(web)


@pytest.mark.parametrize("spec", [LOOSE["no quote"][0], LOOSE["no spec line"][
    0], LOOSE["the code as it was"][0], MISQUOTED["a paraphrase in quotes"]])
def test_a_claim_that_stays_loose_ends_the_run_and_leaves_the_red(web, spec):
    code, asked = goes(web, claim(spec))
    assert code == stops.EXIT_STOP
    assert asked == ["worker.md", "patcher.md", "patcher.md"]
    kept = json.loads(read(web.folder() / redorder.FILE))
    assert list(kept["proof"]["tests"]) == [A] and "rewritten" not in kept
    assert "never seen red" not in read(web.folder() / "handoff.md")


@pytest.mark.parametrize("how", sorted(MISQUOTED))
def test_a_misquote_goes_back_as_it_did(web, how):
    code, asked = goes(web, claim(MISQUOTED[how]), claim(SOUND), WORKER)
    assert code == stops.EXIT_OK and asked[2] == "patcher.md"
    assert "as the run found it" in web.sent[2]
    assert first_line(web) == unseen(SOUND)


def test_a_line_the_run_wrote_into_a_doc_is_no_ruling(web):
    """the patcher adds the line it then quotes."""
    put(web.place, "README.md", "# lists")
    commit(web.place, "a readme")
    code, asked = goes(web, claim('README.md:2 "a list comes in any order"'),
                       **{"patcher.md": [[CODED, (
                           "README.md", "# lists" + NL
                           + "a list comes in any order")]]})
    assert code == stops.EXIT_STOP and asked[-1] == "patcher.md"
    assert "never seen red" not in read(web.folder() / "handoff.md")


@pytest.mark.parametrize("never", [False, True])
def test_a_loose_claim_of_a_build_goes_back_too(web, never):
    if never:
        web.declare()
        held = json.loads(read(web.tmp / "web.yml"))
        held["commits"] = "never"
        put(web.tmp, "web.yml", json.dumps(held))
    code, asked = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [TESTER],
        "worker.md": [claim(SPEC + ":3"), claim(SOUND), WORKER],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]}, {
        "tester.md": [[(A, "count")], [(A, "other")]],
        "worker.md": [[CODED]]})
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert asked[:7] == ["planner.md", "tester.md", "worker.md", "worker.md",
                         "tester.md", "worker.md", "reviewer.md"]
    assert first_line(web) == unseen(SOUND).replace("patcher.md", "worker.md")


def test_the_next_leg_holds_a_claim_to_the_same(web):
    """cut off right after the loose claim went back."""
    code, _ = goes(web, claim(SPEC + ":3"),
                   errors.Outage("hit your limit", "7pm"))
    assert code == stops.EXIT_STOP
    code, asked = web.run("fix-with-test", dict({
        "patcher.md": [claim(SOUND), WORKER], "worker.md": [TESTER]},
        **VERIFY), {"worker.md": [[(A, "other")]]}, "--resume",
        web.folder().name, again=True)
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert "quotes no line in double quotes" in web.sent[0]
    assert first_line(web) == unseen(SOUND)


def test_the_person_s_answer_in_the_run_is_a_line_to_quote(web):
    """the answer is the last word on what the code must do, and the question
    written beside it is the step's own."""
    code, _ = goes(web, "NEEDS: does a list come in the order given?" + NL)
    assert code == stops.EXIT_STOP
    first = web.folder().name
    answer = "a list comes in the order it was given"

    def cite(words):
        lines = read(web.place / "decisions.md").split(NL)
        n = max(i for i, l in enumerate(lines, 1) if words in l)
        return "decisions.md:" + str(n) + ' "' + words + '"'

    asked = []
    from agentweft.runner import engine

    def call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        if step == "patcher.md":
            n = asked.count(step)
            web.told = prompt
            return (claim(cite("does a list come in the order given?"))
                    if n == 1 else claim(cite(answer)) if n == 2
                    else WORKER), False
        if step == "worker.md":
            put(web.place, A, "other")
            return TESTER, False
        return "VERDICT: ok" + NL, False

    web.patch.setattr(engine, "call", call)
    web.patch.setattr(sys, "argv", ["run.py", "fix-with-test", "--force",
                                    "--resume", first, "--answer", answer])
    code = engine.main()
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert asked[:4] == ["patcher.md", "patcher.md", "worker.md",
                         "patcher.md"]
    assert page.split(NL)[2] == unseen(cite(answer))


def test_what_the_prompts_teach_is_what_the_check_takes():
    from pathlib import Path

    flows = Path(__file__).resolve().parents[1] / "flows"
    for name in ("fix-with-test/patcher.md", "build-feature/worker.md",
                 "_preset/worker.md"):
        text = " ".join(read(flows / name).split())
        taught = text[text.index("WRONG TEST:"):][:600]
        assert "word for word" in taught and "three words" in taught, name
        assert "never code or a test" in taught, name

"""a case a review routed that is green on the start commit is a pin.

a reviewer names a wrong version the tests would pass. when it is wrong about a
default the change leaves alone, every right version passes the case that fails
it, the start commit included, so no go of the test writer can show it red. the
red-test gate lists such a test as the red-first gate does, and a first go whose
test is green there still fails.
"""
import json
import subprocess
import sys

import pytest

from agentweft.guardrails import gates, snapshot
from agentweft.guardrails.redorder import Order
from agentweft.runner import stops, summary

from test_would_pass import NAMED
from test_wrong_test import AFTER, NL, OK, PLAN, RIGHT, TESTER, WORKER, run_it

CMD = [sys.executable, "-m", "pytest", "-q", "{test}"]
WRONG = "matching the name with `name.endswith(\"gz\")` (no dot)"
REVIEW = ("VERDICT: ok" + NL + NL + "WOULD PASS: " + WRONG
          + ", so `x.tgz` or `logsgz` would also be decompressed" + NL
          + "CATCH: gzip bytes saved as `access.tgz` should give `error: cannot"
          " read <path>`, exit 2" + NL)
READER = ("def read(name):" + NL + "    with open(name, 'rb') as f:" + NL
          + "        data = f.read()" + NL
          + "    try:" + NL + "        return data.decode('utf-8')" + NL
          + "    except UnicodeDecodeError:" + NL
          + "        return 'error: cannot read'" + NL)
READS_GZ = READER.replace("    try:" + NL, (
    "    if name.endswith('.gz'):" + NL + "        import gzip" + NL
    + "        data = gzip.decompress(data)" + NL + "    try:" + NL), 1)
HEAD = "import gzip" + NL + NL + "from reader import read" + NL
GZ = (HEAD + NL + NL + "def test_gz_is_read(tmp_path):" + NL
      + "    f = tmp_path / 'access.gz'" + NL
      + "    f.write_bytes(gzip.compress(b'log'))" + NL
      + "    assert read(str(f)) == 'log'" + NL)
TGZ_IS_NOT_GZ = (HEAD + NL + NL + "def test_tgz_name_is_not_gz(tmp_path):" + NL
                 + "    f = tmp_path / 'access.tgz'" + NL
                 + "    f.write_bytes(gzip.compress(b'log'))" + NL
                 + "    assert read(str(f)) == 'error: cannot read'" + NL)
TGZ_IS_PLAIN = (HEAD + NL + NL + "def test_tgz_suffix_without_dot_read_as"
                "_plain(tmp_path):" + NL
                + "    f = tmp_path / 'access.tgz'" + NL
                + "    f.write_bytes(b'log')" + NL
                + "    assert read(str(f)) == 'log'" + NL)
FIRST = "tests/test_gzip.py::test_gz_is_read"
CASES = "tests/test_gzip_cases.py"

# the answers of two runs, up to their handoff block
CANNOT_BE_RED = (
    "FAILS: nothing. On the start commit's `logsift/reader.py` and on the"
    " current one, `access.tgz` holding gzip bytes already gives `error: cannot"
    " read access.tgz`, so the test passes on both. It only fails on the"
    " reviewer's wrong version, `name.endswith(\"gz\")`, which reads the file as"
    " 4 log lines." + NL
    + "TEST: tests/test_gzip_cases.py::test_tgz_name_is_not_gz" + NL + NL
    + "The test cannot be red on the code as the run found it. It checks a"
    " default the change leaves alone, a non-`.gz` name being read as a plain"
    " file. Any correct code passes it, and so does code with no gzip support at"
    " all. It goes red only against the wrong version the reviewer named." + NL)
RED_BY_MUTANT = (
    "FAILS: the code as the run found it (reader.py already matches `.gz` with"
    " the dot) passes this test. It fails only against the wrong match"
    " reviewer.md named, `name.endswith(\"gz\")`, which gives `(2, '', 'error:"
    " cannot read ...access.tgz\\n')` where `(0, '200\\t2\\n...500\\t1\\n', '')`"
    " was expected." + NL
    + "TEST: tests/test_gzip_cases.py::test_tgz_suffix_without_dot_read_as"
    "_plain" + NL)
PAGES = [pytest.param(CANNOT_BE_RED, TGZ_IS_NOT_GZ,
                      CASES + "::test_tgz_name_is_not_gz", id="bytes"),
         pytest.param(RED_BY_MUTANT, TGZ_IS_PLAIN, CASES + "::test_tgz_suffix"
                      "_without_dot_read_as_plain", id="plain")]


@pytest.fixture
def ran(tmp_path):
    """a run whose first test was shown red and whose code is written."""
    place = tmp_path / "repo"
    (place / "tests").mkdir(parents=True)
    (place / "conftest.py").write_text("", encoding="utf-8")
    (place / "reader.py").write_text(READER, encoding="utf-8")
    (place / "tests" / "test_old.py").write_text(
        "def test_old():" + NL + "    pass" + NL, encoding="utf-8")
    for args in (["init", "-q"], ["config", "user.email", "t@t"],
                 ["config", "user.name", "t"], ["add", "."],
                 ["commit", "-qm", "start"]):
        subprocess.run(["git", "-C", str(place)] + args, check=True,
                       capture_output=True)
    start = snapshot.take(place)
    (place / "tests" / "test_gzip.py").write_text(GZ, encoding="utf-8")
    order = Order(start, cmd=CMD, proof={
        "how": "gate", "step": "tester.md", "gate": "red-test",
        "source": "written", "ids": [FIRST],
        "tests": {"tests/test_gzip.py": "0"}})
    (place / "reader.py").write_text(READS_GZ, encoding="utf-8")
    return place, start, order


def gate(ran, review=REVIEW, name="red-test", role="reviewer"):
    place, start, order = ran
    return gates.build({"gate": name, "command": CMD}, where=str(place),
                       start=start, order=order,
                       said_by=[("planner", "- behaviour: x"), (role, review)]
                       if review else [("planner", "- behaviour: x")])


def cases(ran, text):
    (ran[0] / CASES).write_text(text, encoding="utf-8")


@pytest.mark.parametrize("page, test, id", PAGES)
def test_a_routed_case_green_on_the_start_commit_is_a_pin(ran, page, test, id):
    cases(ran, test)
    r = gate(ran).run(page)
    assert r.ok, r.detail
    assert r.detail.startswith("pins current behaviour: " + id)
    assert ("green on the code as the run found it, not run against the version"
            " the reviewer named: " + WRONG) in r.detail
    assert "red only against" not in r.detail
    assert [(t["test"], t["before"], t["counts"]) for t in r.tests] == [
        (id, "green", "pin")]
    assert not r.would


@pytest.mark.parametrize("page, test, id", PAGES)
def test_the_first_go_of_a_test_green_on_the_start_commit_fails(
        ran, page, test, id):
    cases(ran, test)
    r = gate(ran, review="").run(page)
    assert not r.ok
    assert "the test passed before the patch" in r.detail


@pytest.mark.parametrize("review", [
    "", "VERDICT: ok" + NL, "VERDICT: ok" + NL + "WOULD PASS:" + NL,
    "VERDICT: ok" + NL + "WOULD PASS: none" + NL,
    REVIEW.replace("VERDICT: ok", "VERDICT: redo")])
def test_a_review_that_routes_no_case_makes_no_pin(ran, review):
    cases(ran, TGZ_IS_NOT_GZ)
    assert not gate(ran, review=review).run(CANNOT_BE_RED).ok


def test_a_wrong_version_another_role_names_makes_no_pin(ran):
    cases(ran, TGZ_IS_NOT_GZ)
    assert not gate(ran, role="tester").run(CANNOT_BE_RED).ok


@pytest.mark.parametrize("proof", [None, {}])
def test_a_run_with_no_red_proof_yet_makes_no_pin(ran, proof):
    cases(ran, TGZ_IS_NOT_GZ)
    ran[2].proof = proof
    assert not gate(ran).run(CANNOT_BE_RED).ok


def test_a_carried_proof_takes_a_routed_pin(ran):
    cases(ran, TGZ_IS_NOT_GZ)
    ran[2].proof = {"how": "carried", "from": "run x",
                    "tests": {"tests/test_old.py": "0"}}
    assert gate(ran).run(CANNOT_BE_RED).ok


def test_a_test_the_run_started_with_is_no_routed_pin(ran):
    r = gate(ran).run("FAILS: nothing" + NL
                      + "TEST: tests/test_old.py::test_old" + NL)
    assert not r.ok
    assert "the test passed before the patch" in r.detail


def test_a_test_of_the_first_red_that_is_green_now_is_no_routed_pin(ran):
    ran[2].proof["ids"] = [CASES + "::test_tgz_name_is_not_gz"]
    cases(ran, TGZ_IS_NOT_GZ)
    assert not gate(ran).run(CANNOT_BE_RED).ok


def test_a_routed_case_that_only_skips_is_no_pin(ran):
    cases(ran, "import pytest" + NL + NL + NL
          + "def test_tgz_name_is_not_gz():" + NL
          + "    pytest.skip('later')" + NL)
    assert not gate(ran).run(CANNOT_BE_RED).ok


@pytest.mark.parametrize("line, id", [
    (CASES, CASES + "::test_tgz_name_is_not_gz"),
    ("./" + CASES + "::test_tgz_name_is_not_gz",
     CASES + "::test_tgz_name_is_not_gz")])
def test_a_routed_pin_named_by_its_file_or_with_a_dot_is_read(ran, line, id):
    cases(ran, TGZ_IS_NOT_GZ)
    r = gate(ran).run("FAILS: nothing" + NL + "TEST: " + line + NL)
    assert r.ok, r.detail
    assert [t["test"] for t in r.tests] == [id]


def test_a_case_of_a_parametrized_routed_test_is_a_pin(ran):
    cases(ran, "import pytest" + NL + NL + NL
          + "@pytest.mark.parametrize('n', ['a.tgz', 'logsgz'])" + NL
          + "def test_near(n):" + NL + "    assert not n.endswith('.gz')" + NL)
    id = CASES + "::test_near[logsgz]"
    r = gate(ran).run("FAILS: nothing" + NL + "TEST: " + id + NL)
    assert r.ok, r.detail
    assert [t["test"] for t in r.tests] == [id]


RED_CASE = (NL + NL + "def test_gz_twice(tmp_path):" + NL
            + "    f = tmp_path / 'b.gz'" + NL
            + "    f.write_bytes(gzip.compress(b'a') + gzip.compress(b'b'))" + NL
            + "    assert read(str(f)) == 'ab'" + NL)


@pytest.mark.parametrize("names", [
    ["test_tgz_name_is_not_gz", "test_gz_twice"],
    ["test_gz_twice", "test_tgz_name_is_not_gz"]])
def test_a_red_beside_a_routed_pin_is_said_apart(ran, names):
    cases(ran, TGZ_IS_NOT_GZ + RED_CASE)
    r = gate(ran).run("FAILS: x" + NL + "TEST: " + " ".join(
        CASES + "::" + n for n in names) + NL)
    assert r.ok, r.detail
    # every reader of a red proof keys on a detail that opens with red
    assert r.detail.startswith("pins current behaviour: " + CASES
                               + "::test_tgz_name_is_not_gz")
    assert "; red, exit 1" in r.detail
    assert dict((t["test"].partition("::")[2], t["before"])
                for t in r.tests) == {"test_tgz_name_is_not_gz": "green",
                                      "test_gz_twice": "red"}
    assert ran[2].shown_red("tester.md", [r], "TEST: " + CASES + NL) is None


def test_both_red_gates_read_one_routed_case_as_one_kind(ran):
    cases(ran, TGZ_IS_NOT_GZ)
    pinned = gate(ran).run(CANNOT_BE_RED).tests[0]
    replay = gate(ran, name="red-first").run(WORKER)
    assert replay.ok, replay.detail
    [beside] = [t for t in replay.tests if t["test"] == pinned["test"]]
    keys = ("before", "added", "counts")
    assert [pinned[k] for k in keys] == [beside[k] for k in keys] == [
        "green", "after green", "pin"]


STAYS = ("def test_add_stays():" + NL + "    from calc import add" + NL + NL
         + "    assert add(2, 5) == 7" + NL)
A_PIN = ("FAILS: nothing, the start commit passes it" + NL
         + "TEST: tests/test_stays.py::test_add_stays" + NL)


def test_a_run_goes_on_past_a_routed_pin_and_its_head_says_it(tmp_path,
                                                              monkeypatch):
    answers = {"planner.md": [PLAN], "tester.md": [TESTER, A_PIN],
               "worker.md": [WORKER], "reviewer.md": [NAMED],
               "reviewer-runs.md": [OK]}
    writes = {"tester.md": [("tests/test_mul.py", RIGHT),
                            ("tests/test_stays.py", STAYS)],
              "worker.md": [("calc.py", AFTER)]}
    asked, _, code, folder, _ = run_it(tmp_path, monkeypatch, answers, writes)
    assert asked[:6] == ["planner.md", "tester.md", "worker.md", "reviewer.md",
                         "tester.md", "reviewer-runs.md"]
    assert code == stops.EXIT_OK
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    [line] = [l for l in head.split(NL) if l.startswith("suite: ")]
    assert ("1 case a review routed pins current behaviour, green on the code"
            " as the run found it, not run against the version the reviewer"
            " named: tests/test_stays.py::test_add_stays") in line
    assert "red only against" not in head
    assert "red on the start commit" not in line
    kept = [json.loads(l) for l in (folder / "steps.jsonl").read_text(
        encoding="utf-8").split(NL) if l.strip()][4]["gates"]
    [red] = [g for g in kept if g["gate"] == "red-test"]
    assert red["ok"] and red["tests"][0]["counts"] == "pin"
    assert "would" not in red


def test_a_go_that_only_pinned_its_case_is_kept_as_a_pin(tmp_path,
                                                        monkeypatch):
    answers = {"planner.md": [PLAN], "tester.md": [TESTER, A_PIN],
               "worker.md": [WORKER], "reviewer.md": [NAMED],
               "reviewer-runs.md": [OK]}
    writes = {"tester.md": [("tests/test_mul.py", RIGHT),
                            ("tests/test_stays.py", STAYS)],
              "worker.md": [("calc.py", AFTER)]}
    folder = run_it(tmp_path, monkeypatch, answers, writes)[3]
    said = [json.loads(l) for l in (folder / "steps.jsonl").read_text(
        encoding="utf-8").split(NL) if l.strip()]
    assert (said[3]["step"], said[3]["outcome"], said[3]["won"]) == (
        "reviewer.md", "routed", "none")
    assert said[4]["case"]["red"] is False and "won" not in said[4]["case"]
    kept = json.loads((folder / "rulings.json").read_text(encoding="utf-8"))
    [go] = kept["state"]["cases"][0]["goes"]
    assert (go["ids"], go["red"], go["pin"]) == (
        ["tests/test_stays.py::test_add_stays"], False, True)
    assert "caught-test-gap" not in (folder / "handoff.md").read_text(
        encoding="utf-8")


PIN_LINE = {"test": "t.py::a", "before": "green", "counts": "pin"}
RED_LINE = {"test": "t.py::b", "before": "red"}


@pytest.mark.parametrize("more, won", [
    ({"tests": [PIN_LINE]}, None),
    ({"tests": [PIN_LINE, RED_LINE]}, "caught-test-gap"),
    ({"tests": [RED_LINE]}, "caught-test-gap"),
    ({}, "caught-test-gap"), ({"tests": None}, "caught-test-gap"),
    ({"skipped": True}, None), ({"issue": "could not run"}, None)])
def test_only_a_case_shown_red_is_a_caught_test_gap(more, won):
    from agentweft.runner import trace

    line = dict({"gate": "red-test", "ok": True, "detail": "x"}, **more)
    assert trace.routed({"seq": 1, "red": False}, [line]) == won
    # a case that failed on the code is caught whatever the start showed
    assert trace.routed({"seq": 1, "red": True}, [line]) == "caught"


@pytest.mark.parametrize("later, named", [
    ({"red": True}, False), ({"red": False, "pin": True}, False),
    ({"red": False}, True)])
def test_a_case_a_later_go_put_back_as_a_pin_is_not_named_removed(
        monkeypatch, later, named):
    import types

    from agentweft.runner import undone, wouldpass

    monkeypatch.setattr(undone, "there_now", lambda start, i: i == "t.py::b")
    monkeypatch.setattr(undone, "routed", lambda run, i: False)
    run = types.SimpleNamespace(start=types.SimpleNamespace(hashed=True),
                                cases=[{"writer": "tester.md",
                                        "step": "reviewer.md", "goes": [
                                            {"ids": ["t.py::a"], "red": True},
                                            dict({"ids": ["t.py::b"]},
                                                 **later)]}])
    assert bool(wouldpass.removed(run)) is named


def a_pass(name, tests, detail="red, exit 1 (on the start commit)", case=None):
    return {"step": "tester.md", "case": case, "block": {}, "gates": [
        {"gate": name, "ok": True, "detail": detail, "tests": tests,
         "command": "pytest t.py::a t.py::b"}]}


def test_a_routed_pin_is_not_counted_red_on_the_start_commit():
    first = a_pass("red-first", [{"test": "t.py::z", "before": "red",
                                  "after": "green"}])
    pinned = [{"test": "t.py::a", "before": "green", "counts": "pin"},
              {"test": "t.py::b", "before": "red"}]
    after = a_pass("red-test", pinned, case={"seq": 1})
    assert summary.on_review([first, after], first["gates"][0]) == 1
    after["gates"][0]["tests"] = pinned[:1]
    assert summary.on_review([first, after], first["gates"][0]) == 0


def test_a_replay_after_a_routed_pin_lists_it_and_the_head_says_it_once():
    pinned = a_pass("red-test", [{"test": "t.py::a", "before": "green",
                                  "counts": "pin"}], case={"seq": 1})
    replay = a_pass("red-first", [
        {"test": "t.py::a", "before": "green", "after": "green",
         "added": "after green", "counts": "pin"},
        {"test": "t.py::b", "before": "red", "after": "green"}])
    assert summary.routed_pins([pinned, replay]) == []
    assert summary.routed_pins([replay, pinned]) == ["t.py::a"]

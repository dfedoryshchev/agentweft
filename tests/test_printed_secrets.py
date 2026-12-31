"""what a tool printed is kept in every record of a run the way `results/`
keeps it: a provider key, the password in a url and a bearer token hidden. a
gate decides on the text as it was printed."""
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import (baseline, redact, redorder, snapshot,
                                  starttests, suitegates, suites, testlog)
from agentweft.guardrails.gates import command_gate
from agentweft.guardrails.gates.base import Result, issue_of
from agentweft.guardrails.gates.redfirst_gate import said_of
from agentweft.runner import state, trace
from test_commit_modes import COUNT_SAID, TESTER, a_place, git, read
from test_commits_never import code_written, leg, new_test
from test_record_secrets import MARK, holders
from test_red_order import a_flow
from test_suite_gates import Bench

NL = chr(10)
DSN = "postgres://app:" + MARK + "@db/x"
SAID = "postgres://app:<hidden>@db/x"
# the files of the place never spell the password, so a copy of one is no hit
BUILT = ("DSN = 'postgres://app:' + '" + MARK[::-1] + "'[::-1] + '@db/x'"
         + NL)
AT_START = (BUILT + NL + NL + "def test_reach():" + NL
            + "    raise RuntimeError('cannot reach ' + DSN)" + NL)
ADDED = ("import report" + NL + BUILT + NL + NL + "def test_count():" + NL
         + "    assert hasattr(report, 'count'), DSN" + NL)
SAYS = ("import sys" + NL + "import report" + NL + BUILT
        + "if not hasattr(report, 'count'):" + NL
        + "    sys.exit('E  connect ' + DSN)" + NL)
PYTEST = "[\"python\", \"-m\", \"pytest\", \"-q\""


def gated(*gates):
    return ("  - role: worker" + NL + "    prompt: worker.md" + NL
            + "    writes: product" + NL + "    gates:" + NL + "".join(gates))


def gate(name, command):
    return ("      - gate: " + name + NL + "        command: " + command + NL)


def put(place, rel, text):
    (place / rel).write_text(text, encoding="utf-8")


def a_repo(tmp_path, **files):
    place = a_place(tmp_path / "repo")
    for rel, text in files.items():
        put(place, rel.replace("__", "/") + ".py", text)
    git(place, "add", ".")
    git(place, "commit", "-qm", "more")
    return place


def count_added(place):
    put(place, "tests/test_count.py", ADDED)
    return COUNT_SAID


@pytest.mark.parametrize("mended", [True, False])
def test_no_record_of_a_run_holds_a_password_its_tests_and_gates_printed(
        tmp_path, monkeypatch, mended):
    place = a_repo(tmp_path, say=SAYS, tests__test_reach=AT_START)
    a_flow(tmp_path, "build", TESTER + gated(
        gate("command", "[\"python\", \"say.py\"]"),
        gate("red-first", PYTEST + ", \"{test}\"]")) + "baseline: on" + NL)
    goes = []

    def worker(where):
        goes.append(1)
        return code_written(where) if mended and len(goes) > 1 else "- none"

    code, sent, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": count_added, "worker.md": worker})
    assert len(goes) > 1 and (code == 0) is mended
    assert holders(state.RUNS) == []
    assert [step for step, prompt in sent if MARK in prompt] == []
    for name in ("gates.md", "steps.jsonl", baseline.FILE):
        assert SAID in read(folder / name), name


def test_a_red_found_at_the_start_is_told_by_the_id_as_it_was_printed(
        tmp_path, monkeypatch):
    """the id holds the password: the record hides it, and the gate still
    finds the test among those red when the run started."""
    place = a_repo(tmp_path, tests__test_reach=(
        "import pytest" + NL + BUILT + NL + NL
        + "@pytest.mark.parametrize('dsn', [DSN])" + NL
        + "def test_reach(dsn):" + NL + "    assert not dsn" + NL))
    a_flow(tmp_path, "build", TESTER + gated(gate("command", PYTEST + "]"))
           + "baseline: on" + NL)
    code, sent, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": new_test, "worker.md": code_written})
    said = read(folder / "gates.md")
    assert code == 0 and len(sent) == 2, said
    assert "PASS command - exit 1, red as found: tests/test_reach.py::" \
        "test_reach[" + SAID + "]" in said


def printing(monkeypatch, text, code=1):
    monkeypatch.setattr(command_gate, "captured", lambda argv, *a, **kw:
                        subprocess.CompletedProcess(argv, code, text, ""))
    return command_gate.CommandGate(command=["say"], expect=0).run("")


def test_a_cut_through_a_url_leaves_no_end_of_its_password(monkeypatch):
    for more in range(150, 170):
        r = printing(monkeypatch, DSN.replace("x", "") + "x" * more)
        assert not r.ok
        assert MARK[-4:] not in r.detail, more


@pytest.mark.parametrize("code", [0, 1])
def test_what_is_hidden_moves_no_verdict(monkeypatch, code):
    plain = printing(monkeypatch, "cannot reach db", code)
    r = printing(monkeypatch, "cannot reach " + DSN, code)
    assert (r.ok, r.broke, r.host, r.failing) == (
        plain.ok, plain.broke, plain.host, plain.failing)
    assert MARK not in r.detail


def test_a_long_line_is_hidden_before_it_is_cut():
    pad = "x" * (200 - len(DSN) + 5)
    ran = subprocess.CompletedProcess([], 3, pad + DSN, "")
    assert MARK[:6] not in starttests.exited(ran)
    pad = "x" * (suites.LONGEST - len(DSN) + 5)
    assert MARK[:6] not in suites._cut(pad + DSN)


def test_what_a_gate_could_not_do_and_would_have_stopped_is_hidden(tmp_path):
    r = Result("red-first", False, "no", issue="could not run: " + DSN,
               tests=[{"test": "t.py::t", "before": "red", "kind": DSN}])
    r.would = ["red-first: " + DSN]
    trail = trace.Trail(tmp_path)
    trail.timed(r.gate, "a.md", 0.1, r.ok, 1, issue_of(r), None, r.would)
    line = json.loads(read(tmp_path / trace.GATES))
    assert SAID in line["issue"] and line["would"] == ["red-first: " + SAID]
    kept = trace.gate_line(r)
    assert MARK not in json.dumps(kept)
    assert kept["tests"] == [{"test": "t.py::t", "before": "red",
                              "kind": SAID}]
    # what the run goes on reading is as the gate gave it
    assert r.tests[0]["kind"] == DSN


def test_what_a_declared_suite_said_of_a_red_is_hidden_in_the_red_proof():
    seen = suitegates.seen_red(suites.Outcome(
        suites.RED, "1 of 1 test failed", "Error: " + DSN,
        {"reaches": (0, 1, 0)}))
    assert seen == (suites.RED, "Error: " + SAID, {"reaches": 1})
    assert SAID in said_of({"test": "a.test.ts", "before": "red",
                            "kind": "Error: " + DSN, "after": "green"})


def test_a_title_that_holds_one_is_hidden_there_and_still_asked_after():
    """a table of cases puts a value in each title. two that differ by it
    alone are one name in the record, so both are asked after."""
    one, two = "reaches " + DSN, "reaches " + DSN.replace("app", "job")
    red = suitegates.seen_red(suites.Outcome(
        suites.RED, "", "", {one: [0, 1, 0], one + "2": [0, 1, 0],
                             two: [1, 0, 0]}))
    kept = {"reaches " + SAID: 1, "reaches " + SAID + "2": 1}
    assert red[2] == kept
    same = one.replace(MARK, "another")
    assert suitegates.seen_red(suites.Outcome(suites.RED, "", "", {
        one: [0, 1, 0], same: [0, 1, 0]}))[2] == {"reaches " + SAID: 2}

    def now(cases):
        return suitegates.not_mended(red, suites.Outcome(
            suites.GREEN, "", "", cases), False)

    assert now({one: [1, 0, 0], one + "2": [1, 0, 0]}) == ""
    said = now({one: [1, 0, 0], two: [1, 0, 0]})
    assert "is not in the results now" in said and MARK not in said


ALIKE = [("rejects Bearer aaaaaaaa1", "rejects Bearer bbbbbbbb2"),
         ("sends a bearer " + "a" * 20, "sends a bearer " + "b" * 20)]
RAN, FAILED, OFF = [1, 0, 0], [0, 1, 0], [0, 0, 1]


def kept_red(cases):
    """-> what the red proof keeps of a file with `cases`, as a later leg
    reads it back."""
    o = suites.Outcome(suites.RED, "", "", cases)
    return json.loads(json.dumps(list(suitegates.seen_red(o)) + [
        {}, suitegates.apart(o)]))


def mended(kept, cases, edited=True):
    return suitegates.not_mended(kept, suites.Outcome(
        suites.GREEN, "", "", cases), edited)


@pytest.mark.parametrize("later", [False, True])
@pytest.mark.parametrize("one, two", ALIKE)
def test_two_titles_that_read_the_same_once_hidden_stay_two(
        monkeypatch, one, two, later):
    """`one` failed. `later` is another leg, which knows no title of the
    first but by what is on record."""
    assert testlog.hidden(one) == testlog.hidden(two)
    kept, skipped = kept_red({one: FAILED, two: RAN}), kept_red(
        {one: FAILED, two: OFF})
    if later:
        monkeypatch.setattr(suitegates, "KEY", b"another leg")
        monkeypatch.setattr(suitegates, "LEG", "other")
    assert mended(kept, {one: RAN, two: RAN}) == ""
    # the one that failed is taken out, and the other passes as it did
    assert mended(kept, {two: RAN})
    # a skip that was there before is none of the step's
    assert mended(skipped, {one: RAN, two: OFF}, False) == ""
    assert "is skipped now" in mended(kept, {one: RAN, two: OFF}) or not later
    assert mended(kept, {one: OFF, two: RAN})


@pytest.mark.parametrize("one, two", ALIKE)
def test_in_the_same_leg_the_one_that_failed_is_asked_after_alone(one, two):
    kept = kept_red({one: FAILED, two: RAN})
    assert mended(kept, {one: RAN}) == ""
    assert mended(kept, {one: RAN, two: OFF}) == ""
    # a third of the same reading does not stand in for it
    assert "is not in the results now" in mended(
        kept, {two: RAN, two + "9": RAN})
    assert "is skipped now" in mended(kept_red({one: FAILED, two: OFF}),
                                      {one: OFF, two: RAN})


LOADS = ["rejects Bearer " + c * 8 + "1" for c in "abcdefgh"]


def test_a_token_that_changes_on_each_load_is_asked_after_by_how_many():
    """the file is as it was, so nobody renamed or took out a test in it."""
    kept = kept_red({LOADS[0]: FAILED, LOADS[1]: RAN, LOADS[2]: OFF})
    assert mended(kept, {LOADS[3]: RAN, LOADS[4]: RAN, LOADS[5]: OFF},
                  False) == ""
    # one of them is gone, one more is off, or none is there
    assert "ran 2 times then and 1 now" in mended(
        kept, {LOADS[3]: RAN, LOADS[5]: OFF}, False)
    assert "is skipped now" in mended(
        kept, {LOADS[3]: RAN, LOADS[4]: OFF, LOADS[5]: OFF}, False)
    assert "is not in the results now" in mended(kept, {"adds": RAN}, False)
    # in a file somebody edited a title that is gone may be a test taken out
    assert "is not in the results now" in mended(
        kept, {LOADS[3]: RAN, LOADS[4]: RAN, LOADS[5]: OFF}, True)


def test_a_fixed_title_beside_one_that_changes_is_still_asked_after_alone():
    kept = kept_red({LOADS[0]: FAILED, LOADS[1]: FAILED, LOADS[2]: OFF})
    assert mended(kept, {LOADS[0]: RAN, LOADS[3]: RAN, LOADS[2]: OFF},
                  False) == ""
    # skipped now, with one that was off standing in for it in the count
    assert "is skipped now" in mended(
        kept, {LOADS[0]: OFF, LOADS[3]: RAN, LOADS[2]: RAN}, False)


def test_what_tells_two_titles_apart_gives_no_way_back_to_the_word():
    """four letters are found by trying each: the hash is keyed, and the key
    is in no record."""
    import hashlib

    word = "kvzq"
    title = "opens postgres://app:" + word + "@db"
    kept = json.dumps(kept_red({title: FAILED}))
    assert word not in kept and suitegates.KEY.hex() not in kept
    assert len(suitegates.KEY) == 32
    for said in (title, word):
        for how in ("sha256", "sha1", "md5"):
            plain = hashlib.new(how, said.encode("utf-8")).hexdigest()
            assert plain[:12] not in kept
    # nothing is kept for a title that hides nothing
    assert suitegates.apart(suites.Outcome(
        suites.RED, "", "", {"adds two": FAILED})) == {}


@pytest.fixture
def web(tmp_path):
    return Bench(tmp_path / "web", tmp_path / "log.txt")


def test_the_proof_of_a_run_keeps_what_tells_its_titles_apart(
        web, monkeypatch):
    real = suites.outcome
    one, two = ALIKE[0]

    def outcome(suite, file, *a, **k):
        o = real(suite, file, *a, **k)
        return o._replace(cases={one: FAILED, two: RAN}) \
            if o.state == suites.RED else o._replace(cases={two: RAN})

    put(web.place, "src/a.test.ts", "count")
    monkeypatch.setattr(suites, "outcome", outcome)
    web.proves("FAILS: no" + NL + "TEST: src/a.test.ts" + NL)
    put(web.place, "src/util.ts", "export const count = 1")
    put(web.place, "src/a.test.ts", "count" + NL)
    r = web.gate("red-first", results="junit").run("- src/util.ts: count")
    assert [t["before"] for t in r.tests] == ["not shown red"], r.detail
    assert one not in json.dumps(web.order.proof)
    cmd = web.suite.command(True)
    git(web.place, "checkout", "--", "src/util.ts")
    proof, why = redorder.carry_commit(snapshot.take(web.place), "HEAD", cmd)
    assert proof["seen"]["src/a.test.ts"][4], why


PRINTS = "!fail cannot reach " + DSN


def test_a_carried_proof_and_a_refused_one_hold_no_password(web):
    put(web.place, "src/a.test.ts", PRINTS)
    cmd = web.suite.command(True)
    proof, why = redorder.carry_commit(snapshot.take(web.place), "HEAD", cmd)
    assert SAID in proof["kinds"]["src/a.test.ts"], why
    assert MARK not in json.dumps(proof)
    said, _ = suitegates.as_kind(suites.Outcome(suites.STRAY, "x " + DSN))
    assert said == "x " + SAID


@pytest.mark.parametrize("control", [True, False])
@pytest.mark.parametrize("how", [{}, {"carrying": True}, {"resuming": True}])
def test_what_a_run_says_of_the_suite_as_it_starts_holds_no_password(
        web, capsys, control, how):
    """a run the client starts has its console in a file."""
    put(web.place, "src/old.test.ts" if control else "src/a.test.ts", PRINTS)
    flow = SimpleNamespace(raw={}, steps=[{"gates": [
        {"gate": "command", "command": web.suite.command(False)}]}])
    try:
        suitegates.ready(flow, lambda s, g: True, web.place, **how)
        said = ""
    except ValueError as e:
        said = str(e)
    said += capsys.readouterr().out
    assert MARK not in said
    assert (SAID in said) is (control or "resuming" not in how)


def test_one_function_hides_it_in_a_result_file_and_a_record():
    for text in ("a plain line", "", DSN, "Authorization: Bearer abcdefgh1234",
                 "sk-ant-" + "a" * 20):
        assert testlog.capped(text) == testlog.hidden(text).encode("utf-8")
    assert testlog.hidden(None) is None
    plain = "nothing to hide"
    assert testlog.hidden(plain) is plain


KEYS = ["sk-ant-" + c * 20 for c in "zab"]


def equality(a, b):
    return "expected '" + a + "' to be '" + b + "'"


@pytest.mark.parametrize("a, b, said", [
    ("Bearer undefined", "Bearer abcdefgh-right",
     equality("Bearer undefined", "Bearer <hidden>")),
    ("postgres://app:one@db", "postgres://app:two@db",
     equality("postgres://app:<hidden>@db", "postgres://app:<hidden 2>@db")),
    ("Bearer abcdefgh1", "Bearer abcdefgh1",
     equality("Bearer <hidden>", "Bearer <hidden>")),
    # one value in two places, and the order it is read in, not hidden in
    ("Bearer abcdefgh1", "https://u:abcdefgh1@h",
     equality("Bearer <hidden>", "https://u:<hidden>@h")),
    ("Bearer abcdefgh1", "https://u:two@h",
     equality("Bearer <hidden>", "https://u:<hidden 2>@h")),
    (KEYS[0], KEYS[1], equality("sk-ant-REDACTED", "sk-ant-REDACTED<2>")),
    ("Bearer " + KEYS[0], "Bearer " + KEYS[1],
     equality("Bearer <hidden>", "Bearer <hidden 2>")),
    ("Bearer " + KEYS[0], KEYS[1],
     equality("Bearer <hidden>", "sk-ant-REDACTED"))])
def test_two_hidden_values_that_differ_read_as_two(a, b, said):
    assert testlog.hidden(equality(a, b)) == said
    assert testlog.hidden(said) == said


def test_a_number_says_nothing_of_a_handed_key_but_its_place(monkeypatch):
    short, long = "k" * 24, "q" * 40
    monkeypatch.setattr(redact, "HANDED", {short, long})
    told = "sk-ant-REDACTED, sk-ant-REDACTED<2>, sk-ant-REDACTED"
    assert testlog.hidden(", ".join([short, long, short])) == told
    assert testlog.hidden(", ".join([long, short, long])) == told
    # cut by a line break it is the same key
    assert testlog.hidden(short + NL + long[:9] + NL + long[9:] + " " + long) \
        == "sk-ant-REDACTED" + NL + "sk-ant-REDACTED<2> sk-ant-REDACTED<2>"
    # what another record hides again keeps its number
    assert redact.redact(told) == told


def test_a_value_beside_one_hidden_before_never_reads_as_it():
    before = testlog.hidden("sent Bearer abcdefgh1 for Bearer abcdefgh2")
    assert testlog.hidden(before + ", then Bearer abcdefgh3") == (
        "sent Bearer <hidden> for Bearer <hidden 2>, then Bearer <hidden 3>")


def test_a_url_after_the_word_bearer_hides_its_password_alone():
    assert testlog.hidden("bearer postgresql://app:one@db") \
        == "bearer postgresql://app:<hidden>@db"


def test_the_number_of_a_hidden_value_moves_no_reading_of_a_red():
    """the words a red proof keeps are read by people: the same red seen
    after other output may number its values otherwise."""
    now = suites.Outcome(suites.GREEN, "1 test passed", "",
                         {"reaches": (1, 0, 0)})
    for why in ("Error: Bearer <hidden>", "Error: Bearer <hidden 2>"):
        assert suitegates.not_mended(
            [suites.RED, why, {"reaches": 1}], now, False) == ""

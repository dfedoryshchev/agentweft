"""no file of a run's folder, and nothing it printed, holds a secret the place
writes out, however a tool or a step spells it; and what the runner compares
is the text as it stood."""
import io
import json
import sys
import types
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import test_beside_request as br
import test_kept_results as shipped
import test_lead as tl
from agentweft.guardrails import redact, retrofence, snapshot, testlog
from agentweft.orchestrate import facts
from agentweft.providers import fake_provider
from agentweft.runner import (consult, engine, fan, fanout, fate, front,
                              handoff, manifest, ruling, state, tickets)
from test_commit_modes import COUNT_SAID, TESTER, WORKER, a_place, git, read
from test_commits_never import code_written, leg, new_test
from test_fan_stop import Fanned
from test_moved_conflict import said, started
from test_moved_conflict import said as quoted
from test_paths_retrofence import kept
from test_paths_retrofence import place as retro_place
from test_red_order import RED_FIRST_GATE, a_flow
from test_retro_fence import put_all
from test_secret_line import BEFORE, LINE, MARK, NL, answer, holders
from test_start_secrets import put

ODD = 'P&ss<1>"word9'
IGNORED = "q8Zr2Lx0Vt7W"


def spelt(value):
    """-> the ways a tool spells `value`, as this test knows them."""
    json_ = json.dumps(value)[1:-1]
    return set([value, json_, json.dumps(json_)[1:-1], escape(value),
                escape(value, {'"': "&quot;"})])


def found_in(folder, *values):
    return sorted(set(p.relative_to(folder).as_posix() for p in folder.rglob(
        "*") if p.is_file() for v in values for s in spelt(v)
        if s.encode("utf-8") in p.read_bytes()))


def test_a_shipped_flow_leaves_no_secret_in_its_folder_or_on_its_output(
        tmp_path, monkeypatch):
    """a file git does not have, one it is told to ignore and one it has
    each set a name to one; a second file, a new test, the test's output and
    every step say them, by the line and with no name by it."""
    monkeypatch.delenv("AGENTWEFT_KEEP_RESULTS", raising=False)
    real_git, real_main = shipped.git, engine.main
    out = io.StringIO()
    every = NL.join([
        "settings.ini:1 sets " + LINE, "DB_PASSWORD=" + ODD,
        "it logs in with " + ODD + " and " + IGNORED,
        json.dumps({"password": ODD, "token": IGNORED}), ""])

    def with_files(where, *args):
        where = Path(where)
        if args[0] == "add":
            put(where, "settings.ini", LINE + NL)
            put(where, ".gitignore", "*.local.conf" + NL)
        real_git(where, *args)
        if args[0] == "commit":
            put(where, "deploy.conf", "DB_PASSWORD=" + ODD + NL)
            put(where, "deploy.local.conf", "API_TOKEN=" + IGNORED + NL)
            put(where, "notes.md", "on staging type " + ODD + NL)

    def main():
        call = engine.call

        def said_more(prompt, timeout=None, cap=3, step="?", provider=None):
            text, cached = call(prompt, timeout, cap, step, provider)
            return text and text + (NL if text.endswith(NL) else NL + NL) \
                + every, cached

        monkeypatch.setattr(engine, "call", said_more)
        monkeypatch.setattr(sys, "stdout", engine.Quiet(out))
        return real_main()

    monkeypatch.setattr(shipped, "git", with_files)
    monkeypatch.setattr(engine, "main", main)
    monkeypatch.setattr(shipped, "ADD_TEST", (
        NL + NL + "def test_add():" + NL + "    from calc import add" + NL
        + "    said = [open(f).read() for f in ('deploy.conf',"
        " 'deploy.local.conf')]" + NL + "    login = lambda *a: a" + NL
        + "    login('me', '" + ODD + "')" + NL + "    print(said)" + NL
        + "    assert add(1, 2) == 3, 'cannot log in: ' + ' '.join(said)"
        + NL))
    code, folder = shipped.run_flow(tmp_path, monkeypatch)
    assert found_in(tmp_path / "runs", ODD, IGNORED, MARK) == []
    printed = out.getvalue()
    assert [v for v in (ODD, IGNORED, MARK) for s in spelt(v)
            if s in printed] == []
    assert holders(tmp_path / "runs") == []
    assert "cannot log in" in "".join(
        read(p) for p in (folder / "results").iterdir())
    for p in folder.rglob("*.json*"):
        for line in read(p).splitlines() if p.suffix == ".jsonl" \
                else [read(p)]:
            json.loads(line)
    assert code == 0, printed[-2000:]


def test_a_resume_reads_a_step_whose_page_hides_one_as_unedited(
        tmp_path, monkeypatch, capsys):
    place = a_place(tmp_path / "repo")
    put(place, "deploy.conf", BEFORE)
    a_flow(tmp_path, "build", TESTER + WORKER)

    def tester(where):
        new_test(where)
        return answer(COUNT_SAID + LINE + ", " + MARK + NL)

    _, _, first = leg(tmp_path, monkeypatch, place, {
        "tester.md": tester, "worker.md": lambda p: ""})
    capsys.readouterr()
    code, sent, _ = leg(tmp_path, monkeypatch, place, {
        "worker.md": code_written}, "--resume", first.name)
    assert code == 0 and [s for s, _ in sent] == ["worker.md"]
    assert "was edited after" not in capsys.readouterr().out
    assert holders(state.RUNS) == []


def test_a_second_loose_file_that_says_the_value_is_kept_without_it(tmp_path):
    place = a_place(tmp_path / "repo")
    text = "to log in on staging type " + MARK + NL
    put(place, "deploy.conf", BEFORE)
    put(place, "notes.md", text)
    snapshot.take(place).save(tmp_path / "run")
    assert holders(tmp_path / "run") == []
    put(place, "notes.md", "gone")
    put(place, "deploy.conf", "HOST=a" + NL + BEFORE)
    shot = snapshot.load(tmp_path / "run")
    assert shot.before("notes.md") == text.encode()
    assert shot.before("deploy.conf") == BEFORE.encode()
    put(place, "deploy.conf", "HOST=a" + NL)
    assert snapshot.load(tmp_path / "run").unkept("notes.md")


def test_the_bytes_of_an_ignored_file_are_never_kept(tmp_path):
    place = a_place(tmp_path / "repo")
    put(place, ".gitignore", "deploy.local.conf" + NL + "cache/" + NL)
    put(place, "deploy.local.conf", BEFORE)
    put(place, "cache/a.conf", "DB_PASSWORD=" + IGNORED + NL)
    shot = snapshot.take(place)
    assert redact.redact("type " + MARK) == "type <hidden>"
    # a folder ignored whole is not looked into
    assert redact.redact("type " + IGNORED) == "type " + IGNORED
    assert "deploy.local.conf" not in json.dumps(shot.to_json())
    redact.WRITTEN.clear()
    shot.save(tmp_path / "run")
    snapshot.load(tmp_path / "run")
    assert redact.redact("type " + MARK) == "type <hidden>"


@pytest.mark.parametrize("folder", ["api/Shop", "api/Shop.Tests", "api/tests",
                                    "web/__tests__", "spec"])
def test_an_ignored_settings_file_is_hidden_whatever_folder_it_is_in(tmp_path,
                                                                     folder):
    place = a_place(tmp_path / "repo")
    put(place, ".gitignore", "*.Local.json" + NL)
    put(place, folder + "/old.json", "{}")
    git(place, "add", ".")
    git(place, "commit", "-qm", "folder")
    put(place, folder + "/appsettings.Local.json", json.dumps(
        {"Db": {"Password": MARK}}))
    snapshot.take(place)
    assert redact.redact("type " + MARK) == "type <hidden>"


@pytest.mark.parametrize("folder", ["api/Shop", "api/Shop.UnitTests"])
def test_a_login_of_letters_and_a_digit_is_hidden_there_too(tmp_path, folder):
    place = a_place(tmp_path / "repo")
    put(place, ".gitignore", "*.Local.json" + NL)
    put(place, folder + "/old.json", "{}")
    git(place, "add", ".")
    git(place, "commit", "-qm", "folder")
    put(place, folder + "/appsettings.Local.json", json.dumps(
        {"Password": "Winterfell9"}))
    snapshot.take(place)
    assert redact.redact("type Winterfell9") == "type <hidden>"


def test_a_file_that_says_an_ignored_login_of_a_test_folder_reads_back(
        tmp_path):
    """what stood where a login was cut out is told by which one of the file's
    names it is, counted the same way each time."""
    place = a_place(tmp_path / "repo")
    login, text = "tests/a.local.conf", "type Winterfell9, then " + MARK + NL
    put(place, ".gitignore", "*.local.conf" + NL)
    put(place, "tests/b.txt", "x")
    git(place, "add", ".")
    git(place, "commit", "-qm", "folder")
    put(place, login, "DB_PASSWORD=Winterfell9" + NL + "DB_PASSWORD=" + MARK
        + NL)
    put(place, "notes.md", text)
    snapshot.take(place).save(tmp_path / "run")
    put(place, "notes.md", "gone")
    assert snapshot.load(tmp_path / "run").before("notes.md") == text.encode()


def test_the_retros_patch_and_what_it_saves_hold_none(tmp_path):
    set_ = LINE.replace("=", " = '") + "'" + NL
    where = retro_place(tmp_path, {
        "README.md": "# x" + NL + NL + "run it." + NL + LINE + NL,
        "config.py": set_ + "PORT = 1" + NL,
        "url.py": "A = 1" + NL + "DSN = 'postgres://me:" + MARK + "@db/x'"
        + NL})
    before = kept(where)
    put_all(where, {
        "README.md": "# x" + NL + NL + "run it twice." + NL + LINE + NL,
        "config.py": set_ + "PORT = 2" + NL,
        "url.py": "A = 2" + NL + "DSN = 'postgres://me:" + MARK + "@db/x'"
        + NL})
    run = tmp_path / "run"
    out = retrofence.hold(before, folder=run)
    retrofence.write_out(out, before, run)
    assert holders(run) == []
    assert "+run it twice." in read(run / retrofence.PATCH)
    saved = dict((e["path"], read(run / e["saved"])) for e in out.entries
                 if e.get("saved"))
    assert saved == {
        "config.py": set_.replace(MARK, "<hidden>") + "PORT = 2" + NL,
        "url.py": retrofence.NOT_COPIED + NL}
    assert set_ + "PORT = 1" in read(where / "config.py")


def test_a_reader_that_quotes_a_line_leaves_out_one_with_a_secret(tmp_path):
    put(tmp_path, "deploy.conf", BEFORE)
    ok, words = facts.run_check(tmp_path, 
                                "grep -n DB_ deploy.conf exits 1")
    assert not ok and "deploy.conf:3:(not quoted" in words
    run = types.SimpleNamespace(workdir=str(tmp_path), start=None)
    words = consult.brief(run, "ba", "the login", "which one?", "none",
                          ["deploy.conf:3", "deploy.conf:1"])
    assert MARK not in words and 'deploy.conf:1 "PORT=1"' in words


SPEC_LINE = "- A new user logs in with Welcome2024 until it is changed."
SPEC = "# login" + NL + SPEC_LINE + NL


def test_a_conflict_on_a_line_that_says_a_secret_is_matched_as_it_stood(
        tmp_path):
    place, _ = started(tmp_path / "place", now=SPEC, was=SPEC)
    put(place, "seed.conf", "DEFAULT_PASSWORD=Welcome2024" + NL)
    start = snapshot.take(place)
    answered = answer(said(2, SPEC_LINE))
    question, wrong = ruling.conflict_of(answered, place, start)
    assert wrong == "" and "TASK.md:2" in question
    # and as a later leg reads that answer back from its page
    question, wrong = ruling.conflict_of(redact.redact(answered), place, start)
    assert wrong == "" and "TASK.md:2" in question


def test_a_run_parks_on_such_a_conflict_and_its_pages_hold_no_secret(
        tmp_path, monkeypatch):
    place = a_place(tmp_path / "repo")
    put(place, "TASK.md", SPEC)
    git(place, "add", "-A")
    git(place, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm",
        "spec")
    put(place, "seed.conf", "DEFAULT_PASSWORD=Welcome2024" + NL)
    a_flow(tmp_path, "build", TESTER + WORKER)
    code, _, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": lambda p: answer(said(2, SPEC_LINE)),
        "worker.md": code_written})
    assert code != 0 and "TASK.md:2" in read(folder / "question.md")
    assert found_in(state.RUNS, "Welcome2024") == []


@pytest.mark.parametrize("ruled", [True, False])
def test_an_override_of_such_a_line_lets_it_change_in_the_next_leg(
        tmp_path, monkeypatch, ruled):
    place = a_place(tmp_path / "repo")
    put(place, "TASK.md", SPEC)
    git(place, "add", "-A")
    git(place, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm",
        "spec")
    put(place, "seed.conf", "DEFAULT_PASSWORD=Welcome2024" + NL)
    a_flow(tmp_path, "build", TESTER + WORKER)
    (tmp_path / "flows" / "build" / "instructions.md").write_text(
        "the task: {TASK}" + NL, encoding="utf-8")
    task = "no first login with Welcome2024 any more"
    first = said(2, SPEC_LINE) if ruled else COUNT_SAID
    _, _, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": lambda p: (new_test(p), answer(first))[1],
        "worker.md": lambda p: ""}, "--task", task)

    def spec_changed(where):
        put(where, "TASK.md", SPEC.replace("Welcome2024", "a sent link"))
        return answer(code_written(where))

    code, sent, _ = leg(tmp_path, monkeypatch, place, {
        "tester.md": lambda p: answer(COUNT_SAID), "worker.md": spec_changed},
        "--resume", folder.name, *(
            ["--answer", "override: the link replaces it"] if ruled else []))
    assert (code == 0) is ruled, read(state.RUNS / folder.name / "why.md")
    assert task in sent[0][1]


def in_place(root):
    """-> the files of the place that say MARK."""
    return [n for n in found_in(root, MARK) if not n.startswith(".git/")]


def with_loose(where, *args):
    git(where, "-c", "user.email=t@t", "-c", "user.name=t", *args)
    if args[0] == "commit":
        put(where, "deploy.conf", BEFORE)


def test_what_the_runner_writes_of_a_steps_words_hides_it_in_the_place_too(
        tmp_path, monkeypatch):
    """a DID and a MUST NOT MISS line, a finding, a question, the lead's
    decision on it and its ruling on the finding each say the value."""
    monkeypatch.setattr(tl, "git", with_loose)
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", engine.Quiet(out))
    says = "the login takes " + MARK
    done = br.page(tl.WORKER, says + " from anyone, against TASK.md:3, at"
                   " calc.py:2", did=says).replace(
        "ADJACENT:", "MUST NOT MISS:" + NL + "- " + says + NL + "DOUBTS:" + NL
        + "- " + says + " in the logs" + NL + "ADJACENT:")
    _, _, code, folder, place = tl.run_it(tmp_path, monkeypatch,
                                          "build-feature", {
        "planner.md": [answer(p) for p in (
            tl.PLAN, tl.DECIDED.replace("rounding", MARK),
            br.BESIDE.replace("another path", says))],
        "tester.md": [answer(tl.TESTER)],
        "worker.md": [answer(tl.NEEDS.replace("should", says + ", should")),
                      answer(done)],
        "reviewer.md": [answer(tl.OK)], "reviewer-runs.md": [answer(tl.OK)]}, {
        "tester.md": [("tests/test_mul.py", tl.TEST)],
        "worker.md": [("", ""), ("calc.py", tl.AFTER)]})
    assert code == 0, out.getvalue()[-1500:]
    assert "<hidden>" in read(folder / "brief.md")
    assert "<hidden>" in read(place / "decisions.md")
    assert "<hidden>" in read(place / "facts" / "INDEX.md")
    assert found_in(state.RUNS, MARK) == [] and MARK not in out.getvalue()
    assert in_place(place) == ["deploy.conf"]
    # the question and the ruling that settled it still read as one
    head = br.head_of(folder)
    assert head.count("should mul round") == 1 and "also open" not in head


def test_a_ticket_a_retired_fact_and_a_proposal_hide_it(
        tmp_path):
    from agentweft.guardrails import factsguard

    redact.written(MARK)
    store = factsguard.Store(tmp_path)
    assert store.propose(["- the login takes " + MARK]) == ""
    fact, why = store.ticket([("scope", "calc.py"), ("kind", facts.TICKET), (
        "claim", tickets.clean("it takes " + MARK))])
    assert why == "" and store.say_also(fact.id, tickets.clean("so " + MARK))
    store.put(facts.Fact("F-0002", facts.LIVE, [
        ("scope", "calc.py"), ("kind", "why"), ("claim", "x is set once")]),
        "calc.py.md")
    assert store.retire("F-0002", "it took " + MARK) == ""
    put(tmp_path, "calc.py", "x = '" + MARK + "'" + NL)
    assert "not quoted" in tickets.quoted_line(tmp_path, "calc.py:1")
    assert in_place(tmp_path) == ["calc.py"]


CARRIED = [("https://app:Zq81kd@db.invalid/x", "https://app:<hidden>@db.invalid/x"),
           ("a header Bearer Zq81kd02aa", "a header Bearer <hidden>")]


@pytest.mark.parametrize("said, left", CARRIED)
def test_a_urls_password_and_a_bearer_token_are_in_no_file_of_the_place(
        tmp_path, said, left):
    from agentweft.guardrails import factsguard
    from agentweft.orchestrate import decisions

    assert redact.redact(said) == redact.redact(left) == left
    store = factsguard.Store(tmp_path)
    assert store.propose(["- it takes " + said]) == ""
    fact, why = store.ticket([("scope", "calc.py"), ("kind", facts.TICKET), (
        "claim", tickets.clean("it takes " + said))])
    assert why == "" and store.say_also(fact.id, tickets.clean("so " + said))
    store.put(facts.Fact("F-0002", facts.LIVE, [
        ("scope", "calc.py"), ("kind", "why"), ("claim", "x is set once")]),
        "calc.py.md")
    assert store.retire("F-0002", "it took " + said) == ""
    decisions.record(tmp_path, "keep " + said, "the lead: " + said)
    assert found_in(tmp_path, "Zq81kd") == []
    for name in ("decisions.md", "facts/PROPOSED.md", "facts/calc.py.md"):
        assert left in read(tmp_path / name), name


@pytest.mark.parametrize("text", [
    CARRIED[0][0], CARRIED[1][0], "Authorization: Bearer Zq81kd02aa.b_c-d=",
    "postgres://app:one@db", "bearer postgresql://app:one@db",
    "Bearer sk-ant-" + "a" * 20, "git@host:a/b", "http://localhost:3000/a@b"])
def test_a_steps_words_and_a_tests_output_hide_what_they_carry_by_one_rule(
        text):
    assert redact.redact(text) == testlog.hidden(text).replace(
        "<hidden 2>", "<hidden>")


@pytest.mark.parametrize("text, left", [
    ("http://localhost:3000?mail=a@b.c", None),
    ("http://localhost:80#a@b.c", None),
    ("https://app:pa?ss@db.invalid", "https://app:<hidden>@db.invalid"),
    ("https://app:pa#ss@db.invalid", "https://app:<hidden>@db.invalid"),
    ("https://app:3000@db.invalid", "https://app:<hidden>@db.invalid"),
    ("WSS://h:80?to=a@b.c", None),
    ("postgres://app:12345#Zq81kd02@db.invalid/x",
     "postgres://app:<hidden>@db.invalid/x"),
    ("redis://app:1?Zq81kd02@db.invalid", "redis://app:<hidden>@db.invalid"),
    ("shttp://app:1?Zq81kd02@db.invalid", "shttp://app:<hidden>@db.invalid")])
def test_a_port_is_no_password_and_a_password_may_hold_what_ends_a_port(
        text, left):
    assert redact.redact(text) == testlog.hidden(text) == (left or text)


def test_what_a_test_printed_keeps_its_numbers_in_a_page():
    said = testlog.hidden("Bearer aaaaaaaa1, Bearer bbbbbbbb2,"
                          " https://u:one@h, https://u:two@h")
    assert "<hidden 4>" in said and redact.redact(said) == said


def test_a_page_keeps_the_head_of_the_line_after_the_word_bearer():
    page = "DOUBTS:" + NL + "- it takes no bearer" + NL + "src/calc.py: read"
    assert redact.redact(page) == page


@pytest.mark.parametrize("word", [
    "authentication", "authentication.", "authorization, then", "credential)",
    "token is missing", "undefined", "a" * 19])
def test_a_short_word_of_letters_alone_after_bearer_is_no_token(word):
    said = "the api wants bearer " + word
    assert redact.redact(said) == testlog.hidden(said) == said


@pytest.mark.parametrize("token", [
    "abcdefg1", "abcd-efgh", "abcdefgh=", "abcdefgh.ijkl", "a" * 20,
    "aBcDeFgHiJ" * 4])
def test_one_with_a_digit_or_a_sign_or_of_twenty_letters_is_a_token(token):
    said = "the api wants bearer {}, and says so"
    assert redact.redact(said.format(token)) == testlog.hidden(
        said.format(token)) == said.format("<hidden>")


@pytest.mark.parametrize("id_", [
    "tests/test_a.py::test_a[https://u:Zq81kd02aa@h]",
    "tests/test_a.py::test_a[Bearer Zq81kd02aa]"])
def test_the_id_of_a_test_keeps_what_a_later_leg_finds_it_by(id_):
    assert redact.redact(id_ + " - Bearer Zq81kd02aa") \
        == id_ + " - Bearer <hidden>"


@pytest.mark.parametrize("said, left", CARRIED)
def test_a_conflict_and_a_finding_that_carry_one_are_known_on_the_next_leg(
        tmp_path, said, left):
    line = "- A new user logs in over " + said + " until it is changed."
    spec = "# login" + NL + line + NL
    place, _ = started(tmp_path / "place", now=spec, was=spec)
    start = snapshot.take(place)
    answered = answer(quoted(2, line))
    for page in (answered, redact.redact(answered)):
        question, wrong = ruling.conflict_of(page, place, start)
        assert wrong == "" and "TASK.md:2" in question
    assert ruling.quotes_line('override: "' + redact.redact(line) + '" goes',
                              line)
    one, other = ({"id": n, "said": words, "spec": [], "at": {"lines": {}},
                   "cites": []} for n, words in (("3.1", redact.redact(line)),
                                                 ("7.1", line)))
    assert fate.same(one, other)
    assert front.norm(redact.redact(line)) == front.norm(line)


def test_an_answer_said_back_hides_it_and_is_known_again(tmp_path):
    redact.written(MARK)
    assert not ruling.said_back(tmp_path, "use " + MARK)
    assert ruling.said_back(tmp_path, "use " + MARK)
    assert found_in(tmp_path, MARK) == []


def test_a_ruling_that_quotes_a_line_with_a_secret_still_covers_it():
    redact.written("Welcome2024")
    said = 'override: "' + redact.redact(SPEC_LINE) + '" goes'
    assert ruling.quotes_line(said, SPEC_LINE)


@pytest.mark.parametrize("cites", [[], ["a.py:3"]])
def test_a_finding_that_says_it_is_itself_on_the_next_leg(cites):
    redact.written(MARK)
    said = "the login takes " + MARK + " from anyone"
    at = {"lines": dict((c, "l") for c in cites)}
    one, other = ({"id": n, "said": words, "spec": [], "at": at,
                   "cites": [{"as": c} for c in cites]}
                  for n, words in (("3.1", redact.redact(said)), ("7.1", said)))
    assert fate.same(one, other)
    assert front.norm(redact.redact(said)) == front.norm(said)
    assert not fate.same(one, dict(other, said="a book is lost twice"))


@pytest.mark.parametrize("folder, value", [
    ("shop2024", "shop2024"), ("repo", "report.py")])
def test_a_value_that_is_a_name_in_a_path_leaves_the_next_leg_its_paths(
        tmp_path, monkeypatch, folder, value):
    place = a_place(tmp_path / folder)
    put(place, "deploy.conf", "DB_PASSWORD=" + value + NL)
    a_flow(tmp_path, "build", TESTER + WORKER)
    _, _, first = leg(tmp_path, monkeypatch, place, {
        "tester.md": lambda p: (new_test(p), answer(COUNT_SAID))[1],
        "worker.md": lambda p: ""})
    assert Path(read(first / "workdir")) == place
    kept = json.loads(read(first / "start-snapshot.json"))
    assert Path(kept["place"]) == place and "report.py" in kept["product"]
    code, sent, _ = leg(tmp_path, monkeypatch, place, {
        "worker.md": lambda p: answer(code_written(p))},
        "--resume", first.name)
    assert code == 0 and [s for s, _ in sent] == ["worker.md"]


def test_a_proof_whose_id_says_it_after_a_space_stands_on_the_next_leg(
        tmp_path, monkeypatch):
    place = a_place(tmp_path / "repo")
    put(place, "deploy.conf", BEFORE)
    a_flow(tmp_path, "build", TESTER + WORKER + RED_FIRST_GATE)
    id_ = "test_count.py::test_count[me " + MARK + "]"

    def tester(where):
        put(where, "tests/test_count.py", NL.join([
            "import pytest", "import report", "",
            "@pytest.mark.parametrize('who', ['me " + MARK + "'])",
            "def test_count(who):", "    assert hasattr(report, 'count')", ""]))
        return answer("FAILS: assert False" + NL
                      + "TEST: tests/test_count.py::test_count" + NL)

    _, _, first = leg(tmp_path, monkeypatch, place, {
        "tester.md": tester, "worker.md": lambda p: ""})
    code, sent, second = leg(tmp_path, monkeypatch, place, {
        "worker.md": lambda p: answer(code_written(p))},
        "--resume", first.name)
    assert code == 0 and [s for s, _ in sent] == ["worker.md"]
    assert ": 1 written first and red" in read(second / "handoff.md")
    assert id_ + " - " in read(second / "results" / "001-red-first-without.txt")


@pytest.mark.parametrize("hidden", [False, True])
def test_a_task_whose_line_says_one_is_not_run_again_on_the_next_leg(
        tmp_path, monkeypatch, hidden):
    monkeypatch.setattr(fan, "hashes", lambda *a, **k: {})
    folder = state.RUNS / "f-1"
    plan = NL.join([fan.TASK + " 1", "log in with password=Zq81kd02aa",
                    fan.FILES, "- a.py", ""])
    begun = []

    class Go(Fanned):
        def save_spent(self):
            pass

        def step(self, step, previous=None, extra="", task=None):
            begun.append(task)
            return handoff.Handoff("worker", "done")

    fanout.run_fanout(Go(folder), handoff.Handoff("planner", plan))
    assert found_in(folder, "Zq81kd02aa") == []
    again = Go(folder)
    again.reuse = manifest.tasks_done(folder, "work.md")
    out = fanout.run_fanout(again, handoff.Handoff(
        "planner", redact.redact(plan) if hidden else plan))
    assert begun == [1] and out.output == "done"


def test_the_id_of_a_test_keeps_the_value_a_later_leg_finds_it_by():
    redact.written("Welcome2024", ("seed.conf", "PASSWORD", 1))
    spaced = "tests/test_a.py::test_logs_in[me Welcome2024 x]"
    assert redact.redact(spaced + " - Welcome2024") == spaced + " - <hidden>"
    assert redact.redact("a.py::test_a - Welcome2024") \
        == "a.py::test_a - <hidden>"
    id_ = "tests/test_a.py::test_logs_in[Welcome2024]"
    assert redact.redact(id_ + " - Welcome2024") == id_ + " - <hidden>"
    for after in ("` fails: it takes ", ": ", ") and ", ", then ", ". ",
                  "\\n    "):
        said = "`tests/test_a.py::test_logs_in[1]" + after
        assert redact.redact(said + "Welcome2024") == said + "<hidden>", after
    held = redact.kept(json.dumps({"test": id_, "why": "Welcome2024"}).encode(),
                       "red-proof.json")
    assert json.loads(held) == {"test": id_, "why": "<hidden>"}


@pytest.mark.parametrize("name", ["a.md", "a.json", "a.jsonl", "a.patch"])
def test_every_writer_of_a_whole_file_hides_it_under_the_runs_alone(tmp_path,
                                                                    name):
    from agentweft.runner import manifest

    redact.written(MARK)
    state.RUNS.mkdir(parents=True, exist_ok=True)
    for where, left in ((state.RUNS, "<hidden>"), (tmp_path, MARK)):
        manifest.written_whole(where / name, MARK.encode())
        assert read(where / name) == left
    manifest.put(state.RUNS / name, MARK)
    manifest.add(state.RUNS / name, MARK)
    assert read(state.RUNS / name) == "<hidden><hidden>"
    assert fake_provider.NOTHING_TO_KEEP == redact.redact(
        fake_provider.NOTHING_TO_KEEP)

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
import test_kept_results as shipped
from agentweft.guardrails import redact, retrofence, snapshot
from agentweft.orchestrate import facts
from agentweft.providers import fake_provider
from agentweft.runner import consult, engine, ruling, state
from test_commit_modes import COUNT_SAID, TESTER, WORKER, a_place, git, read
from test_commits_never import code_written, leg, new_test
from test_moved_conflict import said, started
from test_paths_retrofence import kept
from test_paths_retrofence import place as retro_place
from test_red_order import a_flow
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


def test_the_id_of_a_test_keeps_the_value_a_later_leg_finds_it_by():
    redact.written("Welcome2024", ("seed.conf", "PASSWORD", 1))
    id_ = "tests/test_a.py::test_logs_in[Welcome2024]"
    assert redact.redact(id_ + " - Welcome2024") == id_ + " - <hidden>"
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

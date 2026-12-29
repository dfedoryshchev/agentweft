"""the start snapshot a run keeps on disk holds no text of a file whose name
or text says it may hold a secret: its hash alone, which still tells changed
from unchanged. what reads the start back has the text while the file is as it
was, and says it was not kept once it is not."""
import base64
import hashlib
import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import (baseline, briefing, gates, redorder,
                                  retrofence, snapshot, specfiles, starttests,
                                  testedits)
from agentweft.runner import (acceptance, brief, commits, engine, leftred,
                              manifest, mutation, prompts, resume, ruling,
                              state, summary, wrongtest)
from test_red_first_gate import FIXED, NL, RED_TEST, a_repo, git
from test_red_order import TESTER, WORKER, a_flow

MARK = "marker-of-a-login"
TEXT = '{"login": "' + MARK + '"}' + NL
PYTEST = [sys.executable, "-m", "pytest", "-q", "{test}"]

NAMED = """
    appsettings.json appsettings.Development.json api/AppSettings.json
    appsettings.json.bak Properties/launchSettings.json nuget.config
    NuGet.Config auth.json cfg/api-token.json .npmrc .env .env.local
    web.config App.config src/Web.Release.config connectionStrings.config
    secrets.json local.settings.json Properties/PublishProfiles/x.pubxml
    x.pubxml.user appsettings-dev.json appsettings.json.user
    appsettings.Development.json.disabled
    """.split()
HARMLESS = """
    appsettings.example.json appsettings.template.json appsettings.Dev.sample.json
    .env.example settings.json appsettings.md appsettings.cs myauth.json
    auth.jsonl api-tokens.md launchSettings.md package.json
    app.config.ts app.config.js Web.example.config webpack.config.js
    appsettings-dev.example.json secrets.py secrets.md app.csproj.user
    locales/en/auth.json src/i18n/fr/auth.json lang/de/secrets.json
    """.split()


@pytest.mark.parametrize("rel", NAMED)
def test_a_settings_file_that_often_holds_a_login_is_named_a_secret(rel):
    assert brief.names_secret(rel)


@pytest.mark.parametrize("rel", HARMLESS)
def test_a_sample_or_another_file_of_a_like_name_is_not(rel):
    assert not brief.names_secret(rel)


TOKEN = "gh" + "p_" + "a1B2" * 8
WITH_LOGIN = {
    "json": '{"Main": "Server=db;User Id=sa;Password=' + MARK + '"}',
    "the password first": '<add connectionString="Password=' + MARK
                          + ';Server=db" />',
    "spaces, in quotes": 'x = "Data Source = db; Password = ' + MARK + '";',
    "quoted inside": "Host=db;Password='" + MARK + "';Port=1",
    "yaml": "Main: Host=db;Username=me;Password=" + MARK,
    "a storage account": "AccountName=a;AccountKey=" + MARK + "==;X=y",
    "a queue": "Endpoint=sb://a/;SharedAccessKeyName=k;SharedAccessKey=" + MARK,
    "jdbc": "url=jdbc:mysql://db/x?user=root&password=" + MARK,
    "a url": "DATABASE_URL=postgres://me:" + MARK + "@db:5432/x",
    "a url with no user": "redis://:" + MARK + "@cache:6379",
    "a token": "see " + TOKEN,
    "a private key": "-----BEGIN " + "PRIVATE KEY-----" + NL + MARK,
}
WITH_NONE = {
    "a setter": "Password = password;" + NL + "User = user;",
    "setters on one line": "this.User = user; Password = password; Go();",
    "code that asks": "password = getpass('password: '); user = me",
    "a comparison": "if (password == typed) { ok = 1; }",
    "a keyword": "connect(user=u, password=p)",
    "a field": "o.password=t;o.user=u;",
    "built from names": '$"Server={host};Password={password}"',
    "built by adding": '"Server=" + host + ";Password=" + password + ";"',
    "a format": '"Server=%s;Password=%s;" % (host, password)',
    "a gap": "Server=<host>;Password=<your password>;Port=1",
    "a shell name": "Server=db;Password=${DB_PASSWORD};Port=1",
    "a url built from names": 'f"postgres://{user}:{password}@{host}/db"',
    "a plain url": "https://example.com/reset?user=a&password=b",
    "words": "the password goes in the form; the user = you",
}


@pytest.mark.parametrize("name", WITH_LOGIN)
def test_a_file_is_kept_by_its_hash_when_its_text_holds_a_login(
        tmp_path, name):
    where = tmp_path / "plain"
    put(where, "docs/spec/notes.txt", "line" + NL + WITH_LOGIN[name] + NL)
    _, _, loose = kept(snapshot.take(where), tmp_path / "run")
    assert list(loose["docs/spec/notes.txt"]) == ["sha256"]


@pytest.mark.parametrize("name", WITH_NONE)
def test_code_that_only_speaks_of_a_password_is_kept_whole(tmp_path, name):
    where = tmp_path / "plain"
    put(where, "docs/spec/notes.txt", "line" + NL + WITH_NONE[name] + NL)
    _, _, loose = kept(snapshot.take(where), tmp_path / "run")
    assert WITH_NONE[name] in base64.b64decode(
        loose["docs/spec/notes.txt"]).decode("utf-8")


def test_a_login_in_utf_16_is_seen(tmp_path):
    where = tmp_path / "plain"
    put(where, "docs/spec/notes.txt", "")
    (where / "docs" / "spec" / "notes.txt").write_bytes(
        WITH_LOGIN["json"].encode("utf-16"))
    _, _, loose = kept(snapshot.take(where), tmp_path / "run")
    assert list(loose["docs/spec/notes.txt"]) == ["sha256"]


def test_reading_a_long_text_for_a_login_takes_little():
    import time

    for part in ("password=", "password=x;", "a=b;", "postgres://", NL, " ",
                 "postgres://a:", "Password = ' ", "a", ";", "[", "password=["):
        text = part * (100000 // len(part))
        began = time.perf_counter()
        briefing.holds_connection(text)
        assert time.perf_counter() - began < 2, repr(part)


def put(place, rel, text):
    (place / rel).parent.mkdir(parents=True, exist_ok=True)
    (place / rel).write_bytes(text.encode("utf-8"))


def kept(shot, folder):
    """-> (the snapshot as a resume loads it, the file's text, its `loose`)."""
    shot.save(folder)
    said = (folder / snapshot.FILE).read_text(encoding="utf-8")
    return snapshot.load(folder), said, json.loads(said)["loose"]


def holds_mark(said):
    """whether the saved snapshot holds TEXT, plain or as base64."""
    return MARK in said or any(
        MARK in base64.b64decode(v).decode("utf-8", "replace")
        for v in json.loads(said)["loose"].values() if isinstance(v, str))


@pytest.fixture
def place(tmp_path):
    return a_repo(tmp_path / "repo")


@pytest.mark.parametrize("rel", ["appsettings.json", ".env",
                                 "api/appsettings.Development.json",
                                 "Properties/launchSettings.json",
                                 "nuget.config", ".npmrc", "auth.json",
                                 "api-token.json"])
@pytest.mark.parametrize("tracked", [True, False], ids=["changed", "untracked"])
def test_the_file_on_disk_holds_the_hash_and_no_text(tmp_path, place, rel,
                                                     tracked):
    if tracked:
        put(place, rel, "{}" + NL)
        git(place, "add", "-f", rel)
        git(place, "commit", "-qm", "settings")
    put(place, rel, TEXT)
    put(place, "notes.md", "work not committed" + NL)
    _, said, loose = kept(snapshot.take(place), tmp_path / "run")
    assert not holds_mark(said)
    assert loose[rel] == {"sha256": hashlib.sha256(
        TEXT.encode("utf-8")).hexdigest()}
    assert base64.b64decode(loose["notes.md"]) == b"work not committed" + \
        NL.encode("utf-8")


def test_a_link_to_such_a_file_is_judged_by_where_it_leads(tmp_path, place):
    from conftest import link_file

    put(place, ".env", TEXT)
    link_file(place / "notes.txt", place / ".env")
    _, said, loose = kept(snapshot.take(place), tmp_path / "run")
    assert "notes.txt" in loose and not holds_mark(said)


def test_a_sample_is_kept_whole_until_it_holds_a_token(tmp_path, place):
    put(place, ".env.example", "LOGIN=" + NL)
    put(place, "prod.env.example", "LOGIN=" + "gh" + "p_" + "a1B2" * 8 + NL)
    _, _, loose = kept(snapshot.take(place), tmp_path / "run")
    assert base64.b64decode(loose[".env.example"]) == b"LOGIN=" + \
        NL.encode("utf-8")
    assert list(loose["prod.env.example"]) == ["sha256"]


def test_a_spec_outside_git_named_as_one_is_kept_by_its_hash(tmp_path):
    where = tmp_path / "plain"
    put(where, "docs/spec/appsettings.json", TEXT)
    put(where, "TASK.md", "do it" + NL)
    shot, said, _ = kept(snapshot.take(where), tmp_path / "run")
    assert not holds_mark(said)
    assert shot.before("TASK.md") == b"do it" + NL.encode("utf-8")
    assert specfiles.changes(shot) == []


def test_a_snapshot_an_older_run_kept_whole_is_not_carried_on_whole(tmp_path,
                                                                    place):
    put(place, "appsettings.json", TEXT)
    old = tmp_path / "old"
    shot = snapshot.take(place)
    blob = shot.to_json()
    blob["loose"]["appsettings.json"] = base64.b64encode(
        TEXT.encode("utf-8")).decode("ascii")
    old.mkdir()
    (old / snapshot.FILE).write_text(json.dumps(blob), encoding="utf-8")
    again = snapshot.load(old)
    assert again.before("appsettings.json") == TEXT.encode("utf-8")
    _, said, _ = kept(again, tmp_path / "new")
    assert not holds_mark(said)


def test_a_resume_reads_an_unchanged_one_as_it_was(tmp_path, place):
    put(place, "appsettings.json", TEXT)
    fresh = snapshot.take(place)
    shot, _, _ = kept(fresh, tmp_path / "run")
    assert shot.before("appsettings.json") == TEXT.encode("utf-8")
    assert shot.product_changed() == []
    assert commits.Committer(commits.WIP, shot).pending() == []
    assert baseline.dirty_id(shot) == baseline.dirty_id(fresh)


@pytest.mark.parametrize("now", ["{}", None], ids=["changed", "deleted"])
def test_a_resume_sees_a_changed_one_and_says_its_text_was_not_kept(
        tmp_path, place, now):
    put(place, "appsettings.json", TEXT)
    fresh = snapshot.take(place)
    fresh.save(tmp_path / "run")
    if now is None:
        (place / "appsettings.json").unlink()
    else:
        put(place, "appsettings.json", now)
    shot = snapshot.load(tmp_path / "run")
    assert shot.product_changed() == ["appsettings.json"]
    assert shot.before("appsettings.json") is None
    if now is not None:
        assert commits.Committer(commits.WIP, shot).pending() == [
            "appsettings.json"]
    # a start state that cannot be set out whole never shares the record of
    # one that was
    assert baseline.dirty_id(shot) != baseline.dirty_id(fresh)
    assert leftred.at_start(shot, "appsettings.json") is False
    _, why = ruling.lines_of(str(place), "appsettings.json", 1, 1, shot)
    assert why == "appsettings.json " + snapshot.NOT_KEPT
    # the replay goes on with the file as it is now, and says so
    put(tmp_path / "tree", "appsettings.json", "as committed")
    shot.lay_out(tmp_path / "tree", [])
    laid = tmp_path / "tree" / "appsettings.json"
    assert (laid.read_text(encoding="utf-8") if laid.exists() else None) == now
    assert shot.stood_in() == ["appsettings.json"]
    assert "appsettings.json is laid out as it is now" in shot.stood_in_said()
    # put back as it was after the load, it is as the run found it again
    put(place, "appsettings.json", TEXT)
    assert commits.Committer(commits.WIP, shot).pending() == []
    assert shot.stood_in() == [] and shot.stood_in_said() == ""
    # and a second pick-up keeps the hash it had
    assert json.loads((tmp_path / "run" / snapshot.FILE).read_text(
        encoding="utf-8"))["loose"] == shot.to_json()["loose"]


def test_one_the_layout_is_given_the_bytes_of_needs_no_start_text(tmp_path,
                                                                  place):
    put(place, "appsettings.json", TEXT)
    snapshot.take(place).save(tmp_path / "run")
    put(place, "appsettings.json", "{}")
    shot = snapshot.load(tmp_path / "run")
    tree = tmp_path / "tree"
    shot.lay_out(tree, [("appsettings.json", b"{}")])
    assert (tree / "appsettings.json").read_bytes() == b"{}"


def test_the_start_tests_run_on_the_place_as_it_is_need_no_start_text(
        tmp_path, place):
    from agentweft.guardrails import starttests

    put(place, "appsettings.json", TEXT)
    snapshot.take(place).save(tmp_path / "run")
    put(place, "appsettings.json", "{}")
    shot = snapshot.load(tmp_path / "run")
    starttests.lay_out_now(shot, tmp_path / "tree")
    assert (tmp_path / "tree" / "appsettings.json").read_bytes() == b"{}"
    (place / "appsettings.json").unlink()
    starttests.lay_out_now(shot, tmp_path / "gone")
    assert not (tmp_path / "gone" / "appsettings.json").exists()


def red_first(place, start):
    return gates.build({"gate": "red-first", "command": PYTEST}, where=place,
                       start=start).run("done")


READS_IT = ("import json" + NL + "from calc import add" + NL + NL + NL
            + "def test_add():" + NL + "    json.load(open('appsettings.json'))"
            + NL + "    assert add(1, 2) == 3" + NL)


@pytest.mark.parametrize("resumed", [False, True], ids=["one leg", "resumed"])
def test_the_red_replay_lays_an_unchanged_one_out(tmp_path, place, resumed):
    put(place, "appsettings.json", TEXT)
    shot = snapshot.take(place)
    if resumed:
        shot, _, _ = kept(shot, tmp_path / "run")
    put(place, "tests/test_calc.py", READS_IT)
    put(place, "calc.py", FIXED)
    r = red_first(place, shot)
    assert r, r.detail
    assert r.tests[0]["kind"] == "assertion"


@pytest.mark.parametrize("rel", ["appsettings.json",
                                 "Properties/launchSettings.json"])
def test_the_red_replay_of_a_resume_runs_with_a_changed_one_as_it_is_now(
        tmp_path, place, rel):
    put(place, rel, TEXT)
    snapshot.take(place).save(tmp_path / "run")
    put(place, rel, "{}")
    put(place, "tests/test_calc.py", RED_TEST)
    put(place, "calc.py", FIXED)
    shot = snapshot.load(tmp_path / "run")
    r = red_first(place, shot)
    assert r, r.detail
    assert r.tests[0]["before"] == "red"
    assert rel + " is laid out as it is now, since it " + snapshot.NOT_KEPT \
        in r.detail
    r = gates.build({"gate": "red-test", "red": True, "command": PYTEST},
                    where=place, start=shot).run(
                        "FAILS: -1 is not 3" + NL + "TEST: tests/test_calc.py")
    assert r, r.detail
    assert r.detail.startswith("red, exit 1")
    assert rel + " is laid out as it is now" in r.detail


@pytest.mark.parametrize("rel", ["tests/appsettings.json", "docs/spec/auth.json",
                                 "conftest.py"])
def test_a_start_with_a_changed_file_the_proof_rests_on_is_refused(
        tmp_path, place, rel):
    put(place, rel, "# " + WITH_LOGIN["json"] + NL)
    snapshot.take(place).save(tmp_path / "run")
    put(place, rel, "# {}" + NL)
    shot = snapshot.load(tmp_path / "run")
    assert shot.stood_in() == []
    with pytest.raises(ValueError, match="cannot be set out whole: " + rel):
        shot.lay_out(tmp_path / "tree", [])


# a python test file with a login in it, changed since the run started
HELD_TEST = ("LOGIN = '" + WITH_LOGIN["a url"] + "'" + NL + NL + NL
             + "def test_old():" + NL + "    assert LOGIN" + NL)
ADDED = NL + NL + "def test_new():" + NL + "    assert 1 == 2" + NL


def test_the_start_tests_of_a_test_file_with_a_login_stay_the_start_s(
        tmp_path, place):
    put(place, "tests/test_db.py", HELD_TEST)
    _, said, loose = kept(snapshot.take(place), tmp_path / "run")
    assert not holds_mark(said)
    assert list(loose["tests/test_db.py"]["tests"]) == [
        "tests/test_db.py::test_old"]
    put(place, "tests/test_db.py", HELD_TEST + ADDED)
    shot = snapshot.load(tmp_path / "run")
    assert shot.new_test_ids() == ["tests/test_db.py::test_new"]
    assert wrongtest.born(shot, "tests/test_db.py::test_new")
    assert not wrongtest.born(shot, "tests/test_db.py::test_old")
    gate = gates.build({"gate": "red-test", "red": True, "command": PYTEST},
                       where=place, start=shot)
    assert gate.added_in("tests/test_db.py", place) == \
        "tests/test_db.py::test_new"
    (edit,) = testedits.changes(shot)
    assert edit.unread
    assert edit.items == [("tests/test_db.py",
                           "not compared, " + snapshot.NOT_KEPT)]
    # the ids go on with the hash to the next pick-up
    assert shot.to_json()["loose"] == loose


CASES = ("import pytest" + NL + NL + "CASES = [1, 2]" + NL + NL + NL
         + "class Shared:" + NL + "    def test_held(self):" + NL
         + "        assert LOGIN" + NL + NL + NL
         + "class TestOne(Shared):" + NL + "    pass" + NL + NL + NL
         + "@pytest.mark.parametrize('n', CASES)" + NL
         + "def test_each(n):" + NL + "    assert n" + NL)


def test_the_cases_and_the_inherited_tests_of_such_a_file_are_known(
        tmp_path, place):
    rel = "tests/test_db.py"
    put(place, rel, HELD_TEST + NL + NL + CASES)
    _, said, loose = kept(snapshot.take(place), tmp_path / "run")
    assert not holds_mark(said)
    put(place, rel, HELD_TEST + NL + NL + CASES + ADDED)
    shot = snapshot.load(tmp_path / "run")
    assert shot.new_test_ids() == [rel + "::test_new"]
    assert not wrongtest.born(shot, rel + "::TestOne::test_held")
    put(place, rel, HELD_TEST + NL + NL + CASES.replace("[1, 2]", "[1, 2, 0]"))
    assert shot.new_test_ids() == [rel + "::test_each"]
    assert shot.to_json()["loose"] == loose


def test_one_another_process_holds_for_a_moment_has_not_changed(
        tmp_path, place, monkeypatch):
    put(place, "appsettings.json", TEXT)
    snapshot.take(place).save(tmp_path / "run")
    put(place, "appsettings.json", "{}")
    shot = snapshot.load(tmp_path / "run")
    put(place, "appsettings.json", TEXT)
    opened, left = manifest.opened_shared, [2]

    def shared(path):
        left[0] -= 1
        if left[0] >= 0:
            raise PermissionError(13, "in use", str(path))
        return opened(path)

    monkeypatch.setattr(manifest, "opened_shared", shared)
    assert not shot.unkept("appsettings.json")
    monkeypatch.setattr(manifest, "READ_WAIT", 0.05)
    left[0] = 10 ** 6
    assert ruling.unfound_why(place, "appsettings.json", shot) == \
        "could not be read: PermissionError"


def test_a_summary_of_a_resume_takes_a_changed_one(tmp_path, place):
    put(place, "appsettings.json", TEXT)
    put(place, "auth.json", TEXT)
    put(place, "notes.md", "a")
    fresh = snapshot.take(place)
    fresh.save(tmp_path / "run")
    put(place, "appsettings.json", "{}")
    shot = snapshot.load(tmp_path / "run")
    tree = summary.tree(place)
    tree.seed(shot)
    assert [tree.edited(p) for p in ("appsettings.json", "auth.json",
                                     "notes.md")] == [True, False, False]
    assert [shot.sha_at_start(p) for p in sorted(shot.loose)] == [
        fresh.sha_at_start(p) for p in sorted(fresh.loose)]
    assert shot.sha_at_start("never.there") is None


def test_a_suite_baseline_of_a_resume_is_read_with_a_changed_one_as_it_is(
        tmp_path, place):
    put(place, "appsettings.json", TEXT)
    snapshot.take(place).save(tmp_path / "run")
    records = []
    for now in ("{}", "{ }"):
        put(place, "appsettings.json", now)
        shot = snapshot.load(tmp_path / "run")
        record, why = baseline.ensure(shot, PYTEST, tmp_path / "runs")
        assert record, why
        records.append(record)
    assert records[0]["key"] != records[1]["key"]
    assert records[0]["as_now"] == ["appsettings.json"]
    assert any("appsettings.json as it is now" in line
               for line in baseline.lines(records[0]))


def test_each_other_reader_of_the_start_takes_a_changed_one(tmp_path, place):
    """what else reads the start back in a resumed run, on a product file, a
    data file of the tests and a settings file, all with a login and all
    changed since."""
    login = "LOGIN = '" + WITH_LOGIN["a url"] + "'" + NL
    put(place, "calc.py", login + "def add(a, b):" + NL + "    return a - b"
        + NL)
    put(place, "appsettings.json", TEXT)
    put(place, "tests/data.json", WITH_LOGIN["json"])
    snapshot.take(place).save(tmp_path / "run")
    put(place, "calc.py", FIXED)
    put(place, "appsettings.json", "{}")
    put(place, "tests/data.json", "{}")
    shot = snapshot.load(tmp_path / "run")
    now = dict((rel, (place / rel).read_bytes()) for rel in shot.loose)
    assert mutation.start_copy(shot, place, tmp_path / "copy")
    assert (tmp_path / "copy" / "calc.py").read_bytes() == now["calc.py"]
    assert leftred.revert(shot, shot.test_changes()) == (
        [], ["tests/data.json"])
    before = retrofence.keep(place, start=shot)
    assert before.loose == set(shot.loose)
    assert retrofence.support_why(retrofence.Tests(start=shot), before,
                                  "tests/data.json") == (retrofence.SUPPORT, "")
    # the start test files cannot be set out, so what runs them says so
    result = starttests.replay(shot, PYTEST).result
    assert not result.ok
    assert "tests/data.json " + snapshot.NOT_KEPT in result.detail
    assert redorder.carry_commit(shot, "HEAD", PYTEST)[1].startswith(
        "tests/data.json is not red")
    # and with the data as it was, they run on the product as it is
    put(place, "tests/data.json", WITH_LOGIN["json"])
    result = starttests.replay(shot, PYTEST).result
    assert result.ok, result.detail
    put(place, "tests/data.json", "{}")
    assert now == dict((rel, (place / rel).read_bytes()) for rel in shot.loose)


def test_the_acceptance_check_runs_on_the_found_place_with_a_changed_one(
        tmp_path, place):
    put(place, "appsettings.json", TEXT)
    snapshot.take(place).save(tmp_path / "run")
    put(place, "appsettings.json", "{}")
    shot = snapshot.load(tmp_path / "run")
    body = ("def test_it():" + NL
            + "    assert open('appsettings.json').read() == '{}'" + NL)
    assert acceptance.side(shot, PYTEST, [("it", body)], False, 60,
                           found=True) == ["green"]


@pytest.mark.parametrize("now", [TEXT, "{}", None],
                         ids=["same", "changed", "deleted"])
def test_a_run_is_picked_up_when_its_settings_changed_since(
        tmp_path, monkeypatch, capsys, place, now):
    a_flow(tmp_path, "build", TESTER + WORKER)
    put(place, "appsettings.json", TEXT)
    sent = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        sent.append(step)
        return "", False

    def leg(*args):
        monkeypatch.setattr(sys, "argv", ["run.py", "build", "--force",
                                          "--workdir", str(place)] + list(args))
        engine.main()
        return max((p for p in state.RUNS.iterdir()
                    if (p / "manifest.json").is_file()),
                   key=lambda p: resume.order_of(p.name))

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    first = leg()
    if now is None:
        (place / "appsettings.json").unlink()
    else:
        put(place, "appsettings.json", now)
    del sent[:]
    capsys.readouterr()
    second = leg("--resume", first.name)
    assert sent == ["tester.md"]
    assert second != first
    said = "with appsettings.json as the place holds it now"
    assert (said in capsys.readouterr().out) is (now != TEXT)
    pages = "".join(p.read_text(encoding="utf-8")
                    for p in second.rglob("*.md"))
    assert (said in pages) is (now != TEXT)
    assert MARK not in pages + "".join(
        p.read_text(encoding="utf-8") for p in second.rglob("*.json"))


def test_a_changed_spec_named_as_one_still_needs_a_ruling(tmp_path, place):
    put(place, "docs/spec/auth.json", TEXT)
    snapshot.take(place).save(tmp_path / "run")
    put(place, "docs/spec/auth.json", "{}" + NL)
    shot = snapshot.load(tmp_path / "run")
    (rel, was, now), = specfiles.changes(shot)
    assert rel == "docs/spec/auth.json"
    assert [line for _, line, _ in specfiles.lost(was, now)] == [
        "(" + snapshot.NOT_KEPT + ")"]
    assert snapshot.NOT_KEPT in specfiles.at_start(shot)
    assert "-(" + snapshot.NOT_KEPT + ")" in specfiles.diff(shot)


def test_a_changed_test_file_named_as_one_is_still_the_start_s(tmp_path,
                                                               place):
    rel = "tests/appsettings.test.ts"
    data = "tests/appsettings.json"
    put(place, data, TEXT)
    snapshot.take(place).save(tmp_path / "run")
    put(place, data, "{}")
    shot = snapshot.load(tmp_path / "run")
    assert [r for r, _ in shot.test_changes()] == [data]
    assert testedits.changes(shot) == []
    before = retrofence.keep(place, start=shot)
    why = retrofence.started_with(retrofence.Tests(start=shot), before, data,
                                  TEXT.encode("utf-8"), b"{}")
    assert why == retrofence.START_FILE
    assert not brief.names_secret(rel)


def test_a_renamed_one_is_gone_by_its_old_name_and_hashed_by_its_new(
        tmp_path, place):
    put(place, "auth.json", TEXT)
    git(place, "add", ".")
    git(place, "commit", "-qm", "auth")
    git(place, "mv", "auth.json", "api-token.json")
    _, said, loose = kept(snapshot.take(place), tmp_path / "run")
    assert loose["auth.json"] is None
    assert list(loose["api-token.json"]) == ["sha256"]
    assert not holds_mark(said)

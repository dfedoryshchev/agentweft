"""`agentweft patch <run>`: what a run changed and added as one patch, and the
git command that takes it into another tree."""
import os
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import redact, snapshot
from agentweft.providers import fake_provider
from agentweft.providers.base import Reply
from agentweft.runner import (cli, door, engine, manifest, patch, prompts,
                              resume, state, stops)

NL = "\n"
APP = "".join("line %d\n" % n for n in range(1, 41))
PIXELS = bytes(range(256)) * 3


def git(where, *args):
    r = subprocess.run(["git", "-C", str(where), "-c", "user.name=t", "-c",
                        "user.email=t@t", "-c", "commit.gpgsign=false"]
                       + list(args), capture_output=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return r.stdout


def put(top, rel, data):
    path = Path(top) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes)
                     else data.encode("utf-8"))


def held(top):
    """-> {path: bytes} of every file under `top` but git's own."""
    return {p.relative_to(top).as_posix(): p.read_bytes()
            for p in Path(top).rglob("*")
            if p.is_file() and ".git" not in p.relative_to(top).parts}


class Home(object):
    """a project, a clone of it a run works in, and the command."""

    def __init__(self, tmp, monkeypatch, capsys):
        self.tmp, self.patch, self.capsys = tmp, monkeypatch, capsys
        self.home = tmp / "my own [web] tree"
        self.place = tmp / "the clone"
        self.home.mkdir()
        git(self.home, "init", "-q")
        self.eol("false")
        put(self.home, "src/app.ts", APP)
        put(self.home, "src/old.ts", "gone soon\n")
        put(self.home, "src/logo.png", PIXELS)
        put(self.home, ".gitignore", "node_modules/\n")
        git(self.home, "add", ".")
        git(self.home, "commit", "-qm", "start")
        self.clone()
        flow = tmp / "flows" / "placed"
        put(flow, "flow.yaml", "name: placed\nsteps:\n  - role: worker\n"
            "    prompt: worker.md\nprovider:\n  provider: fake\n"
            "  reply: \"done\"\nspec_files: additions\n")
        put(flow, "worker.md", "do the thing.\n")
        put(flow, "instructions.md", "one step.\n")
        monkeypatch.chdir(tmp)
        monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
        monkeypatch.setattr(resume, "JOURNAL", tmp / "runs" / "journal.md")

    def eol(self, crlf):
        git(self.home, "config", "core.autocrlf", crlf)

    def clone(self, *args):
        git(self.tmp, "clone", "-q", *args, str(self.home), str(self.place))
        if not args:
            git(self.place, "config", "core.autocrlf", "false")

    def both(self, files):
        """have `files` in the start commit of the project and the clone."""
        for rel, data in files.items():
            put(self.home, rel, data)
        git(self.home, "add", "-A")
        git(self.home, "commit", "-qm", "more")
        git(self.place, "pull", "-q")

    def step(self, writes=(), gone=(), also=None):
        for rel, data in dict(writes).items():
            put(self.place, rel, data)
        for rel in gone:
            (self.place / rel).unlink()
        if also is not None:
            also()

    def run(self, writes=(), gone=(), also=None, parked=False):
        """the record of a run whose one step wrote `writes` and deleted
        `gone`, as a leg keeps it; -> its id."""
        run = "placed-2026-01-01-000000"
        folder = state.RUNS / run
        flow = manifest.flow_digest(self.tmp / "flows" / "placed")
        record = manifest.Manifest.new(folder, run, "placed", "placed", [
            "worker.md"], flow, workdir=self.place)
        snapshot.take(self.place, own=state.RUNS).save(folder)
        self.step(writes, gone, also)
        if parked:
            record.stop("worker.md", stops.PARKED, "go on?", self.place,
                        state.RUNS)
        else:
            record.mark("worker.md", manifest.PASSED, run, "done")
            record.finish(self.place, state.RUNS)
        record.save()
        return run

    def whole_run(self, *change, **more):
        """a run of the flow itself, its step the same as `run`'s."""
        def ask(provider, prompt, timeout=None):
            self.step(*change, **more)
            return Reply("- done\n")

        self.patch.setattr(fake_provider.FakeProvider, "ask", ask)
        self.patch.setattr(sys, "argv", ["run.py", "placed", "--force",
                                         "--workdir", str(self.place)])
        engine.main()
        self.capsys.readouterr()
        [run] = [p.name for p in state.RUNS.iterdir()
                 if (p / "manifest.json").is_file()]
        return run

    def say(self, *args):
        """-> (the exit code of `agentweft <args>`, what it printed)."""
        self.patch.setattr(sys, "argv", ["agentweft"] + [str(a) for a in args])
        code = cli.entrypoint()
        return code, self.capsys.readouterr().out

    def land(self, run, *how):
        """have git do in the project what the command prints for it, `how`
        put in front of the file; -> (its exit code, what was printed)."""
        code, said = self.say("patch", run)
        assert code == 0, said
        *words, file = shlex.split(way_in(said))
        r = subprocess.run([str(self.home) if w == "<tree>" else w
                            for w in words] + [*how, file],
                           capture_output=True, encoding="utf-8")
        return r.returncode, said + r.stderr

    def file(self, run):
        return state.RUNS / run / patch.FILE


def way_in(said):
    [line] = [l for l in said.split(NL) if l.startswith("  git -C <tree> ")]
    return line


@pytest.fixture
def web(tmp_path, monkeypatch, capsys):
    return Home(tmp_path, monkeypatch, capsys)


CHANGE = {"src/app.ts": APP.replace("line 20\n", "line twenty\n"),
          "src/new file.ts": "added\n", "src/\u0142\xf3d\u017a.ts": "za\u017c\xf3\u0142\n",
          "src/logo.png": PIXELS[::-1], "src/icon.png": PIXELS + b"\0",
          "src/last.ts": "no newline at the end"}


def test_the_whole_change_lands_in_another_tree_unstaged(web):
    before = held(web.place)
    run = web.run(CHANGE, gone=["src/old.ts"])
    index = (web.place / ".git" / "index").read_bytes()
    put(web.home, "mine.txt", "open work\n")
    git(web.home, "add", "mine.txt")
    head = git(web.home, "rev-parse", "HEAD")
    code, said = web.land(run)
    assert code == 0, said
    assert web.file(run).resolve().as_posix() in said
    # made without a mark on the place or its index
    assert (web.place / ".git" / "index").read_bytes() == index
    after = held(web.place)
    assert set(after) - set(before) >= {"src/new file.ts", "src/icon.png"}
    assert held(web.home) == dict({k: v for k, v in after.items()
                                   if k != "decisions.md"
                                   and not k.startswith("facts/")},
                                  **{"mine.txt": b"open work\n"})
    assert git(web.home, "diff", "--cached", "--name-only") == "mine.txt\n"
    assert git(web.home, "rev-parse", "HEAD") == head


def test_what_is_said_of_the_command_is_so(web):
    run = web.run({"src/app.ts": APP.replace("line 30\n", "theirs\n"),
                   "src/new.ts": "x\n"})
    put(web.home, "src/app.ts", APP.replace("line 30\n", "mine\n"))
    before = held(web.home)
    code, said = web.land(run)
    assert code != 0 and held(web.home) == before
    under = said.split(way_in(said))[1].split(NL)[1:4]
    assert "stages nothing" in under[0] and "does not fit" in under[0]
    assert "hold" in under[1] and "--check" in under[2]
    put(web.home, "src/app.ts", "top\n" + APP)
    before = held(web.home)
    assert web.land(run, "--check")[0] == 0 and held(web.home) == before
    assert web.land(run)[0] == 0
    assert held(web.home)["src/app.ts"].decode() \
        == ("top\n" + APP).replace("line 30\n", "theirs\n")


def a_bash():
    """-> git's own bash on windows, where the one on PATH may be a linux's
    with no such paths; None where there is none."""
    if os.name != "nt":
        return shutil.which("bash")
    top = Path(subprocess.run(["git", "--exec-path"], capture_output=True,
                              encoding="utf-8").stdout.strip()).parents[2]
    return str(top / "bin" / "bash.exe") \
        if (top / "bin" / "bash.exe").is_file() else None


@pytest.mark.parametrize("name", [
    "home.patch", "take home.patch", "it's.patch", "a(1).patch", "a&b.patch",
    "a;b.patch", "a!b.patch", "a$HOME.patch", "a`b`.patch",
    "\u0142\xf3d\u017a.patch"])
def test_the_printed_command_runs_as_it_stands_in_a_shell(web, name):
    run = web.run({"src/new.ts": "x\n"})
    code, said = web.say("patch", run, "--out", name)
    assert code == 0, said
    line = way_in(said)
    file = (web.tmp / name).resolve().as_posix()
    mark = "'" if set(name) & set("$`!") else '"'
    assert line == "  git -C <tree> apply " + mark + file + mark
    bash = a_bash()
    if bash is None:
        pytest.skip("no bash here")
    r = subprocess.run([bash, "-c", line.replace(
        "<tree>", "'" + web.home.as_posix() + "'")], capture_output=True,
        timeout=60)
    assert r.returncode == 0, r.stderr
    assert held(web.home)["src/new.ts"] == b"x\n"


@pytest.mark.parametrize("name", ["it's $5.patch", "it's a `b`.patch"])
def test_a_path_no_quotes_carry_is_left_to_be_quoted_by_hand(web, name):
    run = web.run({"src/new.ts": "x\n"})
    code, said = web.say("patch", run, "--out", name)
    assert code == 0 and (web.tmp / name).is_file()
    assert way_in(said) == "  git -C <tree> apply <file>"
    assert "quoted by hand" in said and (
        web.tmp / name).resolve().as_posix() in said


@pytest.mark.parametrize("more", [["../my tree"], []])
def test_apply_only_names_the_command_of_git(web, more):
    run = web.run({"src/new.ts": "x\n"})
    before = held(web.home)
    line = way_in(web.say("patch", run)[1])
    web.file(run).unlink()
    assert web.say("patch", run, "--apply", *more) == (1, line + NL)
    # the file the line names is there
    assert web.file(run).is_file() and held(web.home) == before


def test_the_patch_of_a_whole_run_is_one_git_reads(web):
    run = web.whole_run(CHANGE, gone=["src/old.ts"])
    assert web.land(run)[0] == 0
    assert held(web.home)["src/icon.png"] == PIXELS + b"\0"
    assert not (web.home / "src" / "old.ts").exists()


def test_what_was_loose_before_the_run_is_not_in_it(web):
    put(web.place, "src/app.ts", APP.replace("line 1\n", "mine\n"))
    put(web.place, "notes.txt", "my own\n")
    put(web.place, "half.ts", "one\n")
    run = web.run({"half.ts": "one\ntwo\n"})
    code, said = web.say("patch", run)
    text = web.file(run).read_text(encoding="utf-8")
    assert code == 0 and "notes.txt" not in text and "mine" not in text
    assert "+two" in text and "+one" not in text and "\n one" in text


NEEDS_LOOSE = "refuses the whole patch: "


def test_a_file_uncommitted_before_that_a_tree_without_it_refuses_is_named(
        web):
    """each of the four alone has git refuse it; one whose loose lines stand
    away from the run's does not."""
    put(web.place, "notes.txt", "mine\n")
    put(web.place, "half.ts", "one\n")
    put(web.place, "src/old.ts", "gone soon, mine\n")
    put(web.place, "src/logo.png", PIXELS + b"\1")
    mine = APP.replace("line 1\n", "mine\n")
    put(web.place, "src/app.ts", mine)
    run = web.run({"half.ts": "one\ntwo\n", "src/new.ts": "x\n",
                   "src/logo.png": PIXELS + b"\2",
                   "src/app.ts": mine.replace("line 30\n", "theirs\n")},
                  gone=["notes.txt", "src/old.ts"])
    before = held(web.home)
    code, said = web.land(run)
    assert code != 0 and held(web.home) == before
    [told] = [l for l in said.split(NL) if NEEDS_LOOSE in l]
    assert told.split(NEEDS_LOOSE)[1].split(", ") == [
        "half.ts", "notes.txt", "src/logo.png", "src/old.ts"]


@pytest.mark.parametrize("before, change, gone", [
    ({}, {"src/new.ts": "x\n", "src/app.ts": APP + "more\n"}, ["src/old.ts"]),
    ({"src/app.ts": APP.replace("line 1\n", "mine\n"), "notes.txt": "mine\n"},
     {"src/app.ts": APP.replace("line 1\n", "mine\n") + "more\n"}, [])],
    ids=["none was", "one the patch does not need"])
def test_no_file_is_named_that_no_tree_needs(web, before, change, gone):
    for rel, data in before.items():
        put(web.place, rel, data)
    run = web.run(change, gone=gone)
    code, said = web.land(run)
    assert code == 0 and NEEDS_LOOSE not in said, said


def test_the_tree_is_said_to_be_its_top_folder_since_git_says_nothing(web):
    run = web.run({"src/new.ts": "x\n", "top.ts": "t\n"})
    top, web.home = web.home, web.home / "src"
    code, said = web.land(run)
    assert code == 0 and not (top / "top.ts").exists()
    assert "the top folder of that tree, the one that holds .git, put for" \
        " <tree>" in said


@pytest.mark.parametrize("flag", ["--skip-worktree", "--assume-unchanged"])
def test_a_file_git_is_told_not_to_look_at_is_named_once_it_is_written(
        web, flag):
    git(web.place, "update-index", flag, "src/app.ts", "src/old.ts")
    run = web.run({"src/new.ts": "x\n"},
                  also=lambda: put(web.place, "src/app.ts", "changed\n"))
    code, said = web.say("patch", run)
    [left] = [l for l in said.split(NL) if "told not to look" in l]
    assert left.startswith("left out") and left.endswith(": src/app.ts")
    assert "A src/new.ts" in said


def test_a_change_beside_a_loose_one_is_the_runs_lines_alone(web):
    mine = APP.replace("line 1\n", "mine\n")
    put(web.place, "src/app.ts", mine)
    run = web.run({"src/app.ts": mine.replace("line 30\n", "theirs\n")})
    assert web.land(run)[0] == 0
    assert held(web.home)["src/app.ts"].decode() \
        == APP.replace("line 30\n", "theirs\n")


def test_what_the_run_committed_is_in_it(web):
    def commit():
        git(web.place, "add", "src")
        git(web.place, "commit", "-qm", "a step's")

    run = web.run({"src/app.ts": APP + "more\n"}, also=commit)
    web.say("patch", run)
    assert "+more" in web.file(run).read_text(encoding="utf-8")


def test_the_tools_own_files_are_left_out_unless_asked(web):
    run = web.run({"src/new.ts": "x\n"})
    put(web.place, "decisions.md", "- a ruling\n")
    put(web.place, "facts/project.md", "## F-0001\n")
    code, said = web.say("patch", run)
    text = web.file(run).read_text(encoding="utf-8")
    assert "decisions.md" not in text and "facts/" not in text
    assert "decisions.md" in said and "--with-notes" in said
    web.say("patch", run, "--with-notes")
    text = web.file(run).read_text(encoding="utf-8")
    assert "b/decisions.md" in text and "b/facts/project.md" in text


def test_a_file_edited_by_hand_since_is_told_apart(web):
    run = web.run({"src/new.ts": "x\n"})
    put(web.place, "src/new.ts", "x, mended by hand\n")
    put(web.place, "src/app.ts", APP + "not the run's\n")
    put(web.place, "aside.txt", "not the run's\n")
    code, said = web.say("patch", run)
    text = web.file(run).read_text(encoding="utf-8")
    assert code == 0 and "+x, mended by hand" in text
    assert "not the run's" not in text
    left = [l for l in said.split(NL) if l.startswith("left out")]
    assert any("aside.txt" in l and "src/app.ts" in l for l in left), said
    assert "src/new.ts has changed since the run" in said


def test_a_file_made_again_after_the_run_deleted_it_is_the_runs(web):
    run = web.run({"src/new.ts": "x\n"}, gone=["src/old.ts"])
    put(web.place, "src/old.ts", "made again\n")
    code, said = web.say("patch", run)
    assert code == 0 and "src/old.ts has changed since the run" in said, said
    assert "not by it" not in said
    assert "+made again" in web.file(run).read_text(encoding="utf-8")


def test_a_checkout_with_crlf_lines_keeps_them(web):
    """git checks a file out with CRLF and holds it with LF: the patch is as
    git holds it, and lands in each tree with that tree's line ends."""
    shutil.rmtree(web.place, onerror=lambda f, p, _: (
        os.chmod(p, stat.S_IWRITE), f(p)))
    web.clone("-c", "core.autocrlf=true")
    crlf = APP.replace("\n", "\r\n")
    assert held(web.place)["src/app.ts"].decode() == crlf
    run = web.run({"src/app.ts": crlf.replace("line 20\r", "twenty\r"),
                   "src/new.ts": "a\r\nb\r\n"})
    assert web.land(run)[0] == 0
    assert held(web.home)["src/app.ts"].decode() \
        == APP.replace("line 20\n", "twenty\n")
    assert held(web.home)["src/new.ts"] == b"a\nb\n"
    git(web.home, "checkout", "-q", "--", ".")
    (web.home / "src" / "new.ts").unlink()
    web.eol("true")
    put(web.home, "src/app.ts", crlf)
    code, said = web.land(run)
    assert code == 0, said
    assert held(web.home)["src/app.ts"].decode() \
        == crlf.replace("line 20\r", "twenty\r")


def test_a_committed_carriage_return_is_kept(web):
    web.both({"win.txt": "a\r\nb\r\nc\r\n"})
    run = web.run({"win.txt": "a\r\nB\r\nc\r\n"})
    code, said = web.land(run)
    assert code == 0, said
    assert held(web.home)["win.txt"] == b"a\r\nB\r\nc\r\n"


def test_a_crlf_file_of_the_repo_under_autocrlf(web):
    """git leaves the line ends of such a file alone, and so does the patch,
    for one that was loose before the run too."""
    crlf = APP.replace("\n", "\r\n")
    web.both({"win.txt": crlf})
    for top in (web.home, web.place):
        git(top, "config", "core.autocrlf", "true")
    mine = crlf.replace("line 2\r", "mine\r")
    put(web.place, "win.txt", mine)
    run = web.run({"win.txt": mine.replace("line 20\r", "B\r")})
    code, said = web.land(run)
    assert code == 0 and "M win.txt  +1 -1" in said, said
    assert held(web.home)["win.txt"].decode() \
        == crlf.replace("line 20\r", "B\r")


def test_line_ends_gitattributes_asks_for_are_no_change(web):
    web.both({".gitattributes": "*.ts text eol=crlf\n"})
    crlf = APP.replace("\n", "\r\n")
    put(web.place, "src/app.ts", crlf)
    run = web.run({"src/app.ts": crlf + "more\r\n", "src/new.ts": "x\r\n"})
    code, said = web.say("patch", run)
    assert code == 0 and "M src/app.ts  +1 -0" in said, said
    assert b"\r" not in web.file(run).read_bytes()


def test_a_place_in_a_folder_of_its_repo(web):
    web.both({"packages/app/main.ts": "one\n"})
    web.place = web.place / "packages" / "app"
    run = web.run({"main.ts": "two\n"})
    code, said = web.land(run)
    assert code == 0, said
    assert held(web.home)["packages/app/main.ts"] == b"two\n"


def test_git_settings_of_the_person_do_not_shape_it(web):
    git(web.place, "config", "diff.noprefix", "true")
    git(web.place, "config", "color.ui", "always")
    run = web.run({"src/new.ts": "trailing   \n"})
    assert web.land(run)[0] == 0
    assert held(web.home)["src/new.ts"] == b"trailing   \n"


def test_a_run_that_still_works_is_refused(web):
    run = web.run({"src/new.ts": "x\n"})
    real = door.status
    web.patch.setattr(door, "status", lambda r: dict(
        real(r), status="working", alive=True))
    code, said = web.say("patch", run)
    assert code == 1 and "still working" in said
    assert not web.file(run).exists()


def test_another_run_at_work_in_the_place_is_refused(web):
    run = web.run({"src/new.ts": "x\n"})
    web.patch.setattr(door, "holds", lambda: {
        web.place.resolve(): ("placed-other", "working")})
    code, said = web.say("patch", run)
    assert code == 1 and "placed-other" in said


def test_a_run_that_waits_gives_its_work_so_far(web):
    run = web.run({"src/new.ts": "x\n"}, parked=True)
    code, said = web.say("patch", run)
    assert code == 0 and "so far" in said


def test_a_run_that_changed_nothing_writes_no_patch(web):
    run = web.run()
    code, said = web.say("patch", run)
    assert code == 0 and "changed nothing" in said and "git -C" not in said
    assert not web.file(run).exists()


def test_a_place_that_is_gone_names_the_patch_made_before(web):
    run = web.run({"src/new.ts": "x\n"})
    web.say("patch", run)
    web.place.rename(web.tmp / "moved")
    code, said = web.say("patch", run)
    assert code == 1 and "is gone" in said
    assert web.file(run).resolve().as_posix() in said


def test_what_it_refuses(web):
    run = web.run({"src/new.ts": "x\n"})
    before = held(web.place)
    for args, why in [
            ((), "usage"), (("nope",), "no run called nope"),
            (("nope", "--apply", "x"), "no run called nope"),
            ((run, "--out"), "--out needs"),
            ((run, "--out", web.place / "x.patch"), "inside the place"),
            ((run, "--aply", "x"), "--aply"), ((run, "stray"), "stray")]:
        code, said = web.say("patch", *args)
        assert code == 1 and why in said, (args, said)
    assert held(web.place) == before and not web.file(run).exists()


def test_a_place_outside_git_has_no_patch(web):
    web.place = web.tmp / "plain"
    put(web.place, "a.txt", "a\n")
    run = web.run({"b.txt": "b\n"})
    code, said = web.say("patch", run)
    assert code == 1 and "git" in said


def test_out_writes_over_a_patch_and_nothing_else(web):
    run = web.run({"src/new.ts": "x\n"})
    before = held(web.home)
    code, said = web.say("patch", run, "--out", web.home / "src" / "app.ts")
    assert code == 1 and "is no patch" in said and held(web.home) == before
    for _ in range(2):
        assert web.say("patch", run, "--out", "home.patch")[0] == 0
    assert "+x" in (web.tmp / "home.patch").read_text(encoding="utf-8")
    assert not web.file(run).exists()


SECRET = "Zq81kd02aa"


@pytest.mark.parametrize("line", [
    'DB_PASSWORD = "' + SECRET + '"\n', 'log_in("' + SECRET + '")\n'])
def test_a_secret_in_the_change_is_in_the_patch_as_it_is_and_said(web, line):
    """hidden, it would not apply, or would apply and break the file. the
    second line names none: the value is known from a file of the place."""
    put(web.place, "deploy.conf", "DB_PASSWORD=" + SECRET + "\n")
    run = web.run({"src/db.py": line, "src/new.ts": "x\n"})
    web.patch.setattr(redact, "WRITTEN", {})
    code, said = web.land(run)
    assert code == 0, said
    assert held(web.home)["src/db.py"].decode() == line
    assert b"<hidden>" not in web.file(run).read_bytes()
    [told] = [l for l in said.split(NL) if "may be a secret" in l]
    assert told.endswith(": src/db.py") and SECRET not in said


def test_a_change_with_no_secret_says_nothing_of_one(web):
    put(web.place, "deploy.conf", "DB_PASSWORD=" + SECRET + "\n")
    run = web.run(dict(CHANGE, **{"src/ask.py": "password = ask()\n"}))
    assert "may be a secret" not in web.say("patch", run)[1]


def test_a_secret_whose_start_was_not_kept_is_left_out(web):
    put(web.place, "secrets.env", "API_TOKEN=abcdef0123456789abcdef\n")
    run = web.run({"secrets.env": "API_TOKEN=zzzzzz0123456789abcdef\n",
                   "src/new.ts": "x\n"})
    code, said = web.say("patch", run)
    text = web.file(run).read_text(encoding="utf-8")
    assert code == 0 and "API_TOKEN" not in text and "+x" in text
    assert any("secrets.env" in l for l in said.split(NL)
               if l.startswith("left out"))


def test_what_git_ignores_and_what_may_be_a_secret_is_said(web):
    web.both({".gitignore": "node_modules/\ngen/\n*.local\n"})
    put(web.place, "old.local", "mine\n")
    run = web.run({"gen/words.ts": "made\n", "conf.local": "made\n",
                   "node_modules/x.js": "x\n", "src/new.ts": "x\n",
                   "deploy.env": "API_TOKEN=abcdef0123456789abcdef\n",
                   "id_rsa": b"\0\1"})
    code, said = web.say("patch", run)
    [left] = [l for l in said.split(NL) if "git ignores it" in l]
    assert "gen/" in left and "conf.local" in left
    assert "old.local" not in left and "node_modules" not in left
    [secret] = [l for l in said.split(NL) if "may be a secret" in l]
    assert "deploy.env" in secret and "new.ts" not in secret
    assert "id_rsa" in secret and "abcdef0123" not in said


def test_a_file_the_run_made_a_folder_and_a_folder_it_made_a_file(web):
    web.both({"util": "u\n", "kit/index.ts": "k\n"})

    def step():
        (web.place / "util").unlink()
        put(web.place, "util/index.ts", "u\n")
        (web.place / "kit" / "index.ts").unlink()
        (web.place / "kit").rmdir()
        put(web.place, "kit", "k\n")

    run = web.run(also=step)
    code, said = web.land(run)
    assert code == 0 and "left out (a repo" not in said, said
    after = held(web.home)
    assert after["util/index.ts"] == b"u\n" and after["kit"] == b"k\n"


@pytest.mark.parametrize("told", [True, False], ids=["git mv", "a bare one"])
def test_a_rename_by_letter_case_is_not_lost_in_silence(web, told):
    """a disk that is blind to case shows git no change, so it is said; on
    any other it is a file gone and a file added."""
    blind = git(web.place, "config", "core.ignorecase").strip() == "true" \
        if (web.place / "SRC").exists() else False

    def step():
        if told:
            git(web.place, "mv", "src/app.ts", "src/App.ts")
        else:
            (web.place / "src" / "app.ts").rename(
                web.place / "src" / "App.ts")

    run = web.run({"src/new.ts": "x\n"}, also=step)
    code, said = web.say("patch", run)
    assert code == 0 and "A src/new.ts" in said, said
    if blind:
        assert "letter case alone" in said
        assert "src/app.ts -> src/App.ts" in said
    else:
        assert "D src/app.ts" in said and "A src/App.ts" in said


def test_a_long_path_that_was_loose_before_the_run(web):
    """laid out again in a temporary folder its path can be over what windows
    opens by its plain name."""
    name = "n" * max(20, 235 - len(str(web.place.resolve()))) + ".ts"
    put(web.place, name, "mine\n")
    run = web.run({name: "mine\nx\n"})
    code, said = web.say("patch", run)
    assert code == 0, said
    text = web.file(run).read_text(encoding="utf-8")
    assert name in text and "+x" in text and "+mine" not in text


def test_a_mode_the_run_committed_is_in_it_and_said(web):
    def commit():
        git(web.place, "update-index", "--chmod=+x", "src/old.ts")
        git(web.place, "commit", "-qm", "to be run")
        if os.name != "nt":
            (web.place / "src" / "old.ts").chmod(0o755)

    run = web.run(also=commit)
    code, said = web.say("patch", run)
    assert code == 0 and "src/old.ts  +0 -0  mode 100755" in said, said
    assert b"new mode 100755" in web.file(run).read_bytes()

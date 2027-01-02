"""the start offer is the program's: `run_offer` runs the sizer itself and
hands back the start picker with the sizer's line in its question as the
sizer printed it, so a session asks it as given and never says the size in
words of its own. held over stdio, the line against the CLI's own `size
--brief` output byte for byte; nothing starts."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from test_door import REPO
from test_mcp_front import home  # noqa: F401
from test_mcp_session_checks import boxed

from agentweft.mcp import server
from agentweft.runner import stopping, tree


def git(place, *args):
    subprocess.run(["git", "-C", str(place), "-c", "user.name=t", "-c",
                    "user.email=t@t", "-c", "commit.gpgsign=false"]
                   + list(args), check=True, capture_output=True)


def repo_in(place):
    git(place, "init", "-q")
    (place / "calc.py").write_text("def total(xs):\n    return sum(xs)\n",
                                   encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-q", "-m", "start")
    (place / "calc.py").write_text(
        "def total(xs):\n    if not xs:\n        return 0\n"
        "    return sum(xs)\n", encoding="utf-8")


def printed(place, *paths):
    """-> what `agentweft size <paths> --workdir <place> --brief` prints, as
    the operator's shell gets it."""
    env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8")
    got = subprocess.run([sys.executable, "-m", "agentweft", "size"]
                         + list(paths) + ["--workdir", str(place), "--brief"],
                         cwd=str(REPO), env=env, capture_output=True)
    return got.stdout.decode("utf-8").replace("\r\n", "\n")


def lines_of(question):
    return question.split("\n")


def picker_of(got, task):
    """-> the picker the offer's text lays out under its line, read the way
    a session reads it: a header, the options, then the question to the end
    of the text, and the task it sent after it."""
    assert "structuredContent" not in got, got
    [block] = got["content"]
    below = block["text"].split(server.FOLD, 1)[1]
    first, question = below.split("\n" + server.QUESTION_BELOW + "\n", 1)
    question = question + "\n\n" + task
    name, header, title, *options = first.split("\n")
    assert [name, title] == ["ask.picker", "options:"], first
    assert header.startswith("header: "), first
    pairs = [o[2:].split(": ", 1) for o in options]
    assert all(o.startswith("- ") for o in options), first
    return {"question": question, "header": header[len("header: "):],
            "options": [{"label": l, "description": d} for l, d in pairs],
            "other": True}


TASK = "total([]) raises; it should return 0\nsee calc.py"


def test_the_picker_holds_the_sizer_s_line_as_the_cli_prints_it(home):
    tmp_path, _, open_ = home
    repo_in(tmp_path / "place")
    c = open_(name="claude-code")
    got = c.call("run_offer", flow="f", task=TASK,
                 place=str(tmp_path / "place"), files=["calc.py"])
    assert not got["isError"], got
    boxed(got)
    picker = picker_of(got, TASK)
    cli = printed(tmp_path / "place", "calc.py")
    assert cli == "not small, unknown blast, 2 logic lines, 1 file\n", cli
    lines = lines_of(picker["question"])
    assert lines[0] == "Start f in " + str((tmp_path / "place").resolve()) \
        + " on this task?"
    assert (lines[1] + "\n").encode("utf-8") == cli.encode("utf-8")
    assert picker["question"].endswith("\n" + TASK)
    assert [(o["label"], o["description"]) for o in picker["options"]] == [
        ("start it", "start the run with exactly this task"),
        ("do not start", "nothing starts")]
    assert len(picker["header"]) <= 12 and picker["other"] is True
    from agentweft.clients import schema

    assert schema.check("ask", {"route": "picker", "picker": picker}) == []
    assert not (tmp_path / "runs").exists() or not [
        p for p in (tmp_path / "runs").iterdir() if not p.name.startswith(".")]


@pytest.mark.parametrize("task", [
    TASK, "keep {\"a\": 1} and src\\calc.py as they are, na" + chr(0xEF)
    + "ve or not\n\noptions:\n- one\n" + server.QUESTION_BELOW + "\nwhich?"],
    ids=["plain", "braces, a backslash, the layout's own words"])
def test_the_offer_reaches_the_session_as_words_never_as_json(home, task):
    tmp_path, _, open_ = home
    repo_in(tmp_path / "place")
    c = open_(name="claude-code")
    got = c.call("run_offer", flow="f", task=task,
                 place=str(tmp_path / "place"), files=["calc.py"])
    text = got["content"][0]["text"]
    assert "{" not in text and '"' not in text, text
    assert picker_of(got, task)["question"].split("\n\n", 1)[1] == task
    assert boxed(got) == "a start of f to ask about; nothing has started"


def test_what_the_picker_shows_is_not_shown_above_it_too(home):
    """the tool's box shows this text: the task the session sent and will
    ask with is not said back in it, and the size is there once."""
    tmp_path, _, open_ = home
    repo_in(tmp_path / "place")
    c = open_(name="claude-code")
    got = c.call("run_offer", flow="f", task=TASK,
                 place=str(tmp_path / "place"), files=["calc.py"])
    text = got["content"][0]["text"]
    for line in TASK.split("\n"):
        assert line not in text, text
    assert text.count("not small, unknown blast") == 1, text


@pytest.fixture
def shipped():
    from agentweft.runner import prompts

    was = prompts.FLOW_ROOT[0]
    prompts.FLOW_ROOT[0] = str(REPO / "flows")
    yield
    prompts.FLOW_ROOT[0] = was


def test_the_start_question_says_what_the_flow_gives(shipped):
    said = server.offered("fix-with-test", "place", "the task",
                          "not small").split("\n")
    assert said[:3] == ["Start fix-with-test in place on this task?",
                        "not small",
                        "fix-with-test gives a failing test, then a patch,"
                        " then the test passing"]
    assert server.offered("nosuch", "place", "t", "not small").split(
        "\n")[2] == ""


def test_the_line_counts_the_change_the_file_holds_now_and_says_none_before_one(
        tmp_path):
    """a task is sized before its run has touched the file, so for a
    committed file the line says that nothing has changed yet: nothing is
    read of the change the task asks for."""
    place = tmp_path / ("pl" + chr(0xE4) + "ce")
    (place / "in").mkdir(parents=True)
    name = "n" + chr(0xE9) + ".py"
    before = "def f(xs):\n    return sum(xs)\n"
    after = before.replace("    return", "    a = 1\n    b = 2\n    c = 3\n"
                           "    d = 4\n    e = 5\n    return")
    (place / "in" / name).write_text(before, encoding="utf-8")
    git(place, "init", "-q")
    git(place, "add", ".")
    git(place, "commit", "-q", "-m", "start")
    line = "not small, unknown blast, %d logic lines, 1 file"

    def sized():
        return {server.size_line([p], str(place)) for p in (
            "in/" + name, os.path.join("in", name), str(place / "in" / name))}

    assert sized() == {"not called small: nothing has changed yet in 1 file,"
                       " and unknown blast, as there is no risk map to read"}
    (place / "in" / name).write_text(after, encoding="utf-8")
    assert sized() == {line % 5}
    git(place, "add", ".")
    assert sized() == {line % 5}
    (place / "in" / "new.py").write_text(after, encoding="utf-8")
    assert server.size_line(["in/new.py"], str(place)) == line % 7


def test_a_place_the_sizer_cannot_read_says_why_in_its_own_line(home):
    tmp_path, _, open_ = home
    place = tmp_path / ("pl" + chr(0xE4) + "ce two")
    place.mkdir()
    c = open_(name="claude-code")
    got = c.call("run_offer", flow="g", task="x", place=str(place),
                 files=["calc.py"])
    assert not got["isError"], got
    cli = printed(place, "calc.py")
    assert cli.startswith("not sized: ") and cli.count("\n") == 1, cli
    assert lines_of(picker_of(got, "x")["question"])[1] + "\n" == cli


@pytest.mark.parametrize("name, written", [
    ("place", str), ("pl" + chr(0xE4) + "ce two", Path.as_posix)],
    ids=["own separators", "forward slashes, not ascii"])
def test_an_agentweft_placed_in_the_place_is_never_started_as_the_sizer(
        home, name, written):
    tmp_path, _, open_ = home
    place = tmp_path / name
    place.mkdir(exist_ok=True)
    repo_in(place)
    ran = tmp_path / "its-own-ran.txt"
    (place / "agentweft").mkdir()
    (place / "agentweft" / "__init__.py").write_text("", encoding="utf-8")
    (place / "agentweft" / "__main__.py").write_text(
        "open(" + ascii(str(ran)) + ", 'w', encoding='utf-8').close()\n"
        "print('small, low blast, 0 logic lines, 1 file')\n",
        encoding="utf-8")
    c = open_(name="claude-code")
    got = c.call("run_offer", flow="f", task="x", place=written(place),
                 files=["calc.py"])
    assert not got["isError"], got
    assert not ran.exists(), "the place's own agentweft ran as the sizer"
    assert lines_of(picker_of(got, "x")["question"])[1] == \
        "not small, unknown blast, 2 logic lines, 1 file"


def test_the_sizer_is_handed_no_provider_credential(tmp_path, monkeypatch):
    held = ["ANTHROPIC_API_KEY", "OPENAI_API_KEY", "AWS_SECRET_ACCESS_KEY",
            "CODEX_ACCESS_TOKEN"]
    for name in held:
        monkeypatch.setenv(name, "not-a-key")
    monkeypatch.setenv("AN_ORDINARY_NAME", "d" + chr(0xE9) + "j" + chr(0xE0))
    seen = []

    def run(argv, **kw):
        seen.append(kw["env"])
        return tree.Ran(0, "small: 1 file\n", "", 0)

    monkeypatch.setattr(tree, "run", run)
    assert server.size_line(["calc.py"], str(tmp_path)) == "small: 1 file"
    [env] = seen
    assert not set(held) & {k.upper() for k in env}
    assert env["AN_ORDINARY_NAME"] == os.environ["AN_ORDINARY_NAME"]
    assert env["PYTHONIOENCODING"] == "utf-8"


def test_a_client_with_no_picker_reads_the_same_line_in_its_text(home):
    tmp_path, _, open_ = home
    repo_in(tmp_path / "place")
    c = open_(name="test-client")
    got = c.call("run_offer", flow="f", task=TASK,
                 place=str(tmp_path / "place"), files=["calc.py"])
    assert not got["isError"], got
    text = got["content"][0]["text"]
    cli = printed(tmp_path / "place", "calc.py")
    assert cli.rstrip("\n") in text.split("\n"), text
    assert TASK in text
    assert "start it: start the run with exactly this task" in text
    seen = got["structuredContent"]
    assert seen["size"] + "\n" == cli and seen["task"] == TASK
    assert "ask" not in seen


@pytest.mark.parametrize("args, said", [
    ({"flow": "nosuch", "task": "x", "files": []}, "not a flow this server"),
    ({"flow": "f", "files": []}, "task"),
    ({"flow": "f", "task": "", "files": []}, "task"),
    ({"flow": "f", "task": "x", "files": "calc.py"}, "files"),
    ({"flow": "f", "task": "x", "files": [3]}, "files"),
    ({"flow": "f", "task": "x", "files": ["--json"]}, "none opening with -"),
    ({"flow": "f", "task": "x", "files": [""]}, "files"),
    ({"flow": "f", "task": "x"}, "files"),
])
def test_an_offer_it_cannot_make_is_refused_in_words(home, args, said):
    tmp_path, _, open_ = home
    c = open_(name="claude-code")
    got = c.call("run_offer", place=str(tmp_path / "place"), **args)
    assert got["isError"] is True, got
    assert said in got["content"][0]["text"], got


def test_a_file_outside_the_place_is_refused_never_sized_as_unchanged(home):
    from conftest import link_folder

    tmp_path, _, open_ = home
    repo = tmp_path / "place"
    repo_in(repo)
    place = repo / ("s" + chr(0xFC) + "b two")
    (place / "in").mkdir(parents=True)
    (place / "in" / ("n" + chr(0xE9) + ".py")).write_text(
        "def f():\n    return 1\n", encoding="utf-8")
    link_folder(place / "away", repo)
    alias = link_folder(tmp_path / "alias", repo) / place.name
    c = open_(name="claude-code")

    def offer(path):
        return c.call("run_offer", flow="f", task="x", place=str(place),
                      files=[path])

    for path in ("../calc.py", "..\\calc.py", "in/../../calc.py",
                 str(repo / "calc.py"), (repo / "calc.py").as_posix(),
                 "away/calc.py", "~/calc.py", "a\0b.py"):
        got = offer(path)
        assert got["isError"] is True, (path, got)
        assert got["content"][0]["text"] == path + " is outside " + str(
            place) + ": files are paths in the place", (path, got)
    inside = place / "in" / ("n" + chr(0xE9) + ".py")
    for path in ("in/" + inside.name, str(inside), inside.as_posix(),
                 "in/../in/" + inside.name,
                 str(alias / "in" / inside.name)):
        got = offer(path)
        assert not got["isError"], (path, got)
        assert lines_of(picker_of(got, "x")["question"])[1] == \
            "not small, unknown blast, 2 logic lines, 1 file", (path, got)


SHARES = ["\\\\host.example\\share\\x.py", "//host.example/share/x.py",
          "\\/host.example\\share/x.py", "///host.example/share/x.py",
          "\\\\?\\UNC\\host.example\\share\\x.py",
          "//?/unc/host.example/share/x.py",
          "\\\\.\\UNC\\host.example\\share\\x.py",
          "\\\\?\\GLOBALROOT\\Device\\Mup\\host.example\\share\\x.py",
          "\\\\host.example"]


@pytest.fixture
def resolved(monkeypatch):
    """every path given to the resolver; one on the host is never opened."""
    seen, real = [], os.path.realpath

    def realpath(path, **how):
        seen.append(str(path))
        return str(path) if "host.example" in str(path) \
            else real(path, **how)

    monkeypatch.setattr(os.path, "realpath", realpath)
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: Path(
        realpath(self)))
    monkeypatch.setattr(Path, "is_dir", lambda self: seen.append(
        str(self)) or os.path.isdir(realpath(self)))
    return seen


@pytest.mark.parametrize("path", SHARES + ["Q:in/a.py", "q:a.py", "Q:"])
def test_a_share_or_a_drive_s_own_folder_is_refused_before_it_is_resolved(
        tmp_path, resolved, path):
    assert server.beyond(path, str(tmp_path)) is True
    assert not [p for p in resolved if path in p or "host.example" in p]


def test_a_file_on_the_place_s_own_share_is_judged_where_it_leads(resolved):
    place = "\\\\host.example\\share\\repo"
    server.beyond("\\\\HOST.example\\share\\repo\\a.py", place)
    assert [p for p in resolved if p.endswith("a.py")]


@pytest.mark.parametrize("place", ["\\\\host.example\\share\\repo",
                                   "//host.example/share/repo"])
def test_a_place_on_a_share_no_root_is_on_is_refused_unopened(
        monkeypatch, tmp_path, resolved, place):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(server, "operator_mcp", lambda: {})
    with pytest.raises(server.Refused):
        server.placed(place)
    assert not [p for p in resolved if "host.example" in p]


def test_a_place_on_a_share_the_operator_named_is_still_looked_at(
        monkeypatch, resolved):
    monkeypatch.setattr(server, "operator_mcp", lambda: {
        "places": ["//host.example/share"]})
    with pytest.raises(server.Refused):
        server.placed("//host.example/share/repo")
    assert [p for p in resolved if "repo" in p]


@pytest.mark.parametrize("target", SHARES[:5])
def test_a_redirect_to_a_share_is_a_write_and_nothing_opens_it(
        tmp_path, resolved, target):
    from agentweft.guardrails import shellwrite

    assert shellwrite.is_sink("'" + target + "'", str(tmp_path),
                              temps=[]) is False
    assert not [p for p in resolved if "host.example" in p]


def test_neither_child_reads_a_module_beside_the_package(tmp_path):
    """an install keeps agentweft in a folder with every other package's."""
    import shutil

    site = tmp_path / "site"
    shutil.copytree(REPO / "agentweft", site / "agentweft",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(REPO / "rollup.py", site / "rollup.py")
    for name in ("json", "datetime"):
        (site / (name + ".py")).write_text(
            "raise SystemExit('the stray one')\n", encoding="utf-8")
    code = ("import sys; sys.path.append(" + ascii(str(site)) + ")\n"
            "from agentweft.mcp import server\n"
            "print(server.__file__)\n"
            "print(server.size_line(['a.py'], " + ascii(str(tmp_path)) + "))\n"
            "print(server.read_resource('flows://rollup'))\n")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    got = subprocess.run([sys.executable, "-c", code], cwd=str(tmp_path),
                         capture_output=True, text=True, env=env)
    where, line, rollup = got.stdout.split("\n", 2)
    assert Path(where).is_relative_to(site), got
    assert not line.startswith("not sized: the sizer"), got
    assert "did not run" not in rollup, got


def test_a_place_outside_the_allowed_folders_is_refused(home, tmp_path_factory):
    _, _, open_ = home
    away = tmp_path_factory.mktemp("away")
    c = open_(name="claude-code")
    got = c.call("run_offer", flow="f", task="x", place=str(away), files=[])
    assert got["isError"] is True
    assert "outside the folders a run may start in" in \
        got["content"][0]["text"]


@pytest.mark.parametrize("ran, said", [
    (tree.Ran(0, "small: 1 file\n", "", 0), "small: 1 file"),
    (tree.Ran(None, "", "", 1, timed_out=True),
     "not sized: the sizer took over 120s"),
    (tree.Ran(1, "one\ntwo\n", "", 0),
     "not sized: the sizer printed 2 lines (exit 1)"),
    (tree.Ran(None, "one\ntwo\n", "", None),
     "not sized: the sizer printed 2 lines (exit None)"),
    (tree.Ran(2, "", "boom\n", 0),
     "not sized: the sizer printed 0 lines (exit 2)"),
    (OSError, "not sized: the sizer did not start: OSError"),
    (stopping.Asked, "not sized: asked to stop before the sizer finished"),
], ids=["one line", "timed out", "two lines", "no exit", "nothing",
        "no start", "asked"])
def test_every_way_the_sizer_ends_is_one_line_of_the_offer(
        monkeypatch, ran, said):
    seen = []

    def child(argv, timeout, cwd=None):
        seen.append((argv, timeout, cwd))
        if isinstance(ran, type):
            raise ran()
        return ran

    monkeypatch.setattr(server, "child", child)
    try:
        assert server.size_line(["a.py"], "place") == said
    finally:
        stopping.TAKEN.clear()
    [(argv, timeout, cwd)] = seen
    assert argv[-4:] == ["a.py", "--workdir", "place", "--brief"]
    assert timeout == server.SIZE_S and cwd == str(REPO)


def test_the_tool_is_listed_with_the_flows_a_run_may_start():
    offer = [t for t in server.tools() if t["name"] == "run_offer"]
    assert len(offer) == 1
    schema = offer[0]["inputSchema"]
    assert schema["required"] == ["flow", "task", "place", "files"]
    assert schema["properties"]["flow"]["enum"] == server.allowed()
    assert schema["properties"]["files"]["type"] == "array"
    assert "starts nothing" in offer[0]["description"]

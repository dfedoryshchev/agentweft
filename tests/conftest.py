import contextlib
import ipaddress
import os
import socket
import subprocess
import sys
import tempfile
import types
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, ".")
from agentweft.clients.claude_code import doctor as client_doctor
from agentweft.guardrails import redact, snapshot
from agentweft.guardrails.gates import base as gates_base
from agentweft.providers import cli_provider, connectors, launcher
from agentweft.runner import doctor, handoff, settings, state


# the examples each property is given, 200 where the environment names no count
FUZZ_EXAMPLES = "AGENTWEFT_FUZZ_EXAMPLES"


def fuzz_profile():
    """every property runs on these settings and holds none of its own: the
    same examples on every run, no folder kept between runs, no wall clock."""
    try:
        from hypothesis import HealthCheck, settings as fuzz
    except ImportError:
        return
    fuzz.register_profile(
        "agentweft", max_examples=int(os.environ.get(FUZZ_EXAMPLES) or 200),
        derandomize=True, database=None, deadline=None,
        suppress_health_check=[HealthCheck.function_scoped_fixture,
                               HealthCheck.too_slow,
                               HealthCheck.data_too_large,
                               HealthCheck.filter_too_much])
    fuzz.load_profile("agentweft")


fuzz_profile()

GOLDEN = Path(__file__).resolve().parent / "golden"
# where the suite says a bare command such as `claude` lies; nothing is there
FOUND = Path(tempfile.gettempdir()).resolve() / "agentweft-tests-no-bin"


def found(name):
    """-> the file the suite says a bare `name` starts."""
    return str(FOUND / name)
REWRITES = pytest.StashKey[list]()


def pytest_addoption(parser):
    parser.addoption("--update-golden", action="append", nargs="?", const="",
                     default=None, metavar="FLOW/PATH",
                     help="write the goldens in tests/golden/ that do not "
                          "exist yet; an existing one is rewritten only when "
                          "named, as flow/path (repeat it or join with ,)")


def golden_names(given):
    """-> None when --update-golden was not passed, else the goldens it
    names, empty for a bare --update-golden."""
    if given is None:
        return None
    return frozenset(n.strip() for v in given for n in v.split(",")
                     if n.strip())


def unknown_goldens(names, folder):
    return sorted(n for n in names if not (folder / (n + ".json")).is_file())


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "network: the test may open connections beyond loopback")
    config.addinivalue_line(
        "markers", "empty_bytecode: the gates' python is handed the new empty "
                   "bytecode folder agentweft makes, not the session's")
    config.stash[REWRITES] = []
    unknown = unknown_goldens(
        golden_names(config.getoption("--update-golden")) or frozenset(),
        GOLDEN)
    # a path given after a bare --update-golden is read as its value
    if unknown:
        raise pytest.UsageError(
            "--update-golden names no golden in tests/golden/: "
            + ", ".join(unknown) + ". a missing golden is written without "
            "a name; put a test path before --update-golden")


def pytest_terminal_summary(terminalreporter, config):
    said = config.stash.get(REWRITES, [])
    if said:
        terminalreporter.section("goldens")
        for line in said:
            terminalreporter.write_line(line)


@pytest.fixture
def update_golden(request):
    return golden_names(request.config.getoption("--update-golden"))


@pytest.fixture
def golden_said(request):
    return request.config.stash[REWRITES]


def refuse(what):
    def refused(*args, **kw):
        pytest.fail(what + " was called from a test. a test talks to the fake "
                    "provider, or patches this itself.")
    return refused


def no_claude(*args, **kw):
    raise ValueError("no Claude Code is looked for in a test")


def version_only(what):
    """-> a stand-in for the cli provider's subprocess.run that answers the
    `--version` every step in a place asks before it starts with the fake
    cli's version, and the `auth status` a step on a login connector (the
    built-in default) asks as the fake cli does, and refuses anything else
    as `refuse` does."""
    refused = refuse(what)

    def run(argv, *args, **kw):
        if list(argv[1:]) == ["--version"]:
            return types.SimpleNamespace(
                returncode=0, stderr="",
                stdout=FakeCli.VERSION[1].decode("utf-8"))
        if list(argv[1:3]) == ["auth", "status"]:
            code, out, _ = FakeCli.logged_in(kw)
            return types.SimpleNamespace(returncode=code, stderr="",
                                         stdout=out.decode("utf-8"))
        return refused(argv, *args, **kw)
    return run


@pytest.fixture(autouse=True, scope="session")
def no_real_provider():
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(httpx, "post", refuse("httpx.post"))
        # the provider's own name for the module, not subprocess.run itself:
        # the mcp client, the mcp server and the command gate spawn processes
        # on purpose and share that module.
        mp.setattr(cli_provider, "subprocess", types.SimpleNamespace(
            run=version_only("the cli provider's subprocess.run"),
            Popen=refuse("the cli provider's subprocess.Popen"),
            TimeoutExpired=subprocess.TimeoutExpired))
        # a go that timed out looks for its transcript among the cli's own
        # sessions, and a test is never handed the machine's
        mp.setattr(handoff, "PROJECTS", "no-such-projects-folder")
        # nor the model the machine's own settings file names
        mp.setattr(cli_provider, "USER_SETTINGS", "no-such-settings.json")
        # nor the plugins the machine's Claude Code installed
        mp.setenv("CLAUDE_CODE_PLUGIN_CACHE_DIR", "no-such-plugins-folder")
        # nor the machine's PATH: every bare command is found in a folder no
        # test makes (`test_launcher.py` searches a PATH of its own)
        mp.setattr(launcher, "search", found)
        # nor the machine's own Claude Code, which `doctor` asks its version
        mp.setattr(client_doctor, "claude_cmd", no_claude)
        # nor which servers it remembers as older ones
        mp.setattr(client_doctor, "config_home",
                   lambda: Path("no-such-claude-folder"))
        yield


def is_loopback(address):
    if not isinstance(address, tuple):
        return True
    host = address[0]
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


NETWORK = {"allowed": False}


def guarded(real):
    def connect(sock, address):
        if not NETWORK["allowed"] and not is_loopback(address):
            pytest.fail("a test opened a connection to %s:%s. a test stays on "
                        "loopback, or is marked network." % address[:2])
        return real(sock, address)
    return connect


@pytest.fixture(autouse=True, scope="session")
def no_network():
    with pytest.MonkeyPatch.context() as mp:
        for name in ("connect", "connect_ex"):
            mp.setattr(socket.socket, name,
                       guarded(getattr(socket.socket, name)))
        yield


@pytest.fixture(autouse=True, scope="session")
def not_the_persons_git_config(tmp_path_factory):
    """the repos the tests set up are theirs: git there reads an empty global
    config and no system one, never the person's hooks path, signer,
    autocrlf or default branch. a test that means a config sets it."""
    empty = tmp_path_factory.mktemp("git") / "config"
    empty.write_text("", encoding="utf-8")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("GIT_CONFIG_GLOBAL", str(empty))
        mp.setenv("GIT_CONFIG_NOSYSTEM", "1")
        yield


@pytest.fixture(autouse=True, scope="session")
def not_on_ci():
    # pytest prints a longer failure summary when CI or BUILD_NUMBER is set,
    # so the tail a failed gate quotes would differ on a ci runner
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv("CI", raising=False)
        mp.delenv("BUILD_NUMBER", raising=False)
        yield


def operators(name):
    """whether `name` is one agentweft reads as the operator's setting (a
    login, a route, a model, an effort, a cap) or a cloud route's: the shell
    the suite runs from may hold one, and a test sets the one it needs."""
    upper = name.upper()
    return (settings.class_of(upper) not in (None, settings.STEERS)
            or upper.startswith(settings.TIERED + ROUTE_PREFIXES))


# the names the bedrock, vertex and foundry routes are read from
ROUTE_PREFIXES = ("AWS_", "GOOGLE_", "AZURE_", "CLOUD_ML_", "VERTEX_REGION_")


@pytest.fixture(autouse=True, scope="session")
def not_the_operators_route():
    with pytest.MonkeyPatch.context() as mp:
        for name in [k for k in os.environ if operators(k)]:
            mp.delenv(name, raising=False)
        yield


@pytest.fixture(autouse=True)
def network_when_marked(request):
    NETWORK["allowed"] = request.node.get_closest_marker("network") is not None
    yield
    NETWORK["allowed"] = False


@pytest.fixture(autouse=True, scope="session")
def scores_kept_aside(tmp_path_factory):
    """a bench or an eval a test runs keeps its records in a file of the
    session's, never in the repo's own bench/scores.jsonl."""
    from agentweft.bench import history

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(history, "SCORES",
                   [tmp_path_factory.mktemp("kept") / "scores.jsonl"])
        yield


PYTHON_RUN = subprocess.run
BYTECODE = {"folder": None, "session": True}


def pytests_bytecode(folder, env):
    """-> a folder in `folder` holding the bytecode of what a pytest run
    loads from the standard library and the installed packages, and of
    nothing else a gate runs."""
    at, kept = folder / "run", folder / "bytecode"
    at.mkdir()
    (at / "test_one.py").write_text("def test_one():\n    assert [1] == [2]\n",
                                    encoding="utf-8")
    env = {k: v for k, v in env.items()
           if k not in ("PYTHONDONTWRITEBYTECODE", "PYTEST_ADDOPTS")}
    env["PYTHONPYCACHEPREFIX"] = str(kept)
    PYTHON_RUN([sys.executable, "-m", "pytest", "-q", "--junitxml=one.xml"],
               cwd=str(at), env=env, capture_output=True)
    return kept


@pytest.fixture(autouse=True, scope="session")
def gates_read_pytests_bytecode(tmp_path_factory):
    """a gate hands its python a new empty bytecode folder, so pytest and
    all it loads is compiled from source again at every start, most of what
    that start costs. here it is handed the session's folder, which holds
    their bytecode and none of a project's; the gate still says that nothing
    is written there."""
    env, real = dict(os.environ), gates_base.tempfile

    @contextlib.contextmanager
    def folder(prefix=None, **how):
        if prefix != "agentweft-pyc-" or not BYTECODE["session"]:
            with real.TemporaryDirectory(prefix=prefix, **how) as at:
                yield at
            return
        if BYTECODE["folder"] is None:
            BYTECODE["folder"] = str(pytests_bytecode(
                tmp_path_factory.mktemp("python"), env))
        yield BYTECODE["folder"]

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(gates_base, "tempfile",
                   types.SimpleNamespace(TemporaryDirectory=folder))
        yield


@pytest.fixture(autouse=True)
def sessions_bytecode_unless_empty(request):
    BYTECODE["session"] = request.node.get_closest_marker(
        "empty_bytecode") is None


def answering(run):
    """-> a `cli_provider.call` that hands each call to a fake shaped like
    `subprocess.run`, for the tests that answer without a process."""
    def call(argv, stdin=None, cwd=None, timeout=None, done=None, env=None):
        try:
            r = run(argv, input=stdin, capture_output=True, encoding="utf-8",
                    errors="replace", cwd=cwd, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            return cli_provider.Ran(None, "", "", 0, timed_out=True)
        return cli_provider.Ran(r.returncode, r.stdout, r.stderr, 0)
    return call


def started_as(real):
    """-> a `subprocess.Popen` stand-in that starts `real(argv)` in a group
    of its own as `tree.started` starts a call: python 3.10 has no
    `process_group`, and `tree.started` hands a stand-in the argv unchanged
    there, so the stand-in goes through the same start itself."""
    from agentweft.runner import tree

    def popen(argv, **kw):
        if tree.GROUP_KW or os.name == "nt":
            return subprocess.Popen(real(argv), **kw)
        env = kw.pop("env", None)
        return tree.started(real(argv), subprocess.Popen, env, **kw)
    return popen


def link_folder(link, to):
    """-> `link`, made a link to the folder `to`, as a macos temp folder is
    reached through /var -> /private/var."""
    try:
        Path(link).symlink_to(to, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
        # windows makes a symlink only with a privilege; a junction is a link
        # to a folder that realpath follows the same way
        import _winapi

        _winapi.CreateJunction(str(to), str(link))
    return Path(link)


def link_file(link, to):
    """-> `link`, made a link to the file `to`. windows makes one only with a
    privilege and has no junction to a file, so the test is skipped there
    without it."""
    try:
        Path(link).symlink_to(to)
    except OSError:
        if sys.platform != "win32":
            raise
        pytest.skip("windows makes a link to a file only with a privilege")
    return Path(link)


def only_slashes(monkeypatch, module):
    """`module` joins paths as linux and macos do, on windows too: a backslash
    in what is joined is a character of a name, no separator."""
    class Slashes(type(Path())):
        def __truediv__(self, said):
            return super().__truediv__(
                said.replace("\\", "%5C") if isinstance(said, str) else said)

    monkeypatch.setattr(module, "Path", Slashes)


@contextlib.contextmanager
def socket_file(path):
    """a socket kept as the file `path`, which no reader can open, while the
    block runs. the test is skipped where python has no such socket."""
    if not hasattr(socket, "AF_UNIX"):
        pytest.skip("needs a socket kept as a file")
    held, here = socket.socket(socket.AF_UNIX), os.getcwd()
    try:
        # a socket's path has 104 bytes at most on macos, 108 on linux, and a
        # test's folder may be longer: bound by its name alone
        os.chdir(str(Path(path).parent))
        try:
            held.bind(Path(path).name)
        finally:
            os.chdir(here)
        yield
    finally:
        held.close()


LOCALE = "cp1252"


def as_the_locale_would(kw):
    """-> (encoding, errors) a text-mode call ends up with when it names none.

    what a Windows machine set to cp1252 does, made deterministic: changing the
    real locale from inside a test is not something a test can do.
    """
    return kw.get("encoding") or LOCALE, kw.get("errors") or "strict"


class FakeCli(object):
    """stands in for `subprocess.run` behind the cli provider.

    it answers with bytes, the way a real process does, and turns them into
    text the way subprocess would on a cp1252 machine. so a call that does not
    name its encoding gets what that machine would give it.
    """

    VERSION = (0, b"2.1.296 (Claude Code)\n", b"")
    LOGGED_IN = (0, b'{"loggedIn": true, "authMethod": "claude.ai"}\n', b"")

    def __init__(self, *answers):
        self.answers = list(answers) or [(0, b"ok", b"")]
        self.calls = []
        self.asides = []
        self.aside_kw = []
        self.version = self.VERSION
        self.auth = self.logged_in

    @classmethod
    def logged_in(cls, kw):
        """what `claude auth status --json` prints: `api_key` when the call's
        environment holds a key, which the cli uses ahead of its login."""
        if "ANTHROPIC_API_KEY" in (kw.get("env") or {}):
            return (0, b'{"loggedIn": true, "authMethod": "api_key"}\n', b"")
        return cls.LOGGED_IN

    def run(self, argv, **kw):
        text = kw.get("text") or kw.get("encoding")
        enc, errors = as_the_locale_would(kw)
        auth = self.auth(kw) if callable(self.auth) else self.auth
        aside = {("--version",): self.version,
                 ("auth", "status"): auth}.get(tuple(argv[1:3]))
        if aside is not None:
            self.asides.append(list(argv))
            self.aside_kw.append(kw)
            code, out, err = aside
            if text:
                out, err = out.decode(enc, errors), err.decode(enc, errors)
            return types.SimpleNamespace(returncode=code, stdout=out,
                                         stderr=err)
        sent = kw.get("input")
        if text and sent is not None:
            sent = sent.encode(enc, errors)
        self.calls.append({"argv": list(argv), "stdin": sent, "kw": kw})
        code, out, err = self.answers.pop(0) if len(self.answers) > 1 \
            else self.answers[0]
        if isinstance(code, BaseException):
            raise code
        if text:
            out = out.decode(enc, errors).replace("\r\n", "\n")
            err = err.decode(enc, errors).replace("\r\n", "\n")
        return types.SimpleNamespace(returncode=code, stdout=out, stderr=err)

    def install(self, monkeypatch):
        monkeypatch.setattr(cli_provider, "subprocess", types.SimpleNamespace(
            run=self.run, TimeoutExpired=subprocess.TimeoutExpired))
        monkeypatch.setattr(cli_provider, "call", answering(self.run))
        return self


@pytest.fixture
def fake_cli(monkeypatch):
    """-> a function taking (exit code, stdout bytes, stderr bytes) answers,
    in order, and putting a FakeCli behind the cli provider."""
    return lambda *answers: FakeCli(*answers).install(monkeypatch)


@pytest.fixture
def cp1252(monkeypatch):
    """the file and process defaults of a cp1252 machine, for the code that
    reads and writes run files and spawns gate commands."""
    import builtins
    import pathlib

    from agentweft.guardrails.gates import command_gate, redtest_gate
    from agentweft.runner import engine, ending, gating, loop

    real_open = builtins.open

    def local_open(file, mode="r", *a, **kw):
        if "b" not in mode and not a and "encoding" not in kw:
            kw["encoding"] = LOCALE
        return real_open(file, mode, *a, **kw)

    for module in (engine, ending, gating, loop):
        monkeypatch.setattr(module, "open", local_open, raising=False)

    real_read, real_write = pathlib.Path.read_text, pathlib.Path.write_text

    def read_text(self, encoding=None, errors=None, **kw):
        return real_read(self, encoding=encoding or LOCALE, errors=errors, **kw)

    def write_text(self, data, encoding=None, errors=None, **kw):
        return real_write(self, data, encoding=encoding or LOCALE, errors=errors,
                          **kw)

    monkeypatch.setattr(pathlib.Path, "read_text", read_text)
    monkeypatch.setattr(pathlib.Path, "write_text", write_text)

    real_run = subprocess.run

    def local_run(argv, **kw):
        if kw.get("text") and not kw.get("encoding"):
            kw["encoding"] = LOCALE
        return real_run(argv, **kw)

    for module in (command_gate, redtest_gate):
        monkeypatch.setattr(module, "subprocess", types.SimpleNamespace(
            run=local_run, TimeoutExpired=subprocess.TimeoutExpired))
    return LOCALE


@pytest.fixture(autouse=True)
def not_a_leg_of_its_own():
    """the test process runs legs in itself, but it is never one: it owns no
    process tree, so no sweep or deadline of a leg can end it."""
    from agentweft.runner import stopping, tree

    # set outright, not through monkeypatch: a test that calls
    # monkeypatch.undo() midway would otherwise turn it back on in the
    # pytest worker, which would then own a kill-on-close job of its own
    tree.ON = False
    yield
    tree.ON = False
    if hasattr(stopping, "STOP"):
        stopping.STOP.clear()


@pytest.fixture(autouse=True)
def runs_and_state_of_its_own(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    # a value one test's key file handed would be redacted in the next test
    monkeypatch.setattr(redact, "HANDED", set(), raising=False)
    monkeypatch.setattr(redact, "WRITTEN", {}, raising=False)
    # nor the key file the machine's own environment names, nor the
    # operator's own connectors file
    monkeypatch.delenv("AGENTWEFT_KEY_FILE", raising=False)
    monkeypatch.delenv("AGENTWEFT_CONNECTORS", raising=False)
    monkeypatch.setattr(settings, "OPERATOR_HOME",
                        [tmp_path / "operator-config"])
    monkeypatch.setattr(settings, "PLACE_ENV", {}, raising=False)
    monkeypatch.setattr(settings, "STARTED_IN_PLACE", None, raising=False)
    # a run made in this process keeps its project's spec list there
    monkeypatch.setattr(snapshot, "project_globs", None)
    monkeypatch.setattr(snapshot, "suite_config", None, raising=False)
    # a leg keeps the gates' python for its process, and this process runs
    # one test's legs after another's, each in an environment of its own
    from agentweft.guardrails.gates import interpreter
    from agentweft.runner import begin, door

    monkeypatch.setattr(interpreter, "KEPT", {})
    monkeypatch.setattr(begin, "PYTEST_STARTS", set())
    # nor the legs one test started, which may be stand-ins with no poll
    monkeypatch.setattr(door, "STARTED", [])


@pytest.fixture
def operator_home_for_legs(monkeypatch):
    """a leg started as a process of its own reads the test's operator
    folder, its connectors file and settings included, never the machine's:
    the patch above holds in this process only."""
    monkeypatch.setenv(settings.HOME, str(settings.operator_home()))
    monkeypatch.delenv("AGENTWEFT_CONNECTORS", raising=False)

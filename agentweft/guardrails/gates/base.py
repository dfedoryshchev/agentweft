"""a check that is a program, not a prompt.

a gate takes the text a step produced and says pass or fail and why. the flow
lists the ones it wants. nothing here knows what a model is.
"""
import contextlib
import locale
import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path

from agentweft.guardrails import testlog
# the provider credentials the run may hold: a gate runs the project's
# commands and tests a model wrote, and neither is handed them
from agentweft.guardrails.owngit import (CREDENTIAL_PREFIXES,  # noqa: F401
                                         CREDENTIALS, SECRET_WORDS,
                                         secret_shaped)

CSI = re.compile("\x1b\\[[0-?]*[ -/]*[@-~]")


def plain(data):
    """-> what a tool printed, `data` as bytes (or text), as plain text:
    each line utf-8 when it decodes as utf-8, else the locale's code page,
    the way a python child writes to a pipe; every line end read as one
    newline; no control sequence. "" for None."""
    if data is None:
        return ""
    if isinstance(data, bytes):
        data = "\n".join(decoded(line) for line in data.split(b"\n"))
    return CSI.sub("", data.replace("\r\n", "\n").replace("\r", "\n"))


def decoded(line):
    try:
        return line.decode("utf-8")
    except UnicodeDecodeError:
        return line.decode(locale.getpreferredencoding(False) or "utf-8",
                           errors="replace")


REAL_RUN = subprocess.run


def captured(argv, run=None, floor=False, **how):
    """-> the finished process of `argv` with its stdout and stderr as plain
    text (`plain`): what the child is handed, its environment included, is
    left as the caller gave it. `run` is the caller's own `subprocess.run`,
    so whatever stands in for that module's processes sees this one too.
    raises as `subprocess.run` does.

    the real one is not called: the command starts through `tree.run`, so a
    timeout ends every process it started (a test runner's workers too), and
    a leg asked to stop ends it at once. a bare python first word starts
    the interpreter `interpreter.started` names for it, by its full path,
    so the operating system searches nothing (raises its NoInterpreter, a
    FileNotFoundError, when none is named). a run of named tests is held to
    no floor on the coverage of the whole suite (`unfloored`), but where
    `floor` says that the command is the flow's own, whose exit it wants."""
    env = None if floor else unfloored(argv, how.get("cwd"), how.get("env"))
    if env is not None:
        how["env"] = env
    if run is not None and run is not REAL_RUN:
        r = run(argv, capture_output=True, **how)
        r.stdout, r.stderr = plain(r.stdout), plain(r.stderr)
        return r
    from agentweft.runner import tree

    from .interpreter import started

    timeout = how.pop("timeout", None)
    unknown = set(how) - {"cwd", "env"}
    if unknown:
        raise TypeError("captured takes cwd, env and timeout, not "
                        + ", ".join(sorted(unknown)))
    ran = tree.run(started(argv), cwd=how.get("cwd"), env=how.get("env"),
                   timeout=timeout, raw=True)
    if ran.timed_out:
        raise subprocess.TimeoutExpired(argv, timeout, plain(ran.stdout),
                                        plain(ran.stderr))
    return subprocess.CompletedProcess(argv, ran.returncode, plain(ran.stdout),
                                       plain(ran.stderr))


def not_found(program, e):
    """-> "not on PATH: <program>", with the cause when no interpreter was
    named for a bare python (`interpreter.NoInterpreter`)."""
    from .interpreter import NoInterpreter

    said = "not on PATH: " + str(program)
    return said + " (" + e.cause + ")" if isinstance(e, NoInterpreter) \
        else said


def credentials():
    """-> every name the run may hold a provider credential under, upper
    case: the api provider's key, the secrets a cloud route logs in with,
    codex's and openai's keys, the name of a connector's key file, and the
    names the operator lists for the model steps (`OPERATOR_ENV`) that are
    shaped as a secret (`secret_shaped`); a listed name that only says where
    a login, a region, a proxy or a program is (a route's names, the names
    every process gets) stays."""
    from agentweft.providers import cli_provider, codex_cli, connectors

    where = set(cli_provider.ROUTE_NAMES) | set(cli_provider.BASE)
    listed = {n for n in cli_provider.operator_listed()
              if secret_shaped(n) and n not in where}
    return set(CREDENTIALS) | set(cli_provider.ROUTE_SECRETS) \
        | {codex_cli.KEY_VAR, "OPENAI_API_KEY", "CODEX_ACCESS_TOKEN",
           connectors.key_var().upper()} | listed


def stripped(env=None):
    """-> `env` (or this process's) without the provider credentials."""
    gone = credentials()
    return {k: v for k, v in (os.environ if env is None else env).items()
            if k.upper() not in gone
            and not k.upper().startswith(CREDENTIAL_PREFIXES)}


@contextlib.contextmanager
def fresh_python(env=None, where=None):
    """-> the environment a gate runs the project's tests in: `env` (or this
    process's) without the provider credentials, plus the names the place's
    `.env` set that its project.yml declares under `env:`
    (`settings.PLACE_ENV`), with python neither writing bytecode nor reading
    any left by an earlier run, and PYTEST_ADDOPTS holding no option that
    runs no test (`runs_something`). with `where`, the folder the tests run
    in, a pytest config there whose addopts hold such an option has them
    overridden by the rest of its addopts (`place_addopts`)."""
    from agentweft.runner import settings, tree

    with tempfile.TemporaryDirectory(prefix="agentweft-pyc-",
                                     dir=tree.scratch()) as empty:
        out = stripped(env)
        out.update(settings.PLACE_ENV)
        # a .pyc is trusted on source mtime in whole seconds plus size, so a
        # same-size edit within the second would run the old code
        out.update(PYTHONDONTWRITEBYTECODE="1", PYTHONPYCACHEPREFIX=empty)
        addopts = runs_something(out.get("PYTEST_ADDOPTS"))
        placed = place_addopts(where) if where is not None else None
        if placed is not None:
            kept = runs_something(placed)
            if kept != placed:
                addopts = shlex.join(["-o", "addopts=" + kept]) + (
                    " " + addopts if addopts else "")
        if addopts:
            out["PYTEST_ADDOPTS"] = addopts
        else:
            out.pop("PYTEST_ADDOPTS", None)
        yield out


# pytest options that end a run having run no test, with exit 0
RUNS_NOTHING = ("--co", "--collect-only", "--collectonly", "--setup-plan",
                "--setup-only", "--fixtures", "--fixtures-per-test",
                "--markers", "--version", "-V", "--help", "-h", "--cache-show")
# the files pytest reads its config from in a folder, in the order it takes
# the first, each with the section that makes it one
PYTEST_CONFIGS = (("pytest.ini", "pytest"), (".pytest.ini", "pytest"),
                  ("pyproject.toml", None), ("tox.ini", "pytest"),
                  ("setup.cfg", "tool:pytest"))


def place_addopts(where):
    """-> the addopts of the pytest config in the folder `where`, as one
    line, the first config pytest would take there; None for no config or
    none it could read."""
    import configparser

    for name, section in PYTEST_CONFIGS:
        path = os.path.join(str(where), name)
        if not os.path.isfile(path):
            continue
        if section is None:
            said = toml_addopts(path)
            if said is False:
                continue
            return said
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read(path, encoding="utf-8")
        except (configparser.Error, OSError, UnicodeDecodeError):
            return None
        if not parser.has_section(section):
            if name.startswith(("pytest", ".pytest")):
                return None
            continue
        return " ".join(parser.get(section, "addopts", fallback="").split())
    return None


def toml_addopts(path):
    """-> a pyproject.toml's pytest addopts as one line, False when it
    holds no pytest section, None when it cannot be read."""
    try:
        import tomllib
    except ImportError:
        try:
            import tomli as tomllib
        except ImportError:
            return None
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, ValueError):
        return None
    tool = data.get("tool") if isinstance(data, dict) else None
    pytest = tool.get("pytest") if isinstance(tool, dict) else None
    if not isinstance(pytest, dict):
        return False
    opts = pytest.get("ini_options", pytest)
    said = opts.get("addopts", "") if isinstance(opts, dict) else ""
    if isinstance(said, list):
        return shlex.join(str(w) for w in said)
    return said if isinstance(said, str) else None


# pytest's options whose value, a word of its own, may be a file and is no
# test asked for
VALUED = ("--ignore", "--ignore-glob", "--deselect", "-k", "-m", "-c", "-p")


def names_tests(argv):
    """whether `argv` starts pytest on named test files or ids, not on the
    whole suite or a folder of it."""
    from agentweft.guardrails.starttests import pytest_at

    at = pytest_at(argv)
    if at is None:
        return False
    words = [str(w) for w in argv[at:]]
    return any(not w.startswith("-") and before not in VALUED
               and w.partition("::")[0].endswith(".py")
               for before, w in zip(words, words[1:]))


def unfloored(argv, cwd, env):
    """-> `env` for a command started in `cwd`: as it is, but where `argv`
    runs named tests and the place's addopts, or the ones in `env`, measure
    coverage with pytest-cov. it ends a run under the project's floor with
    the exit of a failed test, and one test alone never covers what the
    suite does: a green one would read as red, and a red one prove nothing.
    so the floor is off there, the way pytest-cov's own option says it."""
    if not names_tests(argv):
        return env
    out = dict(os.environ if env is None else env)
    said = out.get("PYTEST_ADDOPTS") or ""
    placed = None
    here = os.path.abspath(cwd or ".")
    for folder in [here] + [str(p) for p in Path(here).parents]:
        placed = place_addopts(folder)
        if placed is not None or os.path.exists(os.path.join(folder, ".git")):
            break
    if not re.search(r"(?:^|\s)[\"']?--cov(?=[=\s\"']|$)",
                     said + " " + (placed or "")):
        return env
    out["PYTEST_ADDOPTS"] = (said + " --cov-fail-under=0").strip()
    return out


def runs_something(addopts):
    """-> PYTEST_ADDOPTS `addopts` without the options that run no test, so
    a gate's test run cannot pass by running none. a value pytest could not
    split either is kept as it is: pytest refuses it on its own."""
    if not addopts:
        return addopts
    try:
        words = shlex.split(addopts)
    except ValueError:
        return addopts
    kept = [w for w in words if w not in RUNS_NOTHING]
    return addopts if kept == words else shlex.join(kept)


class Result(object):
    """what a gate decided. `gate` is the gate's name, not the gate.

    `unproven` is the lines of a check the step was asked and said it could
    not decide: neither a pass nor a fail, and carried to the record so a
    passing gate never hides them. `tests` is what a gate that ran tests one
    by one saw of each, None for the rest. `skipped` is a pass the run gave a
    gate it did not run, which proves nothing. `broke` is a fail that is the
    gate's own: it could not run, or could not build what it runs on, so it
    says nothing of the step's work. `issue` is what the gate could not do,
    "could not <what>: <why>", whatever it decided: a test run that timed
    out still fails and a replay that had no start still passes, and neither
    checked what it is there to check. `seconds` is how long it took, None
    until the runner times it, and `began` the clock time it started at.
    `named` is the test ids a red-test gate ran in
    place of a whole file the step named, None when it ran what was named.
    `host` is the fault the machine raised starting a process on every red,
    run twice (`hostfault.py`), "" for none: a fail with it is not the
    step's, and the step is not sent back for it. `ran` is False for a pass
    that executed nothing against the step's work by design (a red-test with
    no command takes the step's word, a quote gate given no quote held
    nothing to its source), True for the rest. `failing` is the test ids a
    failed command's own output named red, every one it counted, None when
    it named none or not all of them. `would` is each thing the gate saw
    that would have stopped the run and, observed only, did not change what
    it decided. `needs` is, on a broke result, the path the gate could not
    find or start (a command's program, a quote gate's source), None when it
    names none (`machines`). `files` is what a gate on a declared suite saw
    of each test file, {file: (state, what it said)} (`suitegates.py`), None
    for any other: on a red-test gate, the files it showed red. `ids` is the
    tests a red-test gate ran, one entry each as the command was handed them,
    borrowed from an earlier step or named by this one, [] when it ran none:
    what the red proof, the steps after it and the handoff's command name.
    `reads` is, on a red-test gate, how it read the answer's TEST line and
    how the one reader does (`testline.differs`), None when they agree: kept
    beside the result, which is the first reading's.
    """

    __slots__ = ("gate", "ok", "_detail", "unproven", "tests", "skipped",
                 "broke", "issue", "seconds", "began", "named", "host",
                 "ran", "failing", "would", "needs", "files", "ids", "reads")

    @property
    def detail(self):
        return self._detail

    @detail.setter
    def detail(self, said):
        self._detail = testlog.hidden(said)

    def __init__(self, gate, ok, detail="", unproven=(), tests=None,
                 skipped=False, broke=False, issue=""):
        self.gate = gate
        self.ok = ok
        self.detail = detail
        self.unproven = list(unproven)
        self.tests = tests
        self.skipped = skipped
        self.broke = broke
        self.issue = issue
        self.seconds = None
        self.began = None
        self.named = None
        self.host = ""
        self.ran = True
        self.failing = None
        self.would = ()
        self.needs = None
        self.files = None
        self.ids = []
        self.reads = None

    def __bool__(self):
        return self.ok

    def __repr__(self):
        return ("PASS " if self.ok else "FAIL ") + self.gate + \
            ((" - " + self.detail) if self.detail else "")


class Gate(object):
    name = "gate"
    options = ()
    where = None
    ranking = ""
    earlier = ()
    said_by = ()
    start = None
    order = None
    project = None
    observe = False
    kept = None

    def __init__(self, **opts):
        self.opts = opts

    def run(self, text):
        raise NotImplementedError

    def ok(self, detail="", unproven=()):
        return Result(self.name, True, detail, unproven)

    def fail(self, detail="", unproven=()):
        return Result(self.name, False, detail, unproven)

    def project_called(self):
        """-> what a message calls the project file this gate reads."""
        return self.project.called() if self.project else "project.yml"

    def broke(self, detail):
        """a fail the gate caused, not the step: see Result."""
        return Result(self.name, False, detail, broke=True)

    def could_not(self, ok, detail, issue):
        """a pass or a fail given without doing the job: `issue` says what
        it could not do. see Result."""
        return Result(self.name, ok, detail, issue=issue)

    def observed(self, said):
        """a pass that proves nothing, for `said`, which would have stopped
        the run: a gate that always decides, and lands one reading of its
        own observing first."""
        r = Result(self.name, True, OBSERVED + said, skipped=True)
        r.would = [self.name + ": " + testlog.hidden(said)]
        return r


def machines(r, place):
    """whether a failed result is the machine's alone, so a pass of the step
    cannot change it: it `broke`, and what it `needs` is not a path in the
    place. a program named with no folder is looked up on PATH; a script or
    a source in the place is the step's to put back (it may have deleted or
    moved it), so that result is the step's."""
    if r.ok or not getattr(r, "broke", False):
        return False
    needs = getattr(r, "needs", None)
    if not needs or not place:
        return True
    from agentweft.guardrails.shellwrite import inside

    said = str(needs)
    if not os.path.isabs(said) and not any(s in said for s in ("/", "\\")):
        return True
    try:
        return not inside(said, str(place), str(place))
    except (OSError, ValueError):
        return False


def issue_of(r):
    """-> "<gate> could not <what>: <why>" for a result whose gate could not
    do its job, "" for one that did. a broke flag set after the result was
    made counts, with the detail as the why."""
    said = getattr(r, "issue", "") or ""
    if not said and getattr(r, "broke", False):
        detail = r.detail or "it gave no reason"
        said = detail if detail.startswith("could not ") \
            else "could not run: " + detail
    return testlog.hidden(r.gate + " " + said) if said else ""


MODE = "observe"
# the red proof the run's order is read off these two
ENFORCED = ("red-test", "red-first")
OBSERVED = "observed only, the outcome is not changed for it: "
HOST = ("the machine could not start a process, twice, which is not the"
        " gate's verdict: ")


def mode_said(name, value):
    """-> what is wrong with a gate's `observe:` value in a flow, "" for
    nothing: a yes or a no, and never on a gate the red proof is read
    off."""
    if not isinstance(value, bool):
        return MODE + " should be true or false, not " + repr(value)
    if value and name in ENFORCED:
        return (name + " cannot observe: the run's red proof is read off it,"
                " so it always decides")
    return ""


def observing(gate, r):
    """-> `r`, or, when `gate` runs observing and `r` failed, a pass that
    proves nothing (`skipped`, so no reader counts it as a check that held)
    whose `would` is the gate and what it said: the fail is recorded as what
    would have stopped the run, and the step goes on as if it passed. a
    fault the machine raised starting a process, twice (`host`), is not the
    gate's verdict: it is observed too, kept on `host`, and its `would`
    says it was the machine's (HOST)."""
    if r.ok or not getattr(gate, "observe", False):
        return r
    said = r.detail or issue_of(r) or "it gave no reason"
    out = Result(r.gate, True, OBSERVED + said, unproven=r.unproven,
                 skipped=True, issue=r.issue)
    out.seconds, out.began, out.host = r.seconds, r.began, r.host
    out.would = [r.gate + ": " + (HOST if r.host else "") + said]
    return out


registry = {}


def register(cls):
    registry[cls.name] = cls
    return cls


def build(config, where=None, ranking="", earlier=(), start=None, order=None,
          said_by=(), project=None, kept=None):
    """{"gate": "regex", ...} -> a Gate. unknown names are an error, not a skip.

    the argument was called `spec`, which in this repo means a FlowSpec. it is
    a dict of gate options and nothing to do with a spec. `where` is the
    directory the run works in, for the gates that run something there.
    `ranking` is the risk map the run's `context:` block brought back, "" when
    there is none, for the gates that pick what to run by it. `earlier` is
    what the run's other steps answered in this process, oldest first, for a
    gate that can take something a step before this one already said.
    `start` is the run's snapshot of the place as it started
    (`guardrails/snapshot.py`), for a gate that compares against it, and
    `order` the red proof the run holds (`guardrails/redorder.py`).
    `said_by` is the same answers as (role, text), for a gate that takes a
    line only from a step of a given role. `project` is the project.yml the
    run held as it started (`orchestrate/project.py`), for a gate that reads
    one; None reads the file now. `kept` is the run's keeper of the test
    runs a gate reads (`testlog.Kept`), None to keep none.

    a gate given `observe: true` runs observing: the runner reads what it
    said through `observing`, after any pass the runner gives a fail in its
    place (`runner/gating.py`), so only a fail that would stop the run is
    observed.
    """
    name = config.get("gate")
    if name not in registry:
        raise ValueError("unknown gate: " + str(name) + ". there is: "
                         + ", ".join(sorted(registry)))
    opts = dict(config)
    opts.pop("gate")
    observe = opts.pop(MODE, False)
    wrong = mode_said(name, observe)
    if wrong:
        raise ValueError("gate " + name + ": " + wrong)
    g = registry[name](**opts)
    g.observe = observe
    g.where = where
    g.ranking = ranking or ""
    g.earlier = list(earlier or ())
    g.said_by = list(said_by or ())
    g.start = start
    g.order = order
    g.project = project
    g.kept = kept
    return g

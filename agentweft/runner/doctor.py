"""`agentweft doctor` (also `check`): whether this machine can run a flow,
checked without a model call and without spending anything.

it finds the flows itself: the folder `--flows` names, else the flows that
ship beside this install, then a `flows` folder where it is started. each
call of each flow is checked on the route a run of it would take
(`selection.routes`), once per distinct provider. then the Claude Code a
session drives runs from (its version against what MCP tasks and their
dialogs need), whether an Elicitation hook could answer a run's dialog with
no person, and which python the gates start (`gates/interpreter.py`) and
whether it can start pytest: read from the environment doctor runs in,
which a run a session starts may not share (the run records its own). a
connector's tiers get a line each, the price table named once; a gateway or
local `base_url` gets a bare TCP connect, nothing sent on it. a tier is said
once per connector, and a route refused for one cause in several flows once,
naming them. each line is short, and the text ends pointing at the first
FAIL line, else at `show <flow> --resolved`; `--json` prints the same checks
for a program.
"""
import json
import os
import re
import shutil
import socket
import sys
import textwrap
from pathlib import Path

from . import prompts, state

OK, WARN, FAIL = "ok", "warn", "FAIL"
WIDTH = 78
# MCP tasks need 2.1.304, answering a task's dialog later 2.1.324, tasks
# where feature flags are not fetched 2.1.317
FLOOR = (2, 1, 324)
VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")


class Line(object):
    __slots__ = ("level", "what", "detail")

    def __init__(self, level, what, detail):
        self.level, self.what, self.detail = level, what, detail

    def text(self):
        head = self.level.ljust(5) + self.what
        # a path or a command is never cut, so it can be copied as printed
        rest = textwrap.wrap(self.detail, WIDTH - 7, break_long_words=False,
                             break_on_hyphens=False) if self.detail else []
        return "\n".join([head] + ["       " + r for r in rest])

    def data(self):
        return {"level": self.level, "what": self.what,
                "detail": self.detail}


def shipped():
    """-> the flows folder beside this install: a clone's `flows/`, which an
    editable install keeps; a plain `pip install .` carries none."""
    return (state.HERE.parent / "flows").resolve()


def roots(argv):
    """-> the flow folders a flow is looked for in, in order, the one finder
    of the flow CLI, `size` and doctor: the one `--flows` names, else the
    folder the run reads by default (a `flows` folder where agentweft
    started), the one `run_start` reads (the operator's `mcp: flows_root:`,
    else the shipped one) and the shipped one, each that exists, once."""
    if "--flows" in argv and argv.index("--flows") + 1 < len(argv):
        return [Path(argv[argv.index("--flows") + 1])]
    from agentweft.mcp import server

    out, named = [], [Path(prompts.FLOW_ROOT[0])]
    try:
        named.append(server.flows_root())
    except ValueError:
        pass
    for p in named + [shipped()]:
        if p.is_dir() and p.resolve() not in [o.resolve() for o in out]:
            out.append(p)
    return out


def root_of(flow, argv):
    """-> the first of `roots` that holds `flow`, None when none does."""
    return next((r for r in roots(argv) if flow in flows_in(r)), None)


def started_root_of(flow, argv):
    """-> the folder `flow` is read from for a run a session starts: the
    one `run_start` reads (the operator's `mcp: flows_root:`, else the
    shipped one) when it holds `flow`, so a project's own copy of that name
    never stands in for it; else `root_of`. the one --flows names, when
    given."""
    if "--flows" not in argv:
        from agentweft.mcp import server

        try:
            root = server.flows_root()
        except ValueError:
            root = None
        if root is not None and flow in flows_in(root):
            return root
    return root_of(flow, argv)


def flows_in(root):
    return sorted(p.name for p in Path(root).iterdir()
                  if p.is_dir() and not p.name.startswith("_")
                  and (p / "flow.yaml").is_file()) if Path(root).is_dir() \
        else []


def reserved(name):
    from .cli import reserved as kept

    return kept(name)


def claude_cmd(environ=None, platform=None, which=shutil.which):
    """-> the Claude Code program to start, as a list. on Windows a `.bat`
    or `.cmd` is refused: cmd.exe parses the arguments again, and an empty
    `--tools ""` or a path with a space would arrive changed."""
    environ = os.environ if environ is None else environ
    platform = platform or sys.platform
    named = (environ.get("AGENTWEFT_CLAUDE") or "").strip()
    if platform == "win32":
        found = named or which("claude.exe")
        if not found:
            home = environ.get("USERPROFILE") or ""
            local = Path(home) / ".local" / "bin" / "claude.exe"
            found = str(local) if home and local.is_file() else None
        if not found:
            raise ValueError("claude.exe was not found on PATH; set"
                             " AGENTWEFT_CLAUDE to its full path")
        if Path(found).suffix.lower() in (".bat", ".cmd"):
            raise ValueError(found + " is a .bat or .cmd wrapper, which"
                             " parses the arguments again; set"
                             " AGENTWEFT_CLAUDE to claude.exe itself")
        return [found]
    found = named or which("claude")
    if not found:
        raise ValueError("claude was not found on PATH; set AGENTWEFT_CLAUDE"
                         " to its full path")
    return [found]


def version_of(cmd):
    """-> the version Claude Code reports, as text, None when it cannot be
    read."""
    from . import tree

    try:
        r = tree.run(list(cmd) + ["--version"], timeout=60)
    except OSError:
        return None
    m = VERSION.search(r.stdout or "")
    return m.group(0) if m and r.returncode == 0 and not r.timed_out \
        else None


def front_door():
    """-> the Line for the Claude Code a session drives runs from."""
    floor = ".".join(str(n) for n in FLOOR)
    try:
        cmd = claude_cmd()
    except ValueError as e:
        return Line(WARN, "claude code", str(e) + "; a session drives runs"
                    " over MCP from Claude Code " + floor + " or later")
    version = version_of(cmd)
    if version is None:
        return Line(WARN, "claude code", cmd[0] + " did not say its version;"
                    " MCP tasks and their dialogs need " + floor
                    + " or later")
    have = tuple(int(n) for n in VERSION.search(version).groups())
    if have < FLOOR:
        return Line(WARN, "claude code", version + " is older than " + floor
                    + ", which MCP tasks and their dialogs need: update it,"
                    " or drive runs from a terminal")
    return Line(OK, "claude code", version + " (MCP tasks need " + floor
                + ")")


def dialogs():
    """-> the Line for whether a hook could answer a run's dialog."""
    from agentweft.mcp import hooked

    held = hooked.in_folder(".")
    if held:
        return Line(WARN, "dialogs", ", ".join(held) + ": "
                    + hooked.refused())
    if hooked.dialog_hooked():
        return Line(WARN, "dialogs", "an Elicitation hook in Claude Code's"
                    " user settings, or in an installed plugin they enable,"
                    " could answer a run's dialog with no person; such an"
                    " answer is recorded"
                    " as operator:dialog-hooked. managed settings are not"
                    " read")
    return Line(OK, "dialogs", "no Elicitation hook in Claude Code's user"
                " settings could answer a run's dialog (managed settings are"
                " not read)")


def connectors_line():
    from agentweft.providers import connectors

    try:
        path = connectors.operator_path()
        connectors.operator()
    except ValueError as e:
        return Line(FAIL, "connectors", str(e))
    if path is None:
        return Line(OK, "connectors", "no connectors file ("
                    + connectors.file_named() + "): " + connectors.DEFAULT
                    + " serves every call. agentweft init writes one")
    return Line(OK, "connectors", str(path))


class Refused(object):
    """a route of a flow that cannot be built (FAIL), or one served below
    the tier its shipped default asks (WARN): why, and the steps."""

    __slots__ = ("text", "sids", "level")

    def __init__(self, text, sids, level=FAIL):
        self.text, self.sids, self.level = text, sids, level


def routes_of(name):
    """-> what a run of flow `name` would ask, from the folder
    prompts.FLOW_ROOT names: a FAIL Line when the flow does not load, a
    Refused per cause, then (provider, tier) for each step it can build."""
    from agentweft.providers import route as routing

    from . import selection
    from .config import config

    try:
        spec = config(name)
    except Exception as e:
        return [Line(FAIL, name, "does not load: " + str(e)[:160])]
    routes, bad = selection.routes(spec)
    if not routes:
        return [Line(FAIL, name, "; ".join(bad))]
    out, refused, fell = [], {}, {}
    for sid, r in routes.items():
        try:
            p = routing.construct(r)
        except ValueError as e:
            refused.setdefault(str(e), []).append(sid)
            continue
        if r.tier and routing.FELL in (r.tier_from or ""):
            fell.setdefault("runs on " + r.tier + " (" + str(r.model)
                            + "), " + r.tier_from, []).append(sid)
        out.append((p, r.tier or ""))
    return ([Refused(text, sids) for text, sids in refused.items()]
            + [Refused(text, sids, WARN) for text, sids in fell.items()]
            + out)


def tier_texts(p):
    """-> the tier lines of `p`'s own check, as its detail words them."""
    from agentweft.providers import preflight

    return [l.text if l.level == preflight.OK else l.level + ": " + l.text
            for l in preflight.tiers(p)]


def prices_named():
    """-> the price table in force as its tier lines name it, "" when it
    cannot be read (each tier line then says so)."""
    from agentweft.guardrails import prices

    try:
        return prices.load().named
    except (OSError, ValueError):
        return ""


def tier_lines(p, named):
    """-> one Line per tier `p`'s connector maps, the price table's name
    left out (`provider_lines` says it once)."""
    from agentweft.providers import preflight

    level = {preflight.OK: OK, preflight.NOTICE: WARN}
    out = []
    for l in preflight.tiers(p):
        word, _, rest = l.text.partition(" ")
        if word not in ("light", "standard", "strong", "frontier"):
            out.append(Line(level.get(l.level, FAIL), p.connector + " tiers",
                            l.text))
            continue
        if named:
            rest = rest.replace(" (" + named + ")", "")
        out.append(Line(level.get(l.level, FAIL),
                        p.connector + " tier " + word, rest))
    return out


REACH_TIMEOUT = 3


def reach(p):
    """-> the Line for whether the host and port of `p`'s gateway or local
    `base_url` take a TCP connect: nothing is sent on it, so no model call
    and no credential; None for any other endpoint."""
    from urllib.parse import urlsplit

    point = p.endpoint or {}
    if point.get("kind") not in ("gateway", "local"):
        return None
    parts = urlsplit(point.get("base_url") or "")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    where = str(parts.hostname) + ":" + str(port)
    try:
        conn = socket.create_connection((parts.hostname, port),
                                        timeout=REACH_TIMEOUT)
    except OSError as e:
        return Line(WARN, p.connector + " reach", where + " did not take a"
                    " TCP connect (" + (e.strerror or type(e).__name__)
                    + "): a run on it fails until it does")
    conn.close()
    return Line(OK, p.connector + " reach", where + " takes a TCP connect"
                " (nothing sent: no model call, no credential)")


def refused_lines(out, refusals, name, got):
    """files the Refused `got` of flow `name`: one Line per cause and level
    across the flows, at the place it was first met, its steps and its flows
    gathered on it (`said_refused` words it)."""
    held = refusals.get((got.level, got.text))
    if held is None:
        line = Line(got.level, name, "")
        refusals[(got.level, got.text)] = (line, list(got.sids), [name])
        out.append(line)
        return
    held[1].extend(s for s in got.sids if s not in held[1])
    if name not in held[2]:
        held[2].append(name)


def said_refused(refusals):
    for (_, text), (line, sids, flows) in refusals.items():
        line.what = flows[0] if len(flows) == 1 else (str(len(flows))
                                                      + " flows")
        line.detail = ", ".join(sids) + ": " + text + (
            "" if len(flows) == 1 else ("; it stops " if line.level == FAIL
                                        else "; in ") + ", ".join(flows))


def tier_failed(out, p, tier, detail):
    """a provider of a connector already said, for `tier`, whose own check
    fails: the tier's line says it, one line per tier."""
    what = p.connector + " tier " + (tier or "untiered")
    line = next((l for l in out if l.what == what), None)
    if line is None:
        out.append(Line(FAIL, what, detail))
        return
    line.level = FAIL
    line.detail = line.detail + "; " + detail


def provider_lines(names):
    """-> one Line per distinct provider the flows `names` would ask (a
    connector once, whatever tier its steps ask), then one per tier its
    connector maps, and the price table named once; a gateway or local
    endpoint's reach once per host and port. a route refused for the same
    cause in several flows is one line naming them."""
    seen, told, reached, out = set(), {}, set(), []
    named, source = prices_named(), []
    refusals = {}
    for name in names:
        for got in routes_of(name):
            if isinstance(got, Line):
                out.append(got)
                continue
            if isinstance(got, Refused):
                refused_lines(out, refusals, name, got)
                continue
            p, tier = got
            key = (p.name, str(p.connector), str(p.auth), str(p.key_file),
                   str(sorted(p.opts.items())))
            if key in seen:
                continue
            seen.add(key)
            if p.connector and key[:4] in told:
                ok, detail = p.check()
                if not ok:
                    tier_failed(out, p, tier, detail)
                continue
            ok, detail = p.check()
            for text in tier_texts(p):
                detail = detail.replace(", " + text, "", 1)
            said = told.setdefault(key[:4], set())
            rows = [l for l in (tier_lines(p, named) if p.connector else [])
                    if l.what + l.detail not in said]
            said.update(l.what + l.detail for l in rows)
            cited = named and " (" + named + ")" in detail
            if named:
                detail = detail.replace(" (" + named + ")", "")
            if (rows or cited) and named and not source:
                source.append(named)
                detail = detail + ", prices from " + named
            what = (p.connector + " (" + p.name + ", " + p.auth + ")"
                    if p.connector else p.name + (" " + tier if tier else ""))
            out.append(Line(OK if ok else FAIL, what, detail))
            out.extend(rows)
            line = reach(p)
            if line is not None and line.detail not in reached:
                reached.add(line.detail)
                out.append(line)
    said_refused(refusals)
    return out


def commands_of(gate):
    """-> every command list a gate's options hold (`command`, and a
    `cold:` block's)."""
    if not isinstance(gate, dict):
        return []
    out = [gate.get("command")]
    if isinstance(gate.get("cold"), dict):
        out.append(gate["cold"].get("command"))
    return [c for c in out if isinstance(c, list) and c
            and all(isinstance(a, str) for a in c)]


def pythons_of(spec, runs=None):
    """-> [(first word, whether it starts pytest)] for each interpreter a
    gate of `spec` starts: a bare python the gates resolve
    (`interpreter.taken`), or any first word of `<it> -m pytest ...`; in the
    order first met. `runs(step, gate)`, when given, says which gates the
    run can start; the others are passed over."""
    from agentweft.guardrails.gates import interpreter

    out = {}
    for s in spec.steps:
        for g in s.get("gates") or ():
            if runs is not None and not runs(s, g):
                continue
            for argv in commands_of(g):
                pytest = argv[1:3] == ["-m", "pytest"]
                if pytest or interpreter.taken(argv[0]):
                    out[argv[0]] = out.get(argv[0], False) or pytest
    return list(out.items())


def gate_pythons(names):
    """-> `pythons_of` over the flows `names`, each first word once."""
    from .config import config

    out = {}
    for name in names:
        try:
            spec = config(name)
        except Exception:
            continue
        for python, pytest in pythons_of(spec):
            out[python] = out.get(python, False) or pytest
    return list(out.items())


def python_found(python, environ=None):
    """-> (the Found a gate's `python` starts, None for a first word the
    gates start as written; why there is none, "" when there is one)."""
    from agentweft.guardrails.gates import interpreter

    try:
        return interpreter.found(python, environ), ""
    except interpreter.NoInterpreter as e:
        return None, str(e)


AS_WRITTEN = ("started as written, by the operating system's own search,"
              " which doctor does not repeat")


def pytest_version(exe):
    """-> the finished `<exe> -m pytest --version`, run in an empty folder
    of its own, in the environment the gates run tests in (`fresh_python`,
    so no provider credential). `-m` puts the folder it starts in first on
    sys.path, so in the project a pytest.py there would be what runs."""
    import subprocess
    import tempfile

    from agentweft.guardrails.gates.base import fresh_python

    with tempfile.TemporaryDirectory(prefix="agentweft-probe-") as empty, \
            fresh_python() as env:
        return subprocess.run([exe, "-m", "pytest", "--version"], cwd=empty,
                              env=env, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=60)


def pytest_said(python, resolved=None):
    """-> (ok, what to say) of whether `python`, as the gates start it,
    can start pytest (`pytest_version`): a local process, no model and no
    spend. a bare python is the interpreter the gates resolve for it
    (`interpreter.found`, or `resolved`), said with how it was found; a
    full path is started as written; any other first word is never looked
    up or started here: (None, AS_WRITTEN)."""
    import subprocess

    from agentweft.guardrails.gates import interpreter

    if interpreter.taken(python) is not None:
        if resolved is None:
            resolved, why = python_found(python)
            if why:
                return False, why
        exe, how = resolved.path, resolved.said()
    elif interpreter.absolute(python, interpreter.on_windows()):
        exe = how = python
    else:
        return None, AS_WRITTEN
    try:
        r = pytest_version(exe)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, "could not start " + exe + ": " + str(e)
    said = [l for l in (r.stdout + "\n" + r.stderr).splitlines() if l.strip()]
    if r.returncode != 0:
        return False, (exe + " cannot start pytest, so every gate that runs"
                       " the tests is red: pip install pytest into it ("
                       + (said[-1].strip() if said else "exit "
                          + str(r.returncode)) + ")")
    return True, (said[0].strip() if said else "pytest") + " (" + how + ")"


def python_lines(python, pytest, pythons):
    """-> the gates Lines for one interpreter the gates start: whether
    pytest starts on it (`-m pytest` gates), else which file it is; a warn
    line per note the resolver kept. each Found is added to `pythons`."""
    resolved, why = python_found(python)
    what = python + (" -m pytest" if pytest else "")
    if why:
        return [Line(FAIL, "gates", what + ": " + why)]
    notes = []
    if resolved is not None:
        if resolved.data() not in pythons:
            pythons.append(resolved.data())
        notes = [Line(WARN, "gates", python + ": " + n)
                 for n in resolved.notes]
    if not pytest:
        return [Line(OK, "gates", what + ": " + resolved.said())] + notes
    ok, detail = pytest_said(python, resolved)
    level = WARN if ok is None else (OK if ok else FAIL)
    return [Line(level, "gates", what + ": " + detail)] + notes


def checked(argv, pythons=None):
    """-> (the Lines, {root: [flow names]}). each interpreter a gate starts
    is added to `pythons` as `interpreter.Found.data` words it."""
    pythons = [] if pythons is None else pythons
    from .engine import load_env

    try:
        load_env()
    except ValueError as e:
        return [Line(FAIL, "settings", str(e))], {}
    out = [connectors_line()]
    found = dict((str(r), flows_in(r)) for r in roots(argv))
    if not any(found.values()):
        where = ", ".join(found) or str(shipped()) + " or ./flows"
        out.append(Line(FAIL, "flows", "none found in " + where + ": name"
                        " a folder of flows with --flows <dir>"))
    was = prompts.FLOW_ROOT[0]
    try:
        for root, names in found.items():
            if not names:
                continue
            prompts.FLOW_ROOT[0] = root
            out.append(Line(OK, "flows", str(len(names)) + " in " + root
                            + ": " + ", ".join(names)))
            kept = [n for n in names if reserved(n)]
            out.extend(Line(FAIL, n, reserved(n)) for n in kept)
            names = [n for n in names if n not in kept]
            out.extend(provider_lines(names))
            for python, pytest in gate_pythons(names):
                out.extend(python_lines(python, pytest, pythons))
    finally:
        prompts.FLOW_ROOT[0] = was
    out.append(front_door())
    out.append(dialogs())
    return out, found


def cmd_doctor():
    """agentweft doctor [--flows <dir>] [--json]"""
    pythons = []
    lines, found = checked(sys.argv, pythons)
    failed = any(l.level == FAIL for l in lines)
    if "--json" in sys.argv:
        print(json.dumps({"ok": not failed, "flows": found,
                          "checks": [l.data() for l in lines],
                          "gates_python": pythons}))
    else:
        for line in lines:
            print(line.text())
        print()
        print(closing(lines))
    return 1 if failed else 0


NEXT = ("next: agentweft show <flow> --resolved says each step's connector"
        " and model")


def closing(lines):
    """-> the one next-step line: the first FAIL line when there is one,
    else NEXT."""
    failed = [l for l in lines if l.level == FAIL]
    if failed:
        return ("next: the line FAIL " + failed[0].what + " above first;"
                " `agentweft doctor` checks the setup again")
    return NEXT

"""`agentweft doctor` (also `check`): whether this machine can run a flow,
checked without a model call and without spending anything.

it finds the flows itself: the folder `--flows` names, else the flows that
ship beside this install, then a `flows` folder where it is started. each
call of each flow is checked on the route a run of it would take
(`selection.routes`), once per distinct provider. then the Claude Code a
session drives runs from (its version against what MCP tasks and their
dialogs need), whether an Elicitation hook could answer a run's dialog with
no person, and whether the python the gates call can start pytest. each
line is short; `--json` prints the same for a program.
"""
import json
import os
import re
import shutil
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


def routes_of(name):
    """-> the Lines of every distinct provider a run of flow `name` would
    ask, from the folder prompts.FLOW_ROOT names."""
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
    out = []
    for r in routes.values():
        try:
            p = routing.construct(r)
        except ValueError as e:
            out.append(Line(FAIL, name, str(e)))
            continue
        out.append((p, r.tier or ""))
    return out


def tier_texts(p):
    """-> the tier lines of `p`'s own check, as its detail words them."""
    from agentweft.providers import preflight

    return [l.text if l.level == preflight.OK else l.level + ": " + l.text
            for l in preflight.tiers(p)]


def provider_lines(names):
    """-> one Line per distinct provider the flows `names` would ask; a
    connector's tier list is said on its first line only."""
    seen, told, out = set(), {}, []
    for name in names:
        for got in routes_of(name):
            if isinstance(got, Line):
                out.append(got)
                continue
            p, tier = got
            key = (p.name, str(p.connector), str(p.auth), str(p.key_file),
                   str(sorted(p.opts.items())))
            if key in seen:
                continue
            seen.add(key)
            ok, detail = p.check()
            said = told.setdefault(key[:4], set())
            for text in tier_texts(p):
                if text in said:
                    detail = detail.replace(", " + text, "", 1)
                said.add(text)
            what = (p.connector + " (" + p.name + ", " + p.auth + ")"
                    if p.connector else p.name) + (" " + tier if tier else "")
            out.append(Line(OK if ok else FAIL, what, detail))
    return out


def gate_pythons(names):
    """-> each interpreter a gate of `names` starts pytest through
    (`python -m pytest ...`), in the order first met."""
    from .config import config

    out = []
    for name in names:
        try:
            spec = config(name)
        except Exception:
            continue
        for s in spec.steps:
            for g in s.get("gates") or ():
                argv = g.get("command") if isinstance(g, dict) else None
                if isinstance(argv, list) and len(argv) > 2 \
                        and argv[1:3] == ["-m", "pytest"] \
                        and argv[0] not in out:
                    out.append(argv[0])
    return out


def pytest_said(python):
    """-> (ok, what to say) of whether `python`, as the gates find it on
    PATH, can start pytest, from `<python> -m pytest --version`: a local
    process, no model and no spend."""
    import subprocess

    exe = shutil.which(python)
    if exe is None:
        return False, python + " is not on PATH"
    try:
        r = subprocess.run([exe, "-m", "pytest", "--version"],
                           capture_output=True, encoding="utf-8",
                           errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, "could not start " + exe + ": " + str(e)
    said = [l for l in (r.stdout + "\n" + r.stderr).splitlines() if l.strip()]
    if r.returncode != 0:
        return False, (exe + " cannot start pytest, so every gate that runs"
                       " the tests is red: pip install pytest into it ("
                       + (said[-1].strip() if said else "exit "
                          + str(r.returncode)) + ")")
    return True, (said[0].strip() if said else "pytest") + " (" + exe + ")"


def checked(argv):
    """-> (the Lines, {root: [flow names]})."""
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
            for python in gate_pythons(names):
                ok, detail = pytest_said(python)
                out.append(Line(OK if ok else FAIL, "gates",
                                python + " -m pytest: " + detail))
    finally:
        prompts.FLOW_ROOT[0] = was
    out.append(front_door())
    out.append(dialogs())
    return out, found


def cmd_doctor():
    """agentweft doctor [--flows <dir>] [--json]"""
    lines, found = checked(sys.argv)
    failed = any(l.level == FAIL for l in lines)
    if "--json" in sys.argv:
        print(json.dumps({"ok": not failed, "flows": found,
                          "checks": [l.data() for l in lines]}))
    else:
        for line in lines:
            print(line.text())
    return 1 if failed else 0

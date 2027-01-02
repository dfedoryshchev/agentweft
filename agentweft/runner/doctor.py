"""`agentweft doctor` (also `check`): whether this machine can run a flow,
checked without a model call and without spending anything.

of a project whose file declares its tests (`tests:`) it says, for each suite,
whether its runner is there and, when the project was named with `--workdir`
or `--project`, whether its control test is green (`suite_line`).

it finds the flows itself: the folder `--flows` names, else the flows that
ship beside this install, then a `flows` folder where it is started. each
call of each flow is checked on the route a run of it would take
(`selection.routes`), once per distinct provider. then each client
adapter's own lines (`clients/base.py` doctor: the program a session drives
runs from, whether a hook could answer a run's dialog with no person), and
which python the gates start (`gates/interpreter.py`) and
whether it can start pytest: read from the environment doctor runs in,
which a run a session starts may not share (the run records its own). a
connector's tiers get a line each, and its provider's price page once (or
why its calls run unpriced, never another provider's page); a gateway or
local `base_url` gets a bare TCP connect, nothing sent on it. a tier is said
once per connector, and a route refused for one cause in several flows once,
naming them. each line is short, and the text ends pointing at the first
FAIL line, else at `show <flow> --resolved`; `--json` prints the same checks
for a program.
"""
import json
import os
import re
import socket
import sys
import textwrap
from pathlib import Path

from . import prompts, settings, state, typed

OK, WARN, FAIL = "ok", "warn", "FAIL"
WIDTH = 78


def shown(said):
    """-> `said` for the terminal on one line, each control character in it
    written out: a flow's name and what its file holds are the project's, and
    an escape in one could wipe or forge the lines around it."""
    from agentweft.clients.notices import plain

    return plain(re.sub(r"\s", " ", said))


class Line(object):
    __slots__ = ("level", "what", "detail")

    def __init__(self, level, what, detail):
        self.level, self.what, self.detail = level, what, detail

    def text(self):
        head = self.level.ljust(5) + shown(self.what)
        # a path or a command is never cut, so it can be copied as printed
        rest = textwrap.wrap(shown(self.detail), WIDTH - 7,
                             break_long_words=False,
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


def clients_lines():
    """-> the Lines each client adapter core has gives doctor, in core's
    order."""
    from agentweft import clients

    return [Line(*said) for cls in clients.core() for said in cls().doctor()]


def shell_name(environ):
    """-> the shell doctor was started from, as an operator names it."""
    if environ.get("MSYSTEM"):
        return "Git Bash"
    if sys.platform == "win32":
        return "PowerShell or cmd"
    return Path(environ.get("SHELL") or "this shell").name


def _same(a, b):
    return os.path.normcase(str(Path(a).resolve())) == \
        os.path.normcase(str(Path(b).resolve()))


def client_programs():
    """-> the programs the client adapters core has start a session with,
    read from their `install` words the way init reads them, "or"-joined;
    "the client" when none names one."""
    from agentweft import clients

    out = []
    for cls in clients.core():
        said = [l.strip() for l in (cls.install or "").splitlines()[1:2]]
        if said and said[0] and said[0].split()[0] not in out:
            out.append(said[0].split()[0])
    return " or ".join(out) or "the client"


def in_session(environ):
    """whether a client adapter core has opened this shell for its session."""
    from agentweft import clients

    return any(cls.shell_var and environ.get(cls.shell_var)
               for cls in clients.core())


def shell_line(environ=None, scripts=None, executable=None):
    """-> the Line naming the agentweft and the python a client's session
    started from this shell finds on its PATH: a warn when that agentweft is
    none, or another install's than this one (`scripts`, where this
    install's commands are). none is no trouble in a session's own shell,
    where this install's environment is active and its full path is given."""
    import shutil
    import sysconfig

    environ = os.environ if environ is None else environ
    starts = client_programs()
    scripts = Path(scripts or sysconfig.get_path("scripts"))
    executable = Path(executable or sys.executable)
    path = environ.get("PATH", "")
    found = shutil.which("agentweft", path=path)
    python = shutil.which("python", path=path) or (
        None if sys.platform == "win32" else shutil.which("python3",
                                                          path=path))
    said = "a session started from this shell (" + shell_name(environ) + ")"
    pythons = (" and python " + python if python else " and no python")
    if not _same(python or executable, executable) or not python:
        pythons = pythons + " on PATH; agentweft itself runs on " \
            + str(executable)
    own, env = typed.program(scripts), environ.get("VIRTUAL_ENV")
    if found is None and own and env and in_session(environ) \
            and _same(env, scripts.parent):
        # an activated environment whose commands are not on PATH: a session's
        # own Git Bash, which built PATH again from before the activation
        return Line(OK, "shell", "the environment agentweft is in is active, "
                    + env + ", and this shell (" + shell_name(environ) + ")"
                    " does not find the name alone: a session's own shell"
                    " builds PATH again. agentweft's server gives the session"
                    " the full path, " + own)
    if found is None:
        return Line(WARN, "shell", said + " finds no agentweft on PATH"
                    + pythons + ". put " + str(scripts) + " on PATH, or"
                    " activate the environment it is in, in the shell that"
                    " starts " + starts)
    if not _same(Path(found).parent, scripts):
        return Line(WARN, "shell", said + " runs agentweft " + found
                    + ", another install than this one (" + str(scripts)
                    + ")" + pythons + ". start " + starts + " from the shell"
                    " where this install is first on PATH")
    said = said + " runs this agentweft, " + found + pythons
    before = environ.get("ORIGINAL_PATH")
    if not environ.get("MSYSTEM") or not before or \
            shutil.which("agentweft", path=before):
        return Line(OK, "shell", said)
    said = said + ". the session's own shell does not find the name alone:" \
        " Git Bash builds PATH again there from ORIGINAL_PATH, as it was" \
        " before the environment was activated"
    if own:
        return Line(OK, "shell", said + ". agentweft's server gives the"
                    " session the full path, " + own)
    return Line(WARN, "shell", said + ". run `unset ORIGINAL_PATH` before you"
                " start " + starts)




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


NOT_CHECKED = "could not be checked: "


def error_said(e):
    return type(e).__name__ + ": " + str(e)[:160]


def check_of(p):
    """-> what `p` says of its own check, a fail naming the error for one
    that raises: a flow's provider block can hold a value of any kind, and
    one flow must not end the check of the rest."""
    try:
        return p.check()
    except Exception as e:
        return False, NOT_CHECKED + error_said(e)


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
    try:
        routes, bad = selection.routes(spec)
    except Exception as e:
        return [Line(FAIL, name, NOT_CHECKED + error_said(e))]
    if not routes:
        return [Line(FAIL, name, "; ".join(bad))]
    out, refused, fell = [], {}, {}
    for sid, r in routes.items():
        try:
            p = routing.construct(r)
        except ValueError as e:
            refused.setdefault(str(e), []).append(sid)
            continue
        if routing.FELL in (r.tier_from or ""):
            fell.setdefault("runs on " + (r.tier + " (" + str(r.model) + ")"
                                          if r.tier else routing.OWN_MODEL)
                            + ", " + r.tier_from, []).append(sid)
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


NO_TABLE = "unpriced: no price table for {provider}"
NONE_LISTED = "unpriced: the price table for {provider} lists none of its models"


def shown_source(source):
    """-> a table section's "<page>, checked <day>" as "<page> (<day>)"."""
    page, _, day = source.partition(", checked ")
    return page + " (" + day + ")" if day else page


def mapped_models(p):
    """-> every model id `p`'s connector maps, with the ids each answers
    as: the shipped tier table's entry under the connector's own map."""
    from agentweft.providers import route, served

    mapping = {}
    if p.connector:
        try:
            mapping = dict(route.tier_table(p.connector))
        except ValueError:
            mapping = {}
    mapping.update(getattr(p, "models", None) or {})
    out = []
    for rung in mapping.values():
        if isinstance(rung, dict) and rung.get("model"):
            out.extend([rung["model"]]
                       + served.names(rung.get("answers_as")))
    return out


def price_said(p, table):
    """-> how `p`'s line says what prices its calls: the page and day its
    own provider's prices were copied from, or why they run unpriced, never
    another provider's page. a provider on no endpoint, or on the first-party
    kind with no model mapped, is priced by the table's own page."""
    from agentweft import tiers
    from agentweft.providers import connectors

    kind = (getattr(p, "endpoint", None) or {}).get("kind")
    for model in mapped_models(p):
        source = table.source_of(model, kind)
        if source:
            return "prices from " + shown_source(source)
    provider = p.connector or p.name
    if kind is None or (kind == connectors.FIRST_PARTY["kind"]
                        and not mapped_models(p)):
        return "prices from " + shown_source(table.source + ", checked "
                                             + table.checked)
    if kind in tiers.PRICED:
        return NONE_LISTED.format(provider=provider)
    return NO_TABLE.format(provider=provider)


MODEL_UNLISTED = re.compile(r"(model \S+), not in the price table by that"
                            r" name: an alias is priced by the id that"
                            r" answers, an id the table lacks runs unpriced")
TIER_UNLISTED = ": the price table in force lists no "


def one_unpriced(detail, tiers_said):
    """-> (`detail`, `tiers_said`) of a provider no price table prices, with
    the lines on how a table would list its ids left out: its one
    `NO_TABLE` line says it."""
    detail = MODEL_UNLISTED.sub(r"\1", detail)
    out = []
    for line in tiers_said:
        if TIER_UNLISTED in line.detail:
            line = Line(OK, line.what, line.detail.split(TIER_UNLISTED)[0])
        out.append(line)
    return detail, out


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


def left_alone(command):
    """-> why doctor does not start `command`, a program a flow names, "" when
    it may. a flow read from the folder doctor was started in is that
    project's, so its author, not the operator, picked the program: one that
    is a file of the project, or on a network share, is started by a run
    alone, since doctor is asked only to look."""
    from agentweft.guardrails.shellwrite import share_of

    if not isinstance(command, str) \
            or not ("/" in command or "\\" in command) \
            or not settings.the_projects(prompts.FLOW_ROOT[0], "."):
        return ""
    said = " a flow of this project names: a run starts it, doctor does not"
    if share_of(command):
        return command + " is on a network share, and" + said
    path = os.path.expanduser(command)
    if path.startswith("~") or "\0" in path:
        # no file at all: the start itself says why
        return ""
    # judged where it is spelled as well as where it leads
    if settings.the_projects(path, ".") or settings.the_projects(
            Path(os.path.abspath(path)).parent, "."):
        return command + " is a file of this project's own that" + said
    return ""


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
    connector maps, and each provider's price page once; a gateway or local
    endpoint's reach once per host and port. a route refused for the same
    cause in several flows is one line naming them."""
    from agentweft.guardrails import prices

    seen, told, reached, out = set(), {}, set(), []
    named, sources = prices_named(), set()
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
            why = "" if p.opts.get("binary") else left_alone(
                getattr(p, "command", None))
            if why:
                out.append(Line(WARN, p.connector or p.name, why))
                continue
            if p.connector and key[:4] in told:
                ok, detail = check_of(p)
                if not ok:
                    tier_failed(out, p, tier, detail)
                continue
            ok, detail = check_of(p)
            for text in tier_texts(p):
                detail = detail.replace(", " + text, "", 1)
            said = told.setdefault(key[:4], set())
            rows = [l for l in (tier_lines(p, named) if p.connector else [])
                    if l.what + l.detail not in said]
            said.update(l.what + l.detail for l in rows)
            cited = named and " (" + named + ")" in detail
            if named:
                detail = detail.replace(" (" + named + ")", "")
            if (rows or cited) and named:
                cost = price_said(p, prices.load())
                if cost == NO_TABLE.format(provider=p.connector or p.name):
                    detail, rows = one_unpriced(detail, rows)
                if cost not in sources:
                    sources.add(cost)
                    detail = detail + ", " + cost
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
    """-> every command list a gate's options hold (`command`, each declared
    suite's on it, and a `cold:` block's)."""
    if not isinstance(gate, dict):
        return []
    out = [gate.get("command")]
    for suite in getattr(out[0], "suites", [])[1:]:
        out.extend(argv for _, argv in suite.starts())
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


def given_place(argv):
    """-> (the folder --workdir names or None, the project file --project
    names or None). raises ValueError for a flag that names none."""
    from .begin import given_project

    place = None
    if "--workdir" in argv:
        place = (argv[argv.index("--workdir") + 1:] or [""])[0]
        if not Path(place or "?").is_dir():
            raise ValueError("--workdir " + (place + " is no folder" if place
                                             else "needs a directory"))
    return place, given_project(argv)


def suite_lines(held, place):
    """-> the Lines on the project file of a run in `place`, `held` or the
    place's own, and on each suite it declares; [] for a file that is not
    there or that declares none and was not named. what the suite starts is
    the project's own code, so its control test is run only when the operator
    named the project: `place` or `held` is not None."""
    import yaml

    from agentweft.guardrails import snapshot, suitegates, suites
    from agentweft.orchestrate import project

    asked = held is not None or place is not None
    try:
        held = held or project.hold(place)
        found = suites.declared(held)
    except (ValueError, yaml.YAMLError) as e:
        return [Line(FAIL, "project", str(e))]
    away = [] if asked else [l for l in (
        away_line(s, Path(".")) for s in found) if l]
    wrong = suitegates.unplaced(found, Path(place or ".")) if found else ""
    if wrong:
        return [Line(FAIL, "project", str(held.path) + ": tests: " + wrong)] \
            + away
    out = [Line(OK, "project", str(held.path) + ": " + (
        suites.said(found) or "no tests:, so the gates start pytest"))] \
        if held.named or found else []
    start = snapshot.take(Path(place or ".")) if found else None
    for s in found:
        out.append(suite_line(s, Path(place or "."), asked))
        none = suites.unnamed([s], start)
        out += [Line(WARN, "suite " + s.name, none)] if none else []
    return out


def away_line(suite, place):
    """-> the Line on a suite that starts from a share `place` is not on, None
    for any other, judged on its words before anything of it is looked up."""
    from agentweft.guardrails.shellwrite import other_share

    away = [w for w in suite.start[:2] or suite.words[:1]
            if other_share(w, place)]
    return Line(WARN, "suite " + suite.name, away[0] + " is on a network"
                " share: a run starts it, doctor does not look for it") \
        if away else None


def suite_line(suite, place, run):
    """-> the Line on one declared suite: whether its runner is there and,
    with `run`, whether its control test is green."""
    from agentweft.guardrails import suitegates, suites, testlog

    what, away = "suite " + suite.name, away_line(suite, place)
    if away and not run:
        return away
    at = suite.at(place)
    whole = suitegates.typed(suite) + suitegates.inside(suite)
    # a word after the program of a command may be a folder or a project
    missing = not_there(suite.start or suite.words[:1], at)
    if missing:
        return Line(FAIL, what, missing)
    late = "the whole of it runs once a step's code has passed, and doctor" \
        " does not run it: " if suite.when == suites.END else ""
    if suite.by_exit:
        return Line(OK, what, "the program of its command is there. " + (
            late or "a run starts only once the command ends in exit 0, which"
            " doctor does not run: ") + whole)
    if suite.control is None:
        return Line(WARN, what, "its runner is there. it names no control:, so"
                    " nothing shows before a run's first step that the runner"
                    " works here. the whole suite: " + whole)
    file = suitegates._file(suite.control, place)
    if not file:
        return Line(FAIL, what, "the control test " + suite.control
                    + " is no file in " + str(place) + ": name a small test"
                    " file that passes there as control:")
    if not run:
        return Line(OK, what, "its runner is there. its control test " + file
                    + " was not run, since that starts the project's own code:"
                    " agentweft doctor --workdir . runs it")
    ran = suitegates.one(suite, file, place)
    if ran.outcome.state != suites.GREEN:
        return Line(FAIL, what, "the control test " + testlog.hidden(
            suitegates.named_in(file, ran.outcome)) + ". make `"
            + suitegates.typed(suite, file) + "` pass in " + str(at)
            + ", or raise its timeout:" * ran.late)
    return Line(OK, what, "the control test " + file + " is green. " + (
        late or "a run starts only once the whole suite is green too, which"
        " doctor does not run: ") + whole)


def not_there(start, place):
    """-> which word of a suite's `start` names no file, "" when each is
    there: its program, looked up as a gate looks it up, and the script after
    it."""
    from agentweft.guardrails.gates import interpreter

    from . import tree

    try:
        program = tree.searched(interpreter.started(list(start)), None)[0]
    except OSError:
        return start[0] + ", which starts it, is not on PATH"
    if ("/" in program or "\\" in program) and not (place / program).is_file():
        return program + ", which starts it, is no file"
    script = start[1] if len(start) > 1 else "-"
    if script.startswith("-") or not re.search(r"[/\\]", script) \
            or (place / script).is_file():
        return ""
    return script + " is not in " + str(place) + ": install the project's" \
        " packages there"


def gate_pythons(names, held=None, place=None):
    """-> `pythons_of` over the flows `names`, each first word once, each
    flow on the suite declared by `held`, or by the project file of `place`,
    as a run is (`begin.on_suites`). one a suite has on a share is left to
    that suite's own line (`away_line`), unless the operator named the
    project, since doctor would start it."""
    from agentweft.guardrails.shellwrite import other_share

    from .begin import on_suites
    from .config import config

    asked, out = held is not None or place is not None, {}
    for name in names:
        try:
            spec = on_suites(config(name), held, place)
        except Exception:
            continue
        away = set() if asked else {
            suite.starts()[-1][1][0] for s in spec.steps
            for g in s.get("gates") or ()
            for suite in getattr(g.get("command"), "suites", ())}
        for python, pytest in pythons_of(spec):
            if python not in away or not other_share(python, "."):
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


def pytest_version(exe, placed=True):
    """-> the finished `<exe> -m pytest --version`, run in an empty folder
    of its own, in the environment the gates run tests in (`fresh_python`,
    so no provider credential). `-m` puts the folder it starts in first on
    sys.path, so in the project a pytest.py there would be what runs. without `placed`
    the names the place's own `.env` set for its tests are left out: an
    option of pytest's own among them can write a file anywhere."""
    import subprocess
    import tempfile

    from agentweft.guardrails.gates.base import fresh_python, stripped

    with tempfile.TemporaryDirectory(prefix="agentweft-probe-") as empty, \
            fresh_python() as env:
        if not placed:
            own = stripped()
            env = {k: own.get(k, v) for k, v in env.items()
                   if k in own or k not in settings.PLACE_ENV}
        return subprocess.run([exe, "-m", "pytest", "--version"], cwd=empty,
                              env=env, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=60)


def pytest_said(python, resolved=None, placed=True):
    """-> (ok, what to say) of whether `python`, as the gates start it,
    can start pytest (`pytest_version`, handed `placed`): a local process, no model and no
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
        r = pytest_version(exe, placed)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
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
    why = left_alone(python) if resolved is None else ""
    if why:
        return [Line(WARN, "gates", what + ": " + why)]
    ok, detail = pytest_said(python, resolved, placed=False)
    level = WARN if ok is None else (OK if ok else FAIL)
    return [Line(level, "gates", what + ": " + detail)] + notes


def checked(argv, pythons=None):
    """-> (the Lines, {root: [flow names]}). each interpreter a gate starts
    is added to `pythons` as `interpreter.Found.data` words it."""
    pythons = [] if pythons is None else pythons
    from .engine import load_env

    try:
        place, held = given_place(argv)
        load_env(place or ".", held)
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
            for python, pytest in gate_pythons(names, held, place):
                out.extend(python_lines(python, pytest, pythons))
    finally:
        prompts.FLOW_ROOT[0] = was
    out.extend(suite_lines(held, place))
    out.extend(clients_lines())
    out.append(shell_line())
    return out, found


def cmd_doctor():
    """agentweft doctor [--workdir <dir>] [--project <file>] [--flows <dir>]
    [--json | --brief]"""
    pythons = []
    lines, found = checked(sys.argv, pythons)
    failed = any(l.level == FAIL for l in lines)
    if "--json" in sys.argv:
        print(json.dumps({"ok": not failed, "flows": found,
                          "checks": [l.data() for l in lines],
                          "gates_python": pythons}))
    elif "--brief" in sys.argv:
        print("\n".join(brief(lines)))
    else:
        for line in lines:
            print(line.text())
        print()
        print(closing(lines))
    return 1 if failed else 0


def brief(lines):
    """-> `--brief`: one line per FAIL and warn check, its detail on the
    same line, then the count of checks, FAILs and warns."""
    out = [l.level + " " + shown(l.what) + (
        ": " + shown(" ".join(l.detail.split())) if l.detail else "")
           for l in lines if l.level != OK]
    count = dict((k, sum(1 for l in lines if l.level == k))
                 for k in (FAIL, WARN))
    return out + ["doctor: %d checked, %d %s, %d %s" % (
        len(lines), count[FAIL], FAIL, count[WARN], WARN)]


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

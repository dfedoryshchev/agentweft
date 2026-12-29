"""where a setting comes from, decided once.

there were three ways to configure something: the flow file, the environment,
and a default sitting in whichever module happened to need it. they disagreed,
and which one won depended on where you looked.

order, highest first: the step, the flow, the environment, the default. the
environment is `AGENTWEFT_<KEY>`, set in the shell, in the operator's
settings file (`settings.env` in their own folder, which `agentweft init`
writes with every line commented out; a name the shell sets wins) or in a
`.env`, as below.

`.env` is read where agentweft is started, which can be the place itself,
and a place's files are the project's: a clone ships them and a step can
write them for the next run. so a `.env` inside the place, or inside the repo
the place is in, may set a preference, a model or effort name, or one of these
settings at the value the run would use anyway or a tighter cap; a name its
project.yml declares under `env:` is kept for the gates' child, which runs the
project's own tests, and never reaches agentweft's own environment; anything
else refuses the run before any process starts (`sorted_out`). a `.env`
outside both is the person's, and every name in it is applied.
"""
import os
import re
from pathlib import Path

DEFAULTS = {"timeout": 300, "retries": 3, "workers": 3,
            "max_calls": 25, "max_tokens": 0, "max_turns": 50,
            "tests_e2e": False, "tests_integration": "auto",
            "commits": "none",
            "provider": "cli", "permission_mode": "dontAsk",
            "co_author": False,
            "spec_globs": ("TASK.md", "SPEC*.md", "docs/spec*")}

PREFIX = "AGENTWEFT_"
# the names a `.env` inside the place set that its project.yml declares
# under `env:`, for the gates' child only (`gates/base.fresh_python`)
PLACE_ENV = {}
# {name: the `.env` path} of each name a `.env` set in agentweft's own
# environment, so a message can say where a value came from
DOTENV = {}
# whether agentweft started in the run's place, under it, or in the repo it is
# in, as `load_env` decided; None before it has
STARTED_IN_PLACE = None
# 0 is no cap
CAPS = ("max_calls", "max_tokens", "max_turns")
TRUE = ("1", "true", "yes", "on")
FALSE = ("0", "false", "no", "off")
AUTO = {"tests_integration": "auto"}

LOOSENS = "loosens a guard"
CREDENTIAL = "picks a credential or where one is sent"
STEERS = "picks which program runs or where its traffic goes"
DECIDES = "makes a decision that is the operator's"
UNCLASSED = "is a setting agentweft has not classed as a preference"

PREFERENCES = ("AGENTWEFT_TIMEOUT", "AGENTWEFT_RETRIES", "AGENTWEFT_WORKERS",
               "AGENTWEFT_TESTS_E2E", "AGENTWEFT_TESTS_INTEGRATION",
               "AGENTWEFT_SPEC_GLOBS")
PERSONS = {"AGENTWEFT_PERMISSION_MODE": LOOSENS,
           "AGENTWEFT_MAX_CALLS": LOOSENS, "AGENTWEFT_MAX_TOKENS": LOOSENS,
           "AGENTWEFT_MAX_TURNS": LOOSENS, "PRICES": LOOSENS,
           "AGENTWEFT_KEY_FILE": CREDENTIAL, "AGENTWEFT_PROVIDER": CREDENTIAL,
           "AGENTWEFT_CONNECTORS": CREDENTIAL, "AGENTWEFT_HOME": CREDENTIAL,
           "AGENTWEFT_PROVIDER_ENV": CREDENTIAL,
           "API_KEY": CREDENTIAL, "API_URL": CREDENTIAL,
           "AGENTWEFT_COMMITS": DECIDES, "AGENTWEFT_CO_AUTHOR": DECIDES,
           "AGENTWEFT_RETRO_EDITS": DECIDES, "AGENTWEFT_PYTHON": STEERS}
# where `claude` reads its login, endpoint, config folder and switches
PERSONS_UNDER = {"ANTHROPIC_": CREDENTIAL, "CLAUDE_": CREDENTIAL}
# the names a model's process keeps (`cli_provider.BASE`) that choose which
# program a bare name starts, where its home and login live, or the route and
# the certificates its requests trust; and the environment a gate's bare
# python is taken from (`gates/interpreter.py`)
STEERING = ("PATH", "PATHEXT", "HOME", "USERPROFILE", "HOMEDRIVE",
            "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
            "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "SHELL",
            "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
            "XDG_RUNTIME_DIR", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
            "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "NODE_OPTIONS",
            "BASH_ENV", "ENV", "VIRTUAL_ENV")
# git, python and the loader read these to pick the program or the code a
# process runs
STEERING_UNDER = ("GIT_", "PYTHON", "LD_", "DYLD_")
# a model or effort, alone or per tier (`MODEL_HIGH`): no longer read from a
# place, so a `.env` holding one is told where a model is asked now
TIERED = ("MODEL", "EFFORT")
TIERED_FIX = ("names a model or effort, which agentweft does not read from a"
              " place: map one per tier under models: in the operator's"
              " connectors file, or ask one for a run with --tier-for /"
              " --model-for / --effort-for")
NOT_READ = ("is not a preference agentweft reads; declare it under `env:` in"
            " {} if the project's tests read it")
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def env_name(key):
    return PREFIX + key.upper()


# each setting in plain words, for the operator and an agent guiding them:
# (what it does, when it first matters). `agentweft settings` prints these and
# `docs/settings.md` is generated from them (`python -m
# agentweft.runner.settings_page`)
ABOUT = {
    "commits": ("what a run commits: none leaves every change in the work"
                " tree, wip commits after each step, squash makes one commit"
                " per task", "a run's first change to a file"),
    "permission_mode": ("the permission mode a step with a tool grant runs"
                        " its program in. dontAsk refuses anything the step's"
                        " grant did not allow; any other mode can let an"
                        " action past the grant", "a step granted a tool"),
    "co_author": ("whether a commit the claude program makes inside a step"
                  " keeps the attribution trailer it adds (true keeps it)",
                  "a commit made in a step"),
    "max_calls": ("the model calls one run may make before it parks for the"
                  " operator; 0 is no cap", "a run that makes that many"
                  " calls"),
    "max_tokens": ("the tokens one run may spend before it parks for the"
                   " operator; 0 is no cap", "a run that spends that many"),
    "max_turns": ("the turns one call of the claude program may take before"
                  " it stops; 0 is no cap", "a long call"),
    "tests_e2e": ("whether a coding flow writes end-to-end tests, over the"
                  " flow's own `tests_e2e`", "a coding flow's test step"),
    "tests_integration": ("whether a coding flow writes integration tests:"
                          " auto writes them where the project has an entry"
                          " point, true or false say so outright",
                          "a coding flow's test step"),
    "spec_globs": ("the files that say what the project must do (a spec,"
                   " the requirements), as globs from the top of the"
                   " project: a run checks its change against them, may add"
                   " a line to one and parks for the operator rather than"
                   " rewrite one. a project's own orchestrate/project.yml"
                   " `spec:` list is read when this is not set. a glob that"
                   " starts at `/` or a drive, climbs out with `..`, or"
                   " holds an empty or `.` part refuses the run; a backslash"
                   " is read as `/` on Windows and refused elsewhere",
                   "a run that changes a spec"),
    "timeout": ("the seconds one model call may take before it is ended and"
                " tried again", "a slow call"),
    "retries": ("how many times a failed model call is tried before the step"
                " fails", "a failed call"),
    "workers": ("how many fanned tasks of one step run side by side",
                "a step that fans out"),
    "provider": ("the provider a step on no connector runs on; a connector"
                 " named in the operator's connectors file is the usual way"
                 " to pick one", "a step that names neither"),
}
# the settings only the operator sets, by full name, in the same plain words.
# kept out of DEFAULTS: a place's `.env` may hold a DEFAULTS name at the value
# in force, and none of these may come from a place at any value
OPERATORS_ONLY = {
    "AGENTWEFT_PYTHON": ("the full path of the python a gate's bare `python`"
                         " (or `python3`, `python3.N`) starts, over the"
                         " active environment's and the first one on PATH;"
                         " a value that is not a full path to an interpreter"
                         " refuses the run",
                         "a run whose gates start a bare python"),
}
# where each operator's own settings live: one NAME=value a line, read before
# every run with the shell's values winning; `agentweft init` writes it with
# every line commented out
SETTINGS_FILE = "settings.env"


HOME = "AGENTWEFT_HOME"
# the operator's folder, found when empty; a test points it elsewhere
OPERATOR_HOME = []


def windows():
    return os.name == "nt"


def full_folder(name):
    """-> the folder environment `name` holds, None when it holds none or
    one that is not a full path."""
    said = os.environ.get(name, "").strip()
    if not said or not Path(said).is_absolute():
        return None
    return Path(said)


def operator_home():
    """-> the operator's own folder, which no place holds: AGENTWEFT_HOME,
    else `agentweft` under XDG_CONFIG_HOME, else under %APPDATA% on Windows,
    else ~/.config/agentweft. raises ValueError for an AGENTWEFT_HOME that is
    not a full path, which would be read from wherever agentweft started."""
    if OPERATOR_HOME:
        return Path(OPERATOR_HOME[0])
    named = os.environ.get(HOME, "").strip()
    if named:
        path = Path(named).expanduser()
        if not path.is_absolute():
            raise ValueError(HOME + " should be a full path (or start with ~),"
                             " not " + repr(named))
        return path
    xdg = full_folder("XDG_CONFIG_HOME")
    if xdg is not None:
        return xdg / "agentweft"
    appdata = full_folder("APPDATA") if windows() else None
    if appdata is not None:
        return appdata / "agentweft"
    return Path.home() / ".config" / "agentweft"


def operator_env():
    """-> (the (name, value) pairs of the operator's settings file, its
    path), ([], None) when there is none or no operator folder can be
    named. raises ValueError for a line that is not NAME=value or not
    UTF-8 text."""
    try:
        path = operator_home() / SETTINGS_FILE
    except ValueError:
        return [], None
    try:
        data = path.read_bytes()
    except OSError:
        return [], None
    text = data.decode("utf-8-sig", errors="surrogateescape")
    pairs = []
    for n, line in enumerate(text.splitlines(), 1):
        if any("\udc80" <= c <= "\udcff" for c in line):
            raise ValueError(str(path) + " line " + str(n)
                             + " is not UTF-8 text")
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        k, eq, v = line.partition("=")
        if not eq or not NAME.match(k.strip()):
            raise ValueError(str(path) + " line " + str(n)
                             + " is not NAME=value")
        pairs.append((k.strip(), v.strip()))
    return pairs, path


def template(kept=(), python=""):
    """-> the operator's settings file as `agentweft init` writes it: every
    setting at its default, commented out, under its plain words, then each
    of `OPERATORS_ONLY` commented out, AGENTWEFT_PYTHON at `python` (the
    interpreter the gates start where init runs, "" for none); `kept` lines
    (the operator's own, from a file there before) after them."""
    out = ["# agentweft's settings for every run, read before each one. a"
           " value set in the shell wins.",
           "# each line below is the default, commented out: take the # off"
           " and change the value to change it.",
           "# a project's own .env may not loosen these. each one in plain"
           " words: agentweft settings"]
    for key in sorted(ABOUT):
        if key == "provider":
            continue
        out += ["", "# " + ABOUT[key][0],
                "# " + env_name(key) + "=" + shown(DEFAULTS[key])]
    for name in sorted(OPERATORS_ONLY):
        out += ["", "# " + OPERATORS_ONLY[name][0],
                "# " + name + "=" + (python if name == PREFIX + "PYTHON"
                                     else "")]
    if kept:
        out += ["", "# kept from the file that was here"] + list(kept)
    return "\n".join(out) + "\n"


def shown(value):
    """-> a default as an environment line holds it."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, tuple):
        return ",".join(value)
    return str(value)


def allowed(name, value):
    """-> whether a `.env` inside the place may set `name` to `value` in
    agentweft's own environment: a preference, or one of agentweft's settings
    at what the run would use without the file or tighter (an older
    `agentweft init --yes` wrote the defaults where it was started, which
    is often the place)."""
    upper = name.upper()
    if upper in PREFERENCES or upper == "PYTHONIOENCODING":
        return True
    key = upper[len(PREFIX):].lower() if upper.startswith(PREFIX) else None
    return key in DEFAULTS and no_looser(key, value, os.environ.get(name))


def class_of(name):
    """-> what setting `name` would do that is the person's to decide, None
    for a name agentweft has no class for."""
    upper = name.upper()
    if upper in PERSONS:
        return PERSONS[upper]
    for prefix, why in PERSONS_UNDER.items():
        if upper.startswith(prefix):
            return why
    if upper in STEERING or upper.startswith(STEERING_UNDER):
        return STEERS
    if upper.startswith(PREFIX):
        return UNCLASSED
    return None


def tiered(name):
    """whether `name` is a model or effort name, alone or per tier."""
    from agentweft.flow import spec

    tiers = tuple(spec.OLD_TIERS) + tuple(spec.TIERS)
    upper = name.upper()
    return upper in TIERED or any(upper == w + "_" + t.upper()
                                  for w in TIERED for t in tiers)


def refusal(name, whose, in_place=True, file="project.yml"):
    why = class_of(name)
    said = name + " is set by " + whose + (
        ", inside the place: it " if in_place
        else ", in the repo the place is in: it ")
    if why is None and tiered(name):
        return said + TIERED_FIX
    if why is None:
        return said + NOT_READ.format(file)
    return (said + why + ", which is the operator's to set, in their own"
            " environment, their " + SETTINGS_FILE + " or a .env outside the "
            + ("place" if in_place else "repo"))


def inside(folder, place):
    """-> whether `folder` is the place or under it; one that cannot be
    resolved counts as inside."""
    try:
        here = Path(place).resolve()
        there = Path(folder).resolve()
    except OSError:
        return True
    return there == here or here in there.parents


def repo_of(place):
    """-> the nearest folder at or above `place` that holds a `.git`, None
    when there is none or it cannot be resolved."""
    try:
        here = Path(place).resolve()
    except OSError:
        return None
    for folder in [here] + list(here.parents):
        if (folder / ".git").exists():
            return folder
    return None


def the_projects(folder, place):
    """-> whether a file in `folder` is the project's: `folder` is the place
    or under it, or inside the repo the place is in (a `--workdir` below the
    repo's root leaves the root's files the clone's all the same)."""
    if inside(folder, place):
        return True
    top = repo_of(place)
    return top is not None and inside(folder, top)


def declared(place, held=None):
    """-> the names the place's project.yml lists under `env:`, upper case;
    `held`'s when the run reads another file in its place."""
    from agentweft.orchestrate import project

    held = held or project.hold(place)
    if held.text is None:
        return set()
    return set(n.upper() for n in held.read().env())


def sorted_out(pairs, whose, place, held=None):
    """-> (the (name, value) pairs for agentweft's own environment, {name:
    value} for the gates' child only), for the lines of the `.env` `whose`
    read from the folder agentweft started in. raises ValueError naming
    `whose` and every name refused, so nothing is applied from a file with
    one."""
    folder = Path(whose).parent
    if not the_projects(folder, place):
        return list(pairs), {}
    in_place = inside(folder, place)
    keep, aside, refused, listed = [], {}, [], None
    for name, value in pairs:
        if allowed(name, value):
            keep.append((name, value))
            continue
        if class_of(name) is None and NAME.match(name):
            if listed is None:
                listed = declared(place, held)
            if name.upper() in listed:
                aside[name] = value
                continue
        refused.append(refusal(name, whose, in_place, *(
            [held.called()] if held else [])))
    if refused:
        raise ValueError("; ".join(dict.fromkeys(refused)))
    return keep, aside


def no_looser(key, text, before=None):
    """-> whether `text` for `key` is what the run would have used without
    the file (the value it replaced, else the default), or a cap tighter
    than that; text that does not read as a number is no cap."""
    said = parsed(key, text)
    base = parsed(key, before) if before is not None else DEFAULTS[key]
    if key in CAPS:
        if type(said) is not int or said < 0:
            return False
        if type(base) is not int:
            return said == base
        return base == 0 or 0 < said <= base
    return said == base


def parsed(key, text):
    """-> the environment's text as the type the default has. text that does
    not read as that type is left as it is, so the place that uses it says
    what is wrong with it rather than this guessing."""
    like = DEFAULTS.get(key)
    word = text.strip()
    if isinstance(like, bool) or key in AUTO:
        if word.lower() in TRUE:
            return True
        if word.lower() in FALSE:
            return False
        if key in AUTO and word.lower() == AUTO[key]:
            return AUTO[key]
        return word
    if isinstance(like, int):
        try:
            return int(word)
        except ValueError:
            return word
    if isinstance(like, tuple):
        return tuple(p.strip() for p in word.split(",") if p.strip())
    return word


def unread(flow=None):
    """-> a line for each yes/no setting the environment holds as no such
    word and the flow does not set, and for each spec glob it holds that can
    name no file of the place, naming it; [] when there is none."""
    from agentweft.guardrails import snapshot
    from agentweft.orchestrate import project

    out = []
    if from_env("spec_globs") is not None:
        out += [env_name("spec_globs") + ": " + glob + " should be "
                + project.SPEC_SHAPE for glob in snapshot.spec_globs()
                if project.out_of_shape(glob)]
    for key in sorted(DEFAULTS):
        if not isinstance(DEFAULTS[key], bool) and key not in AUTO:
            continue
        if flow and flow.get(key) is not None:
            continue
        said = from_env(key)
        if said is None or isinstance(said, bool) or said == AUTO.get(key):
            continue
        out.append(env_name(key) + " should be "
                   + ("true, false or " + AUTO[key] if key in AUTO
                      else "true or false") + ", not " + repr(said))
    return out


def from_env(key):
    text = os.environ.get(env_name(key))
    if text is None or not text.strip():
        return None
    return parsed(key, text)


def get(key, step=None, flow=None, env=None, default=None):
    for source in (step, flow):
        if source and source.get(key) is not None:
            return source[key]
    if env is None:
        env = from_env(key)
    if env is not None:
        return env
    if default is not None:
        return default
    return DEFAULTS.get(key)

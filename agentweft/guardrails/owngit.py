"""the start of every git command agentweft runs itself.

a place's `.git/config` is the place's: `git clone` ships none, except as a
folder that is itself shaped like a git folder (`safe.bareRepository` keeps
git from taking it for one), but a step can write one, and git runs a
`core.fsmonitor` command on a status, the hooks
under `core.hooksPath` on a commit or a checkout, and from git 2.54 every hook
the config declares (`hook.<name>.command` run on `hook.<name>.event`), on the
person's side, with the run's whole environment. so agentweft's own git
switches the first two off on its command line, which ranks above every
config file, with the config's `diff.orderFile`, and before each command
reads the config git will read (includes followed, through the same
switches) and adds `hook.<name>.enabled=false` for every hook name in it. a config git cannot read, a name a `-c` cannot
spell (a `=`, or bytes that are not utf-8 on windows), switches that bring
a windows command line, with room for a launcher's full git path, to 32767
characters or more, or a listing over 30s refuses the command. a `-c` the
caller adds after them still wins (a worktree handed hooks of its own). the edit tools are kept out of `.git/` as
well (`shellwrite.KEEP_ALL`), so this is the second wall, not the only one:
`credential.helper`, `core.sshCommand`, `diff.external` or a `filter.*`
driver a step got into the config some other way would still run, and a hook
key written between the read and the command it guards is not seen.
"""
import os
import subprocess

# an order file git cannot read ends every diff and status, so a file that
# changed reads as one that did not. git knows /dev/null on windows too
OFF = ("-c", "core.fsmonitor=false", "-c", "core.hooksPath=" + os.devnull,
       "-c", "diff.orderFile=/dev/null",
       # a clone can hold a folder shaped like a git folder, its config with it
       "-c", "safe.bareRepository=explicit")

TAKES_VALUE = ("-C", "-c", "--git-dir", "--work-tree", "--namespace")

LIMIT = 32767
# git for windows' cmd\git.exe starts the real git again under its full
# quoted path, which can be MAX_PATH long, in place of `git`
LAUNCHER = 260 + 2 - len("git")
CHECKS_LENGTH = os.name == "nt"
SPELLS_BYTES = os.name != "nt"


# the provider credentials the run may hold, as far as a name alone says;
# `gates.base.credentials` adds the names only the providers know
CREDENTIAL_PREFIXES = ("ANTHROPIC_", "CLAUDE_CODE_OAUTH_",
                       "CLAUDE_CODE_GATEWAY_TOKEN")
CREDENTIALS = ("API_KEY",)
# a part of a name, split on `_`, that says the value is a secret, alone or
# at the end of the part (`APIKEY`, `ACCESSTOKEN`)
SECRET_WORDS = ("KEY", "KEYS", "TOKEN", "TOKENS", "SECRET", "SECRETS",
                "PASSWORD", "PASSWD", "CREDENTIAL", "CREDENTIALS")
# the name a connector's key file is given by (`connectors.key_var`)
KEY_FILE = "AGENTWEFT_KEY_FILE"
PACKAGED = __name__ == "agentweft.guardrails.owngit"


class Refused(OSError):
    """agentweft's own git was not started, and why."""


def secret_shaped(name):
    """whether the name `name` says it holds a secret (SECRET_WORDS)."""
    return any(part.endswith(SECRET_WORDS)
               for part in name.upper().split("_") if part)


def git_config_key(name):
    """whether `name` is a GIT_CONFIG_KEY_<n> of git's own config list."""
    upper = name.upper()
    return upper.startswith("GIT_CONFIG_KEY_") \
        and upper[len("GIT_CONFIG_KEY_"):].isdigit()


def full_path(kept):
    """-> the environment `kept` with only the full folders of its PATH: git
    is looked up there, by itself for what it starts and, off windows
    (`program`), by the system for git; an empty or a relative entry names a
    folder by the current one, which can be the place."""
    said = kept.get("PATH")
    if said is not None:
        kept["PATH"] = os.pathsep.join(
            f for f in said.split(os.pathsep) if os.path.isabs(f.strip('"')))
    return kept


# PATH as it was read -> the git.exe found in it
PROGRAMS = {}


def program():
    """-> the first word of every git command agentweft runs. windows looks a
    bare name up in the current folder and in this process's PATH, never in
    the PATH handed to the program, so there it is the full path of the first
    git.exe in the full folders of PATH. raises FileNotFoundError when they
    hold none."""
    if os.name != "nt":
        return "git"
    path = os.environ.get("PATH", "")
    if path not in PROGRAMS:
        for folder in full_path({"PATH": path})["PATH"].split(os.pathsep):
            found = os.path.join(folder.strip('"'), "git.exe")
            if folder and os.path.isfile(found):
                PROGRAMS[path] = found
                break
        else:
            raise FileNotFoundError("git is not on PATH: none of its full"
                                    " folders holds git.exe")
    return PROGRAMS[path]


def env(base=None):
    """-> the environment agentweft's own git starts with: `base` (or this
    process's) without the provider credentials, since a command the place's
    config names runs with git's environment. this file loaded by its path,
    outside the package, leaves out every name shaped as a secret as well."""
    base = os.environ if base is None else base
    if not PACKAGED:
        # the shell-write hook loads this file by its path under `python -I`,
        # where the package does not import, or imports another copy of it
        return full_path({
            k: v for k, v in base.items()
            if k.upper() not in CREDENTIALS + (KEY_FILE,)
            and not k.upper().startswith(CREDENTIAL_PREFIXES)
            # without it the COUNT left behind makes every git refuse to
            # start
            and (git_config_key(k) or not secret_shaped(k))})
    from agentweft.guardrails.gates.base import stripped

    # a status would else take the lock of the place's index to note file times
    # in it, and a `git add` the person types at that moment fails on the lock
    return full_path(dict(stripped(base), GIT_OPTIONAL_LOCKS="0"))


def _leading(args):
    """-> the options in `args` before the git command, which say where it
    runs and what config it reads."""
    out, i = [], 0
    while i < len(args) and str(args[i]).startswith("-"):
        step = 2 if args[i] in TAKES_VALUE else 1
        out += args[i:i + step]
        i += step
    return out


def hooks_off(*leading):
    """-> `-c hook.<name>.enabled=false` for every hook name in the config a
    git started with `leading` reads, [] when it names none. raises Refused
    when git cannot read that config or a name cannot be spelled in a `-c`;
    OSError when git does not start."""
    try:
        r = subprocess.run([program()] + list(OFF) + list(leading)
                           + ["config", "-z", "--includes", "--get-regexp",
                              r"^hook\."], capture_output=True, timeout=30,
                           env=env())
    except subprocess.TimeoutExpired:
        raise Refused("git took over 30s to list the config's hooks")
    if r.returncode == 1 and not r.stdout:
        return []
    err = r.stderr if isinstance(r.stderr, str) else (r.stderr or b"").decode(
        "utf-8", "replace")
    if r.returncode != 0:
        raise Refused("git could not read the config, so no hook in it can "
                      "be switched off (exit " + str(r.returncode) + "): "
                      + err.strip()[:200])
    out = r.stdout if isinstance(r.stdout, bytes) else r.stdout.encode()
    names = []
    for entry in out.split(b"\0"):
        if not entry:
            continue
        raw = entry.split(b"\n", 1)[0]
        if SPELLS_BYTES:
            # subprocess turns each argument back into bytes with os.fsencode
            key = os.fsdecode(raw)
        else:
            try:
                key = raw.decode("utf-8")
            except UnicodeDecodeError:
                raise Refused("a hook key in the config is not utf-8, and "
                              "this platform's command line cannot carry "
                              "it: " + repr(raw[:80]))
        if not key.startswith("hook."):
            raise Refused("git listed a key that is no hook key: "
                          + key[:80])
        if key.count(".") == 1:
            continue
        name = key[len("hook."):key.rindex(".")]
        if "=" in name:
            raise Refused(key + " names a hook no -c can switch off")
        if name not in names:
            names.append(name)
    flags = []
    for name in names:
        flags += ["-c", "hook." + name + ".enabled=false"]
    return flags


def argv(*args):
    """-> git (`program`) with the place's fsmonitor and hooks off, then
    `args`. raises Refused when the hook switches push a windows command
    line, git's full path taken at its longest, to LIMIT characters or
    more."""
    flags = hooks_off(*_leading(args))
    rest = list(OFF) + flags + list(args)
    if flags and CHECKS_LENGTH:
        line = len(subprocess.list2cmdline(["git"] + rest).encode(
            "utf-16-le")) // 2
        if line + LAUNCHER >= LIMIT:
            raise Refused("switching off the " + str(len(flags) // 2)
                          + " hooks the config names makes a command line of "
                          + str(line) + " characters, and windows starts "
                          "none of " + str(LIMIT) + " or more once a "
                          "launcher puts git's full path, up to "
                          + str(LAUNCHER) + " characters more, in front")
    return [program()] + rest


def check(place):
    """refuse a run on `place` before its first step when agentweft's own
    git would refuse there: raises ValueError naming why. -> a line for the
    person when the place is in a repo and there is no git to read it with,
    "" otherwise. a git that does not start, or a folder that is not there,
    is left to the calls that need them."""
    if not os.path.isdir(str(place)):
        return ""
    try:
        argv("-C", str(place), "status")
    except Refused as e:
        raise ValueError("agentweft runs git in " + str(place) + " only with"
                         " every hook its config declares switched off, and"
                         " it cannot here: " + str(e) + ". fix that config,"
                         " then start the run again")
    except FileNotFoundError:
        if in_repo(place):
            return ("git is not on PATH (only its full folders are looked"
                    " in), so what this run changes in " + str(place)
                    + " is not recorded")
    except OSError:
        pass
    return ""


def in_repo(place):
    """whether `place`, or a folder above it, holds a `.git`."""
    here = os.path.realpath(str(place))
    while not os.path.lexists(os.path.join(here, ".git")):
        if os.path.dirname(here) == here:
            return False
        here = os.path.dirname(here)
    return True

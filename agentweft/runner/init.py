"""`agentweft init`: the one choice a first run needs from the operator.

the first run on someone else's machine needed a claude settings file nobody
had written down, and a run once refused a line init itself had written into
the project. so init asks only how the models are reached (the connector);
over a connectors file already there it asks first whether to keep it. every
other setting keeps the default the runner uses anyway: init writes them,
commented out, into the operator's settings file in their own folder
(`settings.operator_home`), where a place's files cannot reach, and says in
one line that they stand at their defaults, naming any that does not;
`agentweft settings` says each. then the setup check and one next step.
nothing is written into the folder init is started in.
"""
import re
import sys
from pathlib import Path

from . import settings

YES = ("y", "yes")
# how a connector reaches its models, by its auth kind, in the operator's
# words; `{binary}` is the adapter's own program
HOW = {"login": "already logged in: {binary}'s own login (a subscription or"
                " a console login), nothing to hand it",
       "key": "an API key, read at each call from the file AGENTWEFT_KEY_FILE"
              " names",
       "cloud-chain": "a cloud account's own login (a profile and a region)",
       "none": "no credential"}
# the provider an endpoint kind stands for, as the operator would name it
PROVIDER = {"anthropic": "claude"}


class Choice(object):
    """one connector init can offer: a built-in one an installed adapter
    serves."""

    __slots__ = ("name", "provider", "how", "said")

    def __init__(self, name, provider, how, said):
        self.name, self.provider, self.how, self.said = \
            name, provider, how, said


def offered():
    """-> the Choices for every built-in connector but the stub, in the
    order the built-ins are declared: the provider from its endpoint, how it
    connects from its auth kind."""
    from agentweft.providers import connectors

    out = []
    for name, block in connectors.BUILT_IN.items():
        adapter = connectors.ADAPTERS.get(block.get("adapter"))
        if adapter is None or block.get("adapter") == "stub":
            continue
        kind = (block.get("endpoint") or {}).get("kind") or block["adapter"]
        auth = (block.get("auth") or {}).get("kind") or "none"
        said = HOW.get(auth, auth).format(binary=adapter.binary or
                                          block["adapter"])
        out.append(Choice(name, PROVIDER.get(kind, kind), auth, said))
    return out


def picked(said, among):
    """-> the one of `among` (words) `said` names, by the word or its
    number, None for neither."""
    said = said.strip().lower()
    if said.isdigit() and 0 < int(said) <= len(among):
        return among[int(said) - 1]
    return said if said in among else None


def a_file(said):
    """-> the file `said` names (quotes and ~ taken off), None when it names
    none."""
    said = said.strip().strip('"\'')
    if not said:
        return None
    path = Path(said).expanduser()
    return path if path.is_file() else None


def ask(question, among, words, files=False):
    """-> the one of `among` the operator picks; the first on a blank
    line. `words` is what follows each on its line. with `files`, the path
    of an existing file typed in place of a word comes back as that path."""
    if len(among) == 1:
        return among[0]
    print(question)
    for n, (word, said) in enumerate(zip(among, words), 1):
        print("  " + str(n) + ". " + word + said)
    while True:
        got = input("[" + among[0] + "]: ")
        if not got.strip():
            return among[0]
        found = picked(got, among)
        if found is not None:
            return found
        path = a_file(got) if files else None
        if path is not None:
            return path
        print("  one of: " + ", ".join(among) + ", or its number"
              + (", or the path of a connectors file" if files else ""))


CUSTOM = "custom"
CUSTOM_SAID = ": a gateway, Bedrock, a local server or the operator's own adapter"
HOW_TO = "docs/connectors.md and docs/adapters.md say how to write one"
KEEP = "keep as is"


def connector(yes, there=None):
    """-> the Choice the operator picks: the provider, then how it
    connects; or, for a custom provider, the path of a connectors file the
    operator wrote, None for none. a path typed at the first question is a
    custom one. `there` is the operator's connectors file when one is there
    already: the first question then offers KEEP first, and `yes` keeps it;
    else `yes` takes the first of each."""
    choices = offered()
    providers = list(dict.fromkeys(c.provider for c in choices))
    if yes:
        return KEEP if there is not None else choices[0]
    if there is None:
        provider = ask("which provider runs the models",
                       providers + [CUSTOM],
                       [" (default)"] + [""] * (len(providers) - 1)
                       + [CUSTOM_SAID], files=True)
    else:
        provider = ask(str(there) + " is already there; the connectors"
                       " init leaves or writes", [KEEP] + providers
                       + [CUSTOM], [" (default)"] + [""] * len(providers)
                       + [CUSTOM_SAID], files=True)
    if provider == KEEP or isinstance(provider, Path):
        return provider
    if provider == CUSTOM:
        print("a connectors file the operator wrote is copied into the"
              " operator's agentweft folder; " + HOW_TO)
        got = input("its path (Enter for none): ").strip().strip('"\'')
        return Path(got).expanduser() if got else None
    mine = [c for c in choices if c.provider == provider]
    how = ask("how agentweft reaches " + provider + "'s models",
              [c.how for c in mine], [": " + c.said for c in mine])
    return [c for c in mine if c.how == how][0]


def own_file(path):
    """-> (the text of the connectors file at `path`, its default connector
    or "") when the schema takes it; raises ValueError saying why not."""
    import yaml
    from agentweft.providers import connectors

    if path is None:
        raise ValueError("no connectors file given, so nothing was written;"
                         " " + HOW_TO + ", and `agentweft init` again takes"
                         " its path")
    try:
        text = path.read_text(encoding="utf-8")
        data = yaml.safe_load(text)
    except OSError as e:
        bad = ["could not be read: " + (e.strerror or type(e).__name__)]
    except (UnicodeDecodeError, yaml.YAMLError):
        bad = ["is not YAML, so not a connectors file"]
    else:
        bad = ["is empty"] if data is None else connectors.check_file(data)
    if bad:
        raise ValueError(str(path) + ": " + "; ".join(bad) + "; nothing was"
                         " written. " + HOW_TO)
    return text, str((data.get("select") or {}).get("default") or "")


def there():
    """-> the connectors file in the operator's folder when one is there and
    no AGENTWEFT_CONNECTORS names another, else None."""
    from agentweft.providers import connectors

    if connectors.named_path() is not None:
        return None
    path = settings.operator_home() / connectors.FILE
    return path if path.exists() else None


def operator_file(choice):
    """-> (what init says about the operator's connectors file, whether it
    names a connector already). with `choice` None nothing is written; else
    a file naming `choice` is written, an earlier one kept aside
    (`aside`)."""
    from agentweft.providers import connectors

    named = connectors.named_path()
    if named is not None:
        return (connectors.ENV + " names " + str(named) + ", the connectors"
                " file runs read; init leaves it as it is"), True
    path = settings.operator_home() / connectors.FILE
    if choice is None:
        if path.exists():
            return str(path) + ": already there, left as it is", True
        return "", False
    said = aside(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("version: 1\nselect:\n  default: " + choice.name + "\n",
                    encoding="utf-8")
    return said + "wrote " + str(path), False


def aside(path):
    """-> what init says on moving an earlier file at `path` to
    `<path>.old` before writing a new one, "" when there is none."""
    if not path.exists():
        return ""
    old = path.with_name(path.name + ".old")
    path.replace(old)
    return "the earlier " + path.name + " is kept at " + str(old) + "\n"


def copied(path):
    """-> what init says on copying the operator's own connectors file at
    `path` to their agentweft folder; raises ValueError, writing nothing,
    when the schema would refuse it there."""
    from agentweft.providers import connectors

    text, default = own_file(path)
    target = settings.operator_home() / connectors.FILE
    said = aside(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return (said + "copied " + str(path) + " to " + str(target)
            + "\nthe connector: " + (default or connectors.DEFAULT
                                     + ", the built-in default: the file"
                                     " selects none"))


def settings_file(force):
    """-> what init says about the operator's settings file: written with
    every default commented out when it is not there; rewritten with
    `force`, keeping each line the operator set; else left."""
    path = settings.operator_home() / settings.SETTINGS_FILE
    if path.exists() and not force:
        return path, str(path) + ": already there, left as it is"
    kept = []
    if path.exists():
        kept = [l for l in path.read_text(encoding="utf-8").splitlines()
                if l.strip() and not l.strip().startswith("#")]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(settings.template(kept, gate_python()), encoding="utf-8")
    return path, "wrote " + str(path)


def gate_python():
    """-> the full path a gate's bare `python` starts where init runs, ""
    for none (`gates/interpreter.py`)."""
    from agentweft.guardrails.gates import interpreter

    try:
        return interpreter.found("python").path
    except interpreter.NoInterpreter:
        return ""


def summary():
    """-> the one closing line on the settings init did not ask about: at
    their defaults, naming each one that is not."""
    off = [settings.env_name(k) + "=" + settings.shown(settings.get(k))
           for k in sorted(settings.ABOUT) if k != "provider"
           and settings.shown(settings.get(k))
           != settings.shown(settings.DEFAULTS.get(k))]
    return ("settings at their defaults" + (", except " + ", ".join(off)
                                            if off else "")
            + "; `agentweft settings` lists them")


def found(folder, flow):
    """-> `folder` as a path to type when it holds `flow`, or "" when there
    is none: `pip install .` does not carry it, a clone does."""
    if (Path(folder) / flow / "flow.yaml").is_file():
        return folder
    beside = Path(__file__).resolve().parents[2] / folder
    if (beside / flow / "flow.yaml").is_file():
        return str(beside)
    return ""


PLAIN = re.compile(r"^[A-Za-z0-9_./:@+-]+$")


def quoted(path):
    """-> `path` as a command line takes it in bash, cmd and powershell
    alike: forward slashes, in double quotes unless it is plain. a
    backslash outside quotes is eaten by bash."""
    path = path.replace("\\", "/")
    return path if PLAIN.match(path) and not path.startswith("/") \
        and ":" not in path else '"' + path + '"'


def quick_start(checked=()):
    """-> the one next-step line: the first FAIL line of the setup check
    `checked` when there is one, else a run on the fake provider, at $0."""
    failed = [l for l in checked if l.level == "FAIL"]
    if failed:
        return ["next: the line FAIL " + failed[0].what + " above first;"
                " `agentweft doctor` checks the setup again"]
    where = found("examples", "minimal")
    if where:
        return ["next, at $0: agentweft minimal --force --flows "
                + quoted(where)]
    return ["next, from a clone, at $0: agentweft minimal --force --flows"
            " examples"]


HELP = """usage: agentweft init [--yes] [--force]

asks one thing: which provider runs the models and how agentweft reaches
them (the connector a flow that names none runs on). that file is
connectors.yml in the operator's agentweft folder (AGENTWEFT_HOME, else the
user config folder). the provider is claude (the default) or custom: a
gateway, Bedrock, a local server or the operator's own adapter, given as the
path of a connectors file the operator wrote (typed at the first question,
or after custom), which is copied there when the schema takes it; with none,
init points to docs/connectors.md and docs/adapters.md and writes nothing.
when connectors.yml is there already, the first question is keep as is (the
default), claude or custom; a file replaced is kept beside it as
connectors.yml.old. every other setting keeps its default; init writes each,
commented out, into settings.env in the same folder and says in one line
that they stand at their defaults, naming any that does not (`agentweft
settings` says each and where to change it). nothing is written into this
folder. then it checks the setup as `agentweft doctor` does and prints one
next step: the first FAIL line when the check has one. Ctrl+C or the end of
the input at a question writes nothing.

--yes     take the first answer and ask nothing (keep as is on a re-run)
--force   write settings.env again, keeping every line set in it"""

FLAGS = ("--yes", "--force")
NO_ANSWERS = ("init asks its question on stdin and the input ended before"
              " the answer, so nothing was written. `agentweft init --yes`"
              " takes the first answer and asks nothing")
CANCELLED = "init cancelled, nothing written"


def cmd_init():
    """agentweft init [--yes] [--force]"""
    given = sys.argv[2:]
    if "--help" in given or "-h" in given:
        print(HELP)
        return 0
    wrong = [a for n, a in enumerate(given) if a not in FLAGS
             and a != "--flows" and not (n and given[n - 1] == "--flows")]
    if wrong:
        print("init takes --yes and --force, not " + ", ".join(wrong)
              + "\n\n" + HELP)
        return 1
    yes = "--yes" in given
    try:
        settings.operator_home()
    except ValueError as e:
        print(str(e))
        return 1
    from .engine import load_env

    try:
        load_env()
    except ValueError:
        # the setup check at the end prints it as its settings line
        pass
    said, named = operator_file(None)
    earlier = there()
    if not named or earlier is not None:
        try:
            choice = connector(yes, earlier)
        except EOFError:
            print()
            print(NO_ANSWERS)
            return 1
        except KeyboardInterrupt:
            print()
            print(CANCELLED)
            return 130
        if choice == KEEP:
            pass
        elif isinstance(choice, Choice):
            said, _ = operator_file(choice)
            said = said + "\nthe connector: " + choice.name + " (" \
                + choice.provider + ", " + choice.how + ")"
        else:
            try:
                said = copied(choice)
            except ValueError as e:
                print(str(e))
                return 1
    print(said)
    print(settings_file("--force" in given)[1])
    print(summary())
    from . import doctor

    print()
    print("the setup, as agentweft doctor checks it:")
    checked = doctor.checked(sys.argv)[0]
    for line in checked:
        print(line.text())
    print()
    for line in quick_start(checked):
        print(line)
    return 0

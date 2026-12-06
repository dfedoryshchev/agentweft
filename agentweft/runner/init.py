"""`agentweft init`: the one choice a first run needs from the operator.

the first run on someone else's machine needed a claude settings file nobody
had written down, and a run once refused a line init itself had written into
the project. so init asks only how the models are reached (the connector),
and only when the operator's connectors file does not say it yet. every
other setting keeps the default the runner uses anyway: init writes them,
commented out, into the operator's settings file in their own folder
(`settings.operator_home`), where a place's files cannot reach, and prints
each with where to change it. nothing is written into the folder init is
started in.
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


def ask(question, among, words):
    """-> the one of `among` the operator picks; the first on a blank
    line. `words` says each, one a line."""
    if len(among) == 1:
        return among[0]
    print(question)
    for n, (word, said) in enumerate(zip(among, words), 1):
        print("  " + str(n) + ". " + word + ": " + said)
    while True:
        got = input("[" + among[0] + "]: ")
        if not got.strip():
            return among[0]
        found = picked(got, among)
        if found is not None:
            return found
        print("  one of: " + ", ".join(among) + ", or its number")


def connector(yes):
    """-> the Choice the operator picks: the provider, then how it
    connects. `yes` takes the first of each."""
    choices = offered()
    providers = list(dict.fromkeys(c.provider for c in choices))
    if yes:
        return choices[0]
    provider = ask("which provider runs the models", providers,
                   [", ".join(c.how for c in choices if c.provider == p)
                    for p in providers])
    mine = [c for c in choices if c.provider == provider]
    how = ask("how agentweft reaches " + provider + "'s models",
              [c.how for c in mine], [c.said for c in mine])
    return [c for c in mine if c.how == how][0]


def operator_file(choice):
    """-> (what init says about the operator's connectors file, whether it
    names a connector already): a file there is the operator's and is never
    written over; with none, one naming `choice` is written."""
    from agentweft.providers import connectors

    named = connectors.named_path()
    if named is not None:
        return (connectors.ENV + " names " + str(named) + ", the connectors"
                " file runs read; init leaves it as it is"), True
    path = settings.operator_home() / connectors.FILE
    if path.exists():
        return str(path) + ": already there, left as it is", True
    if choice is None:
        return "", False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("version: 1\nselect:\n  default: " + choice.name + "\n",
                    encoding="utf-8")
    return "wrote " + str(path), False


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
    path.write_text(settings.template(kept), encoding="utf-8")
    return path, "wrote " + str(path)


def summary(path):
    """-> the closing lines: every setting init did not ask about, its
    value in force now and where to change it."""
    out = ["", "every other setting keeps its default. to change one, take"
           " the # off its line in " + str(path) + " (or set it in the"
           " shell):"]
    width = max(len(settings.env_name(k)) for k in settings.ABOUT)
    for key in sorted(settings.ABOUT):
        if key == "provider":
            continue
        name = settings.env_name(key)
        now = settings.shown(settings.get(key))
        out.append("  " + name.ljust(width) + "  " + now)
        out.append("  " + " " * width + "  first matters: "
                   + settings.ABOUT[key][1])
    out.append("a spec file says what the project must do: a run checks its"
               " change against it")
    out.append("and parks for the operator rather than rewrite a line of it.")
    out.append("what each setting does, in plain words: agentweft settings")
    return out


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


def quick_start():
    where = found("examples", "minimal")
    out = ["", "to try it on the fake provider, at $0, then on a project:"]
    if where:
        out.append("  agentweft minimal --force --flows " + quoted(where))
    else:
        out.append("  agentweft minimal --force --flows examples"
                   "    (from a clone of agentweft)")
    real = ('  agentweft fix-with-test --workdir <the project> '
            '--task "<the bug, in one line>"')
    flows = found("flows", "fix-with-test")
    if flows == "flows":
        out.append(real)
    elif flows:
        out.append(real + " --flows " + quoted(flows))
    else:
        out.append(real + "    (from a clone of agentweft)")
    out.append("docs/quickstart.md walks both.")
    return out


HELP = """usage: agentweft init [--yes] [--force]

asks one thing: which provider runs the models and how agentweft reaches
them (the connector a flow that names none runs on), and only when the
operator's connectors file does not name one yet. that file is connectors.yml
in the operator's agentweft folder (AGENTWEFT_HOME, else the user config
folder). every other setting keeps its default; init writes each, commented
out, into settings.env in the same folder and prints it with where to change
it. nothing is written into this folder. then it checks the setup as
`agentweft doctor` does and prints the quick start.

--yes     take the first answer and ask nothing
--force   write settings.env again, keeping every line set in it"""

FLAGS = ("--yes", "--force")
NO_ANSWERS = ("init asks its question on stdin and the input ended before"
              " the answer, so nothing was written. `agentweft init --yes`"
              " takes the first answer and asks nothing")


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
    if not named:
        try:
            choice = connector(yes)
        except EOFError:
            print()
            print(NO_ANSWERS)
            return 1
        said, _ = operator_file(choice)
        said = said + "\nthe connector: " + choice.name + " (" \
            + choice.provider + ", " + choice.how + ")"
    print(said)
    path, wrote = settings_file("--force" in given)
    print(wrote)
    for line in summary(path):
        print(line)
    from . import doctor

    print()
    print("the setup, as agentweft doctor checks it:")
    for line in doctor.checked(sys.argv)[0]:
        print(line.text())
    for line in quick_start():
        print(line)
    return 0

"""`agentweft init`: the one choice a first run needs from the operator.

the first run on someone else's machine needed a claude settings file nobody
had written down, and a run once refused a line init itself had written into
the project. so init asks only how the models are reached (the connector): the
adapter in plain words, where it connects, how it signs in (the kinds that
fit), and a model per tier for an adapter with no model of its own; over a
connectors file already there it asks first whether to keep it. every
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
# core's adapters as init offers them: the plain words, then what each does
WORDS = {"claude-cli": ("Claude Code CLI", "runs the operator's installed"
                        " claude, which edits files"),
         "anthropic-messages": ("Messages API", "agentweft's own http client"
                                " for text steps, no file edits")}
WHERE = {"anthropic": ("Anthropic", "direct to Anthropic's own API"),
         "gateway": ("gateway", "a gateway in front of the model, its URL"
                     " asked next"),
         "bedrock": ("Bedrock", "Amazon Bedrock, its region and profile"
                     " asked next"),
         "local": ("local", "a server on this machine or the network, its"
                   " URL asked next")}
SIGNS = {"login": "claude's own login (a subscription or a console login),"
                  " nothing to hand it",
         "key": "an API key, read from a file at each call",
         "cloud-chain": "the AWS profile's own login, never a secret",
         "none": "no credential"}
BUILT_IN_KEY = ("an API key, read at each call from the file"
                " AGENTWEFT_KEY_FILE names")
GATEWAY_KEY = ("an API key, read from a file at each call and sent as a"
               " bearer token")
LOCAL_URL = "http://127.0.0.1:8080"
REGION = "us-east-1"
TIERS = ("light", "standard", "strong", "frontier")
# the tier a step that asks none runs on, where the adapter has no model
NEEDED = "standard"


class Setup(object):
    """what the questions settled: the adapter, the endpoint, the auth and
    the models, all as the connectors file writes them."""

    __slots__ = ("adapter", "endpoint", "auth", "models")

    def __init__(self, adapter, endpoint, auth, models=None):
        self.adapter, self.endpoint, self.auth, self.models = \
            adapter, endpoint, auth, models

    def built_in(self):
        """-> the built-in connector this setup is, None for none."""
        from agentweft.providers import connectors

        for name, block in connectors.BUILT_IN.items():
            if (block.get("adapter"), block.get("endpoint"),
                    (block.get("auth") or {}).get("kind")) == (
                    self.adapter, self.endpoint, self.auth.get("kind")) \
                    and set(self.auth) == {"kind"} and not self.models:
                return name
        return None

    def name(self):
        kind = self.endpoint["kind"]
        return self.adapter if kind == "anthropic" else kind

    def said(self):
        from agentweft.providers import connectors

        kind = self.endpoint["kind"]
        return ((self.built_in() or self.name()) + " (" + plain_of(
            self.adapter, connectors.ADAPTERS.get(self.adapter)) + ", "
            + WHERE.get(kind, (kind,))[0] + ", " + self.auth["kind"] + ")")


def plugged_adapters():
    """-> [(name, class)] of every adapter an installed package declares
    under the adapters entry point that core does not have; one that does
    not load is left out."""
    from importlib.metadata import entry_points

    from agentweft.providers import connectors, schema

    out = []
    for point in sorted(entry_points(group=connectors.ADAPTER_GROUP),
                        key=lambda p: p.name):
        if point.name in schema.ADAPTERS:
            continue
        try:
            cls = connectors.installed_adapter(point.name)
        except Exception:
            continue
        if cls is not None:
            out.append((point.name, cls))
    return out


def auth_plugs():
    """-> the auth kinds installed packages declare under the auth entry
    point, sorted; none is loaded here."""
    from importlib.metadata import entry_points

    from agentweft.providers import connectors, schema

    return sorted(p.name for p in entry_points(group=connectors.AUTH_GROUP)
                  if p.name not in schema.AUTH_KINDS)


NO_ENDPOINT = ("{adapter} is not offered: it declares no endpoint kind"
               " (`endpoints`), and a connector needs one; custom takes a"
               " connectors file for it")


def adapters():
    """-> [(name, class)] init offers: core's, then the installed ones that
    declare an endpoint kind, each one left out said."""
    from agentweft.providers import connectors

    out = [(n, connectors.ADAPTERS[n]) for n in WORDS
           if n in connectors.ADAPTERS]
    for name, cls in plugged_adapters():
        if endpoints_of(name, cls):
            out.append((name, cls))
        else:
            print(NO_ENDPOINT.format(adapter=plain_of(name, cls)))
    return out


def plain_of(name, cls=None):
    if name in WORDS:
        return WORDS[name][0]
    return getattr(cls, "plain", None) or name


def endpoints_of(name, cls):
    from agentweft.providers import connectors

    return tuple(connectors.ENDPOINTS.get(name)
                 or getattr(cls, "endpoints", ()) or ())


def signs_in(name, cls, endpoint):
    """-> the auth kinds that fit adapter `name` on endpoint kind
    `endpoint`, the default first: a login only direct to Anthropic, a cloud
    chain only to its cloud, no credential first for a local server; then
    every installed auth plug wherever a key fits."""
    if endpoint == "bedrock":
        return ["cloud-chain"]
    if name == "claude-cli":
        kinds = ["login", "key"] if endpoint == "anthropic" else ["key"]
    elif name == "anthropic-messages":
        kinds = {"anthropic": ["key"], "local": ["none", "key"]}.get(
            endpoint, ["key", "none"])
    else:
        said = list(getattr(cls, "auth_kinds", None)
                    or ("login", "key", "none"))
        kinds = [k for k in said if k != "cloud-chain" and (
            k != "login" or (endpoint == "anthropic"
                             and getattr(cls, "first_party", ())))]
        if endpoint == "local" and "none" in kinds:
            kinds.remove("none")
            kinds.insert(0, "none")
    if "key" in kinds:
        kinds += [k for k in auth_plugs() if k not in kinds]
    return kinds


def picked(said, among):
    """-> the one of `among` (words) `said` names, by the word or its
    number, None for neither."""
    said = said.strip().lower()
    if said.isdigit() and 0 < int(said) <= len(among):
        return among[int(said) - 1]
    return next((w for w in among if w.lower() == said), None)


def a_file(said):
    """-> the file `said` names (quotes and ~ taken off), None when it names
    none."""
    said = said.strip().strip('"\'')
    if not said:
        return None
    path = Path(said).expanduser()
    return path if path.is_file() else None


def ask(question, options, files=False):
    """-> the word of `options` ([(word, what it does)]) the operator picks;
    the first, the default, on a blank line. one option is taken unasked and
    said. with `files`, the path of an existing file typed in place of a
    word comes back as that path."""
    among = [w for w, _ in options]
    if len(among) == 1 and not files:
        print(question + ": " + among[0] + ", the one that fits")
        return among[0]
    print(question)
    for n, (word, said) in enumerate(options, 1):
        print("  " + str(n) + ". " + word + (" (default)" if n == 1 else "")
              + (": " + said if said else ""))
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
CUSTOM_SAID = ("a connectors file the operator wrote, for a gateway,"
               " Bedrock, a local server or the operator's own adapter")
HOW_TO = "docs/connectors.md and docs/adapters.md say how to write one"
KEEP = "keep as is"
AGAIN = "set up again"


def text(question, default="", check=None, needed=""):
    """-> the operator's answer to a free question, `default` on a blank
    line; with no default, `needed` says why one is asked for. `check(said)`
    says why an answer is refused, "" when it is taken; refused or blank
    with no default, the question is asked again."""
    mark = (" (default " + default + ")" if default
            else " (needed: " + needed + ")" if needed
            else " (default none)")
    while True:
        said = input(question + mark + ": ").strip().strip('"\'')
        if not said:
            if default or not needed:
                return default
            print("  " + needed)
            continue
        why = check(said) if check else ""
        if not why:
            return said
        print("  " + why)


def url_refused(said):
    from urllib.parse import urlsplit

    from agentweft.providers import egress

    if urlsplit(said).scheme not in ("http", "https") \
            or not egress.host_of(said):
        return ("not a URL with a host: write it as http(s)://host[:port]"
                "/path")
    return ""


def full_refused(said):
    from agentweft.providers import connectors

    return "" if connectors.full(said) else ("a full path, or one that"
                                             " starts with ~")


def custom():
    """-> the path of the connectors file the operator wrote, None for
    none."""
    print("a connectors file the operator wrote is copied into the"
          " operator's agentweft folder; " + HOW_TO)
    got = input("its path (default: none): ").strip().strip('"\'')
    return Path(got).expanduser() if got else None


def default_setup():
    return Setup("claude-cli", {"kind": "anthropic"}, {"kind": "login"})


def connector(yes, there=None):
    """-> what the operator picks: a Setup from the questions, KEEP, or
    the path of a connectors file the operator wrote (None for none); a
    path typed at the first question is that file. `there` is the
    operator's connectors file when one is there already: the first
    question is then keep as is, set up again or custom, and `yes` keeps
    it; else `yes` takes every default."""
    if yes:
        return KEEP if there is not None else default_setup()
    if there is not None:
        got = ask(str(there) + " is already there; what init does with it",
                  [(KEEP, "leave it byte for byte"),
                   (AGAIN, "answer the questions below and write a new one"),
                   (CUSTOM, CUSTOM_SAID)], files=True)
        if got == KEEP or isinstance(got, Path):
            return got
        if got == CUSTOM:
            return custom()
    return setup()


def setup():
    """-> the Setup the questions settle, or the custom file's path: how
    agentweft talks to the model, where it connects, how it signs in, and a
    model per tier when the adapter has no model of its own."""
    offered = adapters()
    words = [plain_of(n, c) for n, c in offered]
    got = ask("how agentweft talks to the model",
              [(w, WORDS[n][1] if n in WORDS else
                getattr(c, "does", "") or "an installed adapter, " + n)
               for w, (n, c) in zip(words, offered)]
              + [(CUSTOM, CUSTOM_SAID)], files=True)
    if isinstance(got, Path):
        return got
    if got == CUSTOM:
        return custom()
    name, cls = offered[words.index(got)]
    kind = ask("where it connects", [WHERE.get(k, (k, ""))
                                     for k in endpoints_of(name, cls)])
    kind = next((k for k, w in WHERE.items() if w[0] == kind), kind)
    endpoint = {"kind": kind}
    auth = {}
    if kind == "gateway":
        endpoint["base_url"] = text("the gateway's URL", check=url_refused,
                                    needed="a URL the calls go to")
    elif kind == "local":
        endpoint["base_url"] = text("the server's URL", LOCAL_URL,
                                    check=url_refused)
    elif kind == "bedrock":
        endpoint["region"] = text("the Bedrock region", REGION)
        profile = text("the AWS profile")
        auth = {"cloud": "aws"}
        if profile:
            auth["profile"] = profile
    built = name == "claude-cli" and kind == "anthropic"
    bearer = name == "claude-cli" and kind == "gateway"
    signs = ask("how it signs in", [(k, BUILT_IN_KEY if built and k == "key"
                                     else GATEWAY_KEY if bearer and k == "key"
                                     else SIGNS.get(k, "handed by the"
                                                    " installed auth plug "
                                                    + k))
                                    for k in signs_in(name, cls, kind)])
    auth = dict({"kind": signs}, **auth)
    made = Setup(name, endpoint, auth)
    if signs == "key" and not made.built_in():
        auth["file"] = text("the key file", str(
            settings.operator_home() / (made.name() + "-key")),
            check=full_refused)
        if bearer:
            from agentweft.providers import connectors

            auth["scheme"] = connectors.BEARER
    if getattr(cls, "needs_model", False):
        made.models = models_of(name, kind)
    return made


def models_of(name, kind):
    """-> {tier: {model}} the operator maps: each tier asked, its default the
    shipped claude ladder where the server is Anthropic's or a gateway in
    front of it; a tier with no default and no answer stays unmapped, but
    standard, which a step that asks no tier runs on."""
    from agentweft import tiers as table

    shipped = {}
    if name == "anthropic-messages" and kind != "local":
        shipped = table.load()["connectors"]["claude-sub"]["models"]
    out = {}
    for tier in TIERS:
        said = text("the " + tier + " model", (shipped.get(tier) or {}).get(
            "model", ""), needed="a step that asks no tier runs on it"
            if tier == NEEDED else "")
        if said:
            out[tier] = {"model": said}
    return out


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
    text = file_text(choice)
    said = aside(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return said + "wrote " + str(path), False


def file_text(made):
    """-> the connectors file for the Setup `made`: a built-in named under
    `select: default`, else a connector of its own declared and named there.
    raises ValueError with the schema's complaints, which a file init writes
    never has."""
    import yaml

    from agentweft.providers import connectors

    name = made.built_in()
    data = {"version": 1}
    if name is None:
        name = made.name()
        block = {"adapter": made.adapter, "endpoint": made.endpoint,
                 "auth": made.auth}
        if made.models:
            block["models"] = made.models
        data["connectors"] = {name: block}
    data["select"] = {"default": name}
    text = yaml.safe_dump(data, sort_keys=False, default_flow_style=False)
    bad = connectors.check_file(yaml.safe_load(text))
    if bad:
        raise ValueError("init would write a connectors file the schema"
                         " refuses (" + "; ".join(bad) + "), so nothing was"
                         " written. " + HOW_TO)
    return text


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
    from . import doctor

    if any(l.level == doctor.FAIL for l in checked):
        return [doctor.closing(checked)]
    where = found("examples", "minimal")
    if where:
        return ["next, at $0: agentweft minimal --force --flows "
                + quoted(where)]
    return ["next, from a clone, at $0: agentweft minimal --force --flows"
            " examples"]


HELP = """usage: agentweft init [--yes] [--force]

asks for the connector a flow that names none runs on, written to
connectors.yml in the operator's agentweft folder (AGENTWEFT_HOME, else the
user config folder): how agentweft talks to the model (the adapter:
Claude Code CLI is claude-cli, Messages API is anthropic-messages, then any
adapter an installed package declares), where it connects (Anthropic, a
gateway URL, a Bedrock region and profile, a local server URL), how it signs
in (only the kinds that fit: a login only direct to Anthropic, no credential
the default for a local server, plus any kind an installed package declares
under agentweft.auth), and a model per tier when the adapter has no model of
its own. Enter takes the default each question marks. custom is the path of
a connectors file the operator wrote (typed at the first question, or after
custom), copied there when the schema takes it; with none, init points to
docs/connectors.md and docs/adapters.md and writes nothing. what init writes
passes the connectors schema. when connectors.yml is there already, the
first question is keep as is (the default), set up again or custom; a file
replaced is kept beside it as connectors.yml.old. every other setting keeps
its default; init writes each,
commented out, into settings.env in the same folder and says in one line
that they stand at their defaults, naming any that does not (`agentweft
settings` says each and where to change it). nothing is written into this
folder. then it checks the setup as `agentweft doctor` does and prints one
next step: the first FAIL line when the check has one. Ctrl+C or the end of
the input at a question writes nothing.

--yes     take every default and ask nothing: Claude Code CLI, Anthropic,
          login (keep as is on a re-run)
--force   write settings.env again, keeping every line set in it"""

FLAGS = ("--yes", "--force")
NO_ANSWERS = ("init asks its question on stdin and the input ended before"
              " the answer, so nothing was written. `agentweft init --yes`"
              " takes every default and asks nothing")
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
        elif isinstance(choice, Setup):
            try:
                said, _ = operator_file(choice)
            except ValueError as e:
                print(str(e))
                return 1
            said = said + "\nthe connector: " + choice.said()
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

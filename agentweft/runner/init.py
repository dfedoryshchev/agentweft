"""`agentweft init`: the one choice a first run needs from the operator.

the first run on someone else's machine needed a claude settings file nobody
had written down, and a run once refused a line init itself had written into
the project. so init asks only how the models are reached (the connector),
top-down by kind and built from the adapters installed, never from a list of
products: how steps run (a runner, an API, or custom: a connectors file the
operator wrote), which runner or which provider, where a runner's model
comes from, how it signs in (the kinds that fit), and a model per tier only
where the provider has no default map. each adapter says what init offers
through its class (`kind`, `plain`, `endpoints`, `auth_kinds`,
`first_party`, `providers`, `wire`, `model_routes`); the adapter the answers
resolve to is named once, in the closing summary. over a connectors file
already there it asks first whether to keep it. every other setting keeps
the default the runner uses anyway: init writes them, commented out, into
the operator's settings file in their own folder (`settings.operator_home`),
where a place's files cannot reach, and says in one line that they stand at
their defaults, naming any that does not; `agentweft settings` says each.
then the setup check, brief, how to drive runs from a client whose program
is on PATH, and one next step. nothing is written into the folder init is
started in.
"""
import ipaddress
import os
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit

from . import settings

RUNNER, API = "runner", "api"
URL = "a URL"
# the endpoint kinds a base_url names, and the one a cloud chain signs in to
OPEN = ("gateway", "local")
CLOUD = "bedrock"
NOTES = {"gateway": "its URL asked next",
         "local": "its URL asked next",
         CLOUD: "its region and AWS profile asked next"}
EXAMPLES = 3
RUNNER_SAID = "a program on this machine runs each step and edits the files"
API_SAID = "agentweft calls the model over http, for text steps, no file edits"
URL_SAID = ("a gateway or a server the operator runs; its address and the"
            " format it speaks asked next")
SIGNS = {"login": "the runner's own login (a subscription or a console"
                  " login), nothing to hand it",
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
    the models, all as the connectors file writes them; the connector's
    name, and the runner or provider and where it connects in plain
    words."""

    __slots__ = ("adapter", "endpoint", "auth", "models", "called", "plain",
                 "where")

    def __init__(self, adapter, endpoint, auth, models=None, called="",
                 plain="", where=""):
        self.adapter, self.endpoint, self.auth, self.models = \
            adapter, endpoint, auth, models
        self.called, self.plain, self.where = called, plain, where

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
        return self.called or self.endpoint["kind"]

    def said(self):
        return ((self.built_in() or self.name()) + " (" + ", ".join(
            w for w in (self.plain, self.where, self.auth["kind"]) if w)
            + ") (adapter: " + self.adapter + ")")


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


LEFT_OUT = ("{adapter} is not offered: init offers an adapter by its kind"
            " (`kind`: runner or api) and the endpoint kinds it reaches"
            " (`endpoints`), and it declares one of them not; custom takes a"
            " connectors file for it")


def kind_of(name, cls):
    """-> runner or api for an adapter init can offer, "" for any other."""
    kind = getattr(cls, "kind", None)
    return kind if kind in (RUNNER, API) and endpoints_of(name, cls) else ""


def adapters():
    """-> [(name, class)] init offers: those registered, then the installed
    ones, each that declares a kind and an endpoint kind; a plugged one left
    out is said."""
    from agentweft.providers import connectors

    out = [(n, c) for n, c in connectors.ADAPTERS.items() if kind_of(n, c)]
    for name, cls in plugged_adapters():
        if any(n == name for n, _ in out):
            continue
        if kind_of(name, cls):
            out.append((name, cls))
        else:
            print(LEFT_OUT.format(adapter=plain_of(name, cls)))
    return out


def plain_of(name, cls=None):
    return getattr(cls, "plain", None) or name


def endpoints_of(name, cls):
    from agentweft.providers import connectors

    return tuple(getattr(cls, "endpoints", ()) or connectors.ENDPOINTS.get(
        name) or ())


def signs_in(cls, endpoint, own):
    """-> the auth kinds of adapter `cls` that fit endpoint kind `endpoint`,
    the default first: a cloud chain only to its cloud and nothing else
    there, a login only to the adapter's own hosts (`own`, an endpoint with
    no base_url), no credential never to them and first for a server of
    one's own; then every installed auth plug wherever a key fits."""
    if endpoint == CLOUD:
        return ["cloud-chain"]
    said = list(getattr(cls, "auth_kinds", None) or ("login", "key", "none"))
    mine = own and endpoint not in OPEN
    kinds = [k for k in said if k != "cloud-chain"
             and (k != "login" or (mine and getattr(cls, "first_party", ())))
             and (k != "none" or not own)]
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
    if said.isdecimal() and 0 < int(said) <= len(among):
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
        got = input("choose 1-" + str(len(among)) + ", or Enter for "
                    + among[0] + ": ")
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
CUSTOM_SAID = "a connectors file you wrote, for anything these questions do" \
              " not ask"
HOW_TO = "docs/connectors.md and docs/adapters.md say how to write one"
KEEP = "keep as is"
AGAIN = "set up again"


def text(question, default="", check=None, needed=""):
    """-> the operator's answer to a free question, `default` on a blank
    line; with no default, `needed` says why one is asked for. `check(said)`
    says why an answer is refused, "" when it is taken; refused or blank
    with no default, the question is asked again."""
    prompt = ("type " + question + (", or Enter for " + default if default
                                    else " (needed: " + needed + ")" if needed
                                    else ", or Enter for none") + ": ")
    while True:
        said = input(prompt).strip().strip('"\'')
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
    from agentweft.providers import egress

    if urlsplit(said).scheme not in ("http", "https") \
            or not egress.host_of(said):
        return ("not a URL with a host: write it as http(s)://host[:port]"
                "/path")
    return ""


def near(url):
    """-> whether `url`'s host is this machine or a private network."""
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private


def full_refused(said):
    from agentweft.providers import connectors

    return "" if connectors.full(said) else ("a full path, or one that"
                                             " starts with ~")


def custom():
    """-> the path of the connectors file the operator wrote, None for
    none."""
    print("a connectors file you wrote is copied into the operator's"
          " agentweft folder; " + HOW_TO)
    got = input("type its path, or Enter for none: ").strip().strip('"\'')
    return Path(got).expanduser() if got else None


def default_setup():
    """-> the built-in default connector as a Setup."""
    from agentweft.providers import connectors

    block = connectors.BUILT_IN[connectors.DEFAULT]
    cls = connectors.ADAPTERS.get(block["adapter"])
    kind = block["endpoint"]["kind"]
    return Setup(block["adapter"], dict(block["endpoint"]),
                 dict(block["auth"]), plain=plain_of(block["adapter"], cls),
                 where=dict(r[:2] for r in routes_of(block["adapter"], cls))
                 .get(kind, kind))


def connector(yes, there=None):
    """-> what the operator picks: a Setup from the questions, KEEP, or
    the path of a connectors file the operator wrote (None for none); a
    path typed at the first question is that file. `there` is the
    operator's connectors file when one is there already: the first
    question is then keep as is or set up again, and `yes` keeps it; else
    `yes` takes every default."""
    if yes:
        return KEEP if there is not None else default_setup()
    if there is not None:
        got = ask(str(there) + " is already there; what init does with it",
                  [(KEEP, "leave it byte for byte"),
                   (AGAIN, "answer the questions below and write a new one,"
                    " or take a connectors file you wrote")])
        if got == KEEP:
            return got
    return setup()


def providers_of(apis):
    """-> [(id, display, base URL, has default tiers, name, class)] of the
    providers the api adapters `apis` speak to, each id once, the first
    adapter that names it serving it."""
    out = []
    for name, cls in apis:
        for said in getattr(cls, "providers", ()) or ():
            if any(o[0] == said[0] for o in out):
                continue
            out.append(tuple(said[:4]) + (name, cls))
    return out


def wires_of(apis):
    """-> [(name, class)] of the api adapters a URL can be spoken to in,
    one per wire format."""
    out, seen = [], set()
    for name, cls in apis:
        wire = getattr(cls, "wire", None)
        if wire and wire not in seen and set(endpoints_of(name, cls)) \
                & set(OPEN):
            seen.add(wire)
            out.append((name, cls))
    return out


def routes_of(name, cls):
    """-> [(endpoint kind, display, default URL)] a runner's model may come
    from: what its `model_routes` declares among the kinds it reaches (a
    route's URL, its optional third field, "" when it gives none), else
    each kind as named."""
    reach = endpoints_of(name, cls)
    said = [tuple(r[:3]) + ("",) * (3 - len(r[:3]))
            for r in (getattr(cls, "model_routes", ()) or ())]
    return [r for r in said if r[0] in reach] \
        or [(k, k, "") for k in reach]


def setup():
    """-> the Setup the questions settle, or the custom file's path."""
    offered = adapters()
    runners = [(n, c) for n, c in offered if kind_of(n, c) == RUNNER]
    apis = [(n, c) for n, c in offered if kind_of(n, c) == API]
    provided = providers_of(apis)
    wires = wires_of(apis)
    options = []
    if runners:
        options.append((RUNNER, "e.g. " + ", ".join(
            [plain_of(n, c) for n, c in runners][:EXAMPLES]) + "; "
            + RUNNER_SAID))
    if provided or wires:
        options.append(("API", "e.g. " + ", ".join(
            ([p[1] for p in provided] or [URL])[:EXAMPLES]) + "; "
            + API_SAID))
    got = ask("how steps run", options + [(CUSTOM, CUSTOM_SAID)], files=True)
    if isinstance(got, Path):
        return got
    if got == CUSTOM:
        return custom()
    if got == RUNNER:
        return on_runner(runners)
    return on_api(provided, wires)


def one_of(question, pairs):
    """-> the (name, class) of `pairs` the operator picks by its plain
    words."""
    words = [plain_of(n, c) for n, c in pairs]
    return pairs[words.index(ask(question, [(w, "") for w in words]))]


def on_runner(runners):
    name, cls = one_of("which runner", runners)
    plain = plain_of(name, cls)
    routes = routes_of(name, cls)
    said = ask("where " + plain + "'s model comes from",
               [(d, NOTES.get(k, "")) for k, d, _ in routes])
    kind, where, url = next(r for r in routes if r[1] == said)
    endpoint, auth = reached(kind, url)
    own = kind not in OPEN and kind != CLOUD
    return signed(Setup(name, endpoint, auth, called=kind, plain=plain,
                        where=where), cls, own, own)


def provider_kind(pid, name, cls):
    """-> the endpoint kind provider `pid` is reached on: the one the
    adapter's `provider_endpoints` names, else `pid` itself when it is a
    kind the adapter reaches, else a gateway."""
    said = (getattr(cls, "provider_endpoints", None) or {}).get(pid)
    if said:
        return said
    return pid if pid in endpoints_of(name, cls) else "gateway"


def on_api(provided, wires):
    got = ask("which provider", [(p[1], NOTES.get(p[0]) or (
        "at " + p[2] if p[2] else "its URL asked next")) for p in provided]
              + ([(URL, URL_SAID)] if wires else []))
    if got != URL:
        pid, display, base, has_default, name, cls = next(
            p for p in provided if p[1] == got)
        kind = provider_kind(pid, name, cls)
        if kind in OPEN:
            if not base or kind == "local":
                base = text(display + "'s URL", base, check=url_refused,
                            needed="the address the calls go to")
            endpoint, auth = {"kind": kind, "base_url": base}, {}
        else:
            endpoint, auth = reached(kind)
        return signed(Setup(name, endpoint, auth, called=pid,
                            plain=plain_of(name, cls), where=display),
                      cls, kind != "local", bool(has_default), offer=False)
    address = text("its URL", check=url_refused,
                   needed="the address the calls go to")
    name, cls = one_of("the format it speaks", wires)
    reach = endpoints_of(name, cls)
    kind = "local" if near(address) else "gateway"
    if kind not in reach:
        kind = next(k for k in OPEN if k in reach)
    return signed(Setup(name, {"kind": kind, "base_url": address}, {},
                        called=kind, plain=plain_of(name, cls), where=URL),
                  cls, False, False)


def reached(kind, url=""):
    """-> (the endpoint, the auth keys it brings) of endpoint kind `kind`,
    asking what it needs: a URL (`url` offered when given), or a region and
    a profile."""
    endpoint, auth = {"kind": kind}, {}
    if kind == "gateway":
        endpoint["base_url"] = text("the gateway's URL", url,
                                    check=url_refused,
                                    needed="a URL the calls go to")
    elif kind == "local":
        endpoint["base_url"] = text("the server's URL", url or LOCAL_URL,
                                    check=url_refused)
    elif kind == CLOUD:
        endpoint["region"] = text("the Bedrock region", REGION)
        profile = text("the AWS profile")
        auth = {"cloud": "aws"}
        if profile:
            auth["profile"] = profile
    return endpoint, auth


def held(made, sign):
    """-> whether the connectors file's rules take auth kind `sign` for
    `made`'s adapter and endpoint: an adapter may hold rules of its own
    there (a sign-in it takes on one endpoint and not another). a kind an
    auth plug hands is held as a key is."""
    from agentweft.providers import connectors, schema

    if sign not in schema.AUTH_KINDS:
        sign = connectors.KEY
    auth = dict(made.auth, kind=sign)
    if sign == connectors.KEY:
        auth["file"] = str(Path.home() / "key")
    block = {"adapter": made.adapter, "endpoint": made.endpoint,
             "auth": auth}
    return not any(c.startswith("auth:") for c in connectors.rules(block))


def signed(made, cls, own, has_default, offer=True):
    """-> `made` with its sign-in asked (the kinds that fit, `signs_in`,
    and that the connectors file's rules take), its key file when it reads
    one, and its models: the provider's default map where it has one, else
    a model per tier, the adapter's map offered as each default with
    `offer`."""
    from agentweft.providers import connectors

    kind = made.endpoint["kind"]
    bearer = kind == "gateway" \
        and getattr(cls, "gateway_scheme", None) == connectors.BEARER

    def said(k):
        if k == "key" and Setup(made.adapter, made.endpoint,
                                {"kind": k}).built_in():
            return BUILT_IN_KEY
        if k == "key" and bearer:
            return GATEWAY_KEY
        return SIGNS.get(k, "handed by the installed auth plug " + k)
    signs = ask("how it signs in", [(k, said(k))
                                    for k in signs_in(cls, kind, own)
                                    if held(made, k)])
    made.auth = dict({"kind": signs}, **made.auth)
    if made.built_in():
        return made
    if signs == "key":
        made.auth["file"] = text("the key file", str(
            settings.operator_home() / (made.name() + "-key")),
            check=full_refused)
        scheme = connectors.BEARER if bearer else (getattr(
            cls, "provider_schemes", None) or {}).get(made.called)
        if scheme:
            made.auth["scheme"] = scheme
    shipped = default_map(cls)
    if has_default:
        made.models = dict((t, dict(r)) for t, r in shipped.items()) or None
    else:
        made.models = models_of(shipped if offer and kind not in (
            "local", CLOUD) else {})
    return made


def default_map(cls):
    """-> {tier: rung} the adapter's models default to: its own
    `default_models`, else the shipped tier table's entry its `tier_table`
    names; {} for none."""
    own = getattr(cls, "default_models", None)
    if isinstance(own, dict):
        return own
    name = getattr(cls, "tier_table", "")
    if not name:
        return {}
    from agentweft import tiers as table

    try:
        entry = (table.load().get("connectors") or {}).get(name) or {}
    except ValueError:
        return {}
    return entry.get("models") or {}


def models_of(shipped):
    """-> {tier: {model}} the operator maps, in tier order: each tier asked,
    its default the one `shipped` maps; a tier with no default and no answer
    stays unmapped, but standard, which a step that asks no tier runs on, so
    with no default of its own it is asked first."""
    said = {}
    first = [] if (shipped.get(NEEDED) or {}).get("model") else [NEEDED]
    for tier in first + [t for t in TIERS if t not in first]:
        said[tier] = text("the " + tier + " model", (shipped.get(tier) or {})
                          .get("model", ""), needed="a step that asks no tier"
                          " runs on it" if tier == NEEDED else "")
    return dict((t, {"model": said[t]}) for t in TIERS if said[t])


def own_file(path):
    """-> (the text of the connectors file at `path`, its default connector
    or "") when the schema takes it; raises ValueError saying why not."""
    import yaml
    from agentweft.providers import connectors

    if path is None:
        raise ValueError("no connectors file given, so nothing was written;"
                         " " + HOW_TO + ", and `agentweft init` again takes"
                         " its path")
    from agentweft.flow import reader

    try:
        text = path.read_text(encoding="utf-8")
        data = reader.read(text)
    except OSError as e:
        bad = ["could not be read: " + (e.strerror or type(e).__name__)]
    except reader.Refused as e:
        bad = [str(e)]
    except (UnicodeDecodeError, yaml.YAMLError):
        bad = ["is not YAML, so not a connectors file"]
    except ValueError as e:
        bad = ["could not be read: " + str(e)]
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
    not_linked(path)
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
    """-> what init says on moving an earlier file at `path` beside it
    (`free`) before writing a new one, "" when there is none."""
    if not path.exists():
        return ""
    old = free(path)
    try:
        path.replace(old)
    except OSError as e:
        old.unlink()
        # another init moved it first
        if isinstance(e, FileNotFoundError):
            return ""
        raise
    return KEPT_AT.format(path.name, old)


KEPT_AT = "the earlier {} is kept at {}\n"


def free(path):
    """-> the first of `<path>.old`, `<path>.old.2`, `<path>.old.3` ... that
    nothing holds, a dangling link counted as something, taken with an empty
    file only its owner may read: no earlier copy is ever written over, nor
    one another init makes at the same time."""
    old, n = path.with_name(path.name + ".old"), 2
    while True:
        # windows makes the file a dangling link points to
        if not os.path.lexists(str(old)):
            try:
                os.close(os.open(str(old), os.O_CREAT | os.O_EXCL
                                 | os.O_WRONLY, 0o600))
                return old
            except FileExistsError:
                pass
        old = path.with_name(path.name + ".old." + str(n))
        n += 1


def not_linked(path):
    """raises ValueError when `path` is a link or a junction, dangling or
    not: init writes a plain file of the operator's folder, never through a
    link to wherever it points."""
    from agentweft.guardrails import factsguard

    if factsguard.is_link(path):
        raise ValueError(str(path) + " is a link, and init writes only a"
                         " plain file there, so nothing was written: take"
                         " the link away and run init again")


def copied(path):
    """-> what init says on copying the operator's own connectors file at
    `path` to their agentweft folder; raises ValueError, writing nothing,
    when the schema would refuse it there."""
    from agentweft.providers import connectors

    text, default = own_file(path)
    target = settings.operator_home() / connectors.FILE
    said = aside(target)
    not_linked(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return (said + "copied " + str(path) + " to " + str(target)
            + "\nthe connector: " + (default or connectors.DEFAULT
                                     + ", the built-in default: the file"
                                     " selects none"))


def settings_file(force):
    """-> what init says about the operator's settings file: written with
    every default commented out when it is not there; rewritten with
    `force`, keeping each line the operator set, and a copy of the file
    beside it (`free`) when a note in it is not in what is written; else
    left."""
    path = settings.operator_home() / settings.SETTINGS_FILE
    if path.exists() and not force:
        return path, str(path) + ": already there, left as it is"
    not_linked(path)
    lines = []
    if path.exists():
        try:
            held = path.read_bytes().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError(str(path) + " is not UTF-8 text, so it is left"
                             " as it is: save it as UTF-8 and run init"
                             " again")
        lines = [l for l in held.splitlines() if l.strip()]
    text = settings.template([l for l in lines if not l.strip().startswith(
        "#")], gate_python())
    said = ""
    if not set(lines) <= set(text.splitlines()):
        old = free(path)
        # a copy, not a move: the file written keeps the mode the operator
        # gave it
        try:
            shutil.copy2(str(path), str(old))
        except OSError:
            old.unlink()
            raise
        said = KEPT_AT.format(path.name, old)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path, said + "wrote " + str(path)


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
    """-> the `folder` beside this install as a path to type when it holds
    `flow`, or "" when there is none: `pip install .` does not carry it, a
    clone does. one of that name where init was started is another
    project's, whose flow of that name need not cost nothing."""
    beside = Path(__file__).resolve().parents[2] / folder
    if not (beside / flow / "flow.yaml").is_file():
        return ""
    return folder if Path(folder).resolve() == beside else str(beside)


PLAIN = re.compile(r"^[A-Za-z0-9_./:@+-]+$")


def quoted(path):
    """-> `path` as a command line takes it in bash, cmd and powershell
    alike: forward slashes, in double quotes unless it is plain. a
    backslash outside quotes is eaten by bash."""
    path = path.replace("\\", "/")
    return path if PLAIN.match(path) and not path.startswith("/") \
        and ":" not in path else '"' + path + '"'


CLONE = "<clone>"


def client_lines():
    """-> a line per client adapter core has whose program is on PATH,
    saying how to drive runs from it: the command its `install` words
    give, the clone's folder filled in where the path is there. the client
    a run is driven from is told by the session, never asked here."""
    from agentweft import clients

    out = []
    for cls in clients.core():
        said = [l.strip() for l in (cls.install or "").splitlines()[1:2]]
        if not said or not said[0] \
                or shutil.which(said[0].split()[0]) is None:
            continue
        out.append("to drive runs from " + cls.display + ": "
                   + placed(said[0]))
    return out


def placed(command):
    """-> `command` with the clone's folder in it filled in, where the path
    is there: the folder the package is installed in holds the same
    `agentweft/` a clone does."""
    if CLONE not in command:
        return command
    rest = command.split(CLONE, 1)[1].split()[0]
    path = str(Path(__file__).resolve().parents[2]) + rest
    if not Path(path).exists():
        return command
    return command.replace(CLONE + rest, quoted(path))


def install_words(install):
    """-> a client adapter's `install` words with the clone's folder filled
    in (`placed`), and the line that says what <clone> is dropped once it
    is."""
    lines = install.splitlines()
    filled = [placed(line) for line in lines]
    if filled == lines:
        return install
    return "\n".join(line for line in filled if CLONE not in line)


def checked_lines(checked):
    """-> the setup check as init closes on it: doctor's brief count, then
    each check that is not ok in full."""
    from . import doctor

    return [doctor.brief(checked)[-1]] + [l.text() for l in checked
                                          if l.level != doctor.OK]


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
user config folder), top-down by kind, every option built from the adapters
installed: how steps run (a runner, the default, a program on this machine
that edits files; an API, called over http for text steps; or custom, the
path of a connectors file the operator wrote, which skips the rest), then
which runner or which provider (a URL asks its address and the format it
speaks), where its model comes from (for a runner, only the routes it takes),
how it signs in (only the kinds that fit, plus any kind an installed package
declares under agentweft.auth wherever a key fits), and a model per tier
only where the provider has no default map. a question with one answer that
fits is said, not asked. each question says what to type: a number, or
Enter for the default it names. the adapter the answers resolve to is shown
once, as (adapter: <name>) in the closing summary. custom copies the file
there when the schema takes it; with none, init points to docs/connectors.md
and docs/adapters.md and writes nothing. what init writes passes the
connectors schema. when connectors.yml is there already, the first question
is keep as is (the default) or set up again; a file replaced is kept beside
it as connectors.yml.old (.old.2 and on where that name is taken), and init
says which. every other setting keeps its default; init writes each,
commented out, into settings.env in the same folder and says in one line
that they stand at their defaults, naming any that does not (`agentweft
settings` says each and where to change it). nothing is written into this
folder. then it checks the setup as `agentweft doctor --brief` counts it,
printing in full only the checks that are not ok, says how to drive runs
from each client whose program is on PATH (the command its client adapter
gives, as the usage does), and prints one next step: the first FAIL line
when the check has one. Ctrl+C or the end of the input at a question writes
nothing.

--yes     take every default and ask nothing: the built-in claude-sub (a
          runner on Anthropic under its login; keep as is on a re-run)
--force   write settings.env again, keeping every line set in it; notes the
          operator added are not carried over, and the file that held them
          is kept beside it as settings.env.old"""

FLAGS = ("--yes", "--force")
NO_ANSWERS = ("init asks its question on stdin and the input ended before"
              " the answer, so nothing was written. `agentweft init --yes`"
              " takes every default and asks nothing")
CANCELLED = "init cancelled, nothing written"


def unwritten(e):
    """-> what init says when the operator's folder refused a write."""
    return (str(e.filename or settings.operator_home()) + " can't be"
            " written (" + (e.strerror or type(e).__name__) + "), so init"
            " stopped there: " + settings.HOME + " should name a folder"
            " agentweft can write")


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
            except OSError as e:
                print(unwritten(e))
                return 1
            said = said + "\nthe connector: " + choice.said()
        else:
            try:
                said = copied(choice)
            except ValueError as e:
                print(str(e))
                return 1
            except OSError as e:
                print(unwritten(e))
                return 1
    print(said)
    try:
        print(settings_file("--force" in given)[1])
    except ValueError as e:
        print(str(e))
        return 1
    except OSError as e:
        print(unwritten(e))
        return 1
    print(summary())
    from . import doctor

    print()
    checked = doctor.checked(sys.argv)[0]
    for line in checked_lines(checked):
        print(line)
    print()
    for line in client_lines() + quick_start(checked):
        print(line)
    return 0

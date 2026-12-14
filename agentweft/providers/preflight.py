"""the route preflight: what can be checked about each connector a run uses
before any call is made, at no cost, each failure one line naming the fix.

per connector: the file its program starts and every argument each step on
it will carry through that file (a shim refuses some, so one it would
refuse is named before any call); the program's version
against the floor a step with tools needs; that a step that acts and a step
that only looks are handed one route, and the login method the program
reports inside that world against the connector's auth; for a cloud chain,
whether the single sign-on login of the profile a step gets has lapsed, when
the cached login can say so without a call; each tier's model id and whether the price table in force
prices it under the id the route answers as; and the route names the
operator's own settings file sets, each said as overruled by the connector's
overlay or as not overruled.

it reads routes, it never decides one: every provider it is handed was built
from the route `route.route` chose.
"""
import configparser
import hashlib
import json
import os
import tempfile
from collections import namedtuple
from datetime import datetime, timezone
from pathlib import Path

OK = "ok"
FAIL = "FAIL"
NOTICE = "notice"
Line = namedtuple("Line", "level text")

# the step kinds a route is proven for: one that acts and one that only looks
ACTS = ["read", "edit", "shell"]
LOOKS = ["read"]
UNREAD = object()

# where the aws sdk keeps a single sign-on login (`~/.aws/sso/cache`) and its
# config file; None reads the sdk's own places
AWS_HOME = None


def of(steps):
    """-> [(the connector's label, [Line])] for each connector `steps` uses,
    in the order first met. `steps` is {step id: provider}, every step of the
    run with the provider it would be asked on."""
    by = {}
    for step, p in steps.items():
        by.setdefault(key(p), []).append((step, p))
    return [(label(group[0][1]), connector(group)) for group in by.values()]


def key(p):
    from . import connectors

    return (p.name, p.connector, p.auth, str(p.key_file),
            connectors.label(p), str(getattr(p, "command", None)))


def label(p):
    from . import connectors

    return connectors.label(p)


def refused(checked):
    """-> why the run may not start, "" when it may: every FAIL line, each
    led by its connector. no connector checked never lets a run start."""
    if not checked:
        return "no connector to check: the run asks no step"
    out = [who + ": " + line.text for who, lines in checked
           for line in lines if line.level == FAIL]
    return "; ".join(out)


def lines(checked):
    """-> the lines a person reads, one per check."""
    out = []
    for who, said in checked:
        for line in said:
            out.append("  " + line.level.ljust(6) + " " + who + "  "
                       + line.text)
    return out


def connector(group):
    """-> [Line] for one connector and the steps on it, [(step, provider)]."""
    p = group[0][1]
    if not hasattr(p, "plan"):
        return [Line(OK, p.name + " starts no program")] + tiers(p)
    out = launch(group)
    if any(line.level == FAIL for line in out):
        return out
    if not p.hands_to(p.command):
        return out + [Line(NOTICE, str(p.command) + " is not "
                           + str(p.binary) + ", the adapter's own program:"
                           " its version, login and route are its own")]
    out.extend(version(group))
    out.extend(kinds(p))
    out.extend(expiry(p))
    out.extend(tiers(p))
    out.extend(settings(p))
    return out


def extra(p, method=UNREAD):
    """-> the lines the provider's own check (`agentweft doctor`) adds
    to its version and login: the arguments through a shim, the route for
    both step kinds, a lapsed sign-on, the tier ids and their prices, and the
    settings file's route names. the login method is in its own line there,
    and `method` is the one that check already read."""
    from . import launcher

    try:
        found = p.plan()
    except launcher.Unlaunchable:
        return []
    if found is None or not p.hands_to(p.command):
        return []
    out = [line for line in launch([("a step", p)])
           if line.level == FAIL]
    out.extend(line for line in kinds(p, method)
               if not line.text.startswith("logs in with"))
    return out + expiry(p) + tiers(p) + settings(p)


def launch(group):
    """the file the program starts, and every argument each step will hand
    it through that file."""
    from . import launcher

    p = group[0][1]
    try:
        found = p.plan()
    except launcher.Unlaunchable as e:
        return [Line(FAIL, str(e))]
    if found is None:
        return [Line(FAIL, str(p.command) + " is not on PATH: install it, or"
                     " set `binary:` on the connector to its full path")]
    out = [Line(OK, "starts " + found.path + (
        " through cmd (a shim): every argument each step carries is checked"
        if found.how == launcher.CMD else ""))]
    if found.how != launcher.CMD:
        return out
    # the call's --settings goes into a file under the temp folder on a shim,
    # and that file's path is an argument too
    stand_in = os.path.join(tempfile.gettempdir(),
                            "agentweft-settings-0.json")
    for step, s in group:
        args = list(s.argv("")[0][1:])
        if "--settings" in args:
            args[args.index("--settings") + 1] = stand_in
        try:
            launcher.argv_of(found, args)
        except launcher.Unlaunchable as e:
            out.append(Line(FAIL, step + ": " + str(e)))
    return out


def version(group):
    """the program's version, against the floor a step with tools, or a
    step held by the run's hook, needs."""
    p = group[0][1]
    v = p.version()
    needs = any(s.grant is not None or s.hooked() for _, s in group)
    if v is None:
        said = "could not read " + str(p.command) + " --version: " \
            + (p.version_said or "")[:80]
        return [Line(FAIL if needs else NOTICE, said)]
    shown = dotted(v)
    if p.floor is None:
        return [Line(OK, str(p.command) + " " + shown + ", no floor held: a"
                     " version that lacks a flag a step carries refuses the"
                     " call itself")]
    floor = dotted(p.floor)
    if v >= p.floor:
        return [Line(OK, str(p.command) + " " + shown + ", at the floor "
                     + floor + " or later")]
    said = (str(p.command) + " is " + shown + ", below " + floor + ": a step"
            " with tools is refused there; update it")
    return [Line(FAIL if needs else NOTICE, said)]


def dotted(version):
    return ".".join(str(n) for n in version)


def world(p, grant):
    """-> ({name: value} of the route the process gets, the overlay's
    names), for p's connector asked by a step granted `grant`
    (`Provider.world`)."""
    return p.world(grant)


def kinds(p, method=UNREAD):
    """one route for a step that acts and a step that only looks, and the
    login method the program reports inside it (`method` when the caller
    already read it)."""
    from . import connectors

    if p.auth == connectors.INHERIT:
        return [Line(NOTICE, "on no connector: the run's environment is"
                     " passed on as it is, so no route is proven; name a"
                     " connector to have it proven")]
    try:
        acting, looking = world(p, ACTS), world(p, LOOKS)
    except connectors.NoKey as e:
        return [Line(FAIL, str(e))]
    if acting != looking:
        apart = sorted(n for n in set(acting[0]) | set(looking[0])
                       | set(acting[1]) | set(looking[1])
                       if acting[0].get(n) != looking[0].get(n)
                       or acting[1].get(n) != looking[1].get(n))
        return [Line(FAIL, "a step that acts and a step that only looks"
                     " would be handed different routes (" + ", ".join(apart)
                     + "): a declared connector hands both the same")]
    out = [Line(OK, "the same route for a step that acts and a step that"
                " only looks")]
    if p.auth == connectors.NONE:
        return out
    p.auth_method = p.read_auth() if method is UNREAD else method
    why = connectors.method_refused(p)
    if why:
        return out + [Line(FAIL, why)]
    return out + [Line(OK, "logs in with " + str(p.auth_method)
                       + ", the method its auth takes")]


def aws_files(seen):
    """-> (the aws config file, the sso cache folder) a step's process reads,
    from `seen`, the names that process gets; the sdk's own place when it
    gets none."""
    home = Path(AWS_HOME) if AWS_HOME else Path.home() / ".aws"
    config = seen.get("AWS_CONFIG_FILE") or str(home / "config")
    return Path(config).expanduser(), home / "sso" / "cache"


def seen_by(p):
    """-> {name: value} of the aws names a step that acts gets: its process
    environment with its `--settings` overlay over it, the way the cli reads
    them. None when the route cannot be built (`kinds` says why)."""
    from . import connectors

    try:
        child, lay = world(p, ACTS)
    except connectors.NoKey:
        return None
    return dict(child, **{k: v for k, v in lay.items() if v})


def sso_of(profile, config):
    """-> (the id the aws sdk caches the profile's single sign-on login
    under, the profile's own `endpoint_url` or ""), (None, "") for a profile
    that signs on some other way, as the sdk reads it: the profile's
    `sso_session` names an `[sso-session ...]` block holding the start url,
    else the profile holds `sso_start_url` itself."""
    parser = configparser.RawConfigParser()
    try:
        parser.read_string(config.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, configparser.Error):
        return None, ""
    name = profile or "default"
    section = name if name == "default" else "profile " + name
    if not parser.has_section(section):
        return None, ""
    said = dict(parser.items(section))
    where = said.get("endpoint_url", "")
    if not said.get("sso_account_id") or not said.get("sso_role_name"):
        return None, where
    if said.get("sso_session"):
        block = "sso-session " + said["sso_session"]
        if not parser.has_section(block) or \
                not parser.get(block, "sso_start_url", fallback=""):
            return None, where
        return said["sso_session"], where
    return said.get("sso_start_url") or None, where


def lapses(cache, cache_id):
    """-> when the cached login lapses (aware datetime), None when no login
    is cached for `cache_id` or its time cannot be read. only `expiresAt` is
    taken from the file; the rest of it is a credential."""
    path = cache / (hashlib.sha1(cache_id.encode("utf-8")).hexdigest()
                    + ".json")
    try:
        said = json.loads(path.read_text(encoding="utf-8")).get("expiresAt")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(said, str):
        return None
    try:
        at = datetime.fromisoformat(said.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def expiry(p, now=None):
    """for an aws cloud chain, whether its single sign-on login has lapsed,
    when the cached login can say so with no call."""
    from . import connectors

    if p.auth != connectors.CLOUD:
        return []
    seen = seen_by(p)
    if seen is None:
        return []
    profile = seen.get("AWS_PROFILE") or "default"
    config, cache = aws_files(seen)
    cache_id, where = sso_of(profile, config)
    out = []
    if where:
        out.append(Line(NOTICE, "the aws profile " + profile + " sets"
                        " endpoint_url, which the connector does not"
                        " overrule: its cloud-signed calls go where it says"))
    if cache_id is None:
        return out + [Line(NOTICE, "the aws profile " + profile + " signs on"
                           " without a cached single sign-on login, so when"
                           " its session lapses cannot be read without a"
                           " call")]
    at = lapses(cache, cache_id)
    fix = "aws sso login --profile " + profile
    if at is None:
        return out + [Line(FAIL, "the aws profile " + profile + " has no"
                           " single sign-on login cached: " + fix)]
    now = now or datetime.now(timezone.utc)
    shown = at.strftime("%Y-%m-%d %H:%M UTC")
    if at <= now:
        return out + [Line(FAIL, "the single sign-on login of aws profile "
                           + profile + " lapsed at " + shown + ": " + fix)]
    return out + [Line(OK, "the single sign-on login of aws profile "
                       + profile + " holds until " + shown)]


def tiers(p):
    """each tier's model id on the route, and whether the price table in
    force prices it under the id the route answers as."""
    from agentweft.guardrails import prices

    from . import connectors, route, served

    if p.connector is None:
        return []
    try:
        mapping = dict(route.tier_table(p.connector))
    except ValueError as e:
        return [Line(FAIL, "the shipped tier table could not be read: "
                     + str(e))]
    mapping.update(p.models or {})
    if not mapping:
        return [Line(NOTICE, p.connector + " maps no tier: a step on it asks"
                     " the provider's own default model, which is priced"
                     " once it answers")]
    try:
        table = prices.load()
    except (OSError, ValueError) as e:
        return [Line(FAIL, "the price table could not be read: " + str(e))]
    kind = ((p.endpoint or {}).get("kind")
            or ("anthropic" if p.connector in connectors.BUILT_IN else ""))
    on = " on endpoint kind " + kind if kind else ""
    out = []
    for tier in [t for t in connectors.schema.TIERS if t in mapping]:
        model = mapping[tier].get("model")
        answers = served.names(mapping[tier].get("answers_as")) or [model]
        priced = [a for a in answers if table.rates(a, kind or None)
                  is not None]
        if priced:
            out.append(Line(OK, tier + " " + model + on + ", priced"
                            + ("" if priced == [model] else " as "
                               + priced[0]) + " (" + table.named + ")"))
        else:
            out.append(Line(NOTICE, tier + " " + model + on + ": the price"
                            " table in force (" + table.named + ") lists no "
                            + " or ".join(answers) + ", so its calls run"
                            " unpriced and say so; declare answers_as for"
                            " the id the route answers as, or add the id to"
                            " a price table of the operator's own"))
    return out


def settings(p):
    """the route names the operator's own settings file sets, each said as
    overruled by the connector's overlay or not; names only, never a
    value."""
    from . import connectors

    set_, helpers = p.settings_route()
    if not set_ and not helpers:
        return []
    if p.auth == connectors.INHERIT:
        return [Line(NOTICE, "the operator's settings file sets "
                     + ", ".join(set_ + helpers) + ": on no connector they"
                     " reach the steps that act and never the steps that"
                     " only look")]
    try:
        _, lay = world(p, ACTS)
    except connectors.NoKey:
        return []
    over = [n for n in set_ if n in lay]
    left = [n for n in set_ if n not in lay] + helpers
    out = []
    if over:
        out.append(Line(NOTICE, "the operator's settings file sets "
                        + ", ".join(over) + ", which " + p.connector
                        + "'s overlay overrules with its own route"))
    if left:
        out.append(Line(NOTICE, "the operator's settings file sets "
                        + ", ".join(left) + ", which " + p.connector
                        + "'s overlay does not state: a step that loads the"
                        " settings file can be moved or handed a credential"
                        " by it; take it out of the settings file"))
    return out

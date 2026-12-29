"""how long the prompt cache of a call is asked to live.

writing a context to the cache for an hour costs twice the input price, for
five minutes 1.25 times, and a context read again after its cache has lapsed
is written again whole. so the hour pays only when a session is read again
five to sixty minutes later in more than about six goes of ten. over 83 kept
runs of build-feature and fix-with-test (262 goes) 23 were, so a call asks for
five minutes unless the operator says otherwise.

the one wait worth the hour is inside a go: a command that runs past five
minutes, waited on by the step that runs it, writes that step's context again
each time.
"""
from agentweft.flow.spec import CACHE, gates_of, step_id
from agentweft.providers.base import OWN_CACHE, Life

from . import warm

FIVE, HOUR = CACHE
# the gates whose seconds are one run of the command a step runs itself; a
# red-first gate runs its command many times over
WAITED = ("command", "project", "red-test")


def chosen(run, step, used):
    """-> the Life of the call `step` is about to make on `used`: what the
    step, the flow, the connector or, for the cli, the operator's environment
    says (`Provider.own_cache`), else what the run's own facts say;
    None for a provider that asks for no cache lifetime, or not on this
    call."""
    lives = getattr(used, "cache_lives", None)
    if lives is None or not lives():
        return None
    fm = getattr(run, "fm", None)
    own = next((s for s in (fm.steps if fm is not None else ())
                if step_id(s) == step), {})
    for said, why in ((own.get("cache"), "the step says so"),
                      (fm.get("cache") if fm is not None else None,
                       "the flow says so")):
        if said:
            return Life(said, why)
    if used.own_cache():
        return used.own_cache()
    waits = waited(run, step, own, used)
    if waits and waits.span == HOUR:
        return waits
    if used.carry is not None and getattr(run, "keeps_warm", False):
        return Life(HOUR, warm.FLAG + " holds its session for a late go")
    if waits:
        return waits
    if used.carry is None:
        return Life(FIVE, "nothing carries its session on")
    return Life(FIVE, "what carries its session on comes within five minutes,"
                " or too seldom to pay for an hour")


def operators(run):
    """-> the line a run says as it starts when the operator's environment
    sets the lifetime of its calls, "" when nothing there does."""
    fm = getattr(run, "fm", None)
    if fm is not None and fm.get("cache"):
        return ""
    for used in [run.provider] + list(run.by_step.values()):
        said = used.own_cache()
        if said and said.why != OWN_CACHE:
            return ("prompt cache: " + said.span + " wherever no `cache:` says"
                    " otherwise, since " + said.why)
    return ""


def key_of(name, opts):
    command = (opts or {}).get("command")
    return name, tuple(map(str, command)) if isinstance(command, list) \
        else command


def noted(run, gate, result):
    """-> `result`, once the seconds its command took are kept on the run."""
    if getattr(gate, "name", None) in WAITED and result.seconds is not None \
            and not result.skipped and not result.broke:
        took = getattr(run, "command_took", None)
        if took is None:
            took = run.command_took = {}
        key = key_of(gate.name, gate.opts)
        took[key] = max(took.get(key, 0), result.seconds)
    return result


def waited(run, step, own, used):
    """-> the Life for a gate of `step` whose command the step waits on longer
    than the short lifetime when it runs it itself, None for none. the seconds
    it took in this run say it, else the timeout the flow gives it: that is a
    ceiling, so one of an hour or more may still come back within the hour. a
    command measured past the hour outlives that cache too, so it gets the
    short one. a step that runs no command, or is cut before the short
    lifetime is over, never waits that long."""
    if not own or not used.runs_commands() \
            or run.timeout_for(step) <= warm.SHORT:
        return None
    took = getattr(run, "command_took", None) or {}
    past = None
    for g in gates_of(own):
        name = g.get("gate")
        if name not in WAITED:
            continue
        measured = took.get(key_of(name, g))
        # a project's own ceiling is set far above what its suite takes, so
        # it says nothing of the wait
        if measured is None and getattr(g.get("command"), "ceiling", False):
            continue
        seconds = g.get("timeout") if measured is None else measured
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) \
                or seconds <= warm.SHORT:
            continue
        said = ("its " + name + " gate "
                + ("is given " if measured is None else "took ")
                + str(round(seconds)) + " s"
                + ("" if measured is None else " in this run")
                + ", and it runs that command itself: a wait ")
        if measured is None or measured < warm.LIFETIME:
            return Life(HOUR, said + "past five minutes inside its own go")
        past = past or Life(FIVE, said + "an hour's cache does not outlive"
                            " either")
    return past

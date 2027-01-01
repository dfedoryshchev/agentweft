"""a flow spec: what it takes, what it gives back, and what is always true.

the steps have lived in flow.yaml since september. this adds the part that says
what the thing is FOR, so a run can be judged against something other than my
memory of what it used to look like.
"""
import difflib

from agentweft.guardrails import police


def as_text(value):
    """-> what a flow promises it takes or gives, as one line of text: a list
    its items in turn, any other value as python writes it, "" for
    nothing or a bare `no`."""
    if not value:
        return ""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return value if isinstance(value, str) else str(value)


class Promises(object):
    __slots__ = ("inputs", "outputs", "invariants")

    def __init__(self, inputs="", outputs="", invariants=None):
        self.inputs = as_text(inputs)
        self.outputs = as_text(outputs)
        self.invariants = list(invariants or [])

    def as_prompt(self):
        if not self.invariants:
            return ""
        lines = ["", "this flow promises, every time:"]
        for i in self.invariants:
            lines.append("- " + i)
        return "\n".join(lines) + "\n"


class FlowSpec(object):
    __slots__ = ("name", "steps", "promises", "raw", "off")

    def __init__(self, raw, off=()):
        self.raw = raw
        self.name = raw.get("name", "")
        self.steps = raw.get("steps", [])
        self.off = tuple(off)
        p = raw.get("promises") or {}
        self.promises = Promises(p.get("inputs", ""), p.get("outputs", ""),
                                 p.get("invariants"))

    def get(self, key, default=None):
        return self.raw.get(key, default)

    def __getitem__(self, key):
        return self.raw[key]


def parks_on_fallback(fm):
    """whether the flow says `on_fallback: park`."""
    return fm is not None and fm.get("on_fallback") == PARK


def step_id(step):
    """what a step is called outside flow.yaml: the file its words live in.

    a role is what a step IS and the prompt file is only where its words
    happen to live, so one role can be two steps with a file each. the file
    name is what tells those two apart, which is why it is the name the
    runner, the router and the run directory all use.
    """
    return step.get("prompt", step["role"] + ".md")


def step_name(step):
    """what a step is called by another step: its file, without the `.md`.

    `reports:` is a list a person writes next to a role, and a role has never
    carried an extension there. so the step's name in that list does not carry
    one either, and a flow whose file is named after its role reads the same
    word both ways.
    """
    name = step_id(step)
    return name[:-3] if name.endswith(".md") else name


def named(step):
    """whether a step has a role that is a name, and a prompt that is a file
    name when it has one: a step `step_id` can name. the check refuses any
    other, and the checks that read the steps by name pass over it."""
    if not isinstance(step, dict) or not isinstance(step.get("role"), str) \
            or not step["role"]:
        return False
    return "prompt" not in step or (isinstance(step["prompt"], str)
                                    and bool(step["prompt"]))


def gates_of(step):
    """-> the step's gates that are mappings, [] when `gates:` is no list."""
    gates = step.get("gates")
    return [g for g in gates if isinstance(g, dict)] \
        if isinstance(gates, list) else []


def steps_named(steps, name):
    """-> the steps `name` stands for, in flow order.

    a ROLE stands for every step that declared it, which is what makes a pair
    of personas addressable as the pair they are: the reviewer that was told
    to cut and the reviewer that was told to expand are both the reviewer, and
    a judge that was handed one of them is judging nothing. a STEP's own name
    stands for that one step, for a flow that wants a single stance judged.
    """
    return [s for s in steps if s["role"] == name or step_name(s) == name]


REQUIRED = ("name", "steps")
KNOWN = ("name", "steps", "promises", "schedule", "timeout", "retro_timeout",
         "retries", "workers",
         "journal", "max_calls", "max_tokens", "provider", "context", "workdir",
         "tiers", "investigate", "tests_e2e", "tests_integration", "verify",
         "send_backs", "lead", "on_stop", "spec_files", "baseline",
         "efforts", "commits", "worktree", "sacrifice", "retro", "brief",
         "reviewers", "police", "network", "facts_per_run", "tickets_per_run",
         "lane", "conformance", "small_reviewers", "on_fallback",
         "connectors", "consults", "red_proof", "presets", "acceptance",
         "test_stops", "retro_edits", "continue", "session_size", "cache")
# what the retro's edits do on a run it may edit (`runner/retro.py`): kept,
# never made, or put back and kept as proposed; yaml reads a bare on or off
# as true or false
RETRO_EDITS = ("on", "off", "observe", True, False)
# `test_stops: mid-build` stops a build on each start test a step changes
# after the operator answered the run's test question; the default, `end`,
# holds them to one park after the last gate (`Run.claims_tests`)
TEST_STOPS, TEST_STOP_WHEN, MID_BUILD = "test_stops", ("end", "mid-build"), \
    "mid-build"
# `red_proof: own-step` lets a product step that carries its own red-first
# gate start with no red proof held (`own_steps`)
RED_PROOF, OWN_STEP = "red_proof", "own-step"
# the runner's own last step (`runner/retro.py`): its role, skill and file
RETRO = "retro"
ACCEPTANCE = "acceptance"
# `retro: conditional` runs it only after a run that had something to look
# back at; true runs it after every run, false never
CONDITIONAL = "conditional"
# whether a run reads and keeps the project's facts (`orchestrate/facts.py`);
# yaml reads a bare `off` as false, which is the same answer
LANES = ("project", "off")
# what a fact's check broken by a step's change does to the run: warn says
# so and goes on, fail is a gate that sends the step back
CONFORMANCE = ("warn", "fail")
NO_LEAD = "none"
# the library roles a flow may name as `lead:` when no step of its route plays
# that role: such a lead runs only when a step asks it something
OFF_ROUTE = ("architect", "ba")
# whether the run commits as it goes (`runner/commits.py`)
COMMITS = ("none", "wip", "squash")
# when the run reads the state of the suite it started from
# (`guardrails/baseline.py`)
BASELINE = ("auto", "on", "off")
# what a stop does with the tests the run added or changed: leave them, or
# put them back to their bytes at the start (`runner/leftred.py`)
ON_STOP = ("keep", "revert-tests")
# what a step another model answered does to the run: flag says so and goes
# on, park waits for a person before anything takes its output
FLAG = "flag"
PARK = "park"
ON_FALLBACK = (FLAG, PARK)
# what a step may do to the spec files (`guardrails/specfiles.py`)
SPEC_FILES = ("read-only", "additions")
STEP_KNOWN = ("role", "prompt", "fanout", "on_redo", "must_produce", "workers",
              "gates", "provider", "preflight", "pause", "tier", "tools",
              "reports", "writes_tests", "writes", "effort", "verbosity",
              "continue", "brief", "lens", "on_missed", "mutants", "cache")
WRITES = ("tests", "product", "spec", "none")
# a `writes: spec` step with no `tools:` of its own: looking and editing, no
# shell, since a shell writes where no grant can say
SPEC_GRANT = ["read", "grep", "write", "edit"]
# a `writes: tests` or `writes: product` step with no `tools:` of its own:
# writing code and running its tests. with no grant the cli starts in the
# host's own mode, and a new install's denies writes in `-p`
WORK_GRANT = ["read", "grep", "write", "edit", "shell"]
DEFAULT_GRANTS = {"spec": SPEC_GRANT, "tests": WORK_GRANT,
                  "product": WORK_GRANT}
PROMISES_KNOWN = ("inputs", "outputs", "invariants")
CONTEXT_KNOWN = ("command", "arguments", "tool", "timeout")
PREFLIGHT_KNOWN = ("mode", "threshold")

# `tier` on a step is a class of work, never a model id: a connector's map
# turns it into one. the workflow file's header says the model names came out
# of the imported prompts on the way over, because a tier means something to
# any provider and a version string means something to one of them for about a
# quarter. a flow file naming one would put them back.
TIERS = ("light", "standard", "strong", "frontier")
# the words a tier had before, each refused with the one it became
OLD_TIERS = {"high": "strong", "mid": "standard", "low": "light"}
OLD_KEY = "model"

# `effort` on a step is how hard its model thinks, lowest first: the words
# `claude --effort` and the api's `output_config.effort` both take.
LEVELS = ("low", "medium", "high", "xhigh", "max")

# `verbosity` on a step is how much it says back. `terse` adds
# `fragments/terse.md` to its prompt and caps its answer; `normal` is the
# same as saying nothing.
VERBOSITY = ("normal", "terse")

# `tools` on a step is what it is allowed to touch, and these are the six words
# the imported agent files have been granting each other since they arrived.
# the list is closed on purpose: a grant nothing has a name for is not a
# narrower grant, it is a word this repo cannot check anything against, and it
# would sit in a file looking like a boundary. `guardrails/boundary.py` is what
# reads a grant; this is only the vocabulary it and the flow files share.
GRANTS = ("read", "grep", "write", "edit", "shell", "browser")

PREFLIGHT_MODES = ("flag", "refuse", "park")

# `continue` on a step, or on the flow for every step: `fresh` asks it with
# the whole prompt every time, `resume`, the default, carries its own earlier
# session in the run on and sends only what is new (`runner/run.py`,
# `Run.carry_for`).
CONTINUE = ("fresh", "resume")
RESUME = "resume"
# the size line a carried session is read against, in tokens, by the advice
# each go leaves for the next (`runner/warm.py`); not measured
SESSION_SIZE_KNOWN = ("aim", "edge")
# `cache` on a step, on the flow for every call, or on a connector: how long
# the prompt cache is asked to live. unsaid, the run chooses per call
# (`runner/cachelife.py`)
CACHE = ("5m", "1h")


def continues(step, raw=None):
    """-> whether `step` carries its own session on: its own `continue:`,
    else the flow's, else yes. a fanned-out step runs its tasks side by side
    and never does."""
    if step.get("fanout"):
        return False
    flow = raw.get("continue") if raw is not None else None
    for said in (step.get("continue"), flow):
        if said is not None:
            return said == RESUME
    return True


def brief_on(step, raw):
    """-> whether the step is sent the brief (`runner/brief.py`): its own
    `brief:`, else the flow's, else yes. off, it is not handed what the
    steps before it found and quoted, and starts from the handoff of the step
    before it."""
    for said in (step.get("brief"), raw.get("brief")):
        if said is not None:
            return bool(said)
    return True

# `investigate:` puts one step in front of the flow's own that finds the cause
# of the task and everything it reaches before anything is written. `cause` is
# the cause and its sites, `plan` adds the tests to write and what the person
# has to decide. `auto` is `cause` held back until the first step shows it
# needs one (`runner/investigate.py`). the step's name is not `planner`, which
# already means a step whose lines are fanned out and that is handed the risk
# map.
INVESTIGATE = ("off", "cause", "plan", "auto")
INVESTIGATOR = "investigator"
# one site per line, `file:function`: a few anchors and not the code, which the
# step after reads for itself
SITES = r"^SITES:[ \t]*\n(?:[ \t]*-[ \t]+\S+:\S+.*\n?)+"
ROOTED = r"^ROOTED:[ \t]*(yes|no)\b"


def investigating(raw):
    """-> the mode a flow asked for, "off" when it asked for none.

    a bare `off` in yaml is read as false, so false is off as well.
    """
    value = raw.get("investigate")
    if value is None or value is False:
        return "off"
    return value


def investigator():
    return {"role": INVESTIGATOR, "prompt": INVESTIGATOR + ".md",
            "must_produce": "CAUSE:", "tools": ["read", "grep", "shell"],
            "gates": [{"gate": "regex", "pattern": SITES},
                      {"gate": "regex", "pattern": ROOTED}]}


def with_investigator(raw):
    """-> raw, with the investigator as its first step when it asked for one."""
    if investigating(raw) not in INVESTIGATE[1:]:
        return raw
    out = dict(raw)
    out["steps"] = [investigator()] + list(raw.get("steps") or [])
    return out


# `verify:` says whether the flow's `verify` steps run. `judge` runs them as
# written, `off` takes them out, so a flow whose checks are all programs on the
# steps before keeps its judge as a line to switch on rather than a file to
# rewrite. a flow that does not say is run as written.
VERIFY = ("judge", "off")
VERIFIER = "verify"


def verifying(raw):
    """-> "judge" or "off". a flow that does not say gets "judge" when it has
    a verify step and "off" when it has none; a bare `off` reads as false."""
    value = raw.get("verify")
    if value is False:
        return "off"
    if value is None:
        steps = raw.get("steps") or []
        return "judge" if any(isinstance(s, dict) and s.get("role") == VERIFIER
                              for s in steps) else "off"
    return value


def with_verify(raw):
    """-> raw, with its verify steps taken out when it said `verify: off`."""
    if raw.get("verify") is None:
        return raw
    out = dict(raw)
    out["verify"] = verifying(raw)
    if out["verify"] == "off":
        out["steps"] = [s for s in raw.get("steps") or []
                        if s.get("role") != VERIFIER]
    return out


# `reviewers:` is how many of the flow's reviewer steps run, the first ones in
# flow order. a second reviewer is a second lens, not a second opinion: when
# a flow runs more than one, each says in `lens:` the one line it reads for,
# and no two say the same. each verdict is its own: a redo from any of them
# sends the work back, and the work comes past all of them again.
# `small_reviewers:` is how many of them run on a change the runner sizes
# small (`mcp/preflight.py` `size`); with it the change is sized before the
# first reviewer and the size goes in the handoff.
REVIEWER = "reviewer"


def reviewer_steps(raw):
    return [s for s in raw.get("steps") or []
            if isinstance(s, dict) and s.get("role") == REVIEWER]


def with_reviewers(raw):
    """-> raw, with the reviewer steps past its `reviewers:` count taken out."""
    keep = raw.get("reviewers")
    if not counts(keep):
        return raw
    out = dict(raw)
    kept = reviewer_steps(raw)[:keep]
    out["steps"] = [s for s in raw.get("steps") or []
                    if not (isinstance(s, dict) and s.get("role") == REVIEWER)
                    or any(s is k for k in kept)]
    return out


def check_reviewers(raw):
    """-> complaints about `reviewers:` and the steps' `lens:`."""
    bad = []
    steps = raw.get("steps") or []
    mine = reviewer_steps(raw)
    said = raw.get("reviewers")
    if said is not None and not (counts(said) and 1 <= said <= len(mine)):
        bad.append("reviewers should be a whole number from 1 to "
                   + str(len(mine)) + ", the reviewer steps this flow has")
    small = raw.get("small_reviewers")
    most = said if counts(said) and 1 <= said <= len(mine) else len(mine)
    if small is not None and not (counts(small) and 1 <= small <= most):
        bad.append("small_reviewers should be a whole number from 1 to "
                   + str(most) + ", the reviewers this flow runs")
    lensed = said is not None or any(s.get("lens") is not None for s in mine)
    seen = {}
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        if "lens" not in step and step.get("role") != REVIEWER:
            continue
        at = "step " + str(i) + ": "
        lens = step.get("lens")
        if step.get("role") != REVIEWER:
            bad.append(at + "lens is for a reviewer step, and this one is a "
                       + str(step.get("role")))
        elif lens is None:
            if lensed and len(mine) > 1:
                bad.append(at + "a flow with more than one reviewer gives each"
                           " a lens: the one line of what it reads for that"
                           " the others do not")
        elif not isinstance(lens, str) or not lens.strip() or "\n" in \
                lens.strip():
            bad.append(at + "lens should be one line saying what this"
                       " reviewer reads for")
        elif lens.strip().lower() in seen:
            bad.append(at + "lens is the same as step "
                       + str(seen[lens.strip().lower()]) + "'s; a second"
                       " reviewer reads for what the first does not")
        else:
            seen[lens.strip().lower()] = i
    return bad


# `sacrifice:` is what a flow gives up, in order, when its budget is short
# (`guardrails/sacrifice.py`): steps or roles. what guards the tests is never
# on it, by the word a person would reach for or by the step that carries it.
NEVER = {"tests": "the red test", "red-test": "the red test",
         "red-first": "the red test",
         "start-tests": "the tests the run started with",
         "command": "the suite gate"}
# the gates whose program or numbers come from project.yml: cutting the step
# that carries one switches off a check the project declared
DECLARED = ("project", "coverage", "reject")


def guards(step):
    """-> what of NEVER the step carries, "" for none."""
    gates = [g.get("gate") for g in gates_of(step)
             if isinstance(g.get("gate"), str)]
    if step.get("writes") == "tests" or "red-test" in gates \
            or "red-first" in gates:
        return "the red test"
    if "command" in gates:
        return "the suite gate"
    if set(gates) & set(DECLARED):
        return "a check project.yml declares"
    if "verdict" in gates:
        return "a verdict gate"
    if step.get("writes") == "product":
        return "the tests the run started with"
    return ""


# a `{down: <role>, rungs: <n>, floor: <mark>}` entry moves a role down its
# connector's ladder instead of cutting it; `presets:` names cut points on the
# list. only measured cells can rank a move down against a cut, so both are
# refused until such a line exists
DOWN_KEYS = ("down", "rungs", "floor")
DOWN_WAITS = (" moves a role down its ladder, and no measured line backs a"
              " move down yet: until one does, the list holds cuts only")
PRESETS_WAIT = ("presets: no preset is offered until each entry it cuts has"
                " a measured line behind it")


def check_down(entry, names):
    at = "sacrifice: {down: " + str(entry.get("down")) + "}"
    role = entry.get("down")
    bad = []
    if not isinstance(role, str) or not role:
        bad.append(at + " names no role")
    elif role not in names:
        bad.append(at + ": no step or role called " + role + meant(role, names))
    for key in entry:
        if key not in DOWN_KEYS:
            bad.append(at + ": " + str(key) + " is not a key of a down entry;"
                       " there is: " + ", ".join(DOWN_KEYS))
    rungs = entry.get("rungs", 1)
    if not isinstance(rungs, int) or isinstance(rungs, bool) or rungs < 1:
        bad.append(at + ": rungs should be a whole number, 1 or more")
    if "floor" in entry and entry["floor"] not in TIERS:
        bad.append(at + ": floor should be one of " + ", ".join(TIERS))
    return bad or [at + DOWN_WAITS]


def check_presets(raw, said):
    presets = raw.get("presets")
    if presets is None:
        return []
    if not isinstance(presets, dict):
        return ["presets should be a mapping of name to how many entries of"
                " the sacrifice list it cuts"]
    if not isinstance(said, list) or not said:
        return ["presets name cut points on the sacrifice list, and this flow"
                " has none"]
    bad = []
    for name, k in presets.items():
        if not isinstance(name, str) or not name:
            bad.append("presets: a preset needs a name")
        elif not isinstance(k, int) or isinstance(k, bool):
            bad.append("presets: " + name + " should cut a whole number of"
                       " entries")
        elif k < 1:
            bad.append("presets: " + name + " should cut 1 or more")
        elif k > len(said):
            bad.append("presets: " + name + " cuts " + str(k) + " entries and"
                       " the sacrifice list has " + str(len(said)))
    return bad or [PRESETS_WAIT]


def check_sacrifice(raw):
    """-> complaints about `sacrifice:`, made at load and not when the money
    runs short."""
    from agentweft.guardrails.gates import registry

    said = raw.get("sacrifice")
    presets = check_presets(raw, said)
    if said is None:
        return presets
    if not isinstance(said, list):
        return ["sacrifice should be a list, one step or role per line"]
    steps = [s for s in with_investigator(raw).get("steps") or []
             if named(s)]
    names = []
    for s in steps:
        for name in (s["role"], step_name(s)):
            if name not in names:
                names.append(name)
    bad = []
    seen = []
    for name in said:
        at = "sacrifice: "
        if isinstance(name, dict) and "down" in name:
            bad.extend(check_down(name, names))
            continue
        if not isinstance(name, str):
            bad.append(at + str(name) + " is not a step or a role, one name"
                       " per line")
            continue
        if name in seen:
            bad.append(at + name + " is listed twice; name it once")
            continue
        seen.append(name)
        if name in NEVER:
            bad.append(at + name + " is never cut: it is " + NEVER[name])
        elif name in registry:
            bad.append(at + name + " is a gate, and a gate spends no calls;"
                       " the list cuts steps")
        elif name not in names:
            bad.append(at + "no step or role called " + name
                       + meant(name, names) + ". there is: "
                       + ", ".join(names))
        else:
            kept = [guards(s) for s in steps_named(steps, name) if guards(s)]
            if raw.get("verify") == "judge" and any(
                    s.get("role") == VERIFIER for s in steps_named(steps, name)):
                kept.append("the verify step `verify: judge` says the run"
                            " judges with")
            if kept:
                bad.append(at + name + " is never cut: it carries "
                           + kept[0])
    return bad + presets


TYPES = {"timeout": int, "retro_timeout": int, "retries": int, "workers": int,
         "max_calls": int,
         "max_tokens": int, "journal": bool, "name": str, "workdir": str,
         "tests_e2e": bool, "brief": bool}


def counts(value):
    """-> whether value is a count. yaml reads `yes` as true, and true is an
    int to python, so a bool is turned away by name."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def meant(word, known):
    """-> ", did you mean <the closest known word>?", or "" when none is close."""
    near = difflib.get_close_matches(str(word), list(known), n=1)
    return ", did you mean " + near[0] + "?" if near else ""


def unknown(key, known):
    return "unknown key " + str(key) + meant(key, known)


def block(where, value, known):
    """-> complaints about a nested mapping such as `context:`."""
    if not isinstance(value, dict):
        return [where + " should be a mapping"]
    return [where + ": " + unknown(k, known) for k in value if k not in known]


def check_gates(at, gates):
    """-> complaints about a step's `gates:`, made before the step is paid for.

    `gates.build` refuses the same names, but only once the step has run.
    """
    # here and not at the top: the coverage and reject gates read project.yml
    # through orchestrate, which loads this module
    from agentweft.guardrails.gates import registry
    from agentweft.guardrails.gates.base import MODE, mode_said
    from agentweft.guardrails.gates.redtest_gate import truth

    if not isinstance(gates, list):
        return [at + "gates should be a list"]
    bad = []
    for j, g in enumerate(gates):
        if not isinstance(g, dict):
            bad.append(at + "gate " + str(j) + " should be a mapping")
            continue
        name = g.get("gate")
        if name is None:
            bad.append(at + "gate " + str(j) + " has no gate name")
            continue
        if not isinstance(name, str) or name not in registry:
            bad.append(at + "no such gate " + str(name) + meant(name, registry)
                       + ". there is: " + ", ".join(sorted(registry)))
            continue
        takes = registry[name].options
        if MODE in g and mode_said(name, g[MODE]):
            bad.append(at + "gate " + str(name) + ": "
                       + mode_said(name, g[MODE]))
        for k in getattr(registry[name], "truths", ()):
            if k in g and truth(g[k]) is None:
                bad.append(at + "gate " + str(name) + ": " + k + " should be"
                           " true or false, not " + repr(g[k]))
        for k in g:
            if k not in ("gate", MODE) and k not in takes:
                bad.append(at + "gate " + str(name) + " has no option " + str(k)
                           + meant(k, takes)
                           + ". it takes: " + (", ".join(takes) or "nothing"))
    return bad


def check_project_gates(steps, place=None, held=None):
    """-> complaints about the `project` gates' names, against the
    project.yml of the place the run works in. made once that place is
    known, which is after the flow has loaded."""
    bad = []
    for i, step in enumerate(steps):
        for g in step.get("gates") or []:
            if isinstance(g, dict) and g.get("gate") == "project":
                bad.extend("step " + str(i) + ": " + c for c in
                           check_project_gate(g.get("name"), place, held))
            elif isinstance(g, dict) and g.get("gate") == "reject":
                bad.extend("step " + str(i) + ": " + c for c in
                           check_reject_gate(place, held))
    return bad


def check_reject_gate(place=None, held=None):
    """-> complaints about a `reject` gate against project.yml now: it
    checks the immediate_reject rules that carry a pattern, so with none it
    could check nothing on every pass, and is refused before a step is paid
    for."""
    import yaml

    from agentweft.orchestrate import project

    held = held or project.hold(place)
    if held.text is None:
        return ["gate reject needs a project.yml at " + str(held.path)
                + ", where its rules come from"]
    try:
        rules = held.read().rejects()
    except ValueError as e:
        return [str(e)]
    except yaml.YAMLError as e:
        return [held.called() + ": " + str(e)]
    if not rules:
        return ["gate reject needs an immediate_reject rule with a pattern"
                " in " + held.called() + "; a rule that is only a sentence is handed"
                " to the role, and nothing is left for the gate to check"]
    return []


def check_project_gate(said, place=None, held=None):
    """-> complaints about a `project` gate's name, against project.yml now.

    the gate reads the file again when it runs; this is so a name the file
    does not have stops the run before any step is paid for.
    """
    import yaml

    from agentweft.orchestrate import project

    held = held or project.hold(place)
    if held.text is None:
        return ["gate project " + str(said or "") + " needs a project.yml at "
                + str(held.path) + ", where its command comes from"]
    try:
        have = held.read().gates()
    except ValueError as e:
        return [str(e)]
    except yaml.YAMLError as e:
        return [held.called() + ": " + str(e)]
    names = [str(n) for n in have]
    if not said:
        return ["gate project needs a name, one of: "
                + (", ".join(names) or "none")]
    if said not in have:
        return [held.called() + " has no gate " + str(said)
                + meant(said, names) +". there is: " + (", ".join(names) or "none")]
    return []


def ordered(raw):
    """whether any step of the flow says what it writes."""
    return any(isinstance(s, dict) and s.get("writes") is not None
               for s in raw.get("steps") or [])


def grant_of(step):
    """-> the tools a step may use: its own `tools:`, else the grant of what
    it says it writes (DEFAULT_GRANTS), None for a `writes: none` step or one
    that said neither, which the host's own defaults decide."""
    if step.get("tools") is not None:
        return step["tools"]
    writes = step.get("writes")
    said = DEFAULT_GRANTS.get(writes) if isinstance(writes, str) else None
    return list(said) if said is not None else None


def may_write(step):
    """whether a step may write a file through a tool: it writes tests,
    product or spec, its grant names write or edit, or it has no grant and
    no `writes: none` holding it to looking."""
    if step.get("writes") in ("tests", "product", "spec"):
        return True
    grant = grant_of(step)
    if isinstance(grant, list):
        return any(word in grant for word in ("write", "edit"))
    return step.get("writes") != "none"


def proves_red(step):
    """whether the step has a red-test gate that wants red and runs a
    command to see it."""
    for g in gates_of(step):
        if g.get("gate") != "red-test":
            continue
        red = g.get("red", True)
        if isinstance(red, str):
            red = red.strip().lower() in ("true", "yes", "on", "1")
        if red in (True, 1) and g.get("command"):
            return True
    return False


def own_gate(step):
    """whether the step carries a red-first gate whose command takes
    `{test}`."""
    return any(g.get("gate") == "red-first"
               and isinstance(g.get("command"), (list, tuple))
               and ("{test}" in g["command"]
                    or getattr(g["command"], "one", False))
               for g in gates_of(step))


def own_steps(raw):
    """-> the ids of the `writes: product` steps that may start with no red
    proof held: under `red_proof: own-step`, each that carries its own
    red-first gate (`own_gate`); none without the key."""
    if raw.get(RED_PROOF) != OWN_STEP:
        return set()
    return set(step_id(s) for s in raw.get("steps") or []
               if named(s) and s.get("writes") == "product" and own_gate(s))


def check_red_proof(raw):
    if RED_PROOF not in raw:
        return []
    if raw[RED_PROOF] != OWN_STEP:
        return [RED_PROOF + " should be " + OWN_STEP + " or absent"]
    return [RED_PROOF + ": " + OWN_STEP + " needs a red-first gate with {test}"
            " in its command on " + step_name(s) + ", which writes product"
            for s in raw.get("steps") or []
            if named(s) and s.get("writes") == "product" and not own_gate(s)]


def check(raw):
    """-> list of complaints. a typo in flow.yaml used to just do nothing."""
    bad = []
    for key in REQUIRED:
        if key not in raw:
            bad.append("missing " + key)
    for key in raw:
        if key not in KNOWN:
            bad.append(unknown(key, KNOWN))
            continue
        want = TYPES.get(key)
        if want and not isinstance(raw[key], want):
            bad.append(key + " should be " + want.__name__)
    said = raw.get("tests_integration")
    if said is not None and not isinstance(said, bool) and said != "auto":
        bad.append("tests_integration should be true, false or auto")
    if "send_backs" in raw and not counts(raw["send_backs"]):
        bad.append("send_backs should be a whole number, 0 or more")
    if "consults" in raw and not counts(raw["consults"]):
        bad.append("consults should be a whole number, 0 or more")
    elif raw.get("consults"):
        bad.extend(check_consults(raw))
    if "facts_per_run" in raw and not counts(raw["facts_per_run"]):
        bad.append("facts_per_run should be a whole number, 0 or more")
    if "tickets_per_run" in raw and not counts(raw["tickets_per_run"]):
        bad.append("tickets_per_run should be a whole number, 0 or more")
    if "retro" in raw and not isinstance(raw["retro"], bool) \
            and raw["retro"] != CONDITIONAL:
        bad.append("retro should be true, false or " + CONDITIONAL)
    if "retro_edits" in raw and not any(
            raw["retro_edits"] is w if isinstance(w, bool)
            else raw["retro_edits"] == w for w in RETRO_EDITS):
        bad.append("retro_edits should be on, off or observe")
    if ACCEPTANCE in raw and not isinstance(raw[ACCEPTANCE], bool):
        bad.append("acceptance should be true or false")
    if "lane" in raw and raw["lane"] is not False and raw["lane"] not in LANES:
        bad.append("lane should be one of " + ", ".join(LANES))
    if "conformance" in raw and raw["conformance"] not in CONFORMANCE:
        bad.append("conformance should be warn or fail")
    bad.extend(check_lead(raw))
    if "continue" in raw and raw["continue"] not in CONTINUE:
        bad.append("continue should be one of " + ", ".join(CONTINUE))
    bad.extend(check_session_size(raw))
    bad.extend(check_cache(raw))
    if "on_stop" in raw and raw["on_stop"] not in ON_STOP:
        bad.append("on_stop should be one of " + ", ".join(ON_STOP))
    if "on_fallback" in raw and raw["on_fallback"] not in ON_FALLBACK:
        bad.append("on_fallback should be one of " + ", ".join(ON_FALLBACK))
    if TEST_STOPS in raw and raw[TEST_STOPS] not in TEST_STOP_WHEN:
        bad.append(TEST_STOPS + " should be one of "
                   + ", ".join(TEST_STOP_WHEN))
    if "spec_files" in raw and raw["spec_files"] not in SPEC_FILES:
        bad.append("spec_files should be one of " + ", ".join(SPEC_FILES))
    if "baseline" in raw and raw["baseline"] not in BASELINE + (True, False):
        bad.append("baseline should be one of " + ", ".join(BASELINE))
    bad.extend(check_red_proof(raw))
    if "commits" in raw and raw["commits"] not in COMMITS:
        bad.append("commits should be one of " + ", ".join(COMMITS))
    said = raw.get("worktree")
    if said is not None and not isinstance(said, bool) and \
            not (isinstance(said, str) and said.strip()):
        bad.append("worktree should be true, false or the commit to start "
                   "from")
    if raw.get("promises") is not None:
        more = block("promises", raw["promises"], PROMISES_KNOWN)
        bad.extend(more)
        inv = raw["promises"].get("invariants") if not more else None
        if inv is not None and not isinstance(inv, list):
            bad.append("promises: invariants should be a list")
        elif inv:
            bad.extend("promises: invariant " + str(j) + " should be a line"
                       " of text" for j, line in enumerate(inv)
                       if not isinstance(line, str))
    if raw.get("context") is not None:
        more = block("context", raw["context"], CONTEXT_KNOWN)
        bad.extend(more)
        said = raw["context"].get("command") if not more else None
        if said is not None and not (
                isinstance(said, list) and said
                and all(isinstance(w, str) and w for w in said)):
            bad.append('context: command should be a list of words, such as'
                       ' ["a-server", "--stdio"]')
    if raw.get("connectors") is not None:
        from agentweft.providers import connectors

        bad.extend("connectors: " + c
                   for c in connectors.check(raw["connectors"]))
    if not isinstance(raw.get("provider") or {}, (dict, str)):
        bad.append("provider should be a provider block or a connector's"
                   " name")
    earlier = []
    for i, step in enumerate(raw.get("steps") or []):
        if not isinstance(step, dict) or "role" not in step:
            bad.append("step " + str(i) + " has no role")
            continue
        at = "step " + str(i) + ": "
        if not isinstance(step["role"], str) or not step["role"]:
            bad.append(at + "role should be a name")
            continue
        if "prompt" in step and not (isinstance(step["prompt"], str)
                                     and step["prompt"]):
            bad.append(at + "prompt should be a file name")
            continue
        for key in step:
            if key == OLD_KEY:
                bad.append(at + old_key(step[key]))
            elif key not in STEP_KNOWN:
                bad.append(at + unknown(key, STEP_KNOWN))
        if not isinstance(step.get("provider") or {}, (dict, str)):
            bad.append(at + "provider should be a provider block or a"
                       " connector's name")
        if step["role"] == RETRO or step_id(step) == RETRO + ".md":
            bad.append(at + "retro is the runner's look-back step (`retro:"
                       " true`), so no step is called retro or reads retro.md")
        if step["role"] == ACCEPTANCE or step_id(step) == ACCEPTANCE + ".md":
            bad.append(at + "acceptance is the runner's own call after the"
                       " last step (`acceptance: true`), so no step is called"
                       " acceptance or reads acceptance.md")
        if not isinstance(step.get("writes_tests", False), bool):
            bad.append(at + "writes_tests should be true or false")
        said = step.get("must_produce")
        if said is not None and not (isinstance(said, str) and said.strip()):
            bad.append(at + "must_produce should be the text the step's"
                       " answer has to hold")
        if step.get("on_redo") is not None:
            bad.extend(at + c for c in check_on_redo(step["on_redo"], raw))
        if not isinstance(step.get("brief", True), bool):
            bad.append(at + "brief should be true or false")
        if step.get("writes") is not None and step["writes"] not in WRITES:
            bad.append(at + "writes should be one of " + ", ".join(WRITES))
        if step.get("writes") is None and ordered(raw):
            bad.append(at + "another step says what it writes, so this one"
                       " has to as well, one of " + ", ".join(WRITES))
        if step.get("writes") == "spec" and \
                raw.get("spec_files") == "read-only":
            bad.append(at + "writes: spec, and spec_files: read-only lets no"
                       " step change the spec")
        if step.get("writes") == "tests" and not proves_red(step):
            bad.append(at + "writes: tests needs a red-test gate with red:"
                       " true and a command, the only gate that shows a test"
                       " it wrote failing before product code is written")
        if step.get("gates") is not None:
            bad.extend(check_gates(at, step["gates"]))
        if step.get("preflight") is not None:
            pre = step["preflight"]
            bad.extend(at + c for c in block("preflight", pre, PREFLIGHT_KNOWN))
        if step.get("tier") is not None:
            bad.extend(at + c for c in tier_refused(step["tier"]))
        if step.get("effort") is not None and step["effort"] not in LEVELS:
            bad.append("step " + str(i) + ": effort should be one of "
                       + ", ".join(LEVELS))
        if step.get("verbosity") is not None \
                and step["verbosity"] not in VERBOSITY:
            bad.append("step " + str(i) + ": verbosity should be one of "
                       + ", ".join(VERBOSITY))
        elif step.get("verbosity") == "terse" and may_write(step):
            bad.append(at + "verbosity: terse caps every turn of the step,"
                       " a file it writes through a tool included, so a terse"
                       " step writes nothing: give it writes: none, or tools"
                       " with neither write nor edit")
        # `is not None` rather than truthiness: `tools: []` is a step saying it
        # may touch nothing, which is a boundary and not a missing one.
        if step.get("tools") is not None:
            if not isinstance(step["tools"], list):
                bad.append("step " + str(i) + ": tools should be a list")
            else:
                for tool in step["tools"]:
                    if tool not in GRANTS:
                        bad.append("step " + str(i) + ": no such tool "
                                   + str(tool) + ". there is: "
                                   + ", ".join(GRANTS))
        if step.get("continue") is not None:
            bad.extend(at + c for c in check_continue(step))
        bad.extend(at + c for c in check_cache(step))
        pre = step.get("preflight")
        if isinstance(pre, dict) and \
                pre.get("mode", "flag") not in PREFLIGHT_MODES:
            bad.append("step " + str(i) + ": preflight mode should be one of "
                       + ", ".join(PREFLIGHT_MODES))
        if step.get("reports") is not None:
            if not isinstance(step["reports"], list):
                bad.append("step " + str(i) + ": reports should be a list")
            else:
                for name in step["reports"]:
                    if name not in earlier:
                        bad.append("step " + str(i) + ": reports " + str(name)
                                   + ", which is not a role or a step before "
                                   "it. there is: "
                                   + (", ".join(earlier) or "nothing"))
        target = step.get("on_missed")
        if target is not None and not any(
                isinstance(s, dict) and s.get("role") == target
                and s.get("writes") == "tests"
                for s in (raw.get("steps") or [])[:i]):
            bad.append(at + "on_missed names " + str(target) + ", which is"
                       " not the role of a step before it that writes: tests")
        if "mutants" in step:
            if not counts(step["mutants"]):
                bad.append(at + "mutants should be a whole number, 0 or more")
            elif step["mutants"] and step.get("writes") != "product":
                bad.append(at + "mutants breaks the code a step writes, so it"
                           " goes on a step with writes: product")
        for name in (step["role"], step_name(step)):
            if name not in earlier:
                earlier.append(name)
    if investigating(raw) not in INVESTIGATE:
        bad.append("investigate should be one of " + ", ".join(INVESTIGATE))
    said = raw.get("verify")
    if said is not None and verifying(raw) not in VERIFY:
        bad.append("verify should be one of " + ", ".join(VERIFY))
    elif said == "judge" and not any(
            isinstance(s, dict) and s.get("role") == VERIFIER
            for s in raw.get("steps") or []):
        bad.append("verify: judge, but no step has the role verify")
    bad.extend(check_tiers(with_investigator(raw)))
    bad.extend(check_tiers(with_investigator(raw), "efforts", LEVELS, "level"))
    bad.extend(check_sacrifice(raw))
    bad.extend(check_reviewers(raw))
    bad.extend(police.check_keys(raw))
    return bad


def check_on_redo(target, raw):
    """`on_redo:` is who the work goes back to: a role of the flow, or a
    step by its name (`runner/router.py`)."""
    if not isinstance(target, str) or not target:
        return ["on_redo should be the role the work goes back to"]
    names = []
    for s in with_investigator(raw).get("steps") or []:
        if named(s):
            for name in (s["role"], step_name(s)):
                if name not in names and (name == s["role"]
                                          or step_id(s) == name + ".md"):
                    names.append(name)
    if target in names:
        return []
    return ["on_redo: no step or role called " + target + meant(target, names)
            + ". there is: " + ", ".join(names)]


def check_continue(step):
    if step["continue"] not in CONTINUE:
        return ["continue should be one of " + ", ".join(CONTINUE)]
    if step["continue"] == RESUME and step.get("fanout"):
        return ["continue: resume on a fanned-out step, whose tasks run side"
                " by side with no one session to carry on"]
    return []


def check_cache(block):
    if "cache" in block and block["cache"] not in CACHE:
        return ["cache should be one of " + ", ".join(CACHE)]
    return []


def check_session_size(raw):
    said = raw.get("session_size")
    if said is None:
        return []
    bad = block("session_size", said, SESSION_SIZE_KNOWN)
    if bad:
        return bad
    for key in SESSION_SIZE_KNOWN:
        if key in said and (not counts(said[key]) or not said[key]):
            bad.append("session_size: " + key + " should be a whole number of"
                       " tokens above 0")
    if not bad and "aim" in said and "edge" in said \
            and said["aim"] > said["edge"]:
        bad.append("session_size: aim should be no more than edge")
    return bad


def check_consults(raw):
    """a consult answers under its role's file (`architect.md`), so a step
    of the route that plays that role holds the name a consult would."""
    held = [s["role"] for s in raw.get("steps") or []
            if isinstance(s, dict) and s.get("role") in OFF_ROUTE]
    return ["consults: " + str(raw["consults"]) + " beside a " + role
            + " step: a consult answers as " + role + ".md, the name that"
            " step holds, so give consults: 0" for role in
            sorted(set(held))]


def lead_of(raw):
    """-> the id of the step a flow's `lead:` names, or None when it names
    none. a role stands for its first step."""
    said = raw.get("lead") if hasattr(raw, "get") else None
    if not isinstance(said, str) or said == NO_LEAD:
        return None
    steps = [s for s in raw.get("steps") or [] if named(s)]
    found = steps_named(steps, said) or [s for s in steps
                                         if step_id(s) == said]
    return step_id(found[0]) if found else None


def off_lead(raw):
    """-> the step name a lead that is no step of the route answers under
    (`architect.md`), when `lead:` names a library role of OFF_ROUTE that no
    step plays, else None."""
    said = raw.get("lead") if hasattr(raw, "get") else None
    if said not in OFF_ROUTE or lead_of(raw) is not None:
        return None
    return said + ".md"


def check_lead(raw):
    """`lead:` is a step or a role of the flow, a library role of OFF_ROUTE,
    or `none`, and never the fanned step: one decision cannot come from N
    copies."""
    if "lead" not in raw:
        return []
    said = raw["lead"]
    if not isinstance(said, str) or not said.strip():
        return ["lead should be a step of the flow, or " + NO_LEAD]
    if said == NO_LEAD or off_lead(raw):
        return []
    steps = [s for s in raw.get("steps") or [] if named(s)]
    found = lead_of(raw)
    if found is None:
        names = [step_name(s) for s in steps]
        return ["lead names no step of the flow: " + said
                + meant(said, names + list(OFF_ROUTE)) + ". there is: "
                + ", ".join(names + [NO_LEAD]) + ", or a role that is no"
                " step: " + ", ".join(OFF_ROUTE)]
    if any(step_id(s) == found and s.get("fanout") for s in steps):
        return ["lead: " + said + " is fanned out, and a question needs one"
                " step to decide it"]
    return []


def check_tiers(raw, key="tiers", allowed=TIERS, word="tier"):
    """`tiers:` is a tier per role, held to the same rule as a step's own,
    and `efforts:` a level per role the same way."""
    chosen = raw.get(key)
    if chosen is None:
        return []
    if not isinstance(chosen, dict):
        return [key + " should be a mapping of role to " + word]
    known = []
    for step in raw.get("steps") or []:
        if isinstance(step, dict) and step.get("role") not in known:
            known.append(step.get("role"))
    bad = []
    for role, tier in chosen.items():
        if role not in known:
            bad.append(key + ": no role called " + str(role) + ". there is: "
                       + ", ".join(str(r) for r in known))
        elif allowed is TIERS and isinstance(tier, str) and tier in OLD_TIERS:
            bad.append(key + ": " + str(role) + ": " + tier + " is an old"
                       " tier word; write " + OLD_TIERS[tier])
        elif tier not in allowed:
            bad.append(key + ": " + str(role) + " should be one of "
                       + ", ".join(allowed))
    return bad


def tier_refused(tier):
    """-> why `tier` is not one a step may ask, [] when it is."""
    if tier in TIERS:
        return []
    if isinstance(tier, str) and tier in OLD_TIERS:
        return ["tier " + tier + " is an old tier word; write "
                + OLD_TIERS[tier]]
    return ["tier should be one of " + ", ".join(TIERS)]


def old_key(value):
    """-> the refusal of a step's or a role's `model:`, the key a tier had."""
    if isinstance(value, str) and value in OLD_TIERS:
        return OLD_KEY + " is now tier; write tier: " + OLD_TIERS[value]
    if value in TIERS:
        return OLD_KEY + " is now tier; write tier: " + value
    return (OLD_KEY + " is now tier, one of " + ", ".join(TIERS)
            + "; a model id goes on the operator's connector")


def fan_words(raw):
    """-> `raw` with each step's `fanout:` that is a quoted yes or no word
    read as that word (`truth`): every reader takes any value that is not
    empty as a yes, so `"false"` would fan the step out."""
    from agentweft.guardrails.gates.redtest_gate import truth

    steps = raw.get("steps")
    if not steps or not any(isinstance(s, dict) and isinstance(
            s.get("fanout"), str) for s in steps):
        return raw
    out = []
    for s in steps:
        said = truth(s.get("fanout")) if isinstance(s, dict) and isinstance(
            s.get("fanout"), str) else None
        out.append(s if said is None else dict(s, fanout=said))
    return dict(raw, steps=out)


def load(raw):
    if not isinstance(raw, dict):
        raise ValueError("flow.yaml: should be a mapping")
    if not isinstance(raw.get("steps", []), list):
        raise ValueError("flow.yaml: steps should be a list")
    raw = fan_words(raw)
    bad = check(raw)
    if bad:
        raise ValueError("flow.yaml: " + "; ".join(bad))
    whole = with_investigator(with_reviewers(raw))
    kept = with_verify(whole)
    return FlowSpec(kept, off=verify_off(whole, kept))


def verify_off(whole, kept):
    """-> the ids of the steps `verify: off` took out of `whole`, in flow
    order, () when it took none."""
    left = kept.get("steps") or []
    return tuple(step_id(s) for s in whole.get("steps") or []
                 if isinstance(s, dict) and not any(s is k for k in left))

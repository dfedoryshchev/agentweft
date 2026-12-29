"""the flow vocabulary and the phase vocabulary, put next to each other.

docs/orchestrate.md says a phase is a flow. i wrote that after reading two
files and noticing they looked alike, which is the kind of claim that is right
until someone asks how much alike. this counts it: every key each side accepts,
which of them are one idea under two names, which exist on one side only, and
which words are spelled the same on both sides while meaning different things.

it was only an argument when i wrote it. the merge has happened in the code
since - a phase is translated into flow words and loaded by the flow loader -
and for a while this file kept its own copy of that translation, held against
`workflow.TRANSLATION` and `workflow.RESIDUE` by a test. the phase column is
read off those two now. what is written here is the flow-only side, which
nothing else lists, and the notes.

doing it took two entries out of the shared column. `loop` and `sequential`
read like pairs while both sides were only being described; a translation has
to pick a word, and for those two there was none to pick.

what is left over is the finding, and it is the reverse of what this file used
to predict. the words the phase side has and the flow side does not are not
afternoons of work any more. taking the rest would mean new keys on the loader
the runner actually uses, none of which anything would read. that is the flow
side giving, not the phase side.

two have gone the other way since, and they are the two that arrived with
something that reads them: `tier` and `tools`. that is the test everything
still on the phase-only side keeps failing, and it is a better one than
counting them.
"""
import textwrap

from agentweft.flow import spec

from . import workflow


class Pair(object):
    """one idea, and what each side calls it.

    an empty side is not a gap in the table, it is the finding: that side has
    no word for the thing at all.
    """

    __slots__ = ("flow", "phase", "note")

    def __init__(self, flow, phase, note=""):
        self.flow = flow
        self.phase = phase
        self.note = note

    def both(self):
        return bool(self.flow) and bool(self.phase)


# what each translated word means on both sides. which flow word it became is
# `workflow.TRANSLATION`'s to say, not this table's.
CROSSED = {
    "phase.name":
        "what the unit is called. these paired up when a phase became a flow "
        "spec: the name that used to belong to the group now names the flow "
        "the group turned into.",
    "phase.agents":
        "the ordered list of jobs. it was the loader that made this a pair - "
        "the seats in a phase ARE the steps in the spec it loads as.",
    "agent.agent":
        "the named job. a step has exactly one; a phase holds a list of them.",
    "phase.produces":
        "what comes out, in prose, on both sides, and neither is checked "
        "against the output. `outputs` at least gets printed by `show`; only "
        "the invariants reach a prompt.",
    "phase.entry":
        "what it starts from. the flow describes the input; the phase states "
        "a condition that has to hold first, which is the stronger of the two "
        "and the one nothing reads.",
    "phase.exit":
        "what has to be true about the result. an exit line is an invariant "
        "now and it is still not checked: the checker knows three shapes and "
        "no exit line in the file is any of them.",
    "phase.gate":
        "where it stops on purpose and waits for the operator. the phase side "
        "had "
        "the word first and nothing read it; the flow side does it - the "
        "runner writes a handoff and returns, and --resume carries on past "
        "the step it parked on. two words for it because `gate` on a step was "
        "already taken by a program.",
    "agent.tier":
        "which class of model answers, spelled the same on both sides and "
        "never a version string. it was the first phase word that cost the "
        "flow side a key something READS: the checker takes it and a "
        "provider chooses on it, where the rest of the residue would only "
        "have documented an intention.",
    "agent.tools":
        "what the job may touch. the second word to cost a key that is read, "
        "and the one to be careful about: the checker refuses a tool it has "
        "no name for, the grant goes out in the prompt, and the output is "
        "held against it afterwards. nothing is intercepted, because nothing "
        "here is in the path of a tool call.",
}


FLOW_ONLY = (
    Pair("step.workers", "",
         "how many at once. it read as `sequential`'s pair until the merge "
         "asked which flow word a phase becomes: a step that fans out says how "
         "many copies of ONE role run together, and a phase means several "
         "different ones."),
    Pair("step.on_redo", "",
         "going round again. it read as `loop`'s pair for the same reason and "
         "broke the same way - a flow names who a verdict sends the work back "
         "to, and `send_backs` says how many trips, which is not a count of "
         "rounds."),
    Pair("flow.send_backs", "",
         "how many times a verdict or a failed gate sends the work back before "
         "the run stops for the operator. a phase's `loop` counts rounds, not "
         "trips back, so it stays where it is."),
    Pair("flow.lead", "",
         "the step a question goes to before the operator: it decides inside "
         "the spec, and anything over it still comes to the operator. a "
         "workflow's `lead` is the same word for something else, the prompt "
         "that runs the whole thing, so they are not a pair."),
    Pair("flow.consults", "",
         "how many times a run's lead may ask an architect or a business "
         "analyst role one read-only question before it decides its own. a "
         "workflow has no lead that decides, so nothing to consult for."),
    Pair("flow.on_stop", "",
         "what a run that stops short does with the tests it added or changed: "
         "leaves them, or puts them back to their bytes at the start. a phase "
         "has no word for it."),
    Pair("flow.spec_files", "",
         "what a step may do to the spec: nothing, or add lines. a phase "
         "says to respect the spec in prose, where nothing reads the file "
         "afterwards."),
    Pair("flow.baseline", "",
         "when the run reads the state of the suite it started from: as it "
         "starts, once a test comes back red, or never. a phase has no word "
         "for the state it was handed."),
    Pair("flow.commits", "",
         "whether the run commits as it goes: never, after each step on a "
         "branch of its own, or that and one commit per task at the end. a "
         "phase leaves its commits to whoever runs it."),
    Pair("flow.sacrifice", "",
         "what the run may cut, in order, when its budget plan does not fit. "
         "a phase has no budget plan to cut from."),
    Pair("flow.presets", "",
         "named cut points on the sacrifice list, each how many of its "
         "entries it cuts. a phase has no list to cut, so it has no point "
         "on one."),
    Pair("flow.police", "",
         "whether what a step did with its tools is read off its transcript "
         "after it answers, and the run stopped off task on a call outside "
         "its grant, an install, a host, a secret file or an instruction it "
         "read and followed, or in shadow every hit recorded and the run let "
         "go on. a phase's agents name their tools in prose and "
         "nothing reads what they did with them."),
    Pair("flow.network", "",
         "what the off task check lets a shell call reach: installs, any "
         "host, or the hosts named. a phase has no word for the network."),
    Pair("flow.schedule", "", "when it runs unasked. nothing runs a phase at all."),
    Pair("flow.timeout", "", "how long one call gets before it is a failure."),
    Pair("flow.retro_timeout", "", "how long the retro's call gets, never past the"
         " step timeout."),
    Pair("flow.test_stops", "", "when a start test changed after the operator's"
         " answer is asked about: once at the end, or at each change."),
    Pair("flow.retries", "", "how many tries one call gets before it is given up on."),
    Pair("flow.workers", "", "the default width, which a step may override."),
    Pair("flow.max_calls", "", "the ceiling on calls. a phase has no ceiling."),
    Pair("flow.max_tokens", "", "the ceiling on tokens, charged per step as it goes."),
    Pair("flow.journal", "", "whether the run is written down. no phase is."),
    Pair("flow.provider", "", "who answers. a phase names an agent and leaves it there."),
    Pair("flow.context", "", "the tool a planner asks before it plans."),
    Pair("flow.workdir", "",
         "the directory a run works in, made absolute and checked before the "
         "first call. a phase has no word for a place: its agents name their "
         "own paths in their prompts."),
    Pair("flow.worktree", "",
         "whether a run works in a checkout of its own, made from a commit, "
         "so the operator's tree is never touched. a phase has no word for a "
         "place, so it has none for a second one either."),
    Pair("flow.tiers", "",
         "a tier per role, under a step's own `tier`. a phase has no word "
         "for it: each agent carries its tier in its own file."),
    Pair("flow.efforts", "",
         "how hard each role's model thinks, under a step's own `effort`. a "
         "phase has no word for it, and neither does an agent's file."),
    Pair("flow.retro", "",
         "one last step that reads the run's record, says which gate or "
         "prompt to change, and proposes the facts the runner keeps about the "
         "files it touched; on in the shipped flows, after every run or only "
         "after one that had something to look back at. it never changes how "
         "the run ended; a phase has no step after its last, and no record of "
         "its own to read."),
    Pair("flow.retro_edits", "",
         "whether the retro edits the docs, tests and process notes a "
         "finished run left stale, behind a fence that puts back what may not "
         "stay: on, off, or observe, which puts every edit back and keeps it "
         "as proposed. a phase writes no file after its last step."),
    Pair("flow.acceptance", "",
         "after the last step of a run that got through, the runner asks a "
         "model handed only the request and the spec for one check per "
         "requested item, counts the items itself and runs each check on the "
         "start commit and on the end state: n of m met, observed, never a "
         "stop. a phase's exit names its acceptance lines in words the "
         "operator reads."),
    Pair("flow.continue", "",
         "whether the flow's steps carry their own session on when they go "
         "again, under a step's own `continue`. an agent is one session from "
         "start to end, and a phase has no word for going again."),
    Pair("flow.session_size", "",
         "the session size a step that carries its session on aims under, "
         "and the edge past which the next go is advised to start fresh. a "
         "phase has no session to size."),
    Pair("flow.cache", "",
         "how long the prompt cache of the flow's calls is asked to live, "
         "under a step's own `cache`; unsaid, the run chooses per call. a "
         "phase makes no call of its own."),
    Pair("flow.facts_per_run", "",
         "how many new facts one run's retro may have the runner write. a "
         "phase keeps no facts of its own, so it has nothing to cap."),
    Pair("flow.tickets_per_run", "",
         "how many nice-to-do tickets one run's retro may have the runner "
         "keep for a later run. a phase keeps no facts of its own, so it has "
         "nothing to cap."),
    Pair("flow.lane", "",
         "whether a run reads and keeps the project's facts at all. a phase "
         "keeps no facts of its own, so it has nothing to turn off."),
    Pair("flow.conformance", "",
         "whether a step whose change breaks a fact's check is only told of "
         "it or sent back. a phase keeps no facts, so it has no check to "
         "break."),
    Pair("flow.investigate", "",
         "a step put in front of the flow's own that finds the cause and the "
         "sites it reaches before anything is written. a phase that wants one "
         "names an agent for it, which is a step and not a switch."),
    Pair("flow.tests_integration", "",
         "whether a step that writes tests writes integration tests: on, off, "
         "or auto, which is on where the project has an entry point. a phase "
         "says what to test in its agents' prose, where nothing reads a value."),
    Pair("flow.tests_e2e", "",
         "whether a step that writes tests writes e2e tests. off unless a flow "
         "turns it on, for the same reason as the one above."),
    Pair("flow.verify", "",
         "whether the flow's verify steps run: judge, or off where every check "
         "they would answer is a program on the steps before. a phase's checks "
         "are agents, so there is nothing to switch off."),
    Pair("flow.brief", "",
         "whether the steps are sent what the steps before them found, with "
         "the lines they read quoted, or start from the handoff alone. a "
         "phase's agents read for themselves every time."),
    Pair("flow.reviewers", "",
         "how many of the flow's reviewer steps run, the first ones in its "
         "order. a phase that wants two reviews seats two agents, and has no "
         "word for running fewer of them."),
    Pair("flow.small_reviewers", "",
         "how many reviewers run on a change the runner sizes small from its "
         "blast radius and how much of it is logic. a phase seats the agents "
         "it names whatever the change is."),
    Pair("flow.on_fallback", "",
         "what a step another model answered than the one it asked does to "
         "the run: said first and gone on from, or held for the operator "
         "before "
         "the next step takes its output. a phase reads no transcript, so it "
         "never knows which model answered."),
    Pair("flow.connectors", "",
         "provider blocks under names a step picks beside its model, each "
         "started with its own credential and no other. a phase names an "
         "agent and leaves who answers it and how it logs in to the host."),
    Pair("flow.red_proof", "",
         "whether a step that writes product code may hold the red proof "
         "itself, through its own red-first gate on the start commit, where "
         "otherwise a test step before it must. a phase holds no proof that "
         "a test was red before the code."),
    Pair("step.writes_tests", "",
         "this step writes tests, so it is sent the brief on what to test and "
         "the levels above as values."),
    Pair("step.writes", "",
         "what a step writes: tests, product, spec or none. a product step "
         "does not start before the run holds a red test, and a step that "
         "changes what it did not say it writes fails. a phase says the order "
         "in its agents' prose, where nothing holds it."),
    Pair("step.prompt", "",
         "which file the step sends. an agent's prompt is its own name plus "
         ".md, so it cannot be pointed anywhere else."),
    Pair("step.fanout", "",
         "one role, many copies, one per task the step before listed. a phase "
         "is plural the other way - several different roles at once - and the "
         "flow side has no word for that."),
    Pair("step.reports", "",
         "the reports one step is handed, named by the steps that wrote them, "
         "instead of whatever ran last. it is the fan-in for the other kind of "
         "many: `fanout` is one role in copies and `merge` stitches those back "
         "together, while this is several different roles' work reaching one "
         "step that has to decide between them. the phase side is not getting "
         "a key for it either - the architect names its three inputs in its "
         "own prose, which is the same shape as the paths `hardcoded()` "
         "counts: the wiring written where only a model can read it."),
    Pair("step.must_produce", "",
         "a string the output has to contain, checked by the router. it is "
         "`produces` with teeth."),
    Pair("step.gates", "",
         "a check that is a program. the phase side has no program anywhere."),
    Pair("step.provider", "", "who answers this one step."),
    Pair("step.effort", "",
         "how hard this step's model thinks, raised a level each time the "
         "step is sent back. an agent names a tier and nothing about effort."),
    Pair("step.verbosity", "",
         "how much this step says back: terse words in its prompt and a cap "
         "on its model's output. an agent's prose says how long to be, if "
         "anything."),
    Pair("step.preflight", "", "what to do when a step touches a risky file."),
    Pair("step.continue", "",
         "whether a step that goes again carries its own session on or reads "
         "everything again. an agent is one session from start to end, and a "
         "phase has no word for going again."),
    Pair("step.cache", "",
         "the flow's `cache` for one step, over the flow's own. an agent "
         "names no cache."),
    Pair("step.brief", "",
         "the flow's `brief` for one step, over the flow's own. an agent has "
         "no word for what was found before it."),
    Pair("step.lens", "",
         "the one line a reviewer reads for that the other reviewers do not, "
         "checked to differ and sent to each of them. an agent's stance is in "
         "its own prose, where nothing compares it with the next one's."),
    Pair("step.on_missed", "",
         "where a reviewer's one wrong implementation the tests would pass "
         "goes for the case that fails it: the step that wrote the tests, once "
         "a run. a phase's review sends work back by verdict only, and has no "
         "word for a test the tests are missing."),
    Pair("step.mutants", "",
         "how many small breaks of the change a writing step's green tests "
         "are run against, the survivors and the tests that fail on the same "
         "breaks handed to the step that wrote the tests, once a run. a phase "
         "has no word for a break its tests let through."),
)


# every term in flow_vocabulary() and phase_vocabulary() has to appear here
# exactly once. unmapped() is what enforces that, and a test fails on it, so a
# key added to either side stays visible until someone says what the other side
# calls it - which is the question this whole file exists to keep asking.
MAP = (tuple(Pair(flow, phase, CROSSED.get(phase, ""))
             for phase, flow in workflow.TRANSLATION)
       + FLOW_ONLY
       + tuple(Pair("", term, miss.why)
               for miss in workflow.RESIDUE for term in miss.terms))


def flow_vocabulary():
    """every key a flow file may use, taken from the loader's own lists.

    `promises` is left out as a container; its three keys are here instead,
    and they are the ones a phase has something to say about.
    """
    out = ["flow." + k for k in spec.KNOWN if k != "promises"]
    out = out + ["promises." + k for k in spec.Promises.__slots__]
    return out + ["step." + k for k in spec.STEP_KNOWN]


def phase_vocabulary(wf=None):
    """every key the workflow file actually uses.

    it is `workflow.terms()` and nothing else. the loader has to know which
    words the file uses in order to translate them, so it is the one that
    knows; asking it beats keeping a second walk over the same file here,
    which is the mistake this whole module is about.
    """
    return workflow.terms(wf)


def unmapped(wf=None):
    """-> (flow terms, phase terms) that MAP does not place.

    both are meant to be empty. a new key on either side lands here rather
    than quietly joining a vocabulary nobody compared.
    """
    placed = set()
    for pair in MAP:
        placed.add(pair.flow)
        placed.add(pair.phase)
    return ([t for t in flow_vocabulary() if t not in placed],
            [t for t in phase_vocabulary(wf) if t not in placed])


def pairs():
    return [p for p in MAP if p.both()]


def flow_only():
    return [p for p in MAP if p.flow and not p.phase]


def phase_only():
    return [p for p in MAP if p.phase and not p.flow]


def _stem(term):
    """the bare word, plural dropped.

    crude on purpose. `gates` and `gate` are one word wearing two numbers and
    treating them as different terms would hide the sharpest thing in here.
    """
    word = term.split(".")[-1]
    if word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    return word


def collisions(source=None):
    """words spelled the same on both sides that are not the same idea.

    -> [(word, [flow terms], [phase terms])]. a word both sides use inside ONE
    pair is the two sides agreeing, which is the opposite of what this looks
    for, and so is every phase term sharing a pair with a flow term of the
    word: the flow saying the same idea a second way (a step's `tier` and a
    flow's `tiers:`) is no second meaning on the phase side.
    """
    seen = {}
    for pair in source or MAP:
        for side, term in (("flow", pair.flow), ("phase", pair.phase)):
            if term:
                seen.setdefault(_stem(term), []).append((side, term, pair))
    out = []
    for word in sorted(seen):
        left = [u for u in seen[word] if u[0] == "flow"]
        right = [u for u in seen[word] if u[0] == "phase"]
        if not left or not right:
            continue
        if all(any(l[2] is r[2] for l in left) for r in right):
            continue
        out.append((word, [l[1] for l in left], [r[1] for r in right]))
    return out


class Row(object):
    """one question, asked of both sides, answered in whatever unit fits."""

    __slots__ = ("label", "flow", "phase")

    def __init__(self, label, flow, phase):
        self.label = label
        self.flow = flow
        self.phase = phase


def census(wf=None):
    """the same questions, asked of the files that are actually in the repo.

    the vocabulary above is what the two sides CAN say. this is what they do
    say, which is the half that turns "these look alike" into numbers.
    """
    from agentweft.guardrails import promises
    from agentweft.runner import cli, prompts
    from agentweft.runner.config import config

    from . import project

    wf = wf or workflow.load()
    loaded = []
    for name in cli.flows():
        try:
            loaded.append((name, config(name)))
        except Exception:
            # a broken flow.yaml is `run.py list`'s problem, not this one's
            continue
    specs = [sp for _, sp in loaded]
    steps = [s for sp in specs for s in sp.steps]
    roles = sorted(set(s["role"] for s in steps))
    invariants = [i for sp in specs for i in sp.promises.invariants]
    # the invariant text picks the branch in promises.check, not the output
    # text, so an empty output still says which ones have a checker at all.
    # ok is None for the ones it can only shrug at.
    checkable = [i for i, ok, _ in promises.check("", invariants) if ok is not None]
    capped = [sp for sp in specs
              if sp.get("max_calls") is not None or sp.get("max_tokens") is not None]
    gated = [s for s in steps if s.get("gates")]
    gates = [g for s in gated for g in s["gates"]]

    sent = []
    for name, sp in loaded:
        for s in sp.steps:
            try:
                sent.append(prompts.read(name, spec.step_id(s), s["role"]))
            except (OSError, UnicodeDecodeError):
                # `show` and `step` name the file; here it is not counted
                continue
    pathy_steps = [t for t in sent if project.in_prose(t)]

    seats = [a for p in wf.phases for a in p.agents]
    proj = project.read() if project.path().exists() else None
    sourced = [a for a in seats if proj is not None and proj.read_first(a.name)]
    granted = [s for s in steps if s.get("tools") is not None]
    seats_granted = [a for a in seats if a.declared().get("tools") is not None]
    widths = sorted(len(p.agents) for p in wf.phases)
    conditions = [c for p in wf.phases for c in (p.entry, p.exit) if c]
    phase_caps = [p for p in wf.phases
                  if [k for k in p.raw if k in ("max_calls", "max_tokens", "timeout")]]

    return [
        Row("loaded as",
            str(len(specs)) + " flow specs",
            str(len(wf.phases)) + " flow specs, translated"),
        Row("ordered units",
            str(len(steps)) + " steps in " + str(len(specs)) + " flows",
            str(len(wf.phases)) + " phases"),
        Row("named jobs",
            str(len(steps)) + " roles, " + str(len(roles)) + " distinct",
            str(len(seats)) + " seats, " + str(len(wf.agents())) + " distinct"),
        Row("jobs in one unit",
            "1, a step has one role",
            str(widths[0]) + " to " + str(widths[-1])),
        Row("conditions in prose",
            str(len(invariants)) + " invariants",
            str(len(conditions)) + " entry and exit lines"),
        # the phase side is not a count. entry and exit are read in two
        # places, both of which print them, so there is nothing to count.
        Row("of those, something checks",
            str(len(checkable)) + " of " + str(len(invariants)),
            "none of " + str(len(conditions))),
        Row("checks that are programs",
            str(len(gates)) + " gates on " + str(len(gated)) + " steps",
            "none"),
        # the one row where the two sides are the exact opposite of each
        # other. the word crossed; neither set of files has moved because of
        # it, and this is where that will show up when one of them does.
        Row("declares a tool grant",
            str(len(granted)) + " of " + str(len(steps)) + " steps",
            str(len(seats_granted)) + " of " + str(len(seats)) + " seats"),
        # what `project.yml` is for, as a number. a prompt naming a path only
        # works in the codebase it was written in, and a path that resolves to
        # the wrong document is read rather than refused. the flow side never
        # had the problem: its prompts name nothing outside themselves.
        Row("names a path in its prose",
            str(len(pathy_steps)) + " of " + str(len(sent)) + " steps",
            str(len(project.hardcoded(wf))) + " of " + str(len(seats)) + " seats"),
        # a bare 0 here would read as unwired rather than as a repo that ships
        # no project.yml on purpose (`project.example.yml` is the copy to make).
        Row("reads its pre-work",
            "n/a, no such file for a flow",
            (str(len(sourced)) + " of " + str(len(seats)) + " seats" if proj is not None
             else "0 of " + str(len(seats)) + " seats, no project.yml here")),
        Row("declares a spend ceiling",
            str(len(capped)) + " of " + str(len(specs)) + " flows, rest default",
            str(len(phase_caps)) + " of " + str(len(wf.phases))
            + " phases, no default either"),
        Row("something executes it",
            str(len(steps)) + " of " + str(len(steps)) + " steps",
            "0 of " + str(len(wf.phases)) + " phases"),
    ]


def _wrapped(text, indent=6):
    return textwrap.fill(text, width=78, initial_indent=" " * indent,
                         subsequent_indent=" " * indent)


def _beside(term, note):
    """the term, then its note in the column to the right of it.

    a term too wide for the column takes a line of its own. two of the things
    the merge could not carry are named by a pair of keys, and running the
    note straight on from the second one reads as one long word.
    """
    if len(term) >= 22:
        return "  " + term + "\n" + _wrapped(note, indent=24)
    return textwrap.fill(note, width=78, initial_indent="  " + term.ljust(22),
                         subsequent_indent=" " * 24)


def report(wf=None):
    """-> the lines the command prints, so a test can read them."""
    wf = wf or workflow.load()
    out = []
    both, one, other = pairs(), flow_only(), phase_only()

    out.append("one idea, two names  (" + str(len(both)) + ")")
    for pair in both:
        out.append("  " + pair.flow.ljust(22) + pair.phase)
        out.append(_wrapped(pair.note))

    out.append("")
    out.append("only the flow has a word for it  (" + str(len(one)) + ")")
    for pair in one:
        out.append(_beside(pair.flow, pair.note))

    out.append("")
    out.append("only a phase has a word for it: what the merge could not carry"
               "  (" + str(len(other)) + ")")
    for miss in workflow.RESIDUE:
        out.append(_beside(", ".join(miss.terms), miss.why))

    out.append("")
    out.append("the same word for two things")
    for word, left, right in collisions():
        out.append("  " + word + ": " + ", ".join(left) + "  vs  "
                   + ", ".join(right))

    out.append("")
    out.append("what is in the repo")
    for row in census(wf):
        out.append("  " + row.label.ljust(28) + row.flow.ljust(34) + row.phase)

    out.append("")
    out.append("which side gave")
    out.append(_wrapped(
        str(len(both)) + " ideas have a name on both sides, " + str(len(one))
        + " exist only as a flow key and " + str(len(other))
        + " only as a phase key. the merge has happened in the code and it "
        "answered this question the other way round from the way it was asked: "
        "the phase words that could become flow words have, and every one "
        "still in the list above would cost the FLOW side a new key that "
        "nothing reads. that is the runner giving, not the file, and a runner "
        "does not move in an afternoon. two of the pairs did not survive being "
        "translated at all. the file keeps its own words, and it should - its "
        "header is the record of what was and was not taken out of it on the "
        "way over here.", indent=2))
    return out

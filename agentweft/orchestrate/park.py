"""stopping on purpose, and leaving behind something a person can act on.

the phase file has had a word for this since it came over: `gate: user`, the
point where the whole thing stops and it is my turn. nothing did it. the runner
could only stop by failing, so the two ways a run ends without finishing - it
broke, or it is waiting for me - looked the same in the journal and left the
same thing on disk, which is to say nothing i could act on.

this is the mechanism, and it is deliberately not the phase side's. no phase is
executed here either and this module has never heard of one. it takes what a
run knows - where it got to, what is left, who it waits for - and writes the
section the person being waited for has to read. the runner is what calls it,
and `runner/summary.py` is what writes the file it goes into: every run ends
with one handoff.md, and this is its "needs the operator" section when the run stopped
short, waiting for someone or not.

the runner already has a Handoff and that is a different thing: what one step
passes to the next, machine to machine. this is what a run passes to a person.
"""


def lines(step, who, done, left, command, why=None, again=False, cause=None,
          handed=None, question=None, conflict=False, replayed=False,
          worked=None, stopped_for=None, run_did=(), led=False, edits=False,
          textless=False):
    """the section as the lines it is written from.

    it answers four questions in the order a person asks them: what ran, where
    it stopped, why it stopped, and what to do about it. the last one is a
    command to type, not a description of one. `why` is for a stop the flow
    did not ask for. `again` is a step that produced nothing, so carrying on
    runs it again rather than handing on what it made. `handed` names the step
    whose output `step` was handed when the run parked before `step` ran.

    `who` is None for a run that stopped without waiting for anyone - a gate,
    the cap, a crash. it gets the same section under its `cause`: the step it
    stopped at runs again when it is carried on.

    `question` is what `step` asked. the answer is given on the command
    line, not by editing a file, so the section ends with the command that
    takes it. `worked` is None when the step asked instead of doing the work,
    and otherwise what its gates said of the place it changed before asking,
    "" when they passed. `stopped_for` is what the step did that the run
    stopped on when the question is the runner's, not the step's: it did the
    work, and something in it needs a ruling. `conflict` is a question the
    step raised by finding
    the request contradicts the spec, which has two answers; `replayed` says
    the conflict is a test the run started with gone red. `run_did` is the
    product files the place holds changed since the run started: a step
    that asked without changing anything itself still did not stop a run
    that had done the work, whichever step did it. `led` says the flow
    names a lead, so an answer may hand the call back to it. `edits` is the
    test-edits check's park on tests the step changed, which an override or
    putting them back decides and nothing else does. `textless` is that park
    on files whose text at the start was not kept: only an override does.
    """
    who = named(who)
    if question is not None and conflict:
        return contradicted(step, done, left, command, question, replayed,
                            led)
    if question is not None:
        return ruling(step, who, done, left, command, question, worked,
                      stopped_for, run_did, led, edits, textless)
    if who is None:
        return stopped(step, cause, done, left, command, why, handed)
    out = ["waiting for    " + who]
    if handed:
        out.append("stopped before " + step)
    else:
        out.append(("stopped at     " if again else "stopped after  ") + step)
    out.append("")
    if why:
        out.append(why)
        out.append("so the rest of it has not run.")
    else:
        out.append("nothing failed. " + step + " finished and its checks passed. the flow")
        out.append("asks for " + who + " here, so the rest of it has not run.")
    out.append("")
    ran_and_left(out, done, left, None if handed else step)
    if handed:
        out.append(step + " has not run. it was handed what " + handed + " produced, and")
        out.append("carrying on runs it on that: the go-ahead for the files named above.")
        out.append("edit what " + handed + " produced first to change what it works from.")
    elif again:
        out.append(step + " produced nothing, so it runs again when the"
                   " operator carries on.")
    else:
        out.append("what " + step + " produced is beside this file, as " + step + ".")
        out.append("read it before carrying on. that file is what the next step gets handed,")
        out.append("so editing it is how the operator changes what the rest of"
                   " the run works from.")
    out.append("this park takes no --answer: the command below alone carries"
               " it on.")
    out.append("")
    out.append("to carry on")
    out.append("  " + command)
    return out


def named(who):
    """-> who a park waits for as the section names them: the runner's
    `user` is the operator, and so is a flow's bare `pause: true`. a list
    names each of them."""
    from agentweft.runner import stops

    if isinstance(who, list):
        return ", ".join(str(w) for w in who)
    if who is None:
        return None
    return stops.OPERATOR if who in (True, stops.WAS_OPERATOR) else str(who)


def ran_and_left(out, done, left, step=None):
    """the steps that ran, then the steps left to run: `step`, where the
    run stopped, is not left once it ran; the lines after the block say it
    runs again."""
    out.append("ran")
    for name, seconds in done:
        out.append("  " + (name + " ").ljust(16) + str(seconds) + "s")
    out.append("")
    out.append("left")
    ran = set(name for name, _ in done)
    left = [name for name in left or [] if name != step or name not in ran]
    for name in left or ["nothing"]:
        out.append("  " + name)
    out.append("")


def left_of(lines):
    """-> the steps the "left" block of a section `ran_and_left` wrote
    names, [] when it says nothing is left, None when the section has no
    such block (a refusal, or no section)."""
    lines = list(lines or [])
    if "left" not in lines:
        return None
    out = []
    for line in lines[lines.index("left") + 1:]:
        if not line.startswith("  "):
            break
        out.append(line.strip())
    return [] if out == ["nothing"] else out


ANSWER = ' --answer "<the ruling>"'
YOU_DECIDE = ' --answer "you decide"'


def ruling(step, who, done, left, command, question, worked=None,
           stopped_for=None, run_did=(), led=False, edits=False,
           textless=False):
    out = ["waiting for    " + who, "stopped at     " + step, ""]
    if stopped_for:
        out.append(step + " did the work, then the run stopped for a ruling:"
                   " it " + stopped_for + ".")
    elif worked is None and run_did:
        out.append("the run did the work, then " + step + " asked for a"
                   " ruling: the place holds its change to "
                   + ", ".join(run_did) + ".")
    elif worked is None:
        out.append(step + " asked for a ruling instead of doing the work:")
    else:
        out.append(step + " did the work, then asked for a ruling:")
    out.append("")
    out.extend("  " + line for line in question.strip().split("\n"))
    out.append("")
    if worked == "":
        out.append("its gates ran on what it changed, and passed.")
    elif worked:
        out.append("its gates ran on what it changed, and failed: " + worked)
    out.append("so the rest of it has not run.")
    out.append("")
    ran_and_left(out, done, left, step)
    if edits and textless:
        out.append("override lets the change stand when it names each file. any other")
        out.append("answer decides nothing and the run stays parked. the question and")
        out.append("the answer go into decisions.md.")
        out.append("")
        out.append("to carry on")
        out.append("  " + command + STANDS)
        return out
    if edits:
        out.append("override lets the change stand when it names each test or quotes")
        out.append("the spec line that decides it; put them back sends " + step)
        out.append("again to put each test back as the run found it. any other answer")
        out.append("decides nothing and the run stays parked. the question and the")
        out.append("answer go into decisions.md.")
        if led:
            out.append("an answer that opens with you decide hands the pick between the")
            out.append("two to the flow's lead.")
        out.append("")
        out.append("to carry on")
        out.append("  " + command + STANDS)
        out.append("  " + command + PUT_BACK)
        if led:
            out.append("  " + command + YOU_DECIDE)
        return out
    out.append(step + " runs again with the operator's answer at the end of its")
    out.append("prompt, and the question and the answer go into decisions.md. a")
    if led:
        out.append("longer answer can come from a file: --answer-file <path>. an")
        out.append("answer that opens with you decide hands the call back: the step")
        out.append("makes it, and the flow's lead decides each later question of its")
        out.append("own by its recommendation.")
    else:
        out.append("longer answer can come from a file: --answer-file <path>.")
    out.append("")
    out.append("to carry on")
    out.append("  " + command + ANSWER)
    if led:
        out.append("  " + command + YOU_DECIDE)
    return out


OVERRIDE = ' --answer "override: <the new rule>"'
REQUEST = ' --answer "request: <what to do instead>"'


STANDS = ' --answer "override: <why the change holds>"'
PUT_BACK = ' --answer "put them back"'


def contradicted(step, done, left, command, question, replayed=False,
                 led=False):
    out = ["cause          conflict", "stopped at     " + step, ""]
    if replayed:
        out.append(step + " wrote product code, and the tests the run started")
        out.append("with, run again against it, are not all green as they were:")
    else:
        out.append(step + " found that the request contradicts the spec, and"
                   " the")
        out.append("line it quoted is there as the run found it:")
    out.append("")
    out.extend("  " + line for line in question.strip().split("\n"))
    out.append("")
    out.append("nothing failed, and the rest of it has not run.")
    out.append("")
    ran_and_left(out, done, left, step)
    if replayed:
        out.append("say which one holds. override lets the change stand when it")
        out.append("names each test or quotes the spec line that decides it; "
                   + step)
        out.append("runs again with the operator's answer. request keeps the")
        out.append("tests: the operator's words are added to the request and the")
        out.append("run starts again from its first step that reads it. either")
        out.append("answer goes into decisions.md.")
    else:
        out.append("say which one holds. override lets the request win and lets")
        out.append("that spec line change, nothing else; " + step + " runs again")
        out.append("with the operator's answer. request keeps the spec: the")
        out.append("operator's words are added to the request and the run starts")
        out.append("again from its first step that reads it. either answer goes")
        out.append("into decisions.md.")
    if led:
        out.append("an answer that opens with you decide hands the pick between the")
        out.append("two to the flow's lead.")
    out.append("")
    out.append("to carry on")
    out.append("  " + command + (STANDS if replayed else OVERRIDE))
    out.append("  " + command + REQUEST)
    if led:
        out.append("  " + command + YOU_DECIDE)
    return out


def none_again(step, done, left, command, why):
    """the section for a step that said none again after the operator
    answered its no-red question with neither the close option nor an
    override: the question stays open, and the two answers that settle it
    are the commands to type. another plain answer goes to the step again."""
    from agentweft.runner import ruling as rulings, stops

    out = ["cause          " + stops.NONE_AGAIN, "stopped at     " + step, ""]
    out.append(why + ".")
    out.append("so the rest of it has not run.")
    out.append("")
    ran_and_left(out, done, left, step)
    out.append("the question " + step + " asked stays open, and no second one is")
    out.append("asked. the close option ends the run with no change; an override")
    out.append("makes the red-test gate judge " + step + ". another answer is told")
    out.append("to " + step + " again, and the answer goes into decisions.md.")
    out.append("")
    out.append("to carry on")
    out.append("  " + command + ' --answer "' + rulings.CLOSE + '"')
    out.append("  " + command + OVERRIDE)
    return out


def refused(step, cite, done):
    """the section for a step that declined the work and cited the spec line
    that says why. nothing is owed: the run ends on it."""
    out = ["refused at     " + step, ""]
    out.append(step + " declined the work, citing:")
    out.append("  " + cite)
    out.append("")
    out.append("nothing failed. the run ends here, and that is its answer. to have")
    out.append("the work done anyway, change that line or start a new run whose")
    out.append("task says to.")
    out.append("")
    out.append("ran")
    for name, seconds in done:
        out.append("  " + (name + " ").ljust(16) + str(seconds) + "s")
    return out


def no_change(step, why, done):
    """the section for a run that ends with nothing to change: a step held to
    a red test wrote none and changed nothing under a ruling or the lead's
    decision of this run. nothing is owed: the run ends on it."""
    out = ["no change at   " + step, ""]
    out.append(why + ".")
    out.append("")
    out.append("nothing failed and nothing was changed. the run ends here, and")
    out.append("that is its answer. to have the work done anyway, start a new run")
    out.append("whose task says what to change.")
    out.append("")
    out.append("ran")
    for name, seconds in done:
        out.append("  " + (name + " ").ljust(16) + str(seconds) + "s")
    return out


def stopped(step, cause, done, left, command, why, handed=None):
    out = ["cause          " + str(cause)]
    out.append(("stopped before " if handed else "stopped at     ") + step)
    out.append("")
    if why:
        out.append(why)
    out.append("so the rest of it has not run.")
    out.append("")
    ran_and_left(out, done, left, None if handed else step)
    if handed:
        out.append(step + " has not run. carrying on starts at it, on what "
                   + handed + " produced.")
    else:
        out.append(step + " runs again when the operator carries on; the"
                   " steps before it do not.")
    out.append("")
    out.append("to carry on")
    out.append("  " + command)
    return out

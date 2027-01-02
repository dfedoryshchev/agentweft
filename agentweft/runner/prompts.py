import os
import re
from pathlib import Path

from .task import MARK


def load_prompt(flow, name, rules, role=None, task=None):
    text = read(flow, name, role) + "\n\n" + rules
    return substitute(text, task)


def substitute(text, task=None):
    """{INBOX} and friends. string.Template with $ would mean escaping every
    dollar in a prompt, and safe_substitute swallows typos, so: explicit.

    the task goes in last, so a task that quotes {INBOX} reaches the model as
    it was written.
    """
    for key in ENV_KEYS:
        text = text.replace("{" + key + "}", os.environ.get(key, ""))
    return put_task(text, task)


SPEC_AT_START = "{SPEC_AT_START}"
SPEC_DIFF = "{SPEC_DIFF}"


def reads_spec(text):
    """whether a prompt names the spec as the run found it or its diff."""
    return SPEC_AT_START in text or SPEC_DIFF in text


def spec_of(text, start, said=None):
    """-> {SPEC_AT_START: .., SPEC_DIFF: ..} from the run's start snapshot,
    read as the step is called, {} for a prompt that names neither: a step
    after an edit to the spec gets the spec the edit moved away from, and
    what moved. `said` is as `specfiles.at_start` takes it."""
    if not reads_spec(text):
        return {}
    from agentweft.guardrails import specfiles

    return {SPEC_AT_START: specfiles.at_start(start, said),
            SPEC_DIFF: specfiles.diff(start)}


PLAN = "{PLAN}"
NO_PLAN_STEP = "(no plan step in this flow: its lead runs no step of it)"
NO_BEHAVIOURS = ("(the plan lists no `- behaviour:` line, so nothing here"
                 " is covered by it: check each thing against the spec)")
PLANNED = re.compile(r"^-\s*behaviour:", re.I)


def plan_of(text, plan, led):
    """-> {PLAN: ..} for a prompt that names it, {} for one that does not:
    the `- behaviour:` lines of `plan`, the answer of the flow's lead step,
    each with the indented lines under it, as written and outside code
    fences. `led` is False for a flow whose lead is no step of its route,
    or that names none: it has no plan, and says so; a plan with no such
    line says so too."""
    if PLAN not in text:
        return {}
    if not led:
        return {PLAN: NO_PLAN_STEP}
    from . import verbs

    out, inside = [], False
    for _, line in verbs.visible(plan or ""):
        if PLANNED.match(line):
            inside = True
            out.append(line.rstrip())
        elif inside and line[:1] in (" ", "\t") and line.strip():
            out.append(line.rstrip())
        else:
            inside = False
    return {PLAN: "\n".join(out) if out else NO_BEHAVIOURS}


BRIEF = "{BRIEF}"


def brief_of(brief):
    """-> {BRIEF: ..}, what the steps before this one found, with the lines
    they read quoted."""
    from .brief import NONE_YET

    return {BRIEF: brief or NONE_YET}


def fill(text, values):
    """every placeholder in `values` put into `text` in one pass, so a spec
    line, a quoted line or a task that holds a placeholder's own spelling
    reaches the model as it was written."""
    if not values:
        return text
    pattern = re.compile("|".join(re.escape(k) for k in values))
    return pattern.sub(lambda m: values[m.group(0)], text)


def drop_brief(text, words):
    """the prompt of a step that is not sent the brief: the words that
    introduce it and any {BRIEF} the flow's own words carry, taken out."""
    return text.replace(words, "", 1).replace(BRIEF, "")


def put_task(text, task):
    """{TASK}, on its own because the runner reads a prompt between the two."""
    if task is None:
        return text
    return text.replace(MARK, task)


def read(flow, name, role=None):
    """this flow's words for the role, then the library's words for the role.

    the flow goes first because it says what the material is, and the library
    last because it says how to answer - which is where every flow had already
    put it by hand. a flow with nothing of its own to add needs no file at
    all, which is the point: the role is the library's, the flow only differs.

    `name` is the file the flow's own words are in and `role` is what the step
    said it is. the library answers to the role: two files for one role are
    two sets of flow words and one contract.
    """
    from agentweft.roles import resolver

    own = flow_path(flow, name)
    shared = resolver.role_prompt(role + ".md" if role else name)
    if not own.exists():
        if not shared:
            raise FileNotFoundError(str(own))
        return shared
    text = own.read_text(encoding="utf-8")
    if not shared:
        return text
    return text.rstrip("\n") + "\n\n" + shared


def unread(flow, name, role=None):
    """-> why the words of a step, or of `instructions.md`, cannot be read,
    in a line that names the file; "" when they can."""
    own = flow_path(flow, name)
    try:
        read(flow, name, role)
    except UnicodeDecodeError:
        return str(own) + " is not UTF-8 text: save it as UTF-8"
    except FileNotFoundError:
        return "there is no file " + str(own)
    except OSError as e:
        return str(own) + " can't be read (" \
            + (e.strerror or type(e).__name__) + ")"
    return ""


def mangled(flow, fm):
    """-> why the first of the flow's own files that is there cannot be read,
    "" when each can. every one is read as a run starts (`task.places`)."""
    from agentweft.flow.spec import step_id

    for name in ["instructions.md"] + [step_id(s) for s in fm.steps]:
        if flow_path(flow, name).is_file():
            why = unread(flow, name)
            if why:
                return why
    return ""


# what a step that carries its own session on is sent ahead of what is new
CARRIED_ON = ("this carries on your own session from earlier in this run. your"
              " instructions, the task and what you read there still hold;"
              " what follows is new since your last answer.\n")

FLOW_ROOT = ["flows"]
ENV_KEYS = ("INBOX", "LOGS", "WATCH")


def flow_path(flow, *parts):
    return Path(FLOW_ROOT[0]).joinpath(flow, *parts)

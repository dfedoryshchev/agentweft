"""a run's own words, read from its record: what an event of it says, and a
one-line status, so a session hands the operator the run's words and never
a paraphrase of them."""
from . import door, events


def task_by(run):
    for e in door.of_events(run):
        if e.get("type") == events.RUN_STARTED:
            return (e.get("data") or {}).get("task_by")
    return None


def words_of(run, seq):
    """-> the words event `seq` of `run` stands for, read from the run's
    record; None when the run has no such event."""
    hit = [e for e in door.of_events(run) if e.get("seq") == seq]
    if not hit:
        return None
    e, lines = hit[0], []
    data = e.get("data") or {}
    if e.get("type") == events.QUESTION_ASKED:
        q = data.get("question") or {}
        lines.append(str(q.get("from")) + " asks, at " + str(q.get("step"))
                     + " (run " + run + "):")
        lines.append(q.get("text") or "")
        for c in q.get("cites") or []:
            lines.append("  " + (("%s:%s \"%s\"" % (c["file"], c["line"],
                                                    c["quote"]))
                                 if "file" in c else c.get("text", "")))
        if not q.get("cites"):
            lines.append("  (it cites no line)")
        lines.append("answers: " + ", ".join(
            o["id"] + " (" + o["label"] + ")" for o in q.get("options") or [])
            + ". answer in the dialog, through the session, or with agentweft"
            " answer " + run)
    elif e.get("type") == events.RUN_ENDED:
        found = door.status(run) or {}
        lines.append("run " + run + " " + str(data.get("state"))
                     + (" (" + str(data.get("reason")) + ")"
                        if data.get("reason") else "") + ": "
                     + str(data.get("outcome") or ""))
        lines.append(found.get("head") or "")
        if (found.get("handoff") or {}).get("md"):
            lines.append("handoff: " + found["handoff"]["md"])
        by = task_by(run) or ""
        if by.startswith(events.TASK_BY_PREFIX):
            lines.append("the task text was written by the session's model ("
                         + by[len(events.TASK_BY_PREFIX):] + "), not typed by"
                         " the operator")
    else:
        lines.append("run " + run + ": " + str(e.get("type")) + " at "
                     + str(e.get("step")))
    return "\n".join(l for l in lines if l)


def usd(value):
    """-> a cost as the record holds it (a number, or a string of one) as
    dollars to two places, "" when it is neither."""
    try:
        return "$%.2f" % float(value)
    except (TypeError, ValueError):
        return ""


def status_line(run):
    """-> one cheap line of where `run` is: its state, the outcome's first
    line and its spend so far."""
    found = door.status(run)
    if found is None:
        return "agentweft | no run " + str(run)
    line = "agentweft | " + found["run"] + " " + found["status"] \
        + (" " + found["reason"] if found.get("reason") else "")
    if found.get("outcome"):
        line = line + " | " + found["outcome"].split("\n")[0][:80]
    cost = usd((found.get("cost") or {}).get("usd"))
    if cost:
        line = line + " | " + cost
    return line

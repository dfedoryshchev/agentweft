"""a run's own words, read from its record: what an event of it says, and a
one-line status, so a session hands the operator the run's words and never
a paraphrase of them."""
import datetime

from . import door, events, manifest, question, stops, taskstate


def task_by(run):
    for e in door.of_events(run):
        if e.get("type") == events.RUN_STARTED:
            return (e.get("data") or {}).get("task_by")
    return None


ANSWERS = "answer in the dialog, through the session, or with"


def words_of(run, seq, answers=None):
    """-> the words event `seq` of `run` stands for, read from the run's
    record; None when the run has no such event. a question ends on the
    ways to answer it, `answers` (a client adapter's) before the terminal's
    command, ANSWERS when None."""
    hit = [e for e in door.of_events(run) if e.get("seq") == seq]
    if not hit:
        return None
    e, lines = hit[0], []
    data = e.get("data") or {}
    if e.get("type") == events.QUESTION_ASKED:
        q = data.get("question") or {}
        lines.append(str(q.get("from")) + " asks, at " + str(q.get("step"))
                     + " (run " + run + "):")
        lines.append(question.shown(q))
        if not q.get("cites"):
            lines.append("  (it cites no line)")
        lines.append("answers:")
        lines.extend("  " + str(o.get("id")) + " - " + str(o.get("label"))
                     + ": " + str(o.get("effect") or "")
                     for o in q.get("options") or [])
        lines.append((answers or ANSWERS) + " agentweft answer " + run)
    elif e.get("type") == events.RUN_ENDED:
        lines.append(ended_line(run, data.get("state"), data.get("reason"),
                                data.get("outcome")))
        by = task_by(run) or ""
        if by.startswith(events.TASK_BY_PREFIX):
            lines.append("the task text was written by the session's model ("
                         + by[len(events.TASK_BY_PREFIX):] + "), not typed by"
                         " the operator")
    else:
        lines.append("run " + run + ": " + str(e.get("type")) + " at "
                     + str(e.get("step")))
    return "\n".join(l for l in lines if l)


def ended_line(run, state, reason, outcome):
    """-> the one line an end is said in: the run, its state, why, and its
    outcome. the head and the handoff's path travel beside it, once. a
    cancelled run is said cancelled: its one reason, and the outcome its
    leg saved as interrupted, say nothing more."""
    if state == taskstate.CANCELLED:
        first = str(outcome or "").split("\n")[0]
        line = "run " + str(run) + " " + state
        if first == stops.outcome(stops.INTERRUPT) or first == state:
            return line
        if first.startswith(state + " "):
            return line + first[len(state):]
        return line + (": " + first if first else "")
    return ("run " + str(run) + " " + str(state)
            + (" (" + str(reason) + ")" if reason else "") + ": "
            + str(outcome or "").split("\n")[0])


def usd(value):
    """-> a cost as the record holds it (a number, or a string of one) as
    dollars to two places, "" when it is neither."""
    try:
        return "$%.2f" % float(value)
    except (TypeError, ValueError):
        return ""


def step_now(run):
    """-> the step at work: the one the newest leg made its last call for,
    on its record while it runs (`Run.at_work`), else the step of the run's
    newest event that names one, which is the last that finished. None when
    neither does."""
    folder = door.newest(run)
    record = manifest.load(folder) if folder is not None else None
    if record is not None and record.state == manifest.RUNNING and \
            record.data.get("at_work"):
        return record.data["at_work"]
    for e in reversed(door.of_events(run)):
        if e.get("step"):
            return e["step"]
    return None


ENDED = (taskstate.COMPLETED, taskstate.FAILED, taskstate.CANCELLED)


def stamped(e):
    try:
        return datetime.datetime.strptime(
            str(e.get("ts")), "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc)
    except ValueError:
        return None


def times(run, now=None):
    """-> (seconds worked, seconds waited on the operator) since the run's
    `run.started` event. a leg works from its start to its question or its
    end, to `now` when it is the newest and has neither, and to its last
    event when a later leg started with neither on the record (it died): the
    time between two legs is not worked. a wait runs from a question asked
    to the next leg started, or to `now` while the question is open. None
    when no `run.started`, or no time on it, can be read."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    # since: when the leg at work started, None between two legs. last: the
    # newest time read of it
    since = last = asked = None
    begun = led = False
    worked, waited = 0, 0
    for e in door.of_events(run):
        kind, at = e.get("type"), stamped(e)
        if not begun:
            if kind != events.RUN_STARTED:
                continue
            if at is None:
                return None
            begun, since, last = True, at, at
        elif kind == events.LEG_STARTED:
            if since is not None and led:
                worked += apart(since, last)
                since = None
            if asked is not None and at is not None:
                waited += apart(asked, at)
            asked, led = None, True
            if since is None:
                since = last = at or last
        elif since is not None:
            last = at or last
            if kind in (events.QUESTION_ASKED, events.LEG_ENDED):
                worked += apart(since, last)
                since = None
                asked = last if kind == events.QUESTION_ASKED else None
    if not begun:
        return None
    if since is not None:
        worked += apart(since, now)
    if asked is not None:
        waited += apart(asked, now)
    return worked, waited


def apart(begin, end):
    return max(0, int((end - begin).total_seconds()))


def worked(run, now=None):
    """-> the seconds the run has worked (`times`), None when unknown."""
    got = times(run, now)
    return None if got is None else got[0]


def spoken(secs):
    return (str(secs // 60) + "m " if secs >= 60 else "") + str(secs % 60) \
        + "s"


def progress(found, now=None):
    """-> one line of where a working run is: its state, the step at work
    (`step_now`) and how long it has worked, the time it waited on
    the operator not counted, for a wait that returns before the run asks
    or ends."""
    run = str(found.get("run"))
    line = "run " + run + " " + str(found.get("status"))
    step = step_now(run)
    if step:
        line = line + ", at " + step
    got = times(run, now)
    if got is not None:
        line = line + ", " + spoken(got[0]) + " working" + (
            " (the wait on the operator not counted)" if got[1] else "")
    return line + "; run_wait " + run + " picks it up"


def of_result(found, answers=None):
    """-> the run's own words for what the result object `found` reports:
    its open question (`answers` as `words_of` takes it) or its end, read
    from the event that recorded it; None for a run still working, or one
    whose record holds no such event."""
    run = found.get("run")
    if not run:
        return None
    if found.get("refused") and found.get("head"):
        return ended_line(run, found.get("status"), found.get("reason"),
                          found.get("outcome") or found["head"])
    if found.get("status") == taskstate.INPUT and found.get("questions"):
        qid = found["questions"][0].get("id")
        hit = [e for e in door.of_events(run)
               if e.get("type") == events.QUESTION_ASKED and (
                   (e.get("data") or {}).get("question") or {}).get("id")
               == qid]
    elif found.get("status") in ENDED:
        hit = [e for e in door.of_events(run)
               if e.get("type") == events.RUN_ENDED]
    else:
        return None
    return words_of(run, hit[-1]["seq"], answers) if hit else None


def status_line(run, found=None):
    """-> one cheap line of where `run` is: its state, the step at work
    (`step_now`), the outcome's first line and its spend so far."""
    found = door.status(run) if found is None else found
    if found is None:
        return "agentweft | no run " + str(run)
    line = "agentweft | " + str(found["run"]) + " " + str(found["status"]) \
        + (" " + found["reason"] if found.get("reason") else "")
    step = step_now(found["run"])
    if step:
        line = line + " | at " + step
    if found.get("outcome"):
        line = line + " | " + found["outcome"].split("\n")[0][:80]
    cost = usd((found.get("cost") or {}).get("usd"))
    if cost:
        line = line + " | " + cost
    return line

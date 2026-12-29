"""pick a run back up where it stopped.

there are two ways to stop short. a run that died is picked up AT the step
that died, because that step produced nothing. a run that parked for a person
is picked up AFTER the step it parked on, because that step finished and the
only thing missing was the person - unless it parked before that step ran,
when the manifest keeps the step as not run and the resume starts at it.

where a run stopped is read from its own `manifest.json` (see `manifest`); the
journal is only asked about a run from before there was one.
"""
import datetime
import hashlib
import re

from . import manifest, state, stops

JOURNAL = None


class Stop(object):
    """where a run stopped, why, and whether stopping was the point.

    a failure and a park are both "did not finish", and the journal only had a
    word for the first one until the flow could park. keeping them apart is the
    whole difference between rerunning a step and carrying on past it.

    an outage is written as a park, because the run is waiting, but what it
    waits on is the provider: the step it parked on got no answer and runs
    again. a cap parks before the step that would cross it, so that step runs
    as well.
    """

    __slots__ = ("kind", "step", "when", "cause")

    def __init__(self, kind, step, when, cause=None):
        self.kind = kind
        self.step = step
        self.when = when
        self.cause = cause

    @property
    def parked(self):
        return self.kind == "parked" and self.cause not in stops.AGAIN


def last_stop(flow_name):
    """-> Stop for the most recent unfinished run of this flow, or None."""
    journal = JOURNAL or state.RUNS / "journal.md"
    if not journal.exists():
        return None
    found = None
    for text in journal.read_bytes().decode("utf-8", "replace").split("\n"):
        line = stops.read(text)
        if line is None or line.flow != flow_name:
            continue
        if line.kind == "running":
            # says a run began, not how it ended. one that died without a
            # word leaves the stop before it where it was
            continue
        if line.kind == "stop":
            found = Stop("parked" if line.parked else "failed", line.step,
                         line.when, line.cause)
        else:
            # a later good run means there is nothing to pick up
            found = None
    return found


def last_failure(flow_name):
    """-> (step, when) of the most recent failed run for this flow, or None.

    a park is not a failure and does not answer this. the caller that wants
    either kind asks last_stop.
    """
    stop = last_stop(flow_name)
    if stop and stop.kind == "failed":
        return (stop.step, stop.when)
    return None


def step_output(run_id, step):
    # the step files are written with encoding="utf-8" and were being read back
    # with the platform default, which on this machine is cp1252. a digest with
    # a single smart quote in it came back as a UnicodeDecodeError, and only
    # ever on resume, which is the least convenient place to find out.
    p = state.RUNS / run_id / step
    return text_of(p) if p.exists() else ""


def text_of(p):
    """-> the text of a file the runner wrote, read the way read_text reads
    it, but past a last letter a stop cut short: replaced, not a traceback.
    one another process holds for a moment is waited for (`read_again`)."""
    text = manifest.read_again(p).decode("utf-8", "replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def workdir(run_id):
    """-> the place that run worked in, or "" for a run that never said."""
    p = state.RUNS / run_id / "workdir"
    return text_of(p).strip() if p.exists() else ""


# the most bytes of a flow's name its run ids open with: past it a stamp and
# the suffixes of the files `.legs` keeps per run would not fit the 255 bytes
# of a file name
STEM = 176


def stem_of(flow):
    """-> what the ids of `flow`'s runs open with: its name, or for one of
    more than STEM bytes its start and a digest of the whole, so two names
    that open alike keep their runs apart."""
    whole = flow.encode("utf-8", "surrogateescape")
    if len(whole) <= STEM:
        return flow
    mark = "~" + hashlib.sha256(whole).hexdigest()[:8]
    return whole[:STEM - len(mark)].decode("utf-8", "ignore") + mark


def runs_for(flow):
    """-> the run folders of this flow, oldest first.

    matched on the whole name: `fix-` is also the start of every run of a flow
    called fix-with-test. a long name's runs are found under its stem and
    under the name itself, which their ids held once.
    """
    runs = state.RUNS
    if not runs.exists():
        return []
    named = re.compile("(?:" + re.escape(flow) + "|" + re.escape(stem_of(flow))
                       + r")-\d{4}-\d{2}-\d{2}-\d+(-\d+)?$")
    found = [p.name for p in runs.iterdir() if p.is_dir() and named.match(p.name)]
    return sorted(found, key=lambda name: (began(name), order_of(name)))


def began(run_id):
    """-> when the run started, in seconds since the epoch: its record's
    word, else the local time in its id. an id alone puts a run started
    after a move to a zone further west before the ones already there."""
    kept = manifest.load(state.RUNS / run_id)
    said = kept.data.get("began") if kept is not None else None
    if isinstance(said, (int, float)) and not isinstance(said, bool):
        return float(said)
    m = re.search(r"-(\d{4}-\d{2}-\d{2})-(\d+)(?:-\d+)?$", run_id)
    for text, stamp in ((m.group(1) + m.group(2), "%Y-%m-%d%H%M%S"),
                        (m.group(1), "%Y-%m-%d")) if m else ():
        try:
            return datetime.datetime.strptime(text, stamp).timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    return 0.0


def order_of(run_id):
    """a second run started in the same second as another is `<id>-2`."""
    m = re.match(r"(.*?-\d{4}-\d{2}-\d{2}-\d+)(?:-(\d+))?$", run_id)
    if not m:
        return (run_id, 0)
    return (m.group(1), int(m.group(2) or 1))


def stop_of(run_id):
    """-> the last journal Line of that run, or None when it wrote none."""
    journal = JOURNAL or state.RUNS / "journal.md"
    if not journal.exists():
        return None
    found = None
    for text in journal.read_bytes().decode("utf-8", "replace").split("\n"):
        line = stops.read(text)
        if line is not None and line.run == run_id:
            found = line
    return found


def finished(run_id, kept):
    if kept is not None:
        return kept.state == manifest.FINISHED or bool(
            kept.data.get("cancelled"))
    line = stop_of(run_id)
    return line is not None and line.kind == "ok"


def start_at(run_id, order, kept=None):
    """-> the step a resume of run_id starts at, None when nothing is left.

    the manifest answers when there is one: the first step nothing passed
    for. a run from before manifests is read off its own journal lines, and
    one with no end line died without a word, so it starts at the first step
    with no output on disk.
    """
    if kept is not None:
        return kept.start_at(order)
    line = stop_of(run_id)
    if line is not None and line.kind == "stop":
        if line.parked and line.cause not in stops.AGAIN:
            left = after(order, line.step)
        else:
            left = remaining(order, line.step)
        return left[0] if left else None
    for step in order:
        if not (state.RUNS / run_id / step).exists():
            return step
    return None


def remaining(all_steps, failed_step):
    if failed_step not in all_steps:
        return all_steps
    return all_steps[all_steps.index(failed_step):]


def after(all_steps, done_step):
    """what is left once done_step is done, which is where a park picks up."""
    if done_step not in all_steps:
        return all_steps
    return all_steps[all_steps.index(done_step) + 1:]

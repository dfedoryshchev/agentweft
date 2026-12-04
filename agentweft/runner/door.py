"""the six verbs of a run, one function each: start, status, events, answer,
cancel, resume. every face (the CLI's commands, an MCP server, the lead's
window) is a wrapper over these and adds nothing.

a run is a chain of legs, each one process, and nothing runs between them.
a verb that starts a leg starts `agentweft <flow> ...` with the run's events
on and the id the leg takes picked first, so it can say the id before the
leg has written anything. `detached` starts the leg apart from the caller:
in a process group of its own, out of the caller's job and on a console no
window shows on Windows, so it
runs to its park or its end with the caller gone. the leg's pid, and how far
apart it was started, go in `runs/.legs/<leg id>.json` (what it printed in
`.out` beside it), which is how `status` tells a leg that died from one that
runs, and how `cancel` stops one.

a run is named by its first leg's id; every verb takes that or any leg's.
"""
import datetime
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import events, manifest, question, result, state, stops, taskstate

LEGS = ".legs"
# CREATE_BREAKAWAY_FROM_JOB: the leg leaves the job its caller's console or
# host put it in, so closing that window does not end it
BREAKAWAY = 0x01000000
# what starts a leg: this interpreter running this install's agentweft
LAUNCH = [sys.executable, "-m", "agentweft"]


def newest(run):
    """-> the folder of the run's newest leg, None for no such run."""
    folders = events.legs_of(run)
    return folders[-1] if folders else None


def alive(pid):
    """-> whether a process with `pid` runs, None when it cannot be told."""
    if not isinstance(pid, int) or pid <= 0:
        return None
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel.CloseHandle(handle)
        return bool(ok) and code.value == 259
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def kept(name):
    """-> the folder beside the runs a started leg's pid and output go in,
    named by the leg's id: a leg refused before it began leaves no run
    folder for `--resume` to take as a run."""
    return Path(state.RUNS) / LEGS / name


def leg_of(folder):
    path = Path(str(kept(Path(folder).name)) + ".json")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def in_progress(place):
    """-> the id of a run working in `place` now, None when none is."""
    root = Path(state.RUNS)
    here = Path(place).resolve()
    if not root.is_dir():
        return None
    for folder in root.iterdir():
        record = manifest.load(folder) if folder.is_dir() else None
        if record is None or taskstate.of_record(record)[0] != \
                taskstate.WORKING:
            continue
        try:
            same = Path(record.data.get("workdir") or "").resolve() == here
        except OSError:
            same = False
        if same and alive(leg_of(folder).get("pid")) is not False:
            return record.origin
    return None


def new_id(flow):
    from .begin import new_run_id

    return new_run_id(flow, datetime.datetime.now())


def spawn(argv, run_id, env, detached):
    """start one leg; -> its pid, or (blocking) its exit code once done."""
    from .begin import RUN_ID

    base = kept(run_id)
    base.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, **env)
    env[events.ON] = "1"
    env[RUN_ID] = run_id
    env["PYTHONIOENCODING"] = "utf-8"
    full = list(LAUNCH) + list(argv)
    output = Path(str(base) + ".out")
    if not detached:
        r = subprocess.run(full, env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, encoding="utf-8",
                           errors="replace")
        output.write_text(r.stdout + r.stderr, encoding="utf-8")
        return r.returncode
    out = open(output, "ab")
    kw = {"env": env, "stdin": subprocess.DEVNULL, "stdout": out,
          "stderr": subprocess.STDOUT}
    apart = "session"
    try:
        if sys.platform == "win32":
            # a hidden console, not none: a leg with no console makes every
            # console program it starts open a window of its own
            flags = (subprocess.CREATE_NO_WINDOW
                     | subprocess.CREATE_NEW_PROCESS_GROUP)
            try:
                p = subprocess.Popen(full, creationflags=flags | BREAKAWAY,
                                     **kw)
                apart = "breakaway"
            except OSError:
                # a job that refuses breakaway still lets the leg start, in
                # a group of its own; it then ends when that job is closed
                p = subprocess.Popen(full, creationflags=flags, **kw)
                apart = "group"
        else:
            p = subprocess.Popen(full, start_new_session=True, **kw)
    finally:
        out.close()
    Path(str(base) + ".json").write_text(json.dumps(
        {"pid": p.pid, "apart": apart, "argv": list(argv)}), encoding="utf-8")
    return p.pid


def flow_args():
    from .prompts import FLOW_ROOT

    out = ["--flows", str(Path(FLOW_ROOT[0]).resolve())]
    return out


def start(flow, task=None, place=None, task_by="operator:cli", args=(),
          detached=False):
    """-> {"run", "exit" or "pid"}: start a run of `flow` on `task` in
    `place`. raises ValueError for a flow name kept for a command, a
    `task_by` off its list, or a place a run already works in."""
    from .cli import reserved

    if reserved(flow):
        raise ValueError(reserved(flow))
    wrong = events.task_by_wrong(task_by)
    if wrong:
        raise ValueError(wrong)
    if place is not None:
        busy = in_progress(place)
        if busy:
            raise ValueError(str(place) + " has a run in progress: " + busy)
    run_id = new_id(flow)
    argv = [flow, "--force"] + flow_args()
    if place is not None:
        argv = argv + ["--workdir", str(place)]
    if task is not None:
        fd, held = tempfile.mkstemp(suffix=".md", prefix="agentweft-task-")
        with os.fdopen(fd, "wb") as f:
            f.write(task.encode("utf-8"))
        argv = argv + ["--task-file", held]
    argv = argv + list(args)
    try:
        got = spawn(argv, run_id, {events.TASK_BY: task_by}, detached)
    finally:
        if task is not None and not detached:
            os.remove(held)
    return {"run": run_id, ("pid" if detached else "exit"): got}


def status(run):
    """-> the result object of the run, with `alive` for its newest leg
    (None when no verb started it, so no pid is kept) and `apart`, how far
    from its caller it was started; None for no such run."""
    found = result.of_run(run)
    if found is None:
        return None
    leg = leg_of(newest(run))
    found["alive"] = alive(leg.get("pid")) if leg.get("pid") else None
    found["apart"] = leg.get("apart")
    return found


def of_events(run, since=0):
    """-> the run's events with a seq above `since`."""
    return events.of_run(run, since)


def questions(run):
    found = result.of_run(run)
    return None if found is None else found["questions"]


def answer(run, option, text="", question_id=None, by="operator:cli",
           detached=False):
    """-> {"run", "leg", "exit" or "pid"}: answer the run's open question
    and start its next leg. raises ValueError when the run waits on no
    question, `question_id` is not the open one, the option or text does
    not answer it, or `by` is not how an answer comes."""
    if by == "lead" or events.answer_by_wrong(by):
        raise ValueError(events.answer_by_wrong(by) or "lead answers only"
                         " under the operator's you decide")
    found = result.of_run(run)
    if found is None:
        raise ValueError("no run called " + str(run))
    if found["status"] != taskstate.INPUT or not found["questions"]:
        raise ValueError(str(run) + " is " + found["status"]
                         + ", not waiting on a question")
    q = found["questions"][0]
    if question_id is not None and question_id != q["id"]:
        raise ValueError(str(question_id) + " is not the open question: "
                         + q["id"])
    from .ending import cap_of

    cap = cap_of((manifest.load(newest(run)).data.get("stopped")
                  or {}).get("why") or "")
    more = question.resume_args(q, option, text, cap=cap)
    leg = newest(run).name
    run_id = new_id(found["flow"])
    argv = [found["flow"], "--resume", leg] + flow_args() + more
    got = spawn(argv, run_id, {events.ANSWER_BY: by}, detached)
    return {"run": found["run"], "leg": run_id,
            ("pid" if detached else "exit"): got}


def resume(run, args=(), detached=False):
    """-> {"run", "leg", "exit" or "pid"}: start the next leg of a run that
    died or was left parked."""
    found = result.of_run(run)
    if found is None:
        raise ValueError("no run called " + str(run))
    if found["status"] in (taskstate.COMPLETED, taskstate.CANCELLED):
        raise ValueError(str(run) + " is " + found["status"]
                         + "; there is nothing to carry on")
    if found["status"] == taskstate.WORKING and found.get("alive") is True:
        raise ValueError(str(run) + " is working")
    leg = newest(run).name
    run_id = new_id(found["flow"])
    argv = [found["flow"], "--resume", leg] + flow_args() + list(args)
    got = spawn(argv, run_id, {}, detached)
    return {"run": found["run"], "leg": run_id,
            ("pid" if detached else "exit"): got}


def kill(pid):
    """stop the process `pid` and every process it started."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                       capture_output=True)
        return
    import signal

    try:
        os.killpg(os.getpgid(pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass


def cancel(run, by="operator:cli"):
    """-> the run's result object once it is closed as cancelled: the leg in
    progress is stopped, and a parked run is closed the same way. raises
    ValueError for no such run, or one that already ended."""
    folder = newest(run)
    if folder is None:
        raise ValueError("no run called " + str(run))
    record = manifest.load(folder)
    now, _ = taskstate.of_record(record)
    if now in (taskstate.COMPLETED, taskstate.FAILED, taskstate.CANCELLED):
        raise ValueError(str(run) + " already ended: " + now)
    pid = leg_of(folder).get("pid")
    if now == taskstate.WORKING and alive(pid):
        kill(pid)
    record = manifest.load(folder)
    at = (record.data.get("stopped") or {}).get("step") or next(
        (s["step"] for s in record.data.get("steps") or []
         if s.get("state") not in manifest.DONE), None)
    if record.data.get("state") == manifest.RUNNING:
        record.data["state"] = manifest.STOPPED
        record.data["stopped"] = {"step": at, "cause": stops.INTERRUPT,
                                  "why": "cancelled by " + by}
    record.data["cancelled"] = {
        "by": by, "at": datetime.datetime.now(
            datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if record.data.get("outcome") is None or now == taskstate.INPUT:
        record.data["outcome"] = stops.outcome(stops.INTERRUPT)
    record.save()
    from .ending import journal

    started = datetime.datetime.now()
    journal(record.data.get("name") or record.data.get("flow"),
            stops.status(stops.INTERRUPT, at or "?"), started, run=record.run,
            cause=stops.INTERRUPT, why="cancelled by " + by,
            origin=record.origin if record.origin != record.run else None)
    return status(run)

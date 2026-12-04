"""a leg owns every process it starts, by a kernel object made before any
child is.

`own(leg)` is the first thing a leg does. on Windows it makes a job named
`agentweft-<leg id>` that ends every process in it when its last handle
closes, and puts the leg itself in it: whatever the leg starts from then
on, by any call, is born inside, orphans included, and the leg holds the
only handle, so the kernel ends the whole tree when the leg ends for any
reason. elsewhere a leg a verb started leads a session of its own, and
that session is its tree; a leg started from a terminal cannot leave the
terminal's session, so each call it makes notes its process group in a
ledger (`.legs/<leg>.groups`).

the leg says what it owns in `.legs/<leg>.tree.json`: its pid, when that
process was born (so a reused pid never reads as this leg), the kind, the
job's name or the session's id, and the run. at its end it ends whatever
is left in its tree and writes `.legs/<leg>.end`, which proves its tree
was empty when it went only when it could show that (`proved`).

`members`, `empty` and `kill` read a leg's tree from outside, by its
registration alone, for a cancel, a status or a test.

a process that leaves on purpose is outside: elsewhere one that calls
setsid or daemonises; on Windows one started through a service, WMI or the
task scheduler. a step child that asks to break away from the job is
refused its start.
"""
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import state

JOB = "job"
SESSION = "session"
LEDGER = "ledger"
NONE = "none"
# a run's legs are judged by the proof their tree left: the kind it was
# owned by, or the leg's own exit when it could own nothing
LEG_EXIT = "leg-exit"

# off only inside a test process, which is never a leg of its own
ON = True
OWNED = {}
LEDGER_LOCK = threading.Lock()


def folder():
    return Path(state.RUNS) / ".legs"


def registration(leg):
    return folder() / (str(leg) + ".tree.json")


def end_path(leg):
    return folder() / (str(leg) + ".end")


def groups_path(leg):
    return folder() / (str(leg) + ".groups")


def name(leg):
    return "agentweft-" + str(leg)


KERNEL32 = []


def kernel32():
    if not KERNEL32:
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        k.OpenJobObjectW.restype = wintypes.HANDLE
        k.OpenJobObjectW.argtypes = (wintypes.DWORD, wintypes.BOOL,
                                     wintypes.LPCWSTR)
        k.SetInformationJobObject.argtypes = (
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL,
                                  wintypes.DWORD)
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.AssignProcessToJobObject.argtypes = (wintypes.HANDLE,
                                               wintypes.HANDLE)
        k.QueryInformationJobObject.argtypes = (
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
            ctypes.c_void_p)
        k.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        k.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
        k.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.c_void_p,) * 4
        k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.c_void_p)
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        KERNEL32.append(k)
    return KERNEL32[0]


def kill_on_close(job):
    """-> whether `job` now ends every process in it once its last handle
    closes. no breakaway flag is set, so no process in it can leave."""
    import ctypes

    class Basic(ctypes.Structure):
        _fields_ = [("user_per_process", ctypes.c_int64),
                    ("user_per_job", ctypes.c_int64),
                    ("flags", ctypes.c_uint32),
                    ("least_set", ctypes.c_size_t),
                    ("most_set", ctypes.c_size_t),
                    ("processes", ctypes.c_uint32),
                    ("affinity", ctypes.c_size_t),
                    ("priority", ctypes.c_uint32),
                    ("scheduling", ctypes.c_uint32)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6),
                    ("process_memory", ctypes.c_size_t),
                    ("job_memory", ctypes.c_size_t),
                    ("peak_process", ctypes.c_size_t),
                    ("peak_job", ctypes.c_size_t)]

    info = Extended()
    # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    info.basic.flags = 0x2000
    # 9: JobObjectExtendedLimitInformation
    return bool(kernel32().SetInformationJobObject(
        job, 9, ctypes.byref(info), ctypes.sizeof(info)))


def born(pid):
    """-> when the process `pid` was started, as text, None when that cannot
    be read (no such process included)."""
    if not isinstance(pid, int) or pid <= 0:
        return None
    if sys.platform == "win32":
        import ctypes

        try:
            k = kernel32()
        except (OSError, AttributeError):
            return None
        # PROCESS_QUERY_LIMITED_INFORMATION
        handle = k.OpenProcess(0x1000, False, pid)
        if not handle:
            return None
        made, ended, kern, user = (ctypes.c_uint64(), ctypes.c_uint64(),
                                   ctypes.c_uint64(), ctypes.c_uint64())
        ok = k.GetProcessTimes(handle, ctypes.byref(made), ctypes.byref(ended),
                               ctypes.byref(kern), ctypes.byref(user))
        k.CloseHandle(handle)
        return str(made.value) if ok else None
    proc = Path("/proc") / str(pid) / "stat"
    try:
        raw = proc.read_text(encoding="utf-8", errors="replace")
        # the second field is the command in brackets and may hold spaces
        return raw[raw.rindex(")") + 2:].split()[19]
    except (OSError, ValueError, IndexError):
        pass
    try:
        r = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)],
                           capture_output=True, encoding="utf-8",
                           errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    said = r.stdout.strip()
    return said if r.returncode == 0 and said else None


def alive(pid, when):
    """-> whether the process `pid` born at `when` still runs; a pid now
    held by another process reads as gone. None when it cannot be told."""
    if not isinstance(pid, int) or pid <= 0:
        return None
    now = born(pid)
    if now is None:
        if sys.platform == "win32":
            return False
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except OSError:
            return None
        return None
    if sys.platform == "win32" and not running(pid):
        return False
    return now == when if when else None


def running(pid):
    import ctypes

    k = kernel32()
    handle = k.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    code = ctypes.c_ulong()
    ok = k.GetExitCodeProcess(handle, ctypes.byref(code))
    k.CloseHandle(handle)
    # STILL_ACTIVE
    return bool(ok) and code.value == 259


def own(leg, run=None):
    """make this process the owner of the tree of `leg`, before it starts
    any child, and say so in its registration. -> the kind it owns by."""
    if not ON:
        return None
    me = os.getpid()
    said = {"pid": me, "born": born(me), "run": str(run or leg)}
    kind, handle = NONE, None
    if sys.platform == "win32":
        try:
            k = kernel32()
            handle = k.CreateJobObjectW(None, name(leg))
        except (OSError, AttributeError):
            handle = None
        if handle and kill_on_close(handle) and \
                k.AssignProcessToJobObject(handle, k.GetCurrentProcess()):
            kind = JOB
            said["name"] = name(leg)
        elif handle:
            k.CloseHandle(handle)
            handle = None
    else:
        try:
            leads = os.getsid(0) == me
        except OSError:
            leads = False
        kind = SESSION if leads else LEDGER
        if leads:
            said["sid"] = me
    said["kind"] = kind
    OWNED.clear()
    OWNED.update({"leg": str(leg), "kind": kind, "job": handle,
                  "run": said["run"]})
    folder().mkdir(parents=True, exist_ok=True)
    for stale in (end_path(leg), groups_path(leg)):
        try:
            stale.unlink()
        except OSError:
            pass
    registration(leg).write_text(json.dumps(said), encoding="utf-8")
    return kind


def owned():
    """-> the id of the leg this process owns the tree of, None for none."""
    return OWNED.get("leg")


def noted(pgid):
    """note a process group a call started in the ledger of the leg this
    process owns, when its tree is a ledger or a session."""
    leg = OWNED.get("leg")
    if leg is None or OWNED.get("kind") not in (LEDGER, SESSION):
        return
    with LEDGER_LOCK:
        with open(groups_path(leg), "a", encoding="utf-8") as f:
            f.write(str(pgid) + "\n")


def registered(leg):
    """-> what the leg said it owns, None when it said nothing readable."""
    try:
        data = json.loads(registration(leg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("kind") not in (
            JOB, SESSION, LEDGER, NONE) or not isinstance(data.get("pid"),
                                                          int):
        return None
    return data


def ended(leg):
    """-> the end the leg wrote as its last act, None when it wrote none."""
    try:
        data = json.loads(end_path(leg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def proved(leg, said=None):
    """-> what the leg's end proves: the kind it owned its tree by, when its
    close showed that tree empty, or `leg-exit` for a leg that owned none.
    None for no end, or one that proves nothing: its close could not show
    the tree empty, or its kind is not the one the leg registered (`said`,
    read here when not given)."""
    end = ended(leg)
    if end is None:
        return None
    said = said or registered(leg)
    kind = end.get("kind")
    if said is not None and kind != said["kind"]:
        return None
    if kind == NONE:
        return LEG_EXIT if end.get("proof") == LEG_EXIT else None
    if kind in (JOB, SESSION, LEDGER) and end.get("proof") == kind:
        return kind
    return None


def groups(leg):
    try:
        raw = groups_path(leg).read_text(encoding="utf-8")
    except OSError:
        return set()
    return {int(g) for g in raw.split() if g.isdigit()}


PROC = Path("/proc")


def table():
    """-> [(pid, pgid)] for every process the system lists, None when it
    cannot be listed: read off /proc where the system has it (Linux, where
    a slim image ships no `ps`), else from `ps`."""
    listed = from_proc()
    if listed is not None:
        return listed
    try:
        r = subprocess.run(["ps", "-A", "-o", "pid=,pgid="],
                           capture_output=True, encoding="utf-8",
                           errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    out = []
    for row in r.stdout.split("\n"):
        ids = row.split()
        if len(ids) == 2 and ids[0].isdigit() and ids[1].isdigit():
            out.append((int(ids[0]), int(ids[1])))
    return out


def from_proc():
    """-> [(pid, pgid)] read off /proc/<pid>/stat, None where there is no
    /proc to read."""
    if not (PROC / "self" / "stat").is_file():
        return None
    try:
        names = [p.name for p in PROC.iterdir() if p.name.isdigit()]
    except OSError:
        return None
    out = []
    for name in names:
        try:
            raw = (PROC / name / "stat").read_text(encoding="utf-8",
                                                    errors="replace")
            # after the command: state, ppid, pgrp
            out.append((int(name), int(raw[raw.rindex(")") + 2:].split()[2])))
        except (OSError, ValueError, IndexError):
            # gone between the listing and the read
            continue
    return out


def exists(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def session_of(pid):
    try:
        return os.getsid(pid)
    except OSError:
        return None


def job_ids(job):
    import ctypes

    class Listed(ctypes.Structure):
        _fields_ = [("assigned", ctypes.c_ulong), ("listed", ctypes.c_ulong),
                    ("ids", ctypes.c_size_t * 4096)]

    seen = Listed()
    # 3: JobObjectBasicProcessIdList
    if not kernel32().QueryInformationJobObject(job, 3, ctypes.byref(seen),
                                                ctypes.sizeof(seen), None):
        return None
    return [int(i) for i in seen.ids[:seen.listed]]


# JOB_OBJECT_QUERY | JOB_OBJECT_TERMINATE
JOB_ACCESS = 0x0004 | 0x0008
NOT_FOUND = 2


def opened(leg):
    """-> (a handle on the leg's named job or None, whether it is gone)."""
    import ctypes

    k = kernel32()
    handle = k.OpenJobObjectW(JOB_ACCESS, False, name(leg))
    if handle:
        return handle, False
    return None, ctypes.get_last_error() == NOT_FOUND


def members(leg):
    """-> the pids in the tree of `leg`, the leg's own included while it
    runs; [] once the tree is gone; None when it cannot be told (no
    registration, or one that owns nothing)."""
    said = registered(leg)
    if said is None or said["kind"] == NONE:
        return None
    if said["kind"] == JOB:
        if sys.platform != "win32":
            return None
        handle, gone = opened(leg)
        if handle is None:
            # a name that no longer opens is a job the kernel closed, and
            # with it every process it held
            return [] if gone else None
        try:
            return job_ids(handle)
        finally:
            kernel32().CloseHandle(handle)
    listed = table()
    if listed is None:
        return None
    held = groups(leg)
    sid = said.get("sid") if said["kind"] == SESSION else None
    if sid is not None:
        held.add(sid)
    leader = said["pid"]
    out = []
    for pid, pgid in listed:
        if not exists(pid):
            # the listing's own `ps`, already reaped
            continue
        if pgid in held or (sid is not None and session_of(pid) == sid):
            out.append(pid)
        elif pid == leader and alive(pid, said.get("born")) is not False:
            out.append(pid)
    return out


def empty(leg):
    """-> True when nothing of the leg's tree runs, False while something
    does, None when it cannot be told: a missing or unreadable registration
    is never read as empty."""
    said = registered(leg)
    if said is None:
        return None
    if said["kind"] == NONE:
        up = alive(said["pid"], said.get("born"))
        return None if up is None else not up
    found = members(leg)
    if found is None:
        return None
    return not found


def end_pid(pid):
    if sys.platform == "win32":
        k = kernel32()
        # PROCESS_TERMINATE
        handle = k.OpenProcess(0x0001, False, pid)
        if handle:
            k.TerminateProcess(handle, 1)
            k.CloseHandle(handle)
        return
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


def kill(leg, tries=50):
    """end every process in the tree of `leg`, the leg last; -> whether the
    tree then reads empty (None when that cannot be told). from inside the
    leg this does not return when the leg is ended too."""
    said = registered(leg)
    if said is None:
        return None
    me = said["pid"]
    if said["kind"] == NONE:
        if alive(me, said.get("born")):
            end_pid(me)
        return empty(leg)
    if said["kind"] == JOB:
        if sys.platform != "win32":
            return None
        handle, gone = opened(leg)
        if handle is None:
            return True if gone else None
        try:
            kernel32().TerminateJobObject(handle, 1)
        finally:
            kernel32().CloseHandle(handle)
        return empty(leg)
    clear = 0
    for _ in range(tries):
        found = members(leg)
        if found is None:
            return None
        rest = [p for p in found if p != me]
        if not rest:
            clear = clear + 1
            if clear >= 2:
                break
            continue
        clear = 0
        for pgid in groups(leg) - {me}:
            try:
                os.killpg(pgid, signal.SIGKILL)
            except OSError:
                pass
        for pid in rest:
            end_pid(pid)
        time.sleep(0.05)
    if me == os.getpid():
        os._exit(1)
    if alive(me, said.get("born")):
        end_pid(me)
    return empty(leg)


def close(leg=None):
    """at the end of the leg this process owns: end whatever is left in its
    tree, count it, and write its end: the proof its tree was empty (the
    kind it owned it by) when it showed that, `leg-exit` when it owned
    none, no proof when it could not show it. -> that end, None when this
    process owns no tree."""
    leg = leg or OWNED.get("leg")
    if leg is None or OWNED.get("leg") != leg:
        return None
    me = os.getpid()
    kind = OWNED.get("kind")
    ended_now = set()
    left = None
    if kind != NONE:
        for _ in range(50):
            found = members(leg)
            if found is None:
                break
            rest = [p for p in found if p != me]
            if not rest:
                left = []
                break
            ended_now.update(rest)
            for pid in rest:
                end_pid(pid)
            time.sleep(0.05)
    if kind == NONE:
        shown = LEG_EXIT
    else:
        shown = kind if left == [] else None
    proof = {"pid": me, "at": time.time(), "kind": kind, "proof": shown,
             "killed": len(ended_now) if left == [] else None}
    try:
        end_path(leg).write_text(json.dumps(proof), encoding="utf-8")
    except OSError:
        pass
    OWNED.clear()
    return proof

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
ledger of its own (`.legs/<leg>.<pid>-<key>.groups`, named by the leg's pid
and when it was born), which a later leg of the same id never takes over.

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
import calendar
import json
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import state
from .manifest import after_cut, written_whole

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


def groups_path(leg, said=None):
    """-> the ledger of the leg process `said` names: by default the one
    this process is, else the one registered. None when no process is
    named."""
    if said is None and OWNED.get("leg") == str(leg):
        said = OWNED.get("said")
    said = said or registered(leg)
    if said is None:
        return None
    return folder() / (str(leg) + "." + str(said["pid"]) + "-"
                       + born_key(said.get("born")) + ".groups")


def born_key(when):
    """-> the part of a ledger's name that says when its process was born."""
    import hashlib

    return hashlib.sha256(str(when).encode("utf-8")).hexdigest()[:12]


LEDGER_NAME = re.compile(r"^(\d+)-([0-9a-f]{12})\.groups$")
# a ledger is how a leg owns its tree elsewhere than Windows, and only there
# does `exists` ask without ending the process
SWEEPS = sys.platform != "win32"


def swept(leg):
    """take away the ledgers earlier processes of `leg` left, each whose
    process is gone and none of whose groups still runs: a leg killed with
    no reaper, or whose tree never read empty, leaves its own, and nothing
    else takes it away. one whose process may still run, whose groups cannot
    be listed, or that cannot be read is kept. -> the names taken away."""
    if not SWEEPS:
        return []
    try:
        names = sorted(os.listdir(str(folder())))
    except OSError:
        return []
    out, listed = [], None
    for n in names:
        m = LEDGER_NAME.match(n[len(str(leg)) + 1:]) \
            if n.startswith(str(leg) + ".") else None
        if m is None:
            continue
        pid = int(m.group(1))
        now = born(pid)
        # a name holds only a birth's key, so one made from an older wording
        # cannot be told from another process's
        if (now is None and exists(pid)) or (now is not None and (
                born_key(now) == m.group(2) or now.endswith(UTC))):
            continue
        if listed is None:
            listed = table()
            if listed is None:
                return out
        path = folder() / n
        noted = read_groups(path)
        if noted is None or any(
                g in noted and ours(g, noted[g]) is not False
                for _, g in listed):
            continue
        with LEDGER_LOCK:
            try:
                path.unlink()
                out.append(n)
            except OSError:
                pass
    return out


def name(leg):
    """-> the job's name: a job name is seen by every process of the
    login session, so two installs (two runs folders) with a leg of the
    same id must not meet in one job."""
    import hashlib

    where = os.path.normcase(os.path.abspath(str(state.RUNS)))
    return "agentweft-" + str(leg) + "-" + hashlib.sha256(
        where.encode("utf-8")).hexdigest()[:12]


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
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
        for step in (k.Process32FirstW, k.Process32NextW):
            step.argtypes = (wintypes.HANDLE, ctypes.c_void_p)
        k.CreateFileW.restype = wintypes.HANDLE
        k.CreateFileW.argtypes = (
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
        KERNEL32.append(k)
    return KERNEL32[0]


def pids_of(program):
    """-> the pids of the processes, any user's, started from a file called
    `program`, None where they cannot be listed (windows only)."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD),
                    ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t),
                    ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("priority", wintypes.LONG),
                    ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 260)]

    try:
        k = kernel32()
    except (OSError, AttributeError):
        return None
    # TH32CS_SNAPPROCESS
    listed = k.CreateToolhelp32Snapshot(0x2, 0)
    if listed in (None, NO_HANDLE):
        return None
    try:
        at, out = Entry(), []
        at.size = ctypes.sizeof(at)
        more = k.Process32FirstW(listed, ctypes.byref(at))
        if not more:
            return None
        while more:
            if at.name.lower() == program.lower():
                out.append(at.pid)
            more = k.Process32NextW(listed, ctypes.byref(at))
        return out
    finally:
        k.CloseHandle(listed)


# from 1601, where windows' own clock starts, to 1970, in seconds
FROM_1601 = 11644473600


def born_after(pid, when):
    """whether the process `pid` is known to have been started after the
    wall clock's `when`, two seconds let by, the coarsest a file system
    keeps a time (windows only)."""
    said = born(pid)
    return said is not None and int(said) / 1e7 - FROM_1601 > when + 2


# INVALID_HANDLE_VALUE, as ctypes hands it back
NO_HANDLE = 2 ** (8 * struct.calcsize("P")) - 1


def held_open(path):
    """-> whether some process has the file at `path` open (windows only)."""
    import ctypes

    k = kernel32()
    # GENERIC_READ, shared with nobody, OPEN_EXISTING
    handle = k.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)
    if handle in (None, NO_HANDLE):
        # ERROR_SHARING_VIOLATION
        return ctypes.get_last_error() == 32
    k.CloseHandle(handle)
    return False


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
        # `ps` words the date in its caller's language and zone
        r = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)],
                           capture_output=True, encoding="utf-8",
                           errors="replace", timeout=10,
                           env=dict(os.environ, LC_ALL="C", TZ="UTC"))
    except (OSError, subprocess.SubprocessError):
        return None
    said = r.stdout.strip()
    return said + UTC if r.returncode == 0 and said else None


# marks a birth `ps` said in one wording: an older record holds one with no
# mark, in the language and zone of the shell that wrote it
UTC = " UTC"
WORDED = "%a %b %d %H:%M:%S %Y"
CLOCK = re.compile("[0-9]:[0-9]{2}:[0-9]{2}")
# every zone is less than a day from UTC, by whole quarter hours
DAY, QUARTER = 24 * 3600, 15 * 60


def same(when, now):
    """-> whether `when`, a birth a record holds, is `now`, the one just read
    for its pid. an unmarked date is the same when it names the same moment
    in this shell's zone, and another when it names that moment in no zone,
    else None: the zone it was written in is not known."""
    if when == now:
        return True
    when = str(when)
    if when.endswith(UTC) or not CLOCK.search(when):
        return False
    try:
        kept = time.strptime(when, WORDED)
        read = calendar.timegm(time.strptime(str(now), WORDED + UTC))
        if time.mktime(kept) == read:
            return True
    except (ValueError, OverflowError):
        return None
    off = calendar.timegm(kept) - read
    return None if abs(off) < DAY and off % QUARTER == 0 else False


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
    if sys.platform != "win32" and zombie(pid):
        return False
    return same(when, now) if when else None


def zombie(pid):
    """-> whether the process `pid` has ended and is kept only until its
    parent reads its exit: it runs nothing, though the system still lists
    it under its pid and birth."""
    proc = PROC / str(pid) / "stat"
    try:
        raw = proc.read_text(encoding="utf-8", errors="replace")
        return raw[raw.rindex(")") + 2:].split()[0] in ("Z", "X")
    except (OSError, ValueError, IndexError):
        pass
    if (PROC / "self" / "stat").is_file():
        return False
    try:
        r = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)],
                           capture_output=True, encoding="utf-8",
                           errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and r.stdout.strip().startswith("Z")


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


class Taken(SystemExit):
    """another live leg holds this leg id's registration: this one does not
    start."""


def claim(leg, said):
    """take the leg's registration for this process, made exclusively, so
    a second leg of the same id never writes over the first's. one left by
    a leg that is gone is taken over."""
    path = registration(leg)
    for _ in range(3):
        try:
            with open(path, "x", encoding="utf-8") as f:
                f.write(json.dumps(dict(said, kind=NONE)))
            return
        except FileExistsError:
            pass
        except PermissionError:
            # what windows says where a folder has the name
            if not path.is_dir():
                raise
        prior = registered(leg)
        if prior is None:
            try:
                fresh = abs(time.time() - path.stat().st_mtime) < 10
            except OSError:
                fresh = False
            # a registration still being written by a leg that just started
            if fresh:
                break
        elif prior["pid"] == said["pid"]:
            path.write_text(json.dumps(dict(said, kind=NONE)),
                            encoding="utf-8")
            return
        elif alive(prior["pid"], prior.get("born")) is not False:
            break
        try:
            path.unlink()
        except OSError:
            pass
    raise Taken(str(leg) + " is already running as another process, so "
                "this one does not start")


def own(leg, run=None):
    """make this process the owner of the tree of `leg`, before it starts
    any child, and say so in its registration. -> the kind it owns by.
    raises Taken when another live leg holds the same id."""
    if not ON:
        return None
    me = os.getpid()
    said = {"pid": me, "born": born(me), "run": str(run or leg)}
    folder().mkdir(parents=True, exist_ok=True)
    claim(leg, said)
    swept(leg)
    kind, handle = NONE, None
    if sys.platform == "win32":
        import ctypes

        try:
            k = kernel32()
            ctypes.set_last_error(0)
            handle = k.CreateJobObjectW(None, name(leg))
            # ERROR_ALREADY_EXISTS: another process's job, never joined
            if handle and ctypes.get_last_error() == 183:
                k.CloseHandle(handle)
                handle = None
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
                  "run": said["run"], "said": said})
    if kind == NONE:
        sys.stderr.write(
            "this leg could not own its process tree: each call still ends"
            " what it started, but what outlives the leg is not ended for"
            " it, and its end proves only its own exit\n")
    if kind in (SESSION, LEDGER):
        said["reaper"] = reaper(leg)
        if said["reaper"] is None:
            sys.stderr.write(
                "no reaper could be started for this leg: if it is killed,"
                " what it started is not ended for it\n")
    try:
        end_path(leg).unlink()
    except OSError:
        pass
    written_whole(registration(leg), json.dumps(said).encode("utf-8"))
    return kind


def reaper(leg):
    """-> the pid of the process that ends the leg's tree once the leg is
    gone (`runner/reaper.py`), None when it could not be started. it reads
    a pipe whose writing end only this process holds: a pipe end is not
    handed to children, so the leg's own end is the pipe's. it is told what
    this process owns as it starts and never reads the registration, which a
    later leg of the same id takes over once this one is gone. it starts in
    the folder this package sits in: `-m` puts the folder it starts in first
    on its path, and the leg's own folder may hold files that would shadow
    what it imports."""
    here = str(Path(__file__).resolve().parents[2])
    env = dict(os.environ)
    env["PYTHONPATH"] = here + (os.pathsep + env["PYTHONPATH"]
                                if env.get("PYTHONPATH") else "")
    r, w = os.pipe()
    try:
        p = subprocess.Popen(
            [sys.executable, "-m", "agentweft.runner.reaper", str(leg),
             str(Path(state.RUNS).resolve()),
             json.dumps(OWNED.get("said") or {})], stdin=r,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env,
            cwd=here, start_new_session=True)
    except OSError:
        os.close(w)
        return None
    finally:
        os.close(r)
    OWNED["pipe"] = w
    return p.pid


def owned():
    """-> the id of the leg this process owns the tree of, None for none."""
    return OWNED.get("leg")


def scratch_path(leg):
    return folder() / (str(leg) + ".tmp")


def scratch():
    """-> the folder the leg this process owns makes its gates' temporary
    files in, made on first ask: `close` takes it away at the leg's end and
    the reaper once a killed leg is gone. None when this process owns no
    leg, for the system's own."""
    leg = OWNED.get("leg")
    if leg is None:
        return None
    path = scratch_path(leg)
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    return str(path)


def noted(pgid):
    """note a process group a call started, with when its leader was born,
    in the ledger of the leg this process owns, when its tree is a ledger
    (a session is its tree by itself)."""
    leg = OWNED.get("leg")
    if leg is None or OWNED.get("kind") != LEDGER:
        return
    path = groups_path(leg)
    if path is None:
        return
    with LEDGER_LOCK:
        with open(path, "a", encoding="utf-8") as f:
            f.write(after_cut(path) + str(pgid) + " "
                    + str(born(pgid) or "-") + "\n")


def registered(leg):
    """-> what the leg said it owns, None when it said nothing readable."""
    try:
        data = json.loads(registration(leg).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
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
    except (OSError, ValueError, RecursionError):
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


def groups(leg, said=None):
    """-> {pgid: when its leader was born, None when not known} for every
    group the ledger of the leg process `said` names holds (`groups_path`);
    None for a ledger that cannot be read."""
    path = groups_path(leg, said)
    if path is None:
        return {}
    return read_groups(path)


def read_groups(path):
    """-> {pgid: when its leader was born, None when not known} for every
    group the ledger at `path` holds, {} for no such file (a leg that noted
    none made none), None for one that cannot be read, never an empty one."""
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    out = {}
    for line in raw.split("\n"):
        # a birth read from `ps` is a date with spaces in it
        pgid, _, when = line.strip().partition(" ")
        if pgid.isdigit():
            out[int(pgid)] = when if when not in ("", "-") else None
    return out


def ours(lead, when):
    """-> whether the group or session numbered `lead` is still the one
    recorded: its leader (pid == the number) is the process born at `when`,
    or is gone. a number is free for reuse once its group or session is
    empty, and then another process may lead it. None for a birth that
    cannot be compared (`same`)."""
    if not exists(lead):
        return True
    now = born(lead)
    if now is None or when is None:
        return False
    return same(when, now)


def held_groups(leg, said):
    """-> the groups the leg's ledger shows to be the leg's: none of a
    ledger that cannot be read, which `unsure` says, so a kill still ends
    the leg itself."""
    if said["kind"] != LEDGER:
        return set()
    return {g for g, when in (groups(leg, said) or {}).items()
            if ours(g, when)}


def unsure(leg, said):
    """-> whether the leg's ledger cannot be read, or holds a group that may
    be the leg's or another process's: never ended, and never read as
    gone."""
    if said["kind"] != LEDGER:
        return False
    held = groups(leg, said)
    return held is None or any(ours(g, when) is None
                               for g, when in held.items())


def unread(leg, said):
    """-> the ledger of a leg whose own process is gone, when it cannot be
    read, else None. what it lists is not known, so nothing of it is ever
    ended."""
    if said["kind"] != LEDGER or groups(leg, said) is not None \
            or alive(said["pid"], said.get("born")) is not False:
        return None
    return groups_path(leg, said)


PROC = Path("/proc")


def table():
    """-> [(pid, pgid)] for every process the system lists that runs, None
    when it cannot be listed: read off /proc where the system has it (Linux,
    where a slim image ships no `ps`), else from `ps`. a zombie, ended with
    its exit not yet read by its parent, runs nothing and is left out."""
    listed = from_proc()
    if listed is not None:
        return listed
    try:
        r = subprocess.run(["ps", "-A", "-o", "pid=,pgid=,stat="],
                           capture_output=True, encoding="utf-8",
                           errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    out = []
    for line in r.stdout.split("\n"):
        ids = line.split()
        if len(ids) == 3 and ids[0].isdigit() and ids[1].isdigit() \
                and not ids[2].startswith("Z"):
            out.append((int(ids[0]), int(ids[1])))
    return out


def from_proc():
    """-> [(pid, pgid)] read off /proc/<pid>/stat for every process that
    runs (`table`), None where there is no /proc to read."""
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
            fields = raw[raw.rindex(")") + 2:].split()
            if fields[0] not in ("Z", "X"):
                out.append((int(name), int(fields[2])))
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


def opened(said):
    """-> (a handle on the job a registration names or None, whether it is
    gone)."""
    import ctypes

    if not isinstance(said.get("name"), str):
        return None, False
    k = kernel32()
    handle = k.OpenJobObjectW(JOB_ACCESS, False, said["name"])
    if handle:
        return handle, False
    return None, ctypes.get_last_error() == NOT_FOUND


def closed(said):
    """-> whether a job whose name does not open is the kernel's closing of
    it: only once the leg it names is gone too. a reader in another login
    session (a scheduled run, a service) cannot open a live job's name."""
    return alive(said["pid"], said.get("born")) is False


def members(leg, said=None):
    """-> the pids in the tree of `leg`, the leg's own included while it
    runs; [] once the tree is gone; None when it cannot be told (no
    registration, or one that owns nothing). `said` stands in for the
    registration when the leg reads its own tree."""
    said = said or registered(leg)
    if said is None or said["kind"] == NONE:
        return None
    if said.get("emptied") is True:
        # its reaper ended it: what has its number now is not of this leg
        return []
    if said["kind"] == JOB:
        if sys.platform != "win32":
            return None
        handle, gone = opened(said)
        if handle is None:
            return [] if gone and closed(said) else None
        try:
            return job_ids(handle)
        finally:
            kernel32().CloseHandle(handle)
    listed = table()
    if listed is None:
        return None
    leader = said["pid"]
    out = []
    if said["kind"] == SESSION:
        sid = said.get("sid")
        if not isinstance(sid, int):
            return None
        whose = ours(sid, said.get("born"))
        if not whose:
            return None if whose is None else []
        for pid, pgid in listed:
            if exists(pid) and session_of(pid) == sid:
                out.append(pid)
        return out
    held = held_groups(leg, said)
    for pid, pgid in listed:
        if not exists(pid):
            # the listing's own `ps`, already reaped
            continue
        if pgid in held:
            out.append(pid)
        elif pid == leader and alive(pid, said.get("born")) is not False:
            out.append(pid)
    return out


def empty(leg, said=None):
    """-> True when nothing of the leg's tree runs, False while something
    does, None when it cannot be told: a missing or unreadable registration
    is never read as empty."""
    said = said or registered(leg)
    if said is None:
        return None
    if said["kind"] == NONE:
        up = alive(said["pid"], said.get("born"))
        return None if up is None else not up
    found = members(leg, said)
    if found is None or not found and unsure(leg, said):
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


# how long what is ended has to put down what it holds: git takes its
# index.lock away on a SIGTERM, and killed outright leaves it in the place,
# where no git writes again until someone deletes it
LET_GO = 0.5


def asked_to_go(pids):
    """ask the processes `pids` to end, and wait for LET_GO at most until
    none of them runs. windows has no such ask: its SIGTERM is a kill."""
    if sys.platform == "win32":
        return
    asked = set()
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
            asked.add(pid)
        except OSError:
            pass
    end = time.monotonic() + LET_GO
    while asked and time.monotonic() < end:
        time.sleep(0.02)
        asked.intersection_update(pid for pid, _ in table() or [])


def kill(leg, tries=50, said=None):
    """end every process in the tree of `leg`, the leg last; -> whether the
    tree then reads empty (None when that cannot be told). from inside the
    leg this does not return when the leg is ended too. `said` stands in
    for the registration when the leg ends its own tree."""
    said = said or registered(leg)
    if said is None:
        return None
    me = said["pid"]
    if said["kind"] == NONE:
        if alive(me, said.get("born")):
            end_pid(me)
        return empty(leg, said)
    if said["kind"] == JOB:
        if sys.platform != "win32":
            return None
        handle, gone = opened(said)
        if handle is None:
            return True if gone and closed(said) else None
        try:
            kernel32().TerminateJobObject(handle, 1)
        finally:
            kernel32().CloseHandle(handle)
        return empty(leg, said)
    clear, asked = 0, False
    for _ in range(tries):
        found = members(leg, said)
        if found is None:
            return None
        rest = [p for p in found if p != me]
        if not rest:
            clear = clear + 1
            if clear >= 2:
                break
            continue
        clear = 0
        if not asked:
            asked = True
            asked_to_go(rest)
            # read again: a number let go in the wait can be another's
            rest = [p for p in members(leg, said) or [] if p != me]
        for pgid in held_groups(leg, said) - {me}:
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
        # a kill lands once the process is next scheduled, not on return
        for _ in range(tries):
            if not alive(me, said.get("born")):
                break
            time.sleep(0.05)
    return empty(leg, said)


class Ran(object):
    """what a call left: its exit code, both outputs as text (bytes when
    asked for raw), how many of the processes it started were still running
    and were ended (None when that could not be told), and whether it ran
    out of time."""

    __slots__ = ("returncode", "stdout", "stderr", "killed", "timed_out")

    def __init__(self, returncode, stdout, stderr, killed, timed_out=False):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.killed = killed
        self.timed_out = timed_out


def text(raw):
    """utf-8 whatever the platform default, line ends as text mode gives them."""
    return raw.decode("utf-8", "replace").replace("\r\n", "\n") \
        .replace("\r", "\n")


# how long a process that printed its whole answer is given to exit
GRACE = 5
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
# a call's process takes a group of its own inside the leg's session, so it
# can be ended alone; python 3.10 has no `process_group`, a group set by the
# parent after the start fails once the child has run its program, and
# `preexec_fn` is unsafe beside a fanned step's threads. so the child sets
# its own group and becomes the program. it imports nothing of this package
# and runs isolated: the call's folder is not the clone the leg came from,
# and its files must not shadow what the child imports. its first word is the
# pipe the parent waits on (`_execute_child`): closed as the program takes
# over, or handed the errno of one that cannot start. python ignores these
# signals as it starts and a program keeps what was ignored, so they are put
# back first, as Popen's `restore_signals` does.
GROUP_KW = sys.version_info >= (3, 11)
TRAMPOLINE = [sys.executable, "-I", "-c", "\n".join([
    "import os, signal, sys",
    "said = int(sys.argv[1])",
    "os.setpgid(0, 0)",
    "for name in ('SIGPIPE', 'SIGXFZ', 'SIGXFSZ'):",
    "    if hasattr(signal, name):",
    "        signal.signal(getattr(signal, name), signal.SIG_DFL)",
    "os.set_inheritable(said, False)",
    "try:",
    "    os.execvp(sys.argv[2], sys.argv[2:])",
    "except OSError as e:",
    "    os.write(said, str(e.errno).encode('ascii'))",
    "    sys.exit(127)"])]


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def searched(argv, env):
    """-> `argv` with a bare first word made the file the first full folder
    on the child's PATH holds (`launcher.on_path`): the operating system's
    own search reads an empty or `.` entry as the call's folder, where a
    step can leave a file of the program's name. raises FileNotFoundError
    when no full folder holds one. on Windows a .cmd or .bat file is started
    only when the word names it with its extension (`npm.cmd`), and a
    `.ps1` script never."""
    from agentweft.guardrails.gates import interpreter
    from agentweft.providers import launcher

    program = str(argv[0])
    if "/" in program or os.sep in program:
        return argv
    windows = os.name == "nt"
    path = interpreter.value(os.environ if env is None else env, "PATH",
                             windows)
    found = launcher.on_path(program, os.defpath if path is None else path)
    if found is not None and windows:
        kind = os.path.splitext(found)[1].lower()
        named = os.path.splitext(program)[1].lower() == kind
        if kind not in launcher.EXECUTABLES and not (
                kind in launcher.SHIMS and named):
            found = None
    if found is None:
        raise FileNotFoundError(2, "No such file or directory", program)
    return [found] + list(argv[1:])


def started(argv, start, env, hidden=False, **kw):
    """-> the process of `argv`, started by `start` in a group of its own:
    on Windows a new process group (the job is made by the caller), on a
    console no window shows when `hidden`; elsewhere a process group inside
    this leg's session. a bare program is started by its full path
    (`searched`); a stand-in for Popen is handed `argv` as it is."""
    if start is subprocess.Popen:
        argv = searched(argv, env)
    if os.name == "nt":
        return start(argv, creationflags=NEW_GROUP | (NO_WINDOW if hidden
                                                      else 0), env=env, **kw)
    if GROUP_KW:
        return start(argv, process_group=0, env=env, **kw)
    if start is not subprocess.Popen:
        return start(argv, env=env, **kw)
    return _execute_child(argv, env, **kw)


# hostfault.py knows an error raised starting a process by this frame's name,
# the one Popen raises its own from
def _execute_child(argv, env, **kw):
    """-> the process of `argv`, started through TRAMPOLINE, once it leads
    its own group and is the program: until then a kill of that group finds
    none. raises the OSError Popen raises for a program that cannot start."""
    heard, said = os.pipe()
    try:
        proc = subprocess.Popen(TRAMPOLINE + [str(said)] + list(argv),
                                env=env, pass_fds=(said,), **kw)
    except BaseException:
        os.close(heard)
        raise
    finally:
        os.close(said)
    code = None
    try:
        with open(heard, "rb") as f:
            code = f.read()
    finally:
        if code != b"":
            proc.kill()
            proc.wait()
            for pipe in (proc.stdin, proc.stdout, proc.stderr):
                if pipe is not None:
                    pipe.close()
    if code:
        raise OSError(int(code), os.strerror(int(code)), str(argv[0]))
    proc.args = argv
    return proc


def run(argv, stdin=None, cwd=None, timeout=None, done=None, env=None,
        stop=None, start=None, raw=False, hidden=False):
    """-> Ran. the one place a child process is started. argv runs in a
    group of its own (a job on Windows), both pipes are read as they come so
    neither fills up and stalls it, and the call is over when `done` says
    the output so far is the whole answer, when the process exits, at the
    timeout, or once `stop` is set, whichever is first; the last two count
    as timed out. whatever it started that is still running then is ended.

    once the leg is asked to stop (`stopping.STOP`) nothing is started and
    a call in progress, in any thread, ends its tree and raises
    `stopping.Asked`. `start` stands in for subprocess.Popen. `hidden`
    starts it on a console no window shows, for a caller that may have no
    console of its own (Windows).

    waiting for the pipes to close is not enough: a shell the process left in
    the background holds them open, and the call would last as long as it.
    """
    from . import stopping

    begin = start or subprocess.Popen
    with stopping.BIRTH:
        stopping.check()
        proc = started(argv, begin, env, hidden=hidden, cwd=cwd,
                       stdin=subprocess.PIPE if stdin is not None
                       else subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if os.name == "nt":
            job = job_for(proc.pid)
        else:
            job = None
            try:
                noted(proc.pid)
            except BaseException:
                # in no ledger, it would outlive a leg that is killed, and
                # nobody waits for it once this has raised
                end_tree(proc, job)
                put_down(proc, [], 5)
                for pipe in (proc.stdin, proc.stdout, proc.stderr):
                    if pipe is not None:
                        pipe.close()
                raise
    out, err = [], []
    answer, eof, woke = threading.Event(), threading.Event(), threading.Event()

    def take(pipe, into, watch):
        try:
            while True:
                chunk = pipe.read1(65536)
                if not chunk:
                    break
                into.append(chunk)
                if watch and done and done(text(b"".join(into))):
                    answer.set()
                    woke.set()
        except (OSError, ValueError):
            pass
        if watch:
            eof.set()
            woke.set()

    def give(data):
        try:
            proc.stdin.write(data)
            proc.stdin.close()
        except OSError:
            pass

    hands = [threading.Thread(target=take, args=(proc.stdout, out, True)),
             threading.Thread(target=take, args=(proc.stderr, err, False))]
    if stdin is not None:
        hands.append(threading.Thread(target=give,
                                      args=(stdin.encode("utf-8"),)))
    for t in hands:
        t.daemon = True
        t.start()

    end = None if timeout is None else time.monotonic() + timeout

    def left(most=None):
        if end is None:
            return most
        rest = max(0.0, end - time.monotonic())
        return rest if most is None else min(most, rest)

    timed_out = False
    ended_it = False
    try:
        while not woke.is_set() and proc.poll() is None:
            stopping.check()
            if (end is not None and left() <= 0) or \
                    (stop is not None and stop.is_set()):
                timed_out = True
                break
            woke.wait(left(0.05))
        if not timed_out and proc.poll() is None:
            most = left(GRACE) if answer.is_set() else left()
            until = None if most is None else time.monotonic() + most
            while proc.poll() is None:
                stopping.check()
                if until is not None and time.monotonic() >= until:
                    ended_it = answer.is_set()
                    timed_out = not ended_it
                    break
                time.sleep(0.05)
    except BaseException:
        # in a group of its own it no longer hears the ctrl-c the runner got
        end_tree(proc, job)
        put_down(proc, hands, 1)
        raise
    # what it prints as it is asked to go is no part of its answer
    said = (list(out), list(err)) if ended_it else None
    killed = end_tree(proc, job)
    code = put_down(proc, hands, 5)
    if said:
        out, err = said
    if ended_it:
        code = 0
    if raw:
        return Ran(code, b"".join(out), b"".join(err), killed, timed_out)
    return Ran(code, text(b"".join(out)), text(b"".join(err)), killed,
               timed_out)


def put_down(proc, hands, secs):
    """-> proc's exit code once it is waited for, None when it is still
    running after `secs`. the pipes whose reader has finished are closed; a
    reader still held by a process left in the background keeps its pipe,
    since closing it would wait for that read."""
    for t in hands:
        t.join(secs)
    try:
        code = proc.wait(secs)
    except subprocess.TimeoutExpired:
        code = None
    for t, pipe in zip(hands, (proc.stdout, proc.stderr, proc.stdin)):
        if pipe is not None and not t.is_alive():
            try:
                pipe.close()
            except OSError:
                pass
    return code


def ran(argv, run=None, **how):
    """-> what `run` (subprocess.run by default) returns for a short call
    with its own timeout: refused, as every start is, once the leg is asked
    to stop. it is born in the leg's tree and ends with it."""
    from . import stopping

    if "timeout" not in how:
        raise ValueError("a short call carries its own timeout")
    with stopping.BIRTH:
        stopping.check()
    return (run or subprocess.run)(argv, **how)


def end_tree(proc, job):
    """-> how many processes besides proc were still running, None when that
    could not be told. all of them, proc too, are ended."""
    if os.name == "nt":
        return end_job(proc, job)
    return end_group(proc.pid)


def job_for(pid):
    """-> a job object holding pid, and every process it starts from here on,
    ending them all when it is closed, or None when one could not be made.

    on Windows a process group is no handle on the tree: `taskkill /T` walks
    parent ids, and a shell whose parent has already exited is not found by
    it. a job keeps every descendant, orphaned or not. inside a leg's own
    job it is nested in it.
    """
    try:
        k = kernel32()
    except (OSError, AttributeError):
        return None
    job = k.CreateJobObjectW(None, None)
    if not job:
        return None
    # PROCESS_SET_QUOTA | PROCESS_TERMINATE
    handle = k.OpenProcess(0x0100 | 0x0001, False, pid)
    ok = bool(handle) and kill_on_close(job) and \
        bool(k.AssignProcessToJobObject(job, handle))
    if handle:
        k.CloseHandle(handle)
    if not ok:
        k.CloseHandle(job)
        return None
    return job


def end_job(proc, job):
    if job is None:
        if proc.poll() is None:
            try:
                # a bare name is looked up in the current folder first
                own = os.path.join(os.environ["SystemRoot"], "System32",
                                   "taskkill.exe")
                subprocess.run([own, "/T", "/F", "/PID", str(proc.pid)],
                               capture_output=True, timeout=30,
                               creationflags=getattr(
                                   subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, KeyError, subprocess.SubprocessError):
                pass
        return None
    ids = job_ids(job)
    killed = None if ids is None else len([i for i in ids if i != proc.pid])
    kernel32().TerminateJobObject(job, 1)
    kernel32().CloseHandle(job)
    return killed


def end_group(pgid):
    listed = table()
    here = [pid for pid, g in listed or [] if g == pgid]
    killed = None if listed is None else len([p for p in here if p != pgid])
    asked_to_go(here)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except OSError:
        pass
    forgot(pgid)
    return killed


def forgot(pgid):
    """take a group the leg's call has ended out of its ledger: its number
    is free from now on, and another process may come to lead it."""
    leg = OWNED.get("leg")
    if leg is None or OWNED.get("kind") != LEDGER:
        return
    path = groups_path(leg)
    if path is None:
        return
    with LEDGER_LOCK:
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, ValueError):
            return
        kept = [line for line in raw.split("\n")
                if line.split() and line.split()[0] != str(pgid)]
        # swapped in whole: cut short, by a kill or a full disk, it would
        # lose the groups of the calls still running
        try:
            written_whole(path, "".join(line + "\n" for line in kept)
                          .encode("utf-8"))
        except OSError:
            # the group stays named with its leader's birth, so a number
            # used again is not taken for it
            pass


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
    said = OWNED.get("said")
    ended_now = set()
    left = None
    if kind != NONE:
        for _ in range(50):
            found = members(leg, said)
            if found is None:
                break
            rest = [p for p in found if p != me]
            if not rest:
                left = None if unsure(leg, said) else []
                break
            first = not ended_now
            ended_now.update(rest)
            if first:
                asked_to_go(rest)
                rest = [p for p in members(leg, said) or [] if p != me]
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
        written_whole(end_path(leg), json.dumps(proof).encode("utf-8"))
    except OSError:
        pass
    if kind == LEDGER and left == []:
        with LEDGER_LOCK:
            try:
                groups_path(leg).unlink()
            except OSError:
                pass
    shutil.rmtree(str(scratch_path(leg)), ignore_errors=True)
    OWNED.clear()
    return proof

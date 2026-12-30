"""one way to start a process and one flag to stop them all: once a leg is
asked to stop, `tree.run` starts nothing and every call waiting on a
process, in any thread, ends that process's tree and raises `Asked`; a
gate's command goes through it, so a gate's timeout ends a test runner's
workers too. a scan of the package holds that nothing else starts a
process. the processes here are python sleepers, every one confirmed gone
at the end."""
import ast
import errno
import io
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails.gates import base
from agentweft.runner import stopping, tree

import leg_stub

ROOT = Path(tree.__file__).resolve().parents[1]


def workers_of(notes):
    return [int(line.split()[1]) for line in
            Path(notes).read_text(encoding="utf-8").split("\n")
            if line.startswith("worker ")]


def gone_within(pids, secs):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if not [p for p in pids if leg_stub.up(p)]:
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def notes(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("", encoding="utf-8")
    yield path
    kept = leg_stub.Kept()
    for pid, when in leg_stub.noted(path.read_text(encoding="utf-8"),
                                    word="worker"):
        kept.see(pid, when)
        kept.put_down(pid)
    end = time.monotonic() + 10
    while time.monotonic() < end and kept.live():
        time.sleep(0.05)
    assert kept.live() == []


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def through_the_trampoline(tmp_path, *program):
    argv = list(tree.TRAMPOLINE)
    if os.name == "nt":
        # Windows has no process groups, and its exec starts a new process
        # that does not keep the caller's pipes; the rest runs as is
        argv = [a.replace("os.setpgid(0, 0)", "pass").replace(
            "os.execvp(sys.argv[2], sys.argv[2:])",
            "sys.exit(__import__('subprocess').call(sys.argv[2:]))").replace(
            "os.set_inheritable(said, False)", "pass") for a in argv]
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    # stderr stands in for the pipe the parent reads what went wrong from
    return subprocess.run(argv + ["2"] + list(program), cwd=str(tmp_path),
                          env=env,
                          capture_output=True, encoding="utf-8",
                          errors="replace", timeout=60,
                          creationflags=NO_WINDOW)


def test_the_group_trampoline_runs_where_the_package_cannot_be_imported(
        tmp_path):
    assert "-I" in tree.TRAMPOLINE
    assert not [a for a in tree.TRAMPOLINE[1:] if "agentweft" in a]
    done = through_the_trampoline(tmp_path, sys.executable, "-c",
                                  "print(41 + 1)")
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "42"
    missing = through_the_trampoline(tmp_path, "no-such-program-here")
    assert (missing.returncode, missing.stderr) == (127, str(errno.ENOENT))


class Launched(object):
    """stands in for the trampoline's process: it holds its end of the pipe
    a while, says `code` there when given one, and lets go."""

    def __init__(self, code=None, holds=0.0):
        self.code, self.holds, self.let_go = code, holds, False
        self.stdin, self.stdout, self.stderr = None, io.BytesIO(), io.BytesIO()
        self.killed = self.waited = False

    def __call__(self, argv, **kw):
        self.args = argv
        fd, = kw["pass_fds"]
        assert argv == tree.TRAMPOLINE + [str(fd)] + argv[-2:]
        self.end = os.dup(fd)
        self.thread = threading.Thread(target=self.live)
        self.thread.start()
        return self

    def live(self):
        time.sleep(self.holds)
        if self.code is not None:
            os.write(self.end, str(self.code).encode("ascii"))
        self.let_go = True
        os.close(self.end)

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        self.waited = True


def launched(monkeypatch, **how):
    proc = Launched(**how)
    monkeypatch.setattr(subprocess, "Popen", proc)
    return proc


def test_below_3_11_a_call_has_its_program_and_its_group_once_it_is_started(
        monkeypatch):
    proc = launched(monkeypatch, holds=0.3)
    assert tree._execute_child(["/bin/tool", "x"], None) is proc
    assert proc.let_go
    assert proc.args == ["/bin/tool", "x"]
    assert not proc.killed


@pytest.mark.parametrize("code, kind", [
    (errno.ENOEXEC, OSError), (errno.ENOENT, FileNotFoundError),
    (errno.EACCES, PermissionError)])
def test_below_3_11_a_program_that_cannot_start_raises_as_popen_does(
        monkeypatch, code, kind):
    from agentweft.guardrails import hostfault

    proc = launched(monkeypatch, code=code)
    with pytest.raises(OSError) as e:
        tree._execute_child(["/bin/tool", "x"], None)
    assert type(e.value) is kind
    assert (e.value.errno, e.value.strerror, e.value.filename) == (
        code, os.strerror(code), "/bin/tool")
    assert proc.waited and proc.stdout.closed and proc.stderr.closed
    if kind is OSError:
        assert hostfault.named(e.value).endswith(
            "(in subprocess._execute_child)")


def test_below_3_11_a_ctrl_c_while_a_call_starts_leaves_no_process(
        monkeypatch):
    proc = launched(monkeypatch)

    def cut(*a, **k):
        os.close(a[0])
        raise KeyboardInterrupt()

    monkeypatch.setattr(tree, "open", cut, raising=False)
    with pytest.raises(KeyboardInterrupt):
        tree._execute_child(["/bin/tool", "x"], None)
    assert proc.killed and proc.waited
    assert proc.stdout.closed and proc.stderr.closed


@pytest.mark.skipif(os.name == "nt", reason="the trampoline is used only "
                    "where a call takes a process group of its own")
def test_a_relative_program_is_found_from_the_call_s_folder(tmp_path,
                                                             monkeypatch):
    monkeypatch.setattr(tree, "GROUP_KW", False)
    (tmp_path / "bin").mkdir()
    tool = tmp_path / "bin" / "tool"
    tool.write_text("#!/bin/sh\necho from-the-place\n", encoding="utf-8")
    tool.chmod(0o755)
    p = tree.started(["./bin/tool"], subprocess.Popen, None,
                     cwd=str(tmp_path), stdout=subprocess.PIPE)
    assert p.communicate(timeout=30)[0] == b"from-the-place\n"
    with pytest.raises(FileNotFoundError):
        tree.started(["./bin/none"], subprocess.Popen, None,
                     cwd=str(tmp_path))


@pytest.mark.skipif(os.name == "nt", reason="the trampoline is used only "
                    "where a call takes a process group of its own")
def test_below_3_11_a_call_leads_its_own_group_the_moment_it_is_started(
        monkeypatch):
    monkeypatch.setattr(tree, "GROUP_KW", False)
    p = tree.started([sys.executable, "-c", "import time; time.sleep(60)"],
                     subprocess.Popen, None)
    try:
        assert os.getpgid(p.pid) == p.pid
    finally:
        p.kill()
        p.wait(10)


@pytest.mark.skipif(os.name == "nt", reason="windows has neither signal")
@pytest.mark.parametrize("keyword", sorted({tree.GROUP_KW, False}))
@pytest.mark.parametrize("name", ["SIGPIPE", "SIGXFSZ"])
def test_a_call_s_program_ends_on_a_signal_python_itself_ignores(
        monkeypatch, name, keyword):
    monkeypatch.setattr(tree, "GROUP_KW", keyword)
    number = int(getattr(signal, name))
    r = tree.run(["/bin/sh", "-c", "ulimit -c 0; kill -%d $$; echo ignored"
                  % number], timeout=30)
    assert (r.returncode, r.stdout) == (-number, "")


def test_once_asked_nothing_is_started(notes):
    begun = []
    stopping.halt()
    with pytest.raises(stopping.Asked):
        tree.run(leg_stub.spawner(str(notes), 1),
                 start=lambda *a, **k: begun.append(a))
    with pytest.raises(stopping.Asked):
        tree.ran(["git", "--version"], lambda *a, **k: begun.append(a),
                 timeout=5)
    with pytest.raises(stopping.Asked):
        base.captured(leg_stub.spawner(str(notes), 1), timeout=5)
    assert begun == []
    assert workers_of(notes) == []
    assert isinstance(stopping.Asked(), KeyboardInterrupt)


def test_a_call_in_another_thread_ends_its_tree_when_asked(notes):
    got = []

    def call():
        try:
            tree.run(leg_stub.spawner(str(notes), 2), timeout=60)
            got.append("returned")
        except stopping.Asked:
            got.append("asked")

    t = threading.Thread(target=call)
    t.start()
    end = time.monotonic() + 20
    while len(workers_of(notes)) < 2 and time.monotonic() < end:
        time.sleep(0.05)
    assert len(workers_of(notes)) == 2
    asked_at = time.monotonic()
    stopping.halt()
    t.join(10)
    assert got == ["asked"]
    assert time.monotonic() - asked_at < 3
    assert gone_within(workers_of(notes), 5)


def test_a_gate_timeout_ends_the_command_s_workers(notes, monkeypatch):
    # the call's clock stands still until the command has noted both its
    # workers: on a loaded machine its 3 s ran out before they started
    seen = []

    def clock():
        if not seen:
            lines = notes.read_text(encoding="utf-8").split("\n")[:-1]
            if len([n for n in lines if n.startswith("worker ")]) == 2:
                seen.append(time.monotonic())
        return 0.0 if not seen else 3.0 + time.monotonic() - seen[0]

    monkeypatch.setattr(tree, "time", types.SimpleNamespace(
        monotonic=clock, sleep=time.sleep, time=time.time))
    with pytest.raises(subprocess.TimeoutExpired):
        base.captured(leg_stub.spawner(str(notes), 2), timeout=3)
    assert len(workers_of(notes)) == 2
    assert gone_within(workers_of(notes), 5)


def test_a_gate_command_s_output_and_code_read_as_before(tmp_path):
    r = base.captured([sys.executable, "-c", "import sys; print('out');"
                       " sys.stderr.write('err\\n'); sys.exit(3)"],
                      cwd=str(tmp_path), env=None, timeout=30)
    assert r.returncode == 3
    assert r.stdout == "out\n"
    assert r.stderr == "err\n"


def test_a_stand_in_for_subprocess_run_still_answers_a_gate(monkeypatch):
    import types

    seen = []

    def fake(argv, **kw):
        seen.append(argv)
        return types.SimpleNamespace(returncode=0, stdout=b"ok\r\n",
                                     stderr=b"")

    monkeypatch.setattr(subprocess, "run", fake)
    r = base.captured(["no-such-program"], subprocess.run, timeout=5)
    assert seen == [["no-such-program"]] and r.stdout == "ok\n"


def test_a_missing_gate_command_raises_as_subprocess_did(tmp_path):
    with pytest.raises(FileNotFoundError):
        base.captured(["agentweft-no-such-command"], cwd=str(tmp_path),
                      timeout=10)


def stand_in_in(tmp_path, name):
    """-> (the place, the file a run of the stand-in `name` there leaves)."""
    marker = tmp_path / "ran"
    place = tmp_path / "place"
    place.mkdir()
    stand_in = place / name
    stand_in.write_text("#!/bin/sh\ntouch '" + str(marker) + "'\n",
                        encoding="utf-8")
    stand_in.chmod(0o755)
    return place, marker


@pytest.mark.skipif(os.name == "nt", reason="the stand-in is a POSIX script")
@pytest.mark.parametrize("entry", ["", "."])
def test_a_gate_program_in_the_place_does_not_run_through_a_relative_path_entry(
        tmp_path, monkeypatch, entry):
    from agentweft.guardrails import gates

    place, marker = stand_in_in(tmp_path, "git")
    monkeypatch.setenv("PATH", entry + ":/usr/bin:/bin")
    gates.build({"gate": "command", "command": ["git", "--version"]},
                where=place).run("")
    assert not marker.exists()


@pytest.mark.skipif(os.name == "nt", reason="the stand-in is a POSIX script")
@pytest.mark.parametrize("entry", ["", "."])
def test_a_call_s_bare_program_is_never_found_in_its_folder(tmp_path, entry):
    place, marker = stand_in_in(tmp_path, "git")
    env = dict(os.environ, PATH=entry + ":/usr/bin:/bin")
    tree.run(["git", "--version"], cwd=str(place), env=env, timeout=30)
    assert not marker.exists()


@pytest.mark.skipif(os.name == "nt", reason="the stand-in is a POSIX script")
def test_a_bare_program_no_full_path_folder_holds_is_not_found(tmp_path):
    place, marker = stand_in_in(tmp_path, "agentweft-only-here")
    env = dict(os.environ, PATH=".:/usr/bin:/bin")
    with pytest.raises(FileNotFoundError):
        tree.run(["agentweft-only-here"], cwd=str(place), env=env,
                 timeout=30)
    assert not marker.exists()


def shim_in(tmp_path, monkeypatch, name="mytool"):
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / (name + ".cmd")).write_text("@exit /b 0\r\n", encoding="utf-8")
    monkeypatch.setenv("PATH", str(folder) + os.pathsep + os.environ["PATH"])
    return folder


@pytest.mark.skipif(os.name != "nt", reason="only Windows has shims")
def test_a_gate_command_naming_a_shim_with_its_extension_runs(tmp_path,
                                                              monkeypatch):
    from agentweft.guardrails import gates

    shim_in(tmp_path, monkeypatch)
    place = tmp_path / "place"
    place.mkdir()
    for word in ("mytool.cmd", "MyTool.CMD"):
        r = gates.build({"gate": "command", "command": [word, "x"]},
                        where=place).run("")
        assert r.ok, r.detail


@pytest.mark.skipif(os.name != "nt", reason="only Windows has shims")
def test_a_shim_a_bare_name_finds_or_a_powershell_script_is_not_started(
        tmp_path, monkeypatch):
    folder = shim_in(tmp_path, monkeypatch)
    (folder / "script.ps1").write_text("exit 0\r\n", encoding="utf-8")
    for word in ("mytool", "script", "script.ps1", "none.cmd"):
        with pytest.raises(FileNotFoundError):
            tree.run([word, "x"], cwd=str(tmp_path), timeout=30)


@pytest.mark.skipif(os.name != "nt", reason="names have a case elsewhere")
def test_a_bare_program_is_found_on_a_path_spelled_in_any_case(tmp_path):
    env = dict((k, v) for k, v in os.environ.items() if k.upper() != "PATH")
    folder, name = os.path.split(sys.executable)
    env["Path"] = folder
    r = tree.run([name, "-c", "print(1)"], cwd=str(tmp_path), env=env,
                 timeout=30)
    assert (r.returncode, r.stdout) == (0, "1\n")


def test_a_bare_program_with_no_path_set_is_not_a_traceback(tmp_path):
    with pytest.raises(FileNotFoundError):
        tree.searched(["agentweft-no-such-command"], {})


@pytest.fixture
def legs(tmp_path):
    started = []

    def start(what, **kw):
        leg = leg_stub.Leg(tmp_path, what, **kw)
        started.append(leg)
        return leg

    yield start
    for leg in started:
        leg.end()
    for leg in started:
        assert leg.lies == [], leg.lies


def test_a_leg_asked_inside_a_gate_stops_with_its_workers(legs):
    leg = legs("listen gate")
    leg.wait("ready")
    workers = leg.pids("worker")
    assert len(workers) == 2
    stopping.ask(leg.leg, "operator:cli")
    assert leg.proc.wait(10) == 130
    assert leg.saw("asked")
    assert gone_within(workers, 5)
    assert tree.ended(leg.leg)["proof"] == (
        tree.JOB if sys.platform == "win32" else tree.SESSION)


@pytest.mark.skipif(sys.platform != "win32", reason="only windows ends a"
                    " tree through a program of its own")
def test_a_tree_with_no_job_is_not_ended_by_a_program_the_folder_ships(
        tmp_path, monkeypatch, notes):
    shutil.copy(os.path.join(os.environ["SystemRoot"], "System32",
                             "whoami.exe"), tmp_path / "taskkill.exe")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    proc = subprocess.Popen([sys.executable, "-c",
                             "import time; time.sleep(60)"],
                            creationflags=NO_WINDOW)
    try:
        tree.end_job(proc, None)
        assert proc.wait(5) != 0
    finally:
        proc.kill()
        proc.wait()


# where a process may be started, and the short calls left on
# subprocess.run, each by (file, function)
STARTERS = {("runner/tree.py", None), ("runner/door.py", "spawn")}
# hands its own module's starter to tree.run, the one the suite stands in for
SEAMS = {("providers/cli_provider.py", "call")}
# a cancel ends a tree through tree.kill alone: nothing else kills by number
KILLS = set()
SHORT = {
    ("bench/history.py", "git"), ("guardrails/owngit.py", "hooks_off"),
    ("guardrails/shellwrite.py", "ignored"),
    ("guardrails/shellwrite.py", "tracked_of"), ("mcp/client.py", "_session"),
    ("runner/brief.py", "ignored"), ("runner/doctor.py", "pytest_said"),
    ("runner/doctor.py", "pytest_version"),
}
# short git calls with no timeout of their own: born in the leg's tree and
# ended with it, the floor a timeout on each would raise
UNBOUNDED = {
    ("evals/harness.py", "committed"), ("guardrails/fence.py", "_git"),
    ("guardrails/gates/redfirst_gate.py", "py_files"),
    ("guardrails/signoff.py", "_git"), ("guardrails/snapshot.py", "_git"),
    ("guardrails/worktree.py", "_git"), ("runner/commits.py", "_git"),
    ("runner/fan.py", "_listed"), ("runner/manifest.py", "_git"),
    ("runner/patch.py", "git"), ("runner/summary.py", "_git"),
}
BANNED_WORDS = ("Popen", "creationflags", "start_new_session", "taskkill",
                "killpg", "process_group", "preexec_fn", "ProcessPoolExecutor")
SUBPROCESS_STARTS = ("call", "check_call", "check_output", "getoutput",
                     "getstatusoutput")
OS_STARTS = ("system", "popen", "fork", "forkpty")
OS_PREFIXES = ("spawn", "exec", "posix_spawn")
BANNED_MODULES = ("multiprocessing",)


def os_start(attr):
    return attr in OS_STARTS or attr.startswith(OS_PREFIXES)


def sites():
    """-> (file, function, what, has a timeout) for every place the package
    names a way to start or kill processes, through any name a module is
    imported as."""
    out = []
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        tree_ = ast.parse(path.read_text(encoding="utf-8"))
        names = {}
        for node in ast.walk(tree_):
            if isinstance(node, ast.Import):
                for a in node.names:
                    names[a.asname or a.name.split(".")[0]] = a.name
        stack = []

        def at():
            return stack[0] if stack else None

        class Seen(ast.NodeVisitor):
            def visit_FunctionDef(self, node):
                stack.append(node.name)
                self.generic_visit(node)
                stack.pop()

            visit_AsyncFunctionDef = visit_FunctionDef

            def visit_Import(self, node):
                for a in node.names:
                    if a.name.split(".")[0] in BANNED_MODULES:
                        out.append((rel, at(), a.name, None))

            def visit_ImportFrom(self, node):
                module = node.module or ""
                if module == "subprocess":
                    out.append((rel, at(), "from subprocess import", None))
                elif module.split(".")[0] in BANNED_MODULES:
                    out.append((rel, at(), "from " + module + " import", None))
                for a in node.names:
                    if module == "os" and os_start(a.name):
                        out.append((rel, at(), "os." + a.name, None))
                    elif a.name in BANNED_WORDS:
                        out.append((rel, at(), a.name, None))

            def visit_Call(self, node):
                f = node.func
                if isinstance(f, ast.Attribute) and f.attr == "run" and \
                        isinstance(f.value, ast.Name) and \
                        names.get(f.value.id) == "subprocess":
                    out.append((rel, at(), "run",
                                any(k.arg == "timeout"
                                    for k in node.keywords)))
                self.generic_visit(node)

            def visit_Attribute(self, node):
                owner = names.get(node.value.id) if isinstance(
                    node.value, ast.Name) else None
                if node.attr in BANNED_WORDS:
                    out.append((rel, at(), node.attr, None))
                elif owner == "subprocess" and \
                        node.attr in SUBPROCESS_STARTS:
                    out.append((rel, at(), "subprocess." + node.attr, None))
                elif owner == "os" and os_start(node.attr):
                    out.append((rel, at(), "os." + node.attr, None))
                elif owner == "pty" and node.attr == "spawn":
                    out.append((rel, at(), "pty.spawn", None))
                elif node.attr.startswith("create_subprocess_") or \
                        node.attr in ("subprocess_exec", "subprocess_shell"):
                    out.append((rel, at(), node.attr, None))
                self.generic_visit(node)

            def visit_keyword(self, node):
                if node.arg in BANNED_WORDS:
                    out.append((rel, stack[0] if stack else None, node.arg,
                                None))
                self.generic_visit(node)

            def visit_Constant(self, node):
                if node.value in ("taskkill", "taskkill.exe"):
                    out.append((rel, stack[0] if stack else None, "taskkill",
                                None))

        Seen().visit(tree_)
    return out


def allowed(rel, fn, pins):
    return (rel, None) in pins or (rel, fn) in pins


def test_nothing_else_in_the_package_starts_or_kills_a_process():
    wrong = []
    for rel, fn, what, timed in sites():
        if what == "run":
            if allowed(rel, fn, STARTERS):
                continue
            if allowed(rel, fn, SHORT) and timed:
                continue
            if allowed(rel, fn, UNBOUNDED) and not timed:
                continue
            wrong.append((rel, fn, "subprocess.run", timed))
        elif what in ("killpg", "taskkill") and allowed(rel, fn, KILLS):
            continue
        elif what == "Popen" and allowed(rel, fn, SEAMS):
            continue
        elif not allowed(rel, fn, STARTERS):
            wrong.append((rel, fn, what))
    assert wrong == []


def test_the_scan_sees_every_other_way_to_start_a_process(tmp_path,
                                                          monkeypatch):
    pkg = tmp_path / "pkg" / "runner"
    pkg.mkdir(parents=True)
    (pkg / "stray.py").write_text("\n".join([
        "import asyncio, os, pty, subprocess",
        "import multiprocessing",
        "from subprocess import Popen, check_output",
        "import subprocess as sp",
        "import os as o",
        "from concurrent.futures import ProcessPoolExecutor",
        "def a():",
        "    subprocess.check_output(['x'])",
        "    subprocess.call(['x'])",
        "    subprocess.check_call(['x'])",
        "    subprocess.getoutput('x')",
        "    sp.run(['x'])",
        "    sp.Popen(['x'])",
        "    os.system('x')",
        "    os.popen('x')",
        "    o.spawnv(os.P_NOWAIT, 'x', ['x'])",
        "    os.execvp('x', ['x'])",
        "    os.posix_spawn('x', ['x'], {})",
        "    pty.spawn('x')",
        "    asyncio.create_subprocess_exec('x')",
        "    asyncio.create_subprocess_shell('x')",
        ""]), encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "ROOT", tmp_path / "pkg")
    seen = {what for _, _, what, _ in sites()}
    for what in ("run", "Popen", "subprocess.check_output", "subprocess.call",
                 "subprocess.check_call", "subprocess.getoutput",
                 "from subprocess import", "os.system", "os.popen",
                 "os.spawnv", "os.execvp", "os.posix_spawn", "pty.spawn",
                 "create_subprocess_exec", "create_subprocess_shell",
                 "multiprocessing", "ProcessPoolExecutor"):
        assert what in seen, (what, sorted(seen))


def test_the_scan_sees_a_stray_start():
    rel = "runner/tree.py"
    assert allowed(rel, "run", STARTERS)
    assert not allowed("runner/fanout.py", "run_fanout", STARTERS)
    found = [s for s in sites() if s[0] == "runner/tree.py"
             and s[2] == "Popen"]
    assert found, "the scan no longer sees subprocess.Popen in tree.py"

"""a run cut off mid-step names what the cut step left before it is carried on,
a resume is refused while another host or live process drives a running leg
of the run (unless the operator's `--force-owner` carries it on, recorded),
and a go that failed after it changed the place is recorded as unknown.
"""
import json
import os
import subprocess
import sys
import threading

import pytest

sys.path.insert(0, ".")
from agentweft.providers.base import Reply
from agentweft.runner import engine, manifest, prompts, trace

NL = chr(10)
REAL_STOP = manifest.Manifest.stop


class Killed(BaseException):
    pass


def a_flow(tmp_path, monkeypatch, name, roles):
    d = tmp_path / "flows" / name
    d.mkdir(parents=True)
    body = "name: " + name + NL + "steps:" + NL
    for role in roles:
        body = body + "  - role: " + role + NL + "    prompt: " + role + ".md" \
            + NL
        (d / (role + ".md")).write_text("you are the " + role + "." + NL,
                                        encoding="utf-8")
    (d / "flow.yaml").write_text(body, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    return d


def run(monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["run.py"] + list(argv))
    return engine.main()


def git(place, *args):
    subprocess.run(["git", "-C", str(place), "-c", "user.email=t@t",
                    "-c", "user.name=t"] + list(args), check=True,
                   capture_output=True)


def a_place(tmp_path, name="app.py"):
    place = tmp_path / "place"
    place.mkdir()
    git(place, "init", "-q")
    (place / name).write_text("x = 1" + NL, encoding="utf-8")
    git(place, "add", name)
    git(place, "commit", "-q", "-m", "one")
    return place


def folders(tmp_path):
    return sorted(p for p in (tmp_path / "runs").iterdir() if p.is_dir())


def cut_at(monkeypatch, step, place, name="app.py"):
    """the fake model edits the place in `step` and the process dies there:
    the manifest is left as the last passed step saved it."""

    asked = []

    def call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        if step == cut[0]:
            (place / name).write_text("x = half" + NL, encoding="utf-8")
            raise RuntimeError("the process died")
        return "done by " + step + NL, False

    cut = [step]
    monkeypatch.setattr(engine, "call", call)

    def dies(self, *a, **k):
        raise Killed()

    monkeypatch.setattr(manifest.Manifest, "stop", dies)
    return asked, cut


def test_a_run_cut_off_mid_step_names_what_the_cut_step_left(
        tmp_path, monkeypatch, capsys):
    place = a_place(tmp_path)
    a_flow(tmp_path, monkeypatch, "cut", ["a", "b", "c"])
    asked, cut = cut_at(monkeypatch, "b.md", place)
    with pytest.raises(Killed):
        run(monkeypatch, "cut", "--force", "--workdir", str(place))
    [first] = folders(tmp_path)
    kept = manifest.load(first)
    assert kept.state == manifest.RUNNING
    assert kept.data["passed"]["step"] == "a.md"
    monkeypatch.setattr(manifest.Manifest, "stop", REAL_STOP)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(engine, "call",
                        lambda prompt, timeout=None, cap=3, step="?",
                        provider=None: ("done by " + step + NL, False))
    capsys.readouterr()
    run(monkeypatch, "cut", "--force", "--resume", first.name)
    said = capsys.readouterr().out
    before = said.split("picking")[0]
    assert "never stopped" in before
    assert "its last passed step, a.md" in before
    assert "app.py" in before


def test_a_run_cut_off_in_its_first_step_names_it_since_it_started(
        tmp_path, monkeypatch, capsys):
    place = a_place(tmp_path)
    a_flow(tmp_path, monkeypatch, "first", ["a", "b"])
    cut_at(monkeypatch, "a.md", place)
    with pytest.raises(Killed):
        run(monkeypatch, "first", "--force", "--workdir", str(place))
    [first] = folders(tmp_path)
    assert manifest.load(first).data["passed"]["step"] is None
    monkeypatch.setattr(manifest.Manifest, "stop", REAL_STOP)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(engine, "call",
                        lambda prompt, timeout=None, cap=3, step="?",
                        provider=None: ("done by " + step + NL, False))
    capsys.readouterr()
    run(monkeypatch, "first", "--force", "--resume", first.name)
    before = capsys.readouterr().out.split("picking")[0]
    assert "since it started" in before and "app.py" in before


def test_a_cut_run_whose_place_did_not_move_says_nothing(
        tmp_path, monkeypatch, capsys):
    place = a_place(tmp_path)
    a_flow(tmp_path, monkeypatch, "still", ["a", "b"])
    asked, cut = cut_at(monkeypatch, "b.md", place)
    with pytest.raises(Killed):
        run(monkeypatch, "still", "--force", "--workdir", str(place))
    [first] = folders(tmp_path)
    git(place, "checkout", "-q", "--", "app.py")
    monkeypatch.setattr(manifest.Manifest, "stop", REAL_STOP)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(engine, "call",
                        lambda prompt, timeout=None, cap=3, step="?",
                        provider=None: ("done by " + step + NL, False))
    capsys.readouterr()
    run(monkeypatch, "still", "--force", "--resume", first.name)
    assert "never stopped" not in capsys.readouterr().out


def a_kept(tmp_path, state=manifest.RUNNING, owner=None, stopped_tree=None):
    m = manifest.Manifest.new(tmp_path / "r-1", "r-1", "f", "f", ["a.md"],
                              ("d", {}))
    m.data["state"] = state
    if owner is not None:
        m.data["owner"] = owner
    if stopped_tree is not None:
        m.data["tree"] = stopped_tree
    return m


def dead_pid():
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.Popen([sys.executable, "-c", "pass"], creationflags=flags)
    p.wait()
    return p.pid


def the_parent():
    """-> the owner record of a live process that is not this one."""
    return dict(manifest.owner(), pid=os.getppid(),
                born=manifest.born(os.getppid()))


def test_the_manifest_records_who_drives_the_run(tmp_path):
    kept = a_kept(tmp_path).data["owner"]
    assert kept["pid"] == os.getpid()
    assert kept["host"] and set(kept) == {"host", "user", "pid", "born"}
    assert kept["born"] is not None
    assert kept["born"] == manifest.born(os.getpid())


@pytest.fixture
def another():
    """-> the pid of a live process whose start stamp is not this one's: the
    stamp is kept to the OS's own grain (a clock tick on Linux, a second on
    macOS), and a parent that started its child within one grain shares it."""
    import time

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    started = []
    try:
        for _ in range(4):
            p = subprocess.Popen([sys.executable, "-c",
                                  "import time; time.sleep(60)"],
                                 stdin=subprocess.DEVNULL, creationflags=flags)
            started.append(p)
            if manifest.born(p.pid) not in (None,
                                            manifest.born(os.getpid())):
                yield p.pid
                return
            time.sleep(1.1)
        pytest.fail("no process started with a stamp of its own")
    finally:
        for p in started:
            p.kill()
            p.wait(10)


def test_a_process_s_start_time_tells_it_from_another_one(another):
    assert manifest.born(another) is not None
    assert manifest.born(another) != manifest.born(os.getpid())
    assert manifest.born(dead_pid()) is None


@pytest.mark.parametrize("key", ["host", "user"])
def test_a_running_run_of_another_host_or_user_is_refused(tmp_path, key):
    who = manifest.owner()
    who[key] = "elsewhere-" + key
    who["pid"] = dead_pid()
    said = manifest.driven_elsewhere(a_kept(tmp_path, manifest.RUNNING, who))
    assert "elsewhere-" + key in said and "this host and user" in said
    assert "--force-owner" in said


@pytest.mark.parametrize("key", ["host", "user"])
@pytest.mark.parametrize("state", [manifest.STOPPED, manifest.FINISHED])
def test_a_stopped_run_of_a_renamed_host_or_user_is_carried_on_with_a_line(
        tmp_path, key, state):
    who = manifest.owner()
    who[key] = who[key] + "-renamed"
    kept = a_kept(tmp_path, state, who)
    assert manifest.driven_elsewhere(kept) == ""
    said = manifest.owner_moved(kept)
    assert who[key] in said and "observed" in said


def test_a_run_of_this_host_and_user_has_no_owner_line(tmp_path):
    assert manifest.owner_moved(a_kept(tmp_path, manifest.STOPPED,
                                       manifest.owner())) == ""


def test_a_run_still_running_in_another_live_process_is_refused(tmp_path):
    who = the_parent()
    said = manifest.driven_elsewhere(a_kept(tmp_path, owner=who))
    assert "still running" in said and str(os.getppid()) in said
    assert "--force-owner" in said


def test_a_cut_run_whose_pid_is_now_another_process_is_carried_on(tmp_path,
                                                                 another):
    who = dict(manifest.owner(), pid=another)
    assert manifest.driven_elsewhere(a_kept(tmp_path, owner=who)) == ""


@pytest.mark.parametrize("case", ["dead", "stopped", "own", "no owner",
                                  "owner not a dict", "pid a string",
                                  "pid a bool", "own pid, older start"])
def test_a_run_no_other_process_drives_is_carried_on(tmp_path, case):
    who = dict(manifest.owner(), pid=dead_pid())
    state = manifest.RUNNING
    if case == "stopped":
        who = the_parent()
        state = manifest.STOPPED
    elif case == "own":
        who["pid"] = os.getpid()
        who["born"] = manifest.born(os.getpid())
    elif case == "own pid, older start":
        who["pid"] = os.getpid()
        who["born"] = 1
    elif case == "pid a string":
        who["pid"] = str(os.getppid())
    elif case == "pid a bool":
        who["pid"] = True
    kept = a_kept(tmp_path, state, who)
    if case == "no owner":
        kept.data.pop("owner")
    elif case == "owner not a dict":
        kept.data["owner"] = "someone"
    assert manifest.driven_elsewhere(kept) == ""


def test_a_live_pid_with_no_start_time_kept_is_still_refused(tmp_path):
    who = dict(manifest.owner(), pid=os.getppid())
    who.pop("born")
    said = manifest.driven_elsewhere(a_kept(tmp_path, owner=who))
    assert "still running" in said


def a_live_run(tmp_path, monkeypatch, name="live"):
    a_flow(tmp_path, monkeypatch, name, ["a", "b"])
    calls = []
    monkeypatch.setattr(engine, "call",
                        lambda prompt, timeout=None, cap=3, step="?",
                        provider=None: (calls.append(step)
                                        or ("done" + NL, False)))
    monkeypatch.setattr(sys, "argv", ["run.py"])
    folder = tmp_path / "runs" / (name + "-1")
    m = manifest.Manifest.new(folder, name + "-1", name, name,
                              ["a.md", "b.md"], manifest.flow_digest(
                                  tmp_path / "flows" / name))
    m.data["owner"] = the_parent()
    m.save()
    (folder / "workdir").write_text(str(tmp_path), encoding="utf-8")
    return folder, m, calls


def test_a_resume_of_a_live_run_is_refused_before_any_call(
        tmp_path, monkeypatch, capsys):
    folder, m, calls = a_live_run(tmp_path, monkeypatch)
    capsys.readouterr()
    assert run(monkeypatch, "live", "--force", "--resume", "live-1") == 1
    said = capsys.readouterr().out
    assert "still running" in said and "--force-owner" in said
    assert calls == []
    assert [p.name for p in folders(tmp_path)] == ["live-1"]


def test_the_operator_s_force_owner_carries_it_on_and_is_recorded(
        tmp_path, monkeypatch, capsys):
    folder, m, calls = a_live_run(tmp_path, monkeypatch)
    capsys.readouterr()
    run(monkeypatch, "live", "--force", "--resume", "live-1",
        "--force-owner", "that pid is a service, not this run")
    said = capsys.readouterr().out
    assert "still running" in said
    assert calls == ["a.md", "b.md"]
    new = [p for p in folders(tmp_path) if p.name != "live-1"]
    [leg] = new
    decided = (leg / "decisions.md").read_text(encoding="utf-8")
    assert "--force-owner" in decided
    assert "that pid is a service, not this run" in decided
    from agentweft.runner import ruling

    assert ruling.who() in decided


def test_a_forced_takeover_of_a_live_run_lock_is_said_and_recorded(
        tmp_path, monkeypatch, capsys):
    folder, m, calls = a_live_run(tmp_path, monkeypatch)
    m.data["state"] = manifest.STOPPED
    m.data["owner"] = manifest.owner()
    m.save()
    manifest.lock_of(m).write_text(json.dumps(the_parent()), encoding="utf-8")
    capsys.readouterr()
    run(monkeypatch, "live", "--force", "--resume", "live-1",
        "--force-owner", "the other resume was closed by hand")
    said = capsys.readouterr().out
    assert str(os.getppid()) in said and "carried on" in said
    assert calls == ["a.md", "b.md"]
    [leg] = [p for p in folders(tmp_path) if p.name != "live-1"]
    decided = (leg / "decisions.md").read_text(encoding="utf-8")
    assert "past its owner check" in decided and str(os.getppid()) in decided
    assert "the other resume was closed by hand" in decided


def test_force_owner_with_nothing_refusing_says_so(tmp_path, monkeypatch,
                                                  capsys):
    folder, m, calls = a_live_run(tmp_path, monkeypatch)
    m.data["state"] = manifest.STOPPED
    m.data["owner"] = manifest.owner()
    m.save()
    capsys.readouterr()
    run(monkeypatch, "live", "--force", "--resume", "live-1",
        "--force-owner", "just in case")
    said = capsys.readouterr().out
    assert "--force-owner changes nothing: nothing refused" in said
    assert calls == ["a.md", "b.md"]
    [leg] = [p for p in folders(tmp_path) if p.name != "live-1"]
    assert not (leg / "decisions.md").is_file() or "past its owner check" \
        not in (leg / "decisions.md").read_text(encoding="utf-8")


def test_force_owner_on_a_fresh_run_says_it_changes_nothing(
        tmp_path, monkeypatch, capsys):
    a_flow(tmp_path, monkeypatch, "fresh", ["a"])
    monkeypatch.setattr(engine, "call",
                        lambda prompt, timeout=None, cap=3, step="?",
                        provider=None: ("done" + NL, False))
    capsys.readouterr()
    run(monkeypatch, "fresh", "--force", "--force-owner", "why")
    assert "--force-owner changes nothing" in capsys.readouterr().out


def test_force_owner_with_no_why_is_refused(tmp_path, monkeypatch, capsys):
    folder, m, calls = a_live_run(tmp_path, monkeypatch)
    capsys.readouterr()
    assert run(monkeypatch, "live", "--force", "--resume", "live-1",
               "--force-owner") == 1
    assert "--force-owner needs" in capsys.readouterr().out
    assert calls == []


def a_leg(tmp_path, run_id, state, owner, origin="r-1", resumes="r-1"):
    m = manifest.Manifest.new(tmp_path / run_id, run_id, "f", "f", ["a.md"],
                              ("d", {}), origin=origin, resumes=resumes)
    m.data["state"] = state
    m.data["owner"] = owner
    m.save()
    return m


def test_a_parked_run_whose_carried_leg_is_running_is_refused(tmp_path):
    parked = a_kept(tmp_path, manifest.STOPPED, manifest.owner())
    parked.save()
    a_leg(tmp_path, "r-2", manifest.RUNNING, the_parent())
    said = manifest.driven_elsewhere(parked)
    assert "r-2" in said and "still running" in said


@pytest.mark.parametrize("case", ["dead", "stopped", "another task"])
def test_a_parked_run_whose_legs_are_not_live_is_carried_on(tmp_path, case):
    parked = a_kept(tmp_path, manifest.STOPPED, manifest.owner())
    parked.save()
    who, state, origin = the_parent(), manifest.RUNNING, "r-1"
    if case == "dead":
        who = dict(manifest.owner(), pid=dead_pid())
    elif case == "stopped":
        state = manifest.STOPPED
    else:
        origin = "other-1"
    a_leg(tmp_path, "r-2", state, who, origin=origin,
          resumes=None if origin != "r-1" else "r-1")
    assert manifest.driven_elsewhere(parked) == ""


def test_a_resume_of_a_parked_run_beside_its_running_leg_is_refused(
        tmp_path, monkeypatch, capsys):
    folder, m, calls = a_live_run(tmp_path, monkeypatch)
    m.data["state"] = manifest.STOPPED
    m.data["owner"] = manifest.owner()
    m.save()
    leg = manifest.Manifest.new(tmp_path / "runs" / "live-2", "live-2", "live",
                                "live", ["a.md", "b.md"], ("d", {}),
                                origin="live-1", resumes="live-1")
    leg.data["owner"] = the_parent()
    leg.save()
    capsys.readouterr()
    assert run(monkeypatch, "live", "--force", "--resume", "live-1") == 1
    assert "live-2" in capsys.readouterr().out
    assert calls == []


def test_the_run_lock_is_taken_once(tmp_path):
    kept = a_kept(tmp_path, manifest.STOPPED, manifest.owner())
    kept.save()
    assert manifest.hold(kept) == ""
    lock = manifest.lock_of(kept)
    held = json.loads(lock.read_text(encoding="utf-8"))
    assert held["pid"] == os.getpid()
    assert held["born"] == manifest.born(os.getpid())
    assert manifest.hold(kept) == ""


def test_a_run_lock_a_live_process_holds_refuses_a_second_resume(tmp_path):
    kept = a_kept(tmp_path, manifest.STOPPED, manifest.owner())
    kept.save()
    lock = manifest.lock_of(kept)
    lock.write_text(json.dumps(the_parent()), encoding="utf-8")
    said = manifest.hold(kept)
    assert str(os.getppid()) in said and "--force-owner" in said
    assert manifest.hold(kept, force=True) == ""
    assert json.loads(lock.read_text(encoding="utf-8"))["pid"] == os.getpid()


@pytest.mark.parametrize("case", ["dead", "reused pid", "unreadable"])
def test_a_run_lock_no_live_process_holds_is_taken_over(tmp_path, case):
    kept = a_kept(tmp_path, manifest.STOPPED, manifest.owner())
    kept.save()
    lock = manifest.lock_of(kept)
    if case == "dead":
        lock.write_text(json.dumps(dict(manifest.owner(), pid=dead_pid())),
                        encoding="utf-8")
    elif case == "reused pid":
        lock.write_text(json.dumps(dict(manifest.owner(), pid=os.getppid(),
                                        born=1)), encoding="utf-8")
    else:
        lock.write_text("{not json", encoding="utf-8")
    assert manifest.hold(kept) == ""
    assert json.loads(lock.read_text(encoding="utf-8"))["pid"] == os.getpid()


def test_the_run_lock_is_let_go_when_the_leg_ends(tmp_path, monkeypatch):
    d = a_flow(tmp_path, monkeypatch, "freed", ["a", "b"])
    (d / "flow.yaml").write_text(
        (d / "flow.yaml").read_text(encoding="utf-8").replace(
            "prompt: a.md", "prompt: a.md" + NL + "    pause: user"),
        encoding="utf-8")
    asked = []
    monkeypatch.setattr(engine, "call",
                        lambda prompt, timeout=None, cap=3, step="?",
                        provider=None: (asked.append(step)
                                        or ("done by " + step + NL, False)))
    run(monkeypatch, "freed", "--force")
    [first] = folders(tmp_path)
    assert manifest.load(first).state == manifest.STOPPED
    lock = first.parent / (first.name + "." + manifest.LOCK)
    took = []
    real = manifest.hold

    def held(found, force=False):
        said = real(found, force)
        took.append(lock.exists())
        return said

    monkeypatch.setattr(manifest, "hold", held)
    before = sorted(p.name for p in first.iterdir())
    run(monkeypatch, "freed", "--force", "--resume", first.name)
    assert took == [True] and "b.md" in asked
    assert not lock.exists()
    assert sorted(p.name for p in first.iterdir()) == before


def test_the_run_lock_goes_before_the_place_at_the_leg_s_end(monkeypatch):
    import threading

    from agentweft.runner import door, stopping, tree

    order = []
    monkeypatch.setattr(tree, "close", lambda: order.append("tree"))
    monkeypatch.setattr(manifest, "release", lambda: order.append("lock"))
    monkeypatch.setattr(door, "let_go", lambda leg: order.append("place"))
    monkeypatch.setitem(stopping.LISTENING, "r-ending", threading.Event())
    monkeypatch.setattr(stopping, "ENDING", threading.Event())
    stopping.ended()
    assert order == ["tree", "lock", "place"]


def test_a_carried_leg_s_lock_is_the_first_leg_s(tmp_path):
    first = a_kept(tmp_path, manifest.STOPPED, manifest.owner())
    first.save()
    second = a_leg(tmp_path, "r-2", manifest.STOPPED, manifest.owner())
    manifest.lock_of(first).write_text(json.dumps(the_parent()),
                                       encoding="utf-8")
    assert manifest.lock_of(second) == manifest.lock_of(first)
    assert str(os.getppid()) in manifest.hold(second)


def test_two_resumes_of_one_run_started_together_cannot_both_pass(tmp_path):
    kept = a_kept(tmp_path, manifest.STOPPED, manifest.owner())
    kept.save()
    code = ("import json, sys; sys.path.insert(0, %r);"
            " from agentweft.runner import manifest;"
            " m = manifest.load(%r);"
            " said = manifest.hold(m);"
            " print('REFUSED' if said else 'HELD', flush=True);"
            " sys.stdin.read()") % (os.getcwd(), str(tmp_path / "r-1"))
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    procs = [subprocess.Popen([sys.executable, "-c", code],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              encoding="utf-8", creationflags=flags)
             for _ in range(2)]
    said = sorted(p.stdout.readline().strip() for p in procs)
    for p in procs:
        p.communicate("", timeout=30)
    assert said == ["HELD", "REFUSED"]


def test_a_bare_resume_says_which_run_it_takes(tmp_path, monkeypatch, capsys):
    d = a_flow(tmp_path, monkeypatch, "bare", ["a"])
    (d / "flow.yaml").write_text(
        (d / "flow.yaml").read_text(encoding="utf-8").replace(
            "prompt: a.md", "prompt: a.md" + NL + "    pause: user"),
        encoding="utf-8")
    monkeypatch.setattr(engine, "call",
                        lambda prompt, timeout=None, cap=3, step="?",
                        provider=None: ("done" + NL, False))
    run(monkeypatch, "bare", "--force")
    [first] = folders(tmp_path)
    capsys.readouterr()
    run(monkeypatch, "bare", "--force", "--resume")
    said = capsys.readouterr().out
    assert "--resume names no run, so it takes the newest run of bare: " \
        + first.name in said


class Place(object):
    """a provider whose goes are scripted: each a (text, file to write)."""

    def __init__(self, where, goes):
        self.where = str(where)
        self.goes = list(goes)
        self.name = "scripted"

    def ask(self, prompt, timeout=None):
        text, write = self.goes.pop(0)
        if write:
            (self.where_path() / write).write_text("half" + NL,
                                                   encoding="utf-8")
        if text:
            return Reply(text)
        return Reply("", detail="timed out after 1s", retryable=True)

    def where_path(self):
        from pathlib import Path

        return Path(self.where)


def test_a_failed_go_that_changed_the_place_is_recorded_unknown_and_retried(
        tmp_path, monkeypatch, capsys):
    place = a_place(tmp_path)
    monkeypatch.chdir(tmp_path)
    p = Place(place, [("", "app.py"), ("done" + NL, None)])
    answer = engine.call("go", cap=3, step="worker.md", provider=p)
    assert answer[0] == "done" + NL
    assert len(answer.replies) == 2
    first = answer.replies[0].unknown
    assert first["changed"] == ["app.py"]
    from agentweft.runner import unknown

    assert first["would"] == unknown.WOULD
    assert answer.replies[1].unknown is None
    said = capsys.readouterr().out
    assert "step worker.md: the failed go had changed app.py" in said


@pytest.mark.parametrize("name", ["new file.py", "dir/sub.py",
                                  "caf" + chr(233) + ".py"])
def test_a_failed_go_that_added_a_file_names_it(tmp_path, monkeypatch, name):
    place = a_place(tmp_path)
    if "/" in name:
        (place / "dir").mkdir()
    monkeypatch.chdir(tmp_path)
    p = Place(place, [("", name), ("done" + NL, None)])
    answer = engine.call("go", cap=3, step="w", provider=p)
    [changed] = answer.replies[0].unknown["changed"]
    assert changed.strip('"').endswith(name.split("/")[-1]) or \
        name.split("/")[0] in changed


@pytest.mark.parametrize("case", ["no change", "no place", "not git"])
def test_a_failed_go_with_nothing_read_as_moved_records_nothing(
        tmp_path, monkeypatch, case):
    monkeypatch.chdir(tmp_path)
    if case == "not git":
        place = tmp_path / "plain"
        place.mkdir()
        goes = [("", "a.py"), ("done" + NL, None)]
    else:
        place = a_place(tmp_path)
        goes = [("", None), ("done" + NL, None)]
    p = Place(place, goes)
    if case == "no place":
        p.where = None
        p.goes = [("", None), ("done" + NL, None)]
    answer = engine.call("go", cap=3, step="w", provider=p)
    assert [r.unknown for r in answer.replies] == [None, None]


def test_a_retro_cut_off_after_it_changed_the_place_is_not_gone_again(
        tmp_path, monkeypatch, capsys):
    place = a_place(tmp_path)
    monkeypatch.chdir(tmp_path)
    p = Place(place, [("", "app.py"), ("done" + NL, None)])
    answer = engine.call("go", cap=3, step="retro.md", provider=p)
    assert answer[0] == ""
    assert len(answer.replies) == 1
    assert "not gone again" in capsys.readouterr().out


def test_a_retro_whose_failed_go_left_the_place_as_it_was_goes_again(
        tmp_path, monkeypatch):
    place = a_place(tmp_path)
    monkeypatch.chdir(tmp_path)
    p = Place(place, [("", None), ("done" + NL, None)])
    answer = engine.call("go", cap=3, step="retro.md", provider=p)
    assert answer[0] == "done" + NL and len(answer.replies) == 2


def test_the_step_line_carries_the_unknown_outcome():
    from agentweft.runner import unknown

    a = trace.Attempt()
    r = Reply("", detail="timed out", retryable=True)
    r.unknown = {"changed": ["app.py"], "would": unknown.WOULD}
    a.replies = [r, Reply("ok")]
    assert unknown.of([a]) == [r.unknown]
    b = trace.Attempt()
    b.replies = [Reply("ok")]
    assert unknown.of([b]) is None


def test_of_three_resumes_at_a_dead_run_s_lock_one_holds_it(tmp_path,
                                                            monkeypatch):
    kept = a_kept(tmp_path, manifest.STOPPED, manifest.owner())
    kept.save()
    lock = manifest.lock_of(kept)
    lock.write_text(json.dumps(dict(manifest.owner(), pid=dead_pid())),
                    encoding="utf-8")
    others = [subprocess.Popen([sys.executable, "-c", "input()"],
                               stdin=subprocess.PIPE) for _ in range(2)]
    here = manifest.owner()
    who = dict((name, dict(here, pid=p.pid, born=manifest.born(p.pid)))
               for name, p in zip(("second", "third"), others))
    said, threads = {}, []
    monkeypatch.setattr(manifest, "owner", lambda: who.get(
        threading.current_thread().name, here))
    monkeypatch.setattr(manifest, "_release_at_exit", lambda *a: None)
    real = os.replace

    def meanwhile(name):
        t = threading.Thread(name=name, target=lambda: said.__setitem__(
            name, manifest.hold(kept)))
        threads.append(t)
        t.start()
        t.join(2)

    def replace(one, other):
        # the first has read the dead leg's lock and moves it aside: the
        # second takes it over just before, the third comes just after
        if threads or threading.current_thread() is not \
                threading.main_thread():
            return real(one, other)
        meanwhile("second")
        real(one, other)
        meanwhile("third")

    monkeypatch.setattr(manifest.os, "replace", replace)
    try:
        said["first"] = manifest.hold(kept)
        for t in threads:
            t.join(60)
        assert sorted(said) == ["first", "second", "third"]
        assert len([name for name in said if said[name] == ""]) == 1, said
    finally:
        for p in others:
            p.communicate(b"\n")

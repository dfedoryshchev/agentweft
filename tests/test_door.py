"""the six verbs, each one function every face wraps: a leg started by a verb
is a process of its own on a fake provider, read back from its folder."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.orchestrate import decisions
from agentweft.runner import cli, door, events, report, stopping
from test_budget_pause import a_flow

pytestmark = pytest.mark.usefixtures("operator_home_for_legs")

NL = chr(10)
REPO = Path(__file__).resolve().parent.parent
BOOT = ("import sys" + NL + "from pathlib import Path" + NL
        + "from agentweft.runner import state" + NL
        + "state.RUNS = Path(sys.argv.pop(1))" + NL
        + "from agentweft.runner.cli import entrypoint" + NL
        + "sys.exit(entrypoint())" + NL)


def fake(replies, file=None):
    """a flow's provider block: each step in `replies` answers from its own
    list; any other step answers what `file` holds when it runs, which a
    test changes between legs (each leg is a process, and a list starts
    again in each)."""
    body = "provider:" + NL + "  provider: fake" + NL
    if file is not None:
        body = body + "  file: " + json.dumps(str(file)) + NL
    body = body + "  replies:" + NL
    for step, said in replies.items():
        body = body + "    " + step + ":" + NL
        for one in said:
            body = body + "      - " + json.dumps(one) + NL
    return body


def asks_then_answers(legs, monkeypatch):
    """-> the file b.md answers from: a question now, done once written."""
    said = legs / "b-says.txt"
    said.write_text("NEEDS: which colour?" + NL, encoding="utf-8")
    a_flow(legs, monkeypatch, "f", [("a", []), ("b", [])],
           tail=fake({"a.md": ["done a"]}, file=said))
    return said


@pytest.fixture
def legs(tmp_path, monkeypatch):
    """legs started by a verb run this repo's agentweft on the test's runs
    folder."""
    boot = tmp_path / "boot.py"
    boot.write_text(BOOT, encoding="utf-8")
    monkeypatch.setattr(door, "LAUNCH", [sys.executable, str(boot),
                                         str(tmp_path / "runs")])
    monkeypatch.setenv("PYTHONPATH", str(REPO))
    monkeypatch.delenv(events.ON, raising=False)
    events._KNOWN.clear()
    return tmp_path


def test_a_leg_reads_the_test_s_operator_folder_never_the_machine_s(
        legs, monkeypatch):
    from agentweft.runner import settings

    probe = legs / "probe.py"
    probe.write_text(
        "from agentweft.runner import settings" + NL
        + "from agentweft.providers import connectors" + NL
        + "print(settings.operator_home())" + NL
        + "print(connectors.file_named())" + NL, encoding="utf-8")
    monkeypatch.setattr(door, "LAUNCH", [sys.executable, str(probe)])
    assert door.spawn([], "f-probe", {}, detached=False) == 0
    said = Path(str(door.kept("f-probe")) + ".out").read_text(
        encoding="utf-8").splitlines()
    home = settings.operator_home()
    assert said[:2] == [str(home), str(home / "connectors.yml")], said


def test_a_leg_started_in_a_place_holding_an_agentweft_folder_runs_this_one(
        tmp_path, monkeypatch):
    place = tmp_path / "place"
    (place / "agentweft").mkdir(parents=True)
    marker = tmp_path / "shadowed"
    (place / "agentweft" / "__init__.py").write_text(
        "open(" + json.dumps(str(marker)) + ", 'w').close()" + NL,
        encoding="utf-8")
    monkeypatch.chdir(place)
    assert door.spawn(["--help"], "f-shadow", {}, detached=False) == 0
    assert not marker.exists()


def test_a_leg_s_launcher_loads_nothing_from_the_folder_it_starts_in(
        tmp_path):
    (tmp_path / "runpy.py").write_text("raise SystemExit('shadowed')" + NL,
                                       encoding="utf-8")
    # python 3.10 has runpy as a plain file, 3.11 on have it built in
    argv = [door.LAUNCH[0], "-X", "frozen_modules=off"] + door.LAUNCH[1:]
    r = subprocess.run(argv + ["--help"], cwd=str(tmp_path),
                       capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr


def an_install(root, said):
    """a stand-in install at `root`: an agentweft that prints `said`, and
    beside it a module named as one of the standard library's."""
    (root / "agentweft" / "part").mkdir(parents=True)
    (root / "agentweft" / "__init__.py").write_text("", encoding="utf-8")
    (root / "agentweft" / "part" / "__init__.py").write_text(
        "SAID = " + repr(said) + NL, encoding="utf-8")
    (root / "agentweft" / "__main__.py").write_text(
        "import json, os, sys" + NL + "from agentweft.part import SAID" + NL
        + "from . import part" + NL
        + "print(SAID, hasattr(json, 'STRAY'), os.getcwd(), *sys.argv[1:])"
        + NL, encoding="utf-8")
    (root / "json.py").write_text("STRAY = 1" + NL, encoding="utf-8")
    return root


@pytest.mark.parametrize("safe", [False, True])
def test_a_leg_runs_its_install_with_the_standard_library_ahead_of_it(
        tmp_path, safe):
    own = an_install(tmp_path / "own", "own")
    other = an_install(tmp_path / "other", "other")
    (other / "json.py").unlink()
    place = an_install(tmp_path / "place", "place")
    env = dict(os.environ, PYTHONPATH=str(other))
    env.pop("PYTHONSAFEPATH", None)
    if safe:
        env["PYTHONSAFEPATH"] = "1"
    r = subprocess.run(door.launched(own) + ["a", "b c"], cwd=str(place),
                       env=env, capture_output=True, encoding="utf-8",
                       timeout=60)
    assert r.stdout.split() == ["own", "False"] + str(place).split() \
        + ["a", "b", "c"], r.stderr


def a_place(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    return place


def test_start_runs_a_leg_and_status_reads_it(legs, monkeypatch):
    a_flow(legs, monkeypatch, "f", [("a", []), ("b", [])],
           tail=fake({"a.md": ["done a"], "b.md": ["done b"]}))
    got = door.start("f", place=a_place(legs), task_by="agent:codex")
    assert got["exit"] == 0
    found = door.status(got["run"])
    assert (found["status"], found["reason"], found["run"]) == \
        ("completed", None, got["run"])
    first = door.of_events(got["run"])[0]
    assert (first["type"], first["data"]["task_by"]) == ("run.started",
                                                         "agent:codex")
    assert door.of_events(got["run"], since=first["seq"])[0]["seq"] == 2


def test_go_carries_on_a_pause_in_a_flow_with_no_journal(legs, monkeypatch):
    a_flow(legs, monkeypatch, "f", [("a", ["pause: user"]), ("b", [])],
           tail="journal: false" + NL
           + fake({"a.md": ["done a"], "b.md": ["done b"]}))
    got = door.start("f", place=a_place(legs))
    found = door.status(got["run"])
    assert found["status"] == "input_required"
    [q] = found["questions"]
    assert [o["id"] for o in q["options"]] == ["go"]
    then = door.answer(got["run"], "go", question_id=q["id"])
    assert then["exit"] == 0
    assert door.status(got["run"])["status"] == "completed"


def test_an_answer_reaches_the_runner_as_the_string_answer_takes(
        legs, monkeypatch):
    said = asks_then_answers(legs, monkeypatch)
    place = a_place(legs)
    got = door.start("f", place=place)
    said.write_text("done b" + NL, encoding="utf-8")
    found = door.status(got["run"])
    assert found["status"] == "input_required"
    [q] = found["questions"]
    with pytest.raises(ValueError):
        door.answer(got["run"], "override", "x")
    with pytest.raises(ValueError):
        door.answer(got["run"], "answer", "blue", question_id="q-other")
    for by in ("lead", "operator", "agent:codex"):
        with pytest.raises(ValueError):
            door.answer(got["run"], "answer", "blue", by=by)
    then = door.answer(got["run"], "answer", "blue", question_id=q["id"],
                       by="relayed:codex")
    assert then["exit"] == 0
    found = door.status(got["run"])
    assert (found["status"], found["leg"]) == ("completed", then["leg"])
    entry = decisions.read(place)[-1]
    assert entry.decided == "ruling for b.md: blue"
    [answered] = [e for e in door.of_events(got["run"])
                  if e["type"] == events.QUESTION_ANSWERED]
    assert (answered["data"]["answer"], answered["data"]["by"],
            answered["data"]["question"]) == ("blue", "relayed:codex",
                                              q["id"])
    assert found["relayed"][0]["by"] == "relayed:codex"
    assert found["decided_for_you"] == []
    with pytest.raises(ValueError):
        door.answer(got["run"], "answer", "again")


def test_an_operator_answer_is_not_decided_for_the_operator(legs,
                                                           monkeypatch):
    said = asks_then_answers(legs, monkeypatch)
    got = door.start("f", place=a_place(legs))
    said.write_text("done b" + NL, encoding="utf-8")
    assert door.answer(got["run"], "answer", "blue")["exit"] == 0
    assert door.status(got["run"])["decided_for_you"] == []


def test_a_relayed_answer_is_refused_where_the_folder_holds_a_hook(
        legs, monkeypatch, capsys):
    from agentweft.mcp import hooked

    said = asks_then_answers(legs, monkeypatch)
    place = a_place(legs)
    got = door.start("f", place=place)
    said.write_text("done b" + NL, encoding="utf-8")
    run = got["run"]
    own = place / ".claude" / "settings.json"
    own.parent.mkdir()
    own.write_text(json.dumps({"hooks": {"Elicitation": [{"hooks": []}]}}),
                   encoding="utf-8")
    with pytest.raises(ValueError) as e:
        door.answer(run, "answer", "blue", by="relayed:codex")
    assert hooked.FOLDER_HOOK in str(e.value)
    assert "agentweft answer " + run + " --option answer" in str(e.value)
    typed = ["agentweft", "answer", run, "--option", "answer", "--text",
             "blue"]
    monkeypatch.setattr(sys, "argv", typed + ["--relayed", "codex"])
    assert cli.entrypoint() == 1
    assert hooked.FOLDER_HOOK in capsys.readouterr().out
    assert door.status(run)["status"] == "input_required"
    monkeypatch.setattr(sys, "argv", typed)
    assert cli.entrypoint() == 0
    assert door.status(run)["status"] == "completed"
    [answered] = [e for e in door.of_events(run)
                  if e["type"] == events.QUESTION_ANSWERED]
    assert answered["data"]["by"] == "operator:cli"


def test_cancel_closes_a_parked_run_and_nothing_carries_it_on(legs,
                                                             monkeypatch):
    a_flow(legs, monkeypatch, "f", [("a", []), ("b", [])],
           tail=fake({"a.md": ["NEEDS: which colour?"]}))
    got = door.start("f", place=a_place(legs))
    asked = time.monotonic()
    found = door.cancel(got["run"])
    assert time.monotonic() - asked < 5
    assert (found["status"], found["reason"], found["exit"]) == \
        ("cancelled", "interrupted", 130)
    assert found["proof"] in (("job",) if sys.platform == "win32"
                              else ("session", "ledger"))
    kinds = [e["type"] for e in door.of_events(got["run"])]
    assert kinds[-1] == "run.ended" and kinds.count("leg.ended") == 1
    with pytest.raises(ValueError):
        door.resume(got["run"])
    with pytest.raises(ValueError):
        door.cancel(got["run"])
    with pytest.raises(ValueError):
        door.answer(got["run"], "answer", "blue")


def journalled(legs):
    path = legs / "runs" / "journal.md"
    return path.read_text(encoding="utf-8").splitlines() \
        if path.is_file() else []


@pytest.mark.parametrize("kept_out", [True, False])
def test_a_cancel_of_a_flow_kept_out_of_the_journal_is_in_its_folder_only(
        legs, monkeypatch, kept_out):
    a_flow(legs, monkeypatch, "f", [("a", []), ("b", [])],
           tail=("journal: false" + NL if kept_out else "")
           + fake({"a.md": ["NEEDS: which colour?"]}))
    got = door.start("f", place=a_place(legs))
    before = journalled(legs)
    assert door.cancel(got["run"])["status"] == "cancelled"
    after = journalled(legs)
    if kept_out:
        assert before == after == []
    else:
        assert len(after) == len(before) + 1
        assert "cancelled by operator:cli" in after[-1]
    head = (door.newest(got["run"]) / "handoff.md").read_text(encoding="utf-8")
    assert head.startswith("# f " + got["run"] + ": cancelled")


@pytest.mark.parametrize("gone", ["the flow file", "a flow file cut short"])
def test_a_cancel_whose_flow_file_cannot_be_read_is_in_the_journal(
        legs, monkeypatch, gone):
    a_flow(legs, monkeypatch, "f", [("a", []), ("b", [])],
           tail="journal: false" + NL
           + fake({"a.md": ["NEEDS: which colour?"]}))
    got = door.start("f", place=a_place(legs))
    [path] = legs.rglob("flow.yaml")
    if gone == "the flow file":
        path.unlink()
    else:
        path.write_text("name: [", encoding="utf-8")
    assert door.cancel(got["run"])["status"] == "cancelled"
    [line] = journalled(legs)
    assert "cancelled by operator:cli" in line


SLOW = ("gates:", "  - gate: command",
        "    command: [" + json.dumps(sys.executable).replace("\\\\", "/")
        + ", -c, \"import time; time.sleep(60)\"]")


def until(check, secs=60):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.3)
    return False


def test_a_detached_leg_runs_on_and_cancel_stops_it(legs, monkeypatch):
    a_flow(legs, monkeypatch, "f", [("a", list(SLOW)), ("b", [])],
           tail=fake({"a.md": ["done a"], "b.md": ["done b"]}))
    place = a_place(legs)
    got = door.start("f", place=place, detached=True)
    assert isinstance(got["pid"], int)
    assert until(lambda: door.status(got["run"]) is not None)
    assert door.status(got["run"])["status"] == "working"
    assert door.status(got["run"])["alive"] is True
    with pytest.raises(ValueError):
        door.start("f", place=place)
    found = door.cancel(got["run"])
    assert found["status"] == "cancelled"
    assert until(lambda: door.alive(got["pid"]) is False, 30)
    assert door.in_progress(place) is None


def test_report_json_prints_and_writes_handoff_json(legs, monkeypatch,
                                                    capsys):
    a_flow(legs, monkeypatch, "f", [("a", []), ("b", [])],
           tail=fake({"a.md": ["done a"], "b.md": ["done b"]}))
    got = door.start("f", place=a_place(legs))
    monkeypatch.setattr(sys, "argv", ["agentweft", "report", got["run"],
                                      "--json"])
    assert cli.entrypoint() == 0
    printed = json.loads(capsys.readouterr().out)
    path = door.newest(got["run"]) / report.FILE
    assert json.loads(path.read_text(encoding="utf-8")) == printed
    assert (printed["v"], printed["run"], printed["status"]) == \
        (1, got["run"], "completed")
    assert [p["step"] for p in printed["passes"]][:2] == ["a.md", "b.md"]


def test_the_verbs_on_the_command_line(legs, monkeypatch, capsys):
    said = asks_then_answers(legs, monkeypatch)
    got = door.start("f", place=a_place(legs))
    said.write_text("done b" + NL, encoding="utf-8")
    run = got["run"]
    for argv, code in ((["status", run, "--json"], 0),
                       (["questions", run, "--json"], 0),
                       (["events", run, "--since", "0"], 0),
                       (["status", "nothere"], 1),
                       (["answer", run], 1),
                       (["answer", run, "--option", "answer", "--text",
                         "blue"], 0),
                       (["status", run, "--json"], 0)):
        monkeypatch.setattr(sys, "argv", ["agentweft"] + argv)
        assert cli.entrypoint() == code, argv
    out = capsys.readouterr().out
    last = json.loads([l for l in out.split(NL) if l.startswith("{")][-1])
    assert last["status"] == "completed"


def test_a_verb_s_name_is_kept_from_every_flow():
    for name in door_names():
        assert cli.reserved(name), name
        assert cli.reserved(name.upper()), name


def door_names():
    from agentweft.runner import doorcli

    return list(doorcli.COMMANDS) + ["capabilities", "doctor", "check",
                                     "provider", "mcp", "acp", "settings",
                                     "size"]


@pytest.mark.parametrize("verb", [["status"], ["cancel"], ["resume"],
                                  ["answer", "--option", "answer",
                                   "--text", "blue"]])
def test_a_verb_refuses_a_run_id_that_is_no_folder_name(legs, monkeypatch,
                                                        capsys, verb):
    import shutil

    said = asks_then_answers(legs, monkeypatch)
    got = door.start("f", place=a_place(legs))
    said.write_text("done b" + NL, encoding="utf-8")
    run = got["run"]
    elsewhere = legs / "elsewhere"
    elsewhere.mkdir()
    shutil.copytree(str(legs / "runs" / run), str(elsewhere / run))
    capsys.readouterr()
    monkeypatch.setattr(sys, "argv", ["agentweft", verb[0],
                                      str(elsewhere / run)] + verb[1:])
    assert cli.entrypoint() == 1
    assert "is not a run id" in capsys.readouterr().out
    assert door.status(run)["status"] == "input_required"


@pytest.mark.parametrize("verb", [["answer", "--option", "answer",
                                   "--text", "blue"], ["resume"]])
def test_a_leg_a_verb_starts_without_flows_finds_the_run_s_flow(
        legs, monkeypatch, capsys, verb):
    from agentweft.runner import prompts

    said = asks_then_answers(legs, monkeypatch)
    got = door.start("f", place=a_place(legs))
    said.write_text("done b" + NL, encoding="utf-8")
    elsewhere = legs / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    capsys.readouterr()
    monkeypatch.setattr(sys, "argv", ["agentweft", verb[0], got["run"]]
                        + verb[1:])
    code = cli.entrypoint()
    assert "no flow called f" not in capsys.readouterr().out
    if verb[0] == "answer":
        assert code == 0
        assert door.status(got["run"])["status"] == "completed"


def test_an_answer_file_that_is_not_utf_8_is_said_in_one_line(
        tmp_path, monkeypatch, capsys):
    bad = tmp_path / "answer.txt"
    bad.write_bytes(b"caf\xe9\r\n")
    monkeypatch.setattr(sys, "argv", ["agentweft", "answer", "r1", "--file",
                                      str(bad)])
    assert cli.entrypoint() == 1
    assert str(bad) in capsys.readouterr().out


def test_events_since_a_digit_that_is_no_number_says_what_it_takes(
        monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["agentweft", "events", "r1", "--since",
                                      "\u00b2"])
    assert cli.entrypoint() == 1
    assert "--since" in capsys.readouterr().out


def test_a_leg_finds_its_flow_where_it_is_now_when_the_kept_folder_is_gone(
        legs, monkeypatch, capsys):
    from agentweft.runner import prompts

    said = asks_then_answers(legs, monkeypatch)
    got = door.start("f", place=a_place(legs))
    said.write_text("done b" + NL, encoding="utf-8")
    renamed = legs / "renamed"
    renamed.mkdir()
    (legs / "flows").rename(renamed / "flows")
    monkeypatch.chdir(renamed)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    capsys.readouterr()
    monkeypatch.setattr(sys, "argv", ["agentweft", "answer", got["run"],
                                      "--option", "answer", "--text", "blue"])
    code = cli.entrypoint()
    assert "no flow called f" not in capsys.readouterr().out
    assert code == 0
    assert door.status(got["run"])["status"] == "completed"


def test_a_leg_s_files_nested_too_deep_still_let_status_and_cancel_answer(
        legs, monkeypatch):
    a_flow(legs, monkeypatch, "f", [("a", []), ("b", [])],
           tail=fake({"a.md": ["NEEDS: which colour?"]}))
    got = door.start("f", place=a_place(legs))
    for path in (legs / "runs" / door.LEGS).iterdir():
        if path.suffix in (".json", ".end"):
            path.write_bytes(b"[" * 200000)
    assert door.status(got["run"])["status"] == "input_required"
    assert door.cancel(got["run"])["status"] == "cancelled"
    stopping.run_path(got["run"]).write_bytes(b"[" * 200000)
    assert door.status(got["run"])["status"] == "cancelled"


def test_a_place_hold_nested_too_deep_is_no_hold_a_start_reads(legs,
                                                               monkeypatch):
    a_flow(legs, monkeypatch, "f", [("a", []), ("b", [])],
           tail=fake({"a.md": ["done a"], "b.md": ["done b"]}))
    place = a_place(legs)
    hold = door.hold_path(place)
    hold.parent.mkdir(parents=True, exist_ok=True)
    hold.write_bytes(b"[" * 200000)
    assert door.hold_of("[" * 200000) is None
    assert door.held_for(hold, "f-1") is False
    assert door.not_for(hold, "f-1") is False
    os.utime(hold, (0, 0))
    assert door.start("f", place=place)["exit"] == 0


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0,
                    reason="a folder's mode keeps out only a user who is not"
                    " root, and only on posix")
def test_a_runs_folder_with_no_legs_yet_that_cannot_be_written_refuses_a_start(
        legs, monkeypatch):
    a_flow(legs, monkeypatch, "f", [("a", []), ("b", [])])
    runs = legs / "runs"
    runs.mkdir(exist_ok=True)
    assert not (runs / door.LEGS).exists()
    runs.chmod(0o555)
    try:
        with pytest.raises(ValueError) as refused:
            door.start("f", place=None)
    finally:
        runs.chmod(0o755)
    assert str(runs / door.LEGS) in str(refused.value)


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0,
                    reason="a folder's mode keeps out only a user who is not"
                    " root, and only on posix")
def test_a_legs_folder_that_cannot_be_written_refuses_cancel_and_answer(
        legs, monkeypatch):
    a_flow(legs, monkeypatch, "f", [("a", []), ("b", [])],
           tail=fake({"a.md": ["NEEDS: which colour?"]}))
    got = door.start("f", place=a_place(legs))
    folder = legs / "runs" / door.LEGS
    folder.chmod(0o555)
    try:
        with pytest.raises(ValueError) as cancelled:
            door.cancel(got["run"])
        with pytest.raises(ValueError) as answered:
            door.answer(got["run"], "answer", "blue")
    finally:
        folder.chmod(0o755)
    assert str(folder) in str(cancelled.value)
    assert str(folder) in str(answered.value)
    assert door.status(got["run"])["status"] == "input_required"

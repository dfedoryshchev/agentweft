"""which run ids begin refuses, from the command line or the environment,
and what a run of this place carries, held exactly: each case here kills a
mutant begin's own tests let through."""
import sys

import pytest

from agentweft.runner import begin, state


@pytest.mark.parametrize("name", [
    "", ".", "..", "a/b", "a\\b", "a\0b", "a\nb", "a\x1fb", "a\x7fb",
    "/abs", "C:x", "c:", "x" * (begin.LONGEST + 1),
    "\u00e9" * (begin.LONGEST // 2 + 1)],
    ids=["empty", "dot", "dot dot", "a slash", "a backslash", "a nul",
         "a line break", "the last control below a space", "a delete",
         "a full path", "a path from a drive's own folder", "a drive",
         "one byte too long", "one two-byte letter too long"])
def test_a_name_that_is_not_one_folder_s_is_refused(name):
    assert begin.no_name(name)


@pytest.mark.parametrize("name", [
    "run-1", "a b", "a~b", "job:12", "x" * begin.LONGEST,
    "\u00e9" * (begin.LONGEST // 2)],
    ids=["plain", "a space", "a tilde", "a colon after a word",
         "the longest", "the longest in two-byte letters"])
def test_a_name_that_is_one_folder_s_is_taken(name):
    assert not begin.no_name(name)


def test_a_run_id_the_environment_gives_that_is_not_one_is_said_so(
        monkeypatch):
    monkeypatch.setenv(begin.RUN_ID, "a/b")
    assert begin.given_wrong() == (
        begin.RUN_ID + " is not a run id: a run id names one folder in "
        + str(state.RUNS) + ", in at most " + str(begin.LONGEST)
        + " bytes on one line")


@pytest.mark.parametrize("given", [None, "", "run-1"])
def test_no_run_id_or_a_good_one_is_not_wrong(monkeypatch, given):
    if given is None:
        monkeypatch.delenv(begin.RUN_ID, raising=False)
    else:
        monkeypatch.setenv(begin.RUN_ID, given)
    assert begin.given_wrong() == ""


class Run(object):
    def __init__(self, workdir):
        self.workdir, self.start = str(workdir), "0" * 40


def a_run(name, workdir=None, raw=None):
    folder = state.RUNS / name
    folder.mkdir(parents=True)
    if raw is not None:
        (folder / "workdir").write_bytes(raw)
    elif workdir is not None:
        (folder / "workdir").write_text(str(workdir) + "\n", encoding="utf-8")
    return folder


@pytest.mark.parametrize("given", ["none", "elsewhere", "cut short"])
def test_a_run_that_did_not_work_here_carries_nothing(tmp_path, given):
    here = tmp_path / "here"
    here.mkdir()
    if given == "none":
        a_run("r1")
    elif given == "elsewhere":
        a_run("r1", tmp_path)
    else:
        a_run("r1", raw=str(here).encode("utf-8") + b"\xe2")
    assert begin.carried("r1", Run(here), {}) == (
        None, "r1 did not work in " + str(here))


def test_a_run_here_whose_record_does_not_hold_says_why(tmp_path):
    from agentweft.runner import chain

    here = tmp_path / "here"
    here.mkdir()
    folder = a_run("r1", here)
    (folder / "steps.jsonl").write_text("not a line of json\n{}\n",
                                        encoding="utf-8")
    broke = chain.verify(folder).broken
    assert broke
    assert begin.carried("r1", Run(here), {}) == (
        None, "r1's record does not hold: " + broke)


def test_a_run_here_carries_its_own_proof_and_a_commit_carries_the_commit_s(
        tmp_path, monkeypatch):
    from agentweft.guardrails import redorder

    here = tmp_path / "here"
    here.mkdir()
    folder = a_run("r1", here)
    asked = []
    monkeypatch.setattr(redorder, "carry_run",
                        lambda *a: asked.append(("run",) + a) or ("p", ""))
    monkeypatch.setattr(redorder, "carry_commit",
                        lambda *a: asked.append(("commit",) + a) or ("q", ""))
    monkeypatch.setattr(redorder, "test_command",
                        lambda fm: ["pytest", fm["name"]])
    run = Run(here)
    assert begin.carried("r1", run, {"name": "f"}) == ("p", "")
    assert begin.carried("abc123", run, {"name": "f"}) == ("q", "")
    assert asked == [("run", folder, "r1", run.start),
                     ("commit", run.start, "abc123", ["pytest", "f"])]


def a_fake_flow(tmp_path, monkeypatch, *flags):
    """a one-step flow on the fake provider in tmp_path/flows, the run's
    place a folder of its own, and argv set to start it."""
    import sys

    from agentweft.runner import prompts

    d = tmp_path / "flows" / "f"
    d.mkdir(parents=True)
    (d / "flow.yaml").write_text(
        "name: f\nsteps:\n  - role: worker\n    prompt: worker.md\n"
        "journal: false\nprovider:\n  provider: fake\n", encoding="utf-8")
    (d / "worker.md").write_text("# worker\n\ndo it.\n", encoding="utf-8")
    (d / "instructions.md").write_text("the f flow.\n", encoding="utf-8")
    place = tmp_path / "place"
    place.mkdir()
    monkeypatch.chdir(place)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    monkeypatch.setattr(sys, "argv", ["run.py", "f", "--force",
                                      "--flows", str(tmp_path / "flows")]
                        + list(flags))


@pytest.mark.parametrize("table", ["missing", "not yaml"])
def test_a_price_table_that_cannot_be_read_refuses_the_run_before_a_call(
        tmp_path, monkeypatch, capsys, table):
    from agentweft.providers import fake_provider as fake
    from agentweft.runner import engine

    a_fake_flow(tmp_path, monkeypatch)
    path = tmp_path / "nope.yaml"
    if table == "not yaml":
        path.write_text("models: [\n", encoding="utf-8")
    monkeypatch.setenv("PRICES", str(path))
    asked = []
    real = fake.FakeProvider.ask
    monkeypatch.setattr(fake.FakeProvider, "ask",
                        lambda self, *a, **k: asked.append(1)
                        or real(self, *a, **k))
    assert engine.main() == 1
    assert "nope.yaml" in capsys.readouterr().out
    assert asked == []


def test_a_run_whose_flows_flag_names_no_folder_says_so(tmp_path,
                                                        monkeypatch, capsys):
    import sys

    from agentweft.runner import engine

    a_fake_flow(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["run.py", "f", "--force", "--flows"])
    assert engine.main() == 1
    assert "--flows needs a directory" in capsys.readouterr().out


@pytest.mark.parametrize("flag", ["--max-calls", "--max-tokens"])
def test_a_cap_of_a_digit_that_is_no_number_names_its_flag(flag):
    with pytest.raises(ValueError) as e:
        begin.caps_given(["run.py", "f", flag, "\u00b2"])
    assert flag in str(e.value)


@pytest.mark.parametrize("name", ["AGENTWEFT_MAX_CALLS", "AGENTWEFT_MAX_TOKENS",
                                  "AGENTWEFT_RETRIES", "AGENTWEFT_TIMEOUT"])
def test_a_count_setting_that_is_no_whole_number_is_said_by_its_name(
        tmp_path, monkeypatch, capsys, name):
    from agentweft.runner import engine

    a_fake_flow(tmp_path, monkeypatch)
    monkeypatch.setenv(name, "abc")
    assert engine.main() == 1
    assert name in capsys.readouterr().out


@pytest.mark.parametrize("flag", ["--continue", "--goal-file", "verify"])
def test_a_word_too_long_for_a_file_name_is_said_in_one_line(
        tmp_path, monkeypatch, capsys, flag):
    import sys

    from agentweft.runner import cli, engine

    word = "a" * 300
    a_fake_flow(tmp_path, monkeypatch, flag, word)
    state.RUNS.mkdir(parents=True, exist_ok=True)
    if flag == "verify":
        monkeypatch.setattr(sys, "argv", ["agentweft", "verify", word])
        assert cli.entrypoint() == 1
    else:
        assert engine.main() == 1
    out = capsys.readouterr().out
    assert word in out
    assert "Traceback" not in out


# a whole path past 260 letters is refused on a Windows with its default limit
LONG_PATHS = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows limits a path's length")


@LONG_PATHS
@pytest.mark.parametrize("length", [begin.LONGEST, begin.LONGEST - 7])
def test_a_run_of_a_flow_with_the_longest_name_ends_and_the_verbs_take_it(
        tmp_path, length):
    import os
    import subprocess
    from pathlib import Path

    flow = "f" * length
    d = tmp_path / "flows" / flow
    d.mkdir(parents=True)
    (d / "a.md").write_text("say a\n", encoding="utf-8")
    (d / "flow.yaml").write_text(
        "name: f\nsteps:\n  - role: a\n    prompt: a.md\n"
        "provider:\n  provider: fake\n  reply: done a\n", encoding="utf-8")
    boot = tmp_path / "boot.py"
    boot.write_text(
        "import sys\nfrom pathlib import Path\n"
        "from agentweft.runner import state\n"
        "state.RUNS = Path('runs').resolve()\n"
        "from agentweft.runner.cli import entrypoint\n"
        "sys.exit(entrypoint())\n", encoding="utf-8")
    env = dict(os.environ,
               PYTHONPATH=str(Path(begin.__file__).resolve().parents[2]))
    env.pop(begin.RUN_ID, None)

    def said(*argv):
        got = subprocess.run([sys.executable, str(boot)] + list(argv),
                             cwd=str(tmp_path), env=env, timeout=300,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT)
        return got.returncode, got.stdout.decode("utf-8", "replace")

    code, out = said(flow, "--force")
    assert code == 0, out[-600:]
    [made] = [p.name for p in (tmp_path / "runs").iterdir()
              if (p / "manifest.json").is_file()]
    code, out = said("status", made)
    assert code == 0, out
    assert "completed" in out


@LONG_PATHS
def test_two_long_flow_names_that_open_alike_keep_their_runs_apart():
    import datetime

    from agentweft.runner import resume

    at = datetime.datetime(2026, 1, 2, 3, 4, 5)
    one, two = "f" * 199 + "1", "f" * 199 + "2"
    first, second = begin.new_run_id(one, at), begin.new_run_id(two, at)
    begin.let_go_ids()
    # a run made under the whole name is still that flow's
    whole = one + "-2026-01-01-030405"
    for name in (first, second, whole):
        (state.RUNS / name).mkdir(parents=True)
    assert resume.runs_for(one) == [whole, first]
    assert resume.runs_for(two) == [second]
    assert not begin.no_name(first)


def shut(tmp_path, how):
    """leave no run folder to be made: a file where the runs folder would be,
    or a runs folder this user may not write in."""
    import os

    if how == "a file":
        state.RUNS.write_text("", encoding="utf-8")
        return
    if os.name == "nt" or os.geteuid() == 0:
        pytest.skip("needs permissions that hold for this user")
    state.RUNS.mkdir()
    state.RUNS.chmod(0o500)


@pytest.mark.parametrize("face", ["text", "json"])
@pytest.mark.parametrize("how", ["a file", "read-only"])
def test_a_runs_folder_that_takes_no_run_is_said_in_one_line(
        tmp_path, monkeypatch, capsys, how, face):
    import json

    from agentweft.runner import cli

    a_fake_flow(tmp_path, monkeypatch, "--output-format", face)
    monkeypatch.delenv(begin.RUN_ID, raising=False)
    shut(tmp_path, how)
    try:
        assert cli.entrypoint() == 1
    finally:
        if state.RUNS.is_dir():
            state.RUNS.chmod(0o700)
    out = capsys.readouterr().out
    if face == "json":
        [line] = out.splitlines()
        out = json.loads(line)["head"]
    assert out.strip().splitlines()[-1].startswith(
        "agentweft cannot write in " + str(state.RUNS)), out


def three_steps(tmp_path, monkeypatch, how, tail="", flags=(), first="",
                bad="checker.md"):
    """a flow of worker, checker, closer whose `bad` file is `how`, set to
    start; -> the steps the run asks, in order."""
    from agentweft.runner import engine

    a_fake_flow(tmp_path, monkeypatch, *flags)
    d = tmp_path / "flows" / "f"
    (d / "flow.yaml").write_text(
        "name: f\nsteps:\n  - role: worker\n    prompt: worker.md\n" + first
        + "  - role: checker\n    prompt: checker.md\n"
        "  - role: closer\n    prompt: closer.md\n"
        "journal: false\nprovider:\n  provider: fake\n" + tail,
        encoding="utf-8")
    for name in ("worker.md", "checker.md", "closer.md"):
        (d / name).write_text("do it.\n", encoding="utf-8")
    (d / bad).unlink()
    if how == "a folder":
        (d / bad).mkdir()
    elif how == "not utf-8":
        (d / bad).write_bytes(b"caf\xe9 au lait\n")
    asked = []
    real = engine.call

    def call(prompt, *args, **kw):
        asked.append(kw.get("step"))
        return real(prompt, *args, **kw)

    monkeypatch.setattr(engine, "call", call)
    return asked


@pytest.mark.parametrize("how", ["missing", "a folder", "not utf-8"])
def test_a_step_whose_words_cannot_be_read_is_named_before_a_call_is_paid(
        tmp_path, monkeypatch, capsys, how):
    from agentweft.runner import engine

    asked = three_steps(tmp_path, monkeypatch, how, bad="worker.md")
    assert engine.main() == 1
    assert "worker.md" in capsys.readouterr().out.strip().splitlines()[-1]
    assert asked == []


def test_a_run_that_ends_before_a_step_does_not_need_that_step_s_words(
        tmp_path, monkeypatch, capsys):
    from agentweft.runner import engine

    asked = three_steps(tmp_path, monkeypatch, "missing", "  reply: 'REFUSED:"
                        " SPEC.md:1 \"no new files\"'\n")
    (tmp_path / "place" / "SPEC.md").write_text("no new files\n",
                                                encoding="utf-8")
    assert engine.main() == 0, capsys.readouterr().out
    assert asked == ["worker.md"]


@pytest.mark.parametrize("tail, first", [
    ("", ""), ("sacrifice: [checker]\n", ""), ("", "    pause: user\n")],
    ids=["a later step", "a step the budget may cut", "a step past a pause"])
def test_a_step_the_run_may_never_reach_is_only_said_to_lack_its_words(
        tmp_path, monkeypatch, capsys, tail, first):
    from agentweft.runner import engine

    asked = three_steps(tmp_path, monkeypatch, "missing", tail, first=first)
    engine.main()
    assert asked[:1] == ["worker.md"]
    out = capsys.readouterr().out
    said = [line for line in out[:out.index("started worker.md")].splitlines()
            if "checker.md" in line and "if the run reaches it" in line]
    assert len(said) == 1, out


def test_a_resume_past_a_step_does_not_need_that_step_s_words(
        tmp_path, monkeypatch, capsys):
    from agentweft.runner import engine, resume

    asked = three_steps(tmp_path, monkeypatch, "missing",
                        first="    pause: user\n")
    d = tmp_path / "flows" / "f"
    (d / "checker.md").write_text("check it.\n", encoding="utf-8")
    engine.main()
    (d / "worker.md").unlink()
    [first] = resume.runs_for("f")
    monkeypatch.setattr(sys, "argv", sys.argv + ["--resume", first])
    assert engine.main() == 0, capsys.readouterr().out
    assert asked[:3] == ["worker.md", "checker.md", "closer.md"]


# what a shell hands over for a byte that is not UTF-8
ODD = "caf\udce9"


@pytest.mark.parametrize("flags, named", [
    (["--goal", ODD], "--goal"), (["--model-for", "worker=" + ODD],
                                  "--model-for"),
    (["--skip-tests", ODD], "--skip-tests"),
    (["--skip", "length", ODD], "--skip"), (["--flows", None], "--flows"),
    (["--workdir", None], "--workdir"), (["--project", ODD], "--project")],
    ids=["goal", "model", "skip tests", "skip", "flows", "workdir",
         "project"])
def test_words_no_record_can_hold_are_refused_by_their_flag(
        tmp_path, monkeypatch, capsys, flags, named):
    import os
    import shutil

    from agentweft.runner import engine

    a_fake_flow(tmp_path, monkeypatch)
    flow = tmp_path / "flows" / "f" / "flow.yaml"
    flow.write_text(flow.read_text(encoding="utf-8").replace(
        "worker.md\n", "worker.md\n    gates:\n      - gate: length\n"
        "        max_lines: 9\n"), encoding="utf-8")
    if None in flags:
        odd = str(tmp_path / ODD)
        try:
            shutil.copytree(str(tmp_path / "flows"), odd)
        except (OSError, UnicodeError):
            pytest.skip("needs a disk that takes a name that is no UTF-8")
        flags = [named, odd]
        if named == "--flows":
            monkeypatch.setattr(sys, "argv", sys.argv[:3])
    monkeypatch.setattr(sys, "argv", sys.argv + flags)
    assert engine.main() == 1
    out = capsys.readouterr().out.strip()
    assert len(out.splitlines()) == 1 and out.startswith(named + " "), out
    assert not state.RUNS.exists() or not [
        p for p in state.RUNS.iterdir() if p.name != ".legs"]


@pytest.mark.parametrize("flag", ["--ranking", "--force-owner"])
def test_a_word_of_a_flag_that_records_nothing_may_hold_any_byte(
        tmp_path, monkeypatch, flag):
    from agentweft.runner import engine

    a_fake_flow(tmp_path, monkeypatch, flag, ODD)
    assert engine.main() == 0

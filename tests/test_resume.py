import datetime
import sys

import pytest

sys.path.insert(0, ".")
from agentweft import runner
from agentweft.runner import engine, resume, stops


def test_remaining_starts_at_the_failed_step():
    steps = ["planner.md", "worker.md", "merge.md", "reviewer.md"]
    assert runner.remaining(steps, "merge.md") == ["merge.md", "reviewer.md"]


def test_remaining_is_everything_when_the_step_is_unknown():
    steps = ["worker.md", "reviewer.md"]
    assert runner.remaining(steps, "gone.md") == steps


def test_last_failure_reads_the_journal(tmp_path, monkeypatch):
    j = tmp_path / "journal.md"
    j.write_text("2025-11-20 09:00  weekly digest  failed at merge.md  12s\n")
    monkeypatch.setattr(resume, "JOURNAL", j)
    assert resume.last_failure("weekly digest")[0] == "merge.md"


def test_a_journal_whose_last_line_a_full_disk_cut_still_reads(tmp_path,
                                                               monkeypatch):
    from agentweft.runner import result, spend, state

    run = "weekly-digest-2025-11-20-1"
    first = ("2025-11-20 09:00  weekly digest  failed at merge.md  12s  " + run
             + "  no answer  1 call, 5 tokens  it said nothing")
    j = tmp_path / "journal.md"
    j.write_bytes(
        (first + "\n2025-11-20 10:00  caf\u00e9").encode("utf-8")[:-1])
    monkeypatch.setattr(resume, "JOURNAL", j)
    monkeypatch.setattr(state, "RUNS", tmp_path)
    assert resume.last_failure("weekly digest")[0] == "merge.md"
    assert resume.stop_of(run).step == "merge.md"
    assert result.seconds_of([run]) == 12
    assert spend.report(tmp_path)[0] == first


def test_a_later_good_run_clears_the_failure(tmp_path, monkeypatch):
    j = tmp_path / "journal.md"
    j.write_text("2025-11-20 09:00  weekly digest  failed at merge.md  12s\n"
                 "2025-11-20 10:00  weekly digest  ok  40s  x.md\n")
    monkeypatch.setattr(resume, "JOURNAL", j)
    assert resume.last_failure("weekly digest") is None


def a_parked_journal(tmp_path, monkeypatch, step="reviewer.md",
                     run_id="demo-flow-2026-08-30-152241"):
    """park a run the way the engine parks one, and read it back the way the
    resume reads it, so the two halves are pinned against each other rather
    than against a line typed out by hand.
    """
    monkeypatch.chdir(tmp_path)
    engine.journal("demo flow", "parked at " + step, datetime.datetime.now(),
                   run=run_id, cause="parked", spend="1 call",
                   why="waiting for user")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")


def test_a_parked_run_reads_back_as_parked_and_not_as_a_failure(tmp_path,
                                                                monkeypatch):
    a_parked_journal(tmp_path, monkeypatch)
    stop = resume.last_stop("demo flow")
    assert stop.parked
    assert stop.step == "reviewer.md"
    # a park is not a failure, and must not answer the question asking for one
    assert resume.last_failure("demo flow") is None


def test_a_run_that_died_and_a_run_that_parked_are_told_apart(tmp_path,
                                                              monkeypatch):
    j = tmp_path / "journal.md"
    monkeypatch.setattr(resume, "JOURNAL", j)
    j.write_text("2026-08-30 15:22  demo flow  failed at worker.md  12s\n")
    assert resume.last_stop("demo flow").kind == "failed"
    assert not resume.last_stop("demo flow").parked
    j.write_text("2026-08-30 15:22  demo flow  parked at worker.md  12s  demo-1\n")
    assert resume.last_stop("demo flow").kind == "parked"
    assert resume.last_stop("demo flow").parked


def test_a_park_picks_up_after_the_step_and_a_failure_picks_up_at_it():
    # the parked step finished and passed its checks; the step that died left
    # nothing behind, so it is the one place the two answers differ
    steps = ["planner.md", "worker.md", "reviewer.md"]
    assert resume.after(steps, "worker.md") == ["reviewer.md"]
    assert resume.remaining(steps, "worker.md") == ["worker.md", "reviewer.md"]


def test_nothing_is_left_when_the_step_that_parked_was_the_last_one():
    assert resume.after(["planner.md", "reviewer.md"], "reviewer.md") == []


def test_after_is_everything_when_the_step_is_unknown():
    steps = ["worker.md", "reviewer.md"]
    assert resume.after(steps, "gone.md") == steps


def test_the_parked_line_keeps_the_run_id_for_the_person_reading_it(tmp_path,
                                                                    monkeypatch):
    """the step is what the resume arithmetic runs on. the run id is which
    folder to go and look in, and it rides in the column after the seconds
    rather than coming back as part of the Stop.
    """
    a_parked_journal(tmp_path, monkeypatch)
    line = (tmp_path / "runs" / "journal.md").read_text().strip()
    assert line.split("  ")[1] == "demo flow"
    assert line.split("  ")[2] == "parked at reviewer.md"
    assert line.split("  ")[4] == "demo-flow-2026-08-30-152241"


def test_the_run_to_pick_up_is_the_newest_one_of_that_flow(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ["demo-2026-08-29-1", "demo-2026-08-30-1", "other-2026-08-30-1"]:
        (tmp_path / "runs" / name).mkdir(parents=True)
    assert resume.runs_for("demo") == ["demo-2026-08-29-1", "demo-2026-08-30-1"]
    assert resume.runs_for("demo")[-1] == "demo-2026-08-30-1"


def test_what_the_parked_step_produced_is_read_back_as_utf8(tmp_path, monkeypatch):
    # a digest with one smart quote in it came back as a UnicodeDecodeError,
    # and only ever on resume
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "runs" / "demo-1"
    folder.mkdir(parents=True)
    smart = "it" + chr(8217) + "s fine"
    (folder / "reviewer.md").write_text(smart, encoding="utf-8")
    assert resume.step_output("demo-1", "reviewer.md") == smart


def test_a_flow_that_does_not_journal_does_not_pick_a_finished_run_back_up(
        tmp_path, monkeypatch, capsys):
    """it journals a stop and never the clean run after it; the run's own
    record says it finished, so a resume does not pick it back up at a step
    that had since gone through."""
    from agentweft.runner import prompts

    flow = tmp_path / "flows" / "quiet"
    flow.mkdir(parents=True)
    for step in ["worker.md", "reviewer.md"]:
        (flow / step).write_text("# step\n\ndo the thing.\n", encoding="utf-8")
    (flow / "instructions.md").write_text("two steps, both answer.\n",
                                          encoding="utf-8")
    (flow / "flow.yaml").write_text(
        "name: quiet\n"
        "steps:\n"
        "  - role: worker\n"
        "    prompt: worker.md\n"
        "  - role: reviewer\n"
        "    prompt: reviewer.md\n"
        "promises:\n"
        "  invariants:\n"
        "    - every line names a file\n"
        "timeout: 120\n"
        "journal: false\n"
        "provider:\n"
        "  provider: fake\n"
        '  reply: "VERDICT: ok\\n\\n- notes.md | changed | moved\\n"\n',
        encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    engine.journal("quiet", "failed at reviewer.md", datetime.datetime.now())
    monkeypatch.setattr(sys, "argv", ["run.py", "quiet", "--force",
                                      "--flows", "flows"])
    engine.main()
    capsys.readouterr()

    monkeypatch.setattr(sys, "argv", ["run.py", "quiet", "--force", "--flows",
                                      "flows", "--resume"])
    engine.main()
    said = capsys.readouterr().out
    assert "picking" not in said
    assert "finished. there is nothing to pick up" in said


def test_a_step_that_left_nothing_behind_reads_as_empty(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert resume.step_output("demo-1", "gone.md") == ""


def test_with_no_journal_there_is_no_stop_and_no_line_of_a_run(tmp_path,
                                                               monkeypatch):
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "journal.md")
    assert resume.last_stop("demo flow") is None
    assert resume.stop_of("demo-flow-2026-08-30-1") is None


def test_with_no_runs_folder_a_flow_has_no_runs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert resume.runs_for("demo") == []


def test_a_run_folder_named_by_hand_sorts_by_its_name_alone():
    assert resume.order_of("demo-by-hand") == ("demo-by-hand", 0)
    assert resume.order_of("demo-2026-08-30-1-3") == ("demo-2026-08-30-1", 3)


def a_journal_of(tmp_path, monkeypatch, *lines):
    j = tmp_path / "journal.md"
    j.write_text("".join(l + "\n" for l in lines), encoding="utf-8")
    monkeypatch.setattr(resume, "JOURNAL", j)
    monkeypatch.chdir(tmp_path)


STEPS = ["planner.md", "worker.md", "reviewer.md"]
RUN = "demo-flow-2026-08-30-1"


def test_a_run_from_before_manifests_resumes_after_a_park(tmp_path,
                                                          monkeypatch):
    a_journal_of(tmp_path, monkeypatch, "2026-08-30 15:22  demo flow  "
                 "parked at worker.md  12s  " + RUN + "  parked  1 call")
    assert resume.start_at(RUN, STEPS) == "reviewer.md"
    assert not resume.finished(RUN, None)


def test_a_run_from_before_manifests_that_parked_on_its_last_step_is_done(
        tmp_path, monkeypatch):
    a_journal_of(tmp_path, monkeypatch, "2026-08-30 15:22  demo flow  "
                 "parked at reviewer.md  12s  " + RUN + "  parked  1 call")
    assert resume.start_at(RUN, STEPS) is None


def test_a_run_from_before_manifests_resumes_at_a_step_that_failed(
        tmp_path, monkeypatch):
    a_journal_of(tmp_path, monkeypatch, "2026-08-30 15:22  demo flow  "
                 "failed at worker.md  12s  " + RUN)
    assert resume.start_at(RUN, STEPS) == "worker.md"


def test_a_run_from_before_manifests_runs_again_the_step_an_outage_parked(
        tmp_path, monkeypatch):
    a_journal_of(tmp_path, monkeypatch, "2026-08-30 15:22  demo flow  "
                 "parked at worker.md  12s  " + RUN + "  " + stops.OUTAGE +
                 "  1 call")
    assert resume.start_at(RUN, STEPS) == "worker.md"


def test_the_last_line_of_a_run_is_its_stop_and_other_runs_are_not_read(
        tmp_path, monkeypatch):
    a_journal_of(tmp_path, monkeypatch,
                 "2026-08-30 15:22  demo flow  failed at worker.md  12s  " +
                 RUN,
                 "2026-08-30 15:30  demo flow  ok  40s  " + RUN + "  x.md",
                 "2026-08-30 15:40  demo flow  failed at planner.md  3s  "
                 "demo-flow-2026-08-30-2")
    assert resume.stop_of(RUN).kind == "ok"
    assert resume.finished(RUN, None)
    assert resume.stop_of("demo-flow-2026-08-30-3") is None


def test_a_run_from_before_manifests_with_no_line_starts_at_its_first_missing_output(
        tmp_path, monkeypatch):
    a_journal_of(tmp_path, monkeypatch)
    folder = tmp_path / "runs" / RUN
    folder.mkdir(parents=True)
    assert not resume.finished(RUN, None)
    assert resume.start_at(RUN, STEPS) == "planner.md"
    (folder / "planner.md").write_text("plan\n", encoding="utf-8")
    assert resume.start_at(RUN, STEPS) == "worker.md"
    for step in STEPS:
        (folder / step).write_text("out\n", encoding="utf-8")
    assert resume.start_at(RUN, STEPS) is None


def test_a_run_file_cut_mid_letter_is_read_on_resume_not_a_traceback(
        tmp_path):
    import types
    from pathlib import Path

    from agentweft.runner import result, state, summary

    folder = Path(state.RUNS) / "f-2026-01-01-1"
    folder.mkdir(parents=True)
    (folder / "worker.md").write_bytes(b"done, caf\xc3")
    (folder / "workdir").write_bytes(str(tmp_path).encode("utf-8") + b"\xe2\x82")
    (folder / summary.FILE).write_bytes(b"# summary\r\n\r\nall caf\xc3")
    (folder / "steps.jsonl").write_text(
        '{"seq": 1, "step": "worker.md", "file": "worker.md"}\n',
        encoding="utf-8")
    assert resume.step_output(folder.name, "worker.md").startswith("done, caf")
    assert resume.workdir(folder.name).startswith(str(tmp_path))
    assert "all caf" in result.head_of(folder)
    flow = types.SimpleNamespace(steps=[], fm={})
    [ran] = summary._passes_in(folder, {}, flow)
    assert ran["step"] == "worker.md"


def test_a_continue_naming_a_run_whose_workdir_file_is_cut_says_so(tmp_path):
    import types
    from pathlib import Path

    from agentweft.runner import begin, state

    folder = Path(state.RUNS) / "f-2026-01-01-1"
    folder.mkdir(parents=True)
    (folder / "workdir").write_bytes(
        str(tmp_path / "other").encode("utf-8") + b"\xe2\x82")
    run = types.SimpleNamespace(workdir=str(tmp_path), start=None)
    assert begin.carried(folder.name, run, {}) == (
        None, folder.name + " did not work in " + str(tmp_path))


@pytest.mark.skipif(sys.platform == "win32",
                    reason="TZ sets the zone only on a POSIX libc")
def test_resume_with_no_id_takes_the_run_started_last_in_whichever_zone(
        tmp_path):
    import os
    import subprocess

    flow = tmp_path / "flows" / "f"
    flow.mkdir(parents=True)
    (flow / "flow.yaml").write_text(
        "name: f\nsteps:\n  - role: a\n    pause: user\n  - role: b\n"
        "provider:\n  provider: fake\n  reply: done\n", encoding="utf-8")
    for name in ("a.md", "b.md"):
        (flow / name).write_text("say it\n", encoding="utf-8")
    boot = tmp_path / "boot.py"
    boot.write_text(
        "import sys\nfrom pathlib import Path\n"
        "from agentweft.runner import state\n"
        "state.RUNS = Path('runs').resolve()\n"
        "from agentweft.runner.cli import entrypoint\n"
        "sys.exit(entrypoint())\n", encoding="utf-8")

    def said(zone, *flags):
        env = dict(os.environ, PYTHONPATH=os.getcwd(), TZ=zone)
        env.pop("AGENTWEFT_RUN_ID", None)
        got = subprocess.run(
            [sys.executable, str(boot), "f", "--force"] + list(flags),
            cwd=str(tmp_path), env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
        return got.stdout.decode("utf-8", "replace")

    def made():
        return set(p.parent.name for p in
                   (tmp_path / "runs").glob("*/manifest.json"))

    said("UTC0")
    first = made()
    # five hours behind: the later run's id has the earlier stamp
    said("WST5")
    [last] = made() - first
    assert "newest run of f: " + last in said("WST5", "--resume")


def test_runs_whose_records_say_no_start_keep_the_order_of_their_ids(
        tmp_path, monkeypatch):
    import json

    from agentweft.runner import state

    monkeypatch.setattr(state, "RUNS", tmp_path)
    ids = ["f-2026-08-29-9", "f-2026-08-29-090000", "f-2026-08-30-080000",
           "f-2026-08-30-080000-2", "f-2026-08-30-080000-10",
           "f-2026-99-30-080000"]
    for name in ids:
        (tmp_path / name).mkdir()
    (tmp_path / ids[2] / "manifest.json").write_text(json.dumps(
        {"run": ids[2], "steps": [], "began": "soon"}), encoding="utf-8")
    assert sorted(resume.runs_for("f")) == sorted(ids)
    assert [n for n in resume.runs_for("f") if n in ids[1:5]] == ids[1:5]

import sys

import pytest

sys.path.insert(0, ".")
from agentweft import runner
from agentweft.flow import spec
from agentweft.orchestrate import park
from agentweft.roles import resolver
from agentweft.runner import engine, prompts, summary

DONE = [("planner.md", 3), ("worker.md", 12)]


def a_handoff(left=None, command="agentweft demo --resume demo-1"):
    return park.lines("worker.md", "user", DONE,
                      ["reviewer.md"] if left is None else left, command)


def test_the_section_says_where_it_stopped_and_why():
    text = "\n".join(a_handoff())
    assert "waiting for    the operator" in text
    assert "stopped after  worker.md" in text
    # the whole reason the section exists: this is a stop, not a failure
    assert "nothing failed." in text


def test_it_lists_what_ran_and_what_is_left():
    text = "\n".join(a_handoff())
    assert "  planner.md      3s" in text
    assert "  worker.md       12s" in text
    assert "  reviewer.md" in text


def test_nothing_left_is_still_written_as_a_word():
    assert "  nothing" in "\n".join(a_handoff(left=[]))


def test_it_points_at_the_file_the_next_step_would_have_been_handed():
    assert "as worker.md." in "\n".join(a_handoff())


def test_a_question_after_the_run_changed_the_product_says_the_work_is_done():
    lines = park.lines("patcher.md", "user", DONE, ["reviewer.md"],
                       "agentweft demo --resume demo-1",
                       question="NEEDS: is test_old wrong?",
                       run_did=["calc.py"])
    text = "\n".join(lines)
    assert "instead of doing the work" not in text
    assert ("the run did the work, then patcher.md asked for a ruling: the"
            " place holds its change to calc.py.") in text


def test_a_question_with_no_product_change_still_says_it_asked_instead():
    lines = park.lines("patcher.md", "user", DONE, ["reviewer.md"],
                       "agentweft demo --resume demo-1",
                       question="NEEDS: is test_old wrong?", run_did=[])
    assert "patcher.md asked for a ruling instead of doing the work:" in lines


def test_the_last_thing_it_says_is_the_command_to_type():
    lines = a_handoff(command="agentweft demo --resume demo-1 --force")
    assert lines[-2] == "to carry on"
    assert lines[-1] == "  agentweft demo --resume demo-1 --force"


def test_the_handoff_lands_beside_the_step_outputs(tmp_path):
    lines = summary.build("demo-1", "demo flow", None, [], {"git": False},
                          [], "", stopped={"cause": "parked",
                                           "why": "waiting for user",
                                           "at": "worker.md"},
                          needs=a_handoff())
    path = summary.write(tmp_path / "demo-1", lines)
    assert path == tmp_path / "demo-1" / summary.FILE
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# demo flow demo-1: needs the operator: ruling at worker.md")
    assert "## needs the operator\nwaiting for    the operator\n" in text
    assert text.endswith("\n")


def test_the_command_carries_the_switches_the_run_was_started_with(monkeypatch):
    """it is printed to be typed, so a switch this run needs has to come along
    or the command in the handoff is one you have to fix before you can use it.
    """
    monkeypatch.setattr(sys, "argv",
                        ["run.py", "demo", "--force", "--flows", "tmp/flows"])
    assert engine.resume_command("demo", "demo-1") == \
        "agentweft demo --resume demo-1 --flows tmp/flows"
    monkeypatch.setattr(sys, "argv", ["run.py", "demo"])
    assert engine.resume_command("demo", "demo-1") == \
        "agentweft demo --resume demo-1"


def test_a_step_says_who_the_run_waits_for_once_it_is_done():
    fm = runner.config("summarise-and-check")
    by_role = resolver.resolve(fm.raw, runner.flow_path("summarise-and-check"))
    run = runner.Run("summarise-and-check", fm, by_role)
    run.fm = spec.load({"name": "x", "steps": [
        {"role": "worker"},
        {"role": "reviewer", "pause": "user"},
    ]})
    assert run.pause_for("reviewer.md") == "user"
    assert run.pause_for("worker.md") is None
    assert run.pause_for("gone.md") is None


def a_stubborn_reviewer(tmp_path, monkeypatch, name, after=()):
    """a worker that answers, a reviewer that says redo every time, and
    whatever steps come after it. run through main() the way it is typed."""
    flow = tmp_path / "flows" / name
    flow.mkdir(parents=True)
    body = ("name: " + name + "\n"
            "steps:\n"
            "  - role: worker\n"
            "    prompt: worker.md\n"
            "    provider:\n"
            "      provider: fake\n"
            '      reply: "- notes.md | changed\\n"\n'
            "  - role: reviewer\n"
            "    prompt: reviewer.md\n"
            "    provider:\n"
            "      provider: fake\n"
            '      reply: "VERDICT: redo\\n\\nstill wrong\\n"\n')
    for role in after:
        body = body + "  - role: " + role + "\n    prompt: " + role + ".md\n"
    (flow / "flow.yaml").write_text(body + "provider:\n  provider: fake\n",
                                    encoding="utf-8")
    (flow / "instructions.md").write_text("the " + name + " flow.\n",
                                          encoding="utf-8")
    for role in ("worker", "reviewer") + tuple(after):
        (flow / (role + ".md")).write_text("# " + role + "\n\ndo it.\n",
                                           encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(sys, "argv", ["run.py", name, "--force",
                                      "--flows", "flows"])
    engine.main()
    run_dir = sorted(p for p in (tmp_path / "runs").iterdir() if p.is_dir())[-1]
    journal = (tmp_path / "runs" / "journal.md").read_text().strip().split("\n")
    return run_dir, journal[-1]


def test_a_redo_past_the_cap_parks_instead_of_walking_on(tmp_path, monkeypatch):
    run_dir, line = a_stubborn_reviewer(tmp_path, monkeypatch, "stubborn",
                                        after=("merge",))
    assert line.split("  ")[2] == "parked at reviewer.md"
    assert "still asks for a redo" in line
    assert line.split("  ")[4] == run_dir.name
    assert not (run_dir / "merge.md").exists()
    handoff = (run_dir / summary.FILE).read_text(encoding="utf-8")
    assert "stopped after  reviewer.md" in handoff
    assert "nothing failed." not in handoff
    assert "redo" in handoff
    assert "reviewer.md sent the work back: still wrong" in handoff


def test_a_redo_past_the_cap_on_the_last_step_is_not_an_ok_run(tmp_path,
                                                               monkeypatch):
    run_dir, line = a_stubborn_reviewer(tmp_path, monkeypatch, "stubborn-last")
    assert line.split("  ")[2] == "parked at reviewer.md"
    assert (run_dir / summary.FILE).exists()


def needs_you(flow, path, tmp_path, monkeypatch, capsys):
    from test_golden import CASES, replay
    got = replay(flow, CASES[(flow, path)], tmp_path, monkeypatch, capsys)
    text = "\n".join(got["handoff"])
    return text.split("## needs the operator")[1].split("\n## ")[0]


def test_a_stop_on_a_rewritten_spec_line_says_the_step_did_the_work(
        tmp_path, monkeypatch, capsys):
    text = needs_you("build-feature", "spec-rewrite", tmp_path, monkeypatch,
                     capsys)
    assert "instead of doing the work" not in text
    assert "worker.md did the work, then the run stopped for a ruling: it" \
        " removed or rewrote spec lines the run started with." in text


def test_a_stop_on_a_changed_start_test_says_the_step_did_the_work(
        tmp_path, monkeypatch, capsys):
    text = needs_you("fix-with-test", "start-test-edited", tmp_path,
                     monkeypatch, capsys)
    assert "instead of doing the work" not in text
    assert "worker.md did the work, then the run stopped for a ruling: it" \
        " changed tests the run started with." in text


def test_a_question_asked_with_the_tree_unchanged_still_says_so(
        tmp_path, monkeypatch, capsys):
    text = needs_you("code-review", "ruling", tmp_path, monkeypatch, capsys)
    assert "worker.md asked for a ruling instead of doing the work:" in text


def test_a_long_step_s_name_and_its_seconds_are_told_apart():
    from agentweft.orchestrate import park

    name = "reviewer-of-the-api.md"
    done = [(name, 12), ("a.md", 3)]
    for lines in (park.lines("a.md", "user", done, [], "again"),
                  park.refused("a.md", "n.md:1", done),
                  park.no_change("a.md", "nothing to do", done)):
        ran = [line.split() for line in lines[lines.index("ran") + 1:][:2]]
        assert ran == [[name, "12s"], ["a.md", "3s"]]


@pytest.mark.parametrize("said, who", [
    ("true", "the operator"), ("[sam, kim]", "sam, kim"), ("7", "7")])
def test_a_pause_that_is_no_word_still_waits_for_someone(
        tmp_path, monkeypatch, said, who):
    flow = tmp_path / "flows" / "asks"
    flow.mkdir(parents=True)
    (flow / "flow.yaml").write_text(
        "name: asks\nsteps:\n  - {role: worker, pause: " + said + "}\n"
        "  - {role: next}\nprovider: {provider: fake, reply: done}\n",
        encoding="utf-8")
    for name in ("worker", "next"):
        (flow / (name + ".md")).write_text("do it\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(sys, "argv", ["run.py", "asks", "--force",
                                      "--flows", "flows"])
    engine.main()
    kept = next((tmp_path / "runs").glob("asks-*/handoff.md"))
    text = kept.read_text(encoding="utf-8")
    assert "waiting for    " + who in text.splitlines(), text
    journal = (tmp_path / "runs" / "journal.md").read_text(encoding="utf-8")
    assert "parked at worker.md" in journal

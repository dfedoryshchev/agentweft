"""the retro's kept edits are one `retro:` commit after the task's under
`commits: wip` or `squash`, or an unstaged set under `commits: none` with
runs/<id>/retro.patch, which undoes exactly them, and retro-edits.json. a
run that did not finish keeps none; every edit put back becomes the ticket
it would have been, and a resumed leg takes the kept ones as the runner's."""
import json
import subprocess
import sys

sys.path.insert(0, ".")
from agentweft.guardrails import factsguard, retrofence, snapshot
from agentweft.runner import retro, stops, upkeep
from test_commit_modes import (COUNT, COUNT_SAID, TESTER, WORKER,
                               WORKER_SAID, git, head)
from test_retro_changes import folders, run_build
from test_retro_edits_block import CITE, GAP, WHY, said
from test_retro_fence import (fixed_readme, recorded, renamed_place,
                              the_run)

NL = chr(10)
TASKS_README = recorded("README.md") + NL + "see TASK.md for the spec." + NL


def task_and_retro(tmp_path, monkeypatch, mode="", answer=None, writes=None):
    """the worker changes cli.py and the README's last line; the retro then
    changes the README's flag line."""
    place = renamed_place(tmp_path)
    does = {"worker.md": ({"logcount/cli.py": recorded("logcount/cli.py"),
                           "README.md": TASKS_README}, WORKER_SAID),
            "retro.md": (writes if writes is not None else {
                "README.md": TASKS_README.replace("--file", "--output")},
                answer or said(("README.md", WHY, GAP, CITE)))}
    code = run_build(tmp_path, monkeypatch, place,
                     WORKER + "retro: true" + NL + "retro_edits: on" + NL
                     + ("commits: " + mode + NL if mode else ""), does,
                     None, "--skip-tests", "a flag renamed, no test asked")
    return code, place


def handoff():
    return (folders()[-1] / "handoff.md").read_text(encoding="utf-8")


def test_under_none_the_patch_undoes_the_retro_and_keeps_the_tasks_change(
        tmp_path, monkeypatch):
    code, place = task_and_retro(tmp_path, monkeypatch)
    assert code == stops.EXIT_OK
    folder = folders()[-1]
    assert (place / "README.md").read_text(encoding="utf-8") \
        == TASKS_README.replace("--file", "--output")
    assert git(place, "diff", "--cached", "--name-only") == ""
    patch = folder / retrofence.PATCH
    subprocess.run(["git", "-C", str(place), "apply", "-R", str(patch)],
                   check=True, capture_output=True)
    assert (place / "README.md").read_text(encoding="utf-8") == TASKS_README
    [entry] = json.loads((folder / factsguard.EDITS_FILE).read_text(
        encoding="utf-8"))
    assert entry["path"] == "README.md" and entry["gate"] == "kept"
    assert (entry["why"], entry["gap"]) == (WHY, GAP)
    assert entry["sha256"] and entry["before"] != entry["sha256"]
    note = handoff()
    assert upkeep.CHANGES in note
    assert "- README.md (+1 -1): " + WHY + "; gap: " + GAP in note
    assert ("- undo: git apply -R runs/" + folder.name + "/"
            + retrofence.PATCH) in note


def test_under_wip_the_kept_edit_is_one_retro_commit_after_the_tasks(
        tmp_path, monkeypatch):
    place = None
    code, place = task_and_retro(tmp_path, monkeypatch, "wip")
    assert code == stops.EXIT_OK
    subject, body = git(place, "log", "-1", "--format=%s%n%b").split(NL, 1)
    assert subject == "retro: kept README.md current"
    assert "README.md: " + WHY + " (gap: " + GAP + ")" in body
    assert git(place, "diff-tree", "--no-commit-id", "--name-only", "-r",
               "HEAD").split() == ["README.md"]
    assert git(place, "log", "-2", "--format=%s").split(NL)[1] \
        == "wip(build): worker.md"
    assert git(place, "status", "--porcelain") == ""
    note = handoff()
    assert upkeep.COMMITTED in note
    assert "- undo: git revert " + head(place)[:12] in note
    last = json.loads((folders()[-1] / "steps.jsonl").read_text(
        encoding="utf-8").strip().split(NL)[-1])
    assert last["facts"]["commit"] == head(place)


def test_under_squash_the_retro_commit_comes_after_the_squashed_one(
        tmp_path, monkeypatch):
    code, place = task_and_retro(tmp_path, monkeypatch, "squash")
    assert code == stops.EXIT_OK
    subjects = git(place, "log", "-2", "--format=%s").split(NL)
    assert subjects[0] == "retro: kept README.md current"
    assert subjects[1].startswith("build")


def test_a_run_that_did_not_finish_keeps_no_edit(tmp_path, monkeypatch):
    from test_commit_modes import a_place

    place = a_place(tmp_path / "repo")
    (place / "README.md").write_text("# report" + NL, encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-qm", "docs")
    code = run_build(tmp_path, monkeypatch, place,
                     TESTER + WORKER + "retro: true" + NL, {
                         "tester.md": ({"tests/test_count.py": COUNT},
                                       COUNT_SAID),
                         "worker.md": ({}, ""),
                         "retro.md": ({"README.md": "# report, said" + NL},
                                      said(("README.md", WHY, GAP,
                                            'README.md:1 "# report"')))})
    assert code != stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") \
        == "# report" + NL
    last = json.loads((folders()[-1] / "steps.jsonl").read_text(
        encoding="utf-8").strip().split(NL)[-1])
    [entry] = last["facts"]["edits"]
    assert (entry["gate"], entry["why"]) == ("restored", retrofence.UNDONE)


def test_a_product_edit_put_back_becomes_the_ticket_it_would_have_been(
        tmp_path, monkeypatch):
    place = renamed_place(tmp_path)
    left = recorded("logcount/cli.py")
    line = "        argv = argv[:at] + argv[at + 2:]"
    assert line in left
    assert the_run(tmp_path, monkeypatch, place, {
        "logcount/cli.py": left.replace(line, "        del argv[at:at + 2]")},
        said(("logcount/cli.py", "two slices where one del does",
              "the reviewer read the flag, not the slice", CITE))) \
        == stops.EXIT_OK
    assert (place / "logcount" / "cli.py").read_text(encoding="utf-8") \
        == left
    [fact] = [f for f in factsguard.Store(place).read()
              if f.kind == "nice-to-do"]
    assert fact.scopes == ["logcount/cli.py"]
    assert fact.claim == ('replace "argv = argv[:at] + argv[at + 2:]" with'
                          ' "del argv[at:at + 2]"')
    note = handoff()
    assert ("- put back logcount/cli.py (+1 -1): "
            + retrofence.WHY[retrofence.PRODUCT] + "; ticket " + fact.id) \
        in note


def test_a_resumed_leg_takes_the_kept_edits_as_the_runners(tmp_path):
    folder = tmp_path / "run"
    folder.mkdir()
    (folder / factsguard.EDITS_FILE).write_text(json.dumps([
        {"path": "README.md", "gate": "kept", "sha256": "ab" * 32},
        {"path": "app.py", "gate": "restored", "sha256": "cd" * 32}]),
        encoding="utf-8")
    assert factsguard.applied_in([folder]) == {"README.md": "ab" * 32}


def test_the_patch_carries_an_instruction_files_text_as_proposed_only(
        tmp_path, monkeypatch):
    place = renamed_place(tmp_path)
    (place / "CLAUDE.md").write_text("notes" + NL, encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-qm", "notes")
    assert the_run(tmp_path, monkeypatch, place, {
        "README.md": fixed_readme(), "CLAUDE.md": "notes, more" + NL},
        said(("README.md", WHY, GAP, CITE),
             ("CLAUDE.md", WHY, GAP, CITE))) == stops.EXIT_OK
    patch = (folders()[-1] / retrofence.PATCH).read_text(encoding="utf-8")
    proposed, applied = patch.split("diff --git", 1)
    assert "# proposed, not applied: CLAUDE.md" in proposed
    assert "# +notes, more" in proposed
    assert "CLAUDE.md" not in applied
    assert (place / "CLAUDE.md").read_text(encoding="utf-8") == "notes" + NL
    subprocess.run(["git", "-C", str(place), "apply", "-R", "--check",
                    str(folders()[-1] / retrofence.PATCH)], check=True,
                   capture_output=True)

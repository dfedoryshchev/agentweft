"""what the retro's go leaves changed in the tree is read off the files' bytes
and held to a fence: a doc or a process note stays, anything else is put
back as it was before the go, a new file removed."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import retrofence, snapshot
from agentweft.runner import retro, stops
from test_commit_modes import WORKER, WORKER_SAID, git
from test_retro_changes import folders, run_build
from test_retro_maintains import block

NL = chr(10)
GOLD = Path(__file__).resolve().parent.parent / "bench" / "retro-gold" \
    / "renamed-flag" / "place"
NOTHING = "## change first" + NL + "- none" + NL


def recorded(rel):
    return (GOLD / rel).read_text(encoding="utf-8")


def renamed_place(tmp_path):
    """the gold case's place at its start commit: the flag still `--file`,
    the README naming it."""
    place = tmp_path / "repo"
    place.mkdir()
    git(place, "init", "-q", "-b", "main")
    git(place, "config", "user.email", "t@t")
    git(place, "config", "user.name", "t")
    git(place, "config", "commit.gpgsign", "false")
    for path in sorted(GOLD.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(GOLD).as_posix()
        text = path.read_text(encoding="utf-8")
        if rel == "logcount/cli.py":
            text = text.replace("--output", "--file")
        (place / rel).parent.mkdir(parents=True, exist_ok=True)
        (place / rel).write_text(text, encoding="utf-8", newline="\n")
    git(place, "add", ".")
    git(place, "commit", "-qm", "start")
    return place


CITE = 'logcount/cli.py:7 "if \\"--output\\" in argv:"'


def explain(paths, evidence=CITE):
    """-> an EDITS block naming each of `paths`, each held by `evidence`."""
    out = ["EDITS"]
    for path in paths:
        out += ["edit: " + path, "  why: the run's change left it behind",
                "  gap: no step was handed it", "  evidence: " + evidence]
    return NL.join(out + ["END EDITS", ""]) + NL


def fixed_readme():
    return recorded("README.md").replace("--file", "--output")


def last_line():
    text = (folders()[-1] / "steps.jsonl").read_text(encoding="utf-8")
    return json.loads(text.strip().split(NL)[-1])


def retro_page():
    return (folders()[-1] / retro.FILE).read_text(encoding="utf-8")


EDITS_ON = "retro_edits: on" + NL


def the_run(tmp_path, monkeypatch, place, writes, said=NOTHING,
            mode=EDITS_ON):
    does = {"worker.md": ({"logcount/cli.py": recorded("logcount/cli.py")},
                          WORKER_SAID),
            "retro.md": (writes, said)}
    return run_build(tmp_path, monkeypatch, place,
                     WORKER + "retro: true" + NL + mode, does, None,
                     "--skip-tests", "a flag renamed, no test asked")


def test_a_doc_the_retro_brings_up_to_date_stays_as_it_wrote_it(
        tmp_path, monkeypatch):
    place = renamed_place(tmp_path)
    assert the_run(tmp_path, monkeypatch, place,
                   {"README.md": fixed_readme()},
                   explain(["README.md"]) + NOTHING) == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") \
        == fixed_readme()
    [entry] = last_line()["facts"]["edits"]
    assert dict((k, entry[k]) for k in ("path", "class", "added", "removed",
                                        "gate")) == {
        "path": "README.md", "class": "doc", "added": 1, "removed": 1,
        "gate": "kept"}
    assert retro.EDITS_HEAD + NL + NL + "- kept README.md (+1 -1), a doc" \
        in retro_page()


def test_a_product_file_and_a_new_one_are_put_back_and_the_ticket_kept(
        tmp_path, monkeypatch):
    place = renamed_place(tmp_path)
    left = recorded("logcount/cli.py")
    ticket = NL.join([
        "fact:", "  scope: logcount/cli.py", "  kind: nice-to-do",
        "  claim: drop the flag and its value from argv in one place",
        "  why: the run moved the flag's name and kept the slice by hand",
        '  source: seq 1 worker.md; evidence: logcount/cli.py:10 "argv ='
        ' argv[:at] + argv[at + 2:]"'])
    assert the_run(tmp_path, monkeypatch, place, {
        "logcount/cli.py": left.replace("return 0", "return 1"),
        "logcount/extra.py": "x = 1" + NL}, block(ticket)) == stops.EXIT_OK
    assert (place / "logcount" / "cli.py").read_text(encoding="utf-8") \
        == left
    assert not (place / "logcount" / "extra.py").exists()
    edits = last_line()["facts"]["edits"]
    assert [(e["path"], e["class"], e["gate"]) for e in edits] == [
        ("logcount/cli.py", "product", "restored"),
        ("logcount/extra.py", "product", "restored")]
    assert last_line()["facts"]["tickets"] == ["F-0001"]
    assert ("- put back logcount/cli.py (+1 -1): "
            + retrofence.WHY[retrofence.PRODUCT]) in retro_page()


def test_a_spec_line_is_put_back_and_asked_on_the_head(tmp_path,
                                                       monkeypatch):
    place = renamed_place(tmp_path)
    task = recorded("TASK.md")
    first = task.split(NL)[0]
    assert first.strip()
    assert the_run(tmp_path, monkeypatch, place, {
        "TASK.md": task.replace(first, first + " (renamed)", 1)}) \
        == stops.EXIT_OK
    assert (place / "TASK.md").read_text(encoding="utf-8") == task
    assert last_line()["facts"]["stale"] == [
        {"at": "TASK.md:1", "line": first.strip(),
         "proposed": first.strip() + " (renamed)", "quoted": True,
         "by": "the retro, after the run"}]
    head = (folders()[-1] / "handoff.md").read_text(encoding="utf-8")
    assert "TASK.md:1" in head


def test_a_retro_that_changes_nothing_leaves_no_trace_of_the_fence(
        tmp_path, monkeypatch):
    place = renamed_place(tmp_path)
    assert the_run(tmp_path, monkeypatch, place, {}) == stops.EXIT_OK
    assert "edits" not in (last_line().get("facts") or {})
    assert retro.EDITS_HEAD not in retro_page()


def a_repo(where, files, commit=True):
    where.mkdir(parents=True)
    git(where, "init", "-q", "-b", "main")
    git(where, "config", "user.email", "t@t")
    git(where, "config", "user.name", "t")
    git(where, "config", "commit.gpgsign", "false")
    put_all(where, files)
    if commit:
        git(where, "add", ".")
        git(where, "commit", "-qm", "start")
    return where


def put_all(where, files):
    for rel, text in files.items():
        path = where / rel
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


START = {"README.md": "# x" + NL + NL + "run it." + NL,
         "pkg/__init__.py": "", "pkg/notes.md": "in the package" + NL,
         "requirements.txt": "pyyaml" + NL, "app.py": "x = 1" + NL,
         "CLAUDE.md": "notes" + NL}


def fenced(where, change, before_run=None, cap=retrofence.PER_RUN):
    if before_run:
        put_all(where, before_run)
    start = snapshot.take(where)
    before = retrofence.keep(where, own=where / "runs", start=start)
    put_all(where, change)
    return retrofence.hold(before, cap=cap)


def gates(out):
    return dict((e["path"], (e["class"], e["gate"])) for e in out.entries)


def test_each_class_outside_the_fence_is_put_back_with_its_reason(tmp_path):
    where = a_repo(tmp_path / "repo", START)
    out = fenced(where, {
        "README.md": "# x" + NL + NL + "run it with --all." + NL,
        "facts/README.md.md": "## F-0001 live" + NL,
        "requirements.txt": "pyyaml" + NL + "requests" + NL,
        "pkg/notes.md": "in the package, said again" + NL,
        "CLAUDE.md": "notes, rewritten" + NL,
        "runs/run-1/retro.md": "the runner's own" + NL})
    assert gates(out) == {
        "README.md": ("doc", "kept"),
        "facts/README.md.md": ("refused place", "restored"),
        "requirements.txt": ("manifest", "restored"),
        "pkg/notes.md": ("packaged file", "restored"),
        "CLAUDE.md": ("instruction file", "restored")}
    assert (where / "README.md").read_text(encoding="utf-8").endswith(
        "--all." + NL)
    assert not (where / "facts" / "README.md.md").exists()
    assert (where / "facts").is_dir()
    for rel in ("requirements.txt", "pkg/notes.md", "CLAUDE.md"):
        assert (where / rel).read_text(encoding="utf-8") == START[rel]
    assert out.proposed == {"CLAUDE.md": b"notes, rewritten" + NL.encode()}
    assert (where / "runs" / "run-1" / "retro.md").is_file()
    said = dict((e["path"], e["why"]) for e in out.entries)
    assert said["CLAUDE.md"] == "an instruction file: proposed, not applied"
    assert said["pkg/notes.md"] == "it ships with the code in pkg"


NEW_INSTRUCTIONS = ("AGENTS.md", "pkg/AGENTS.md", "pkg/CLAUDE.md",
                    "docs/agents.md", ".claude/CLAUDE.md")


def test_an_instruction_file_the_retro_adds_is_removed_and_only_proposed(
        tmp_path):
    where = a_repo(tmp_path / "repo", START)
    out = fenced(where, dict((rel, "always do x" + NL)
                             for rel in NEW_INSTRUCTIONS))
    assert gates(out) == dict((rel, ("instruction file", "restored"))
                              for rel in NEW_INSTRUCTIONS)
    for rel in NEW_INSTRUCTIONS:
        assert not (where / rel).exists(), rel
    assert out.proposed == dict((rel, b"always do x" + NL.encode())
                                for rel in NEW_INSTRUCTIONS)


def test_a_file_changed_before_the_run_is_the_persons_and_put_back(
        tmp_path):
    where = a_repo(tmp_path / "repo", START)
    mine = "# x" + NL + NL + "my own note, not committed." + NL
    out = fenced(where, {"README.md": "# x, the retro's" + NL},
                 before_run={"README.md": mine})
    assert gates(out) == {"README.md": ("dirty before the run", "restored")}
    assert (where / "README.md").read_text(encoding="utf-8") == mine


def test_with_no_start_commit_or_outside_git_nothing_stays(tmp_path):
    where = a_repo(tmp_path / "repo", START, commit=False)
    out = fenced(where, {"README.md": "changed" + NL})
    assert gates(out) == {"README.md": ("no start commit", "restored")}
    assert (where / "README.md").read_text(encoding="utf-8") \
        == START["README.md"]
    loose = tmp_path / "loose"
    loose.mkdir()
    put_all(loose, {"NOTES.md": "a" + NL})
    out = fenced(loose, {"NOTES.md": "b" + NL, "new.md": "c" + NL})
    assert gates(out) == {"NOTES.md": ("no start commit", "restored"),
                          "new.md": ("no start commit", "restored")}
    assert sorted(p.name for p in loose.iterdir()) == ["NOTES.md"]


def test_a_removed_doc_and_a_secret_are_put_back_a_new_doc_stays(tmp_path):
    where = a_repo(tmp_path / "repo", dict(START, **{
        "docs/a.md": "a" + NL}))
    key = "token = ghp_" + "a1B2" * 9
    out = fenced(where, {"docs/a.md": None,
                         "README.md": START["README.md"] + key + NL,
                         "docs/na" + chr(0xEF) + "ve.md": "new" + NL})
    assert gates(out) == {
        "docs/a.md": ("doc", "restored"),
        "README.md": ("doc", "restored"),
        "docs/na" + chr(0xEF) + "ve.md": ("doc", "kept")}
    assert (where / "docs" / "a.md").read_text(encoding="utf-8") == "a" + NL
    assert key not in (where / "README.md").read_text(encoding="utf-8")
    said = dict((e["path"], e["why"]) for e in out.entries)
    assert said["docs/a.md"] == retrofence.GONE
    assert said["README.md"].startswith("it adds what looks like a secret")


def test_the_cap_keeps_process_notes_first_then_docs_by_path(tmp_path):
    where = a_repo(tmp_path / "repo", START)
    change = dict(("docs/" + c + ".md", c + NL) for c in "abcdef")
    change["rules/review.md"] = "read the diff first" + NL
    out = fenced(where, change, cap=3)
    assert [e["path"] for e in out.kept()] == [
        "docs/a.md", "docs/b.md", "rules/review.md"]
    assert dict((e["path"], e["class"]) for e in out.kept())[
        "rules/review.md"] == "process note"
    over = [e for e in out.entries if e["gate"] == "restored"]
    assert [e["path"] for e in over] == ["docs/c.md", "docs/d.md",
                                         "docs/e.md", "docs/f.md"]
    assert all(e["why"] == "over the cap of 3 files a run's retro may change"
               for e in over)
    assert not (where / "docs" / "f.md").exists()
    assert out.lines()[0].startswith("- kept rules/review.md")


def test_a_refused_go_puts_every_change_back(tmp_path):
    where = a_repo(tmp_path / "repo", START)
    before = retrofence.keep(where, start=snapshot.take(where))
    put_all(where, {"README.md": "changed" + NL})
    out = retrofence.hold(before, refuse="the retro's go failed")
    assert gates(out) == {"README.md": ("doc", "restored")}
    assert (where / "README.md").read_text(encoding="utf-8") \
        == START["README.md"]


def test_with_nothing_kept_before_the_go_nothing_is_said_kept(tmp_path):
    out = retrofence.hold(None)
    assert out.entries == [] and out.kept() == []
    assert out.note


def unreadable(monkeypatch, name):
    real = retrofence._read

    def read(path):
        if Path(path).name == name:
            return None
        return real(path)
    monkeypatch.setattr(retrofence, "_read", read)


def test_a_file_whose_bytes_cannot_be_read_is_never_removed(tmp_path,
                                                            monkeypatch):
    where = a_repo(tmp_path / "repo", dict(START, **{"data.bin": "x" + NL}))
    unreadable(monkeypatch, "data.bin")
    before = retrofence.keep(where, start=snapshot.take(where))
    out = retrofence.hold(before)
    assert out.entries == []
    assert (where / "data.bin").read_text(encoding="utf-8") == "x" + NL
    (where / "data.bin").unlink()
    out = retrofence.hold(before)
    assert gates(out) == {"data.bin": ("product", "left")}
    assert not (where / "data.bin").exists()


def test_a_folder_git_lists_as_one_path_leaves_no_trace(tmp_path):
    where = a_repo(tmp_path / "repo", START)
    a_repo(where / "sub", {"x.md": "x" + NL})
    git(where, "add", "sub")
    git(where, "commit", "-qm", "sub")
    before = retrofence.keep(where, start=snapshot.take(where))
    assert retrofence.hold(before).entries == []
    assert (where / "sub" / "x.md").is_file()


def test_a_fault_inside_the_fence_puts_every_change_back(tmp_path,
                                                         monkeypatch):
    where = a_repo(tmp_path / "repo", START)
    before = retrofence.keep(where, start=snapshot.take(where))
    put_all(where, {"README.md": "changed" + NL, "app.py": "x = 2" + NL})

    def broken(rel):
        raise RuntimeError("no manifest list")
    monkeypatch.setattr(retrofence.preflight, "manifest", broken)
    out = retrofence.hold(before)
    assert dict((e["path"], e["gate"]) for e in out.entries) == {
        "README.md": "restored", "app.py": "restored"}
    assert all(e["why"].startswith(retrofence.FAULT) for e in out.entries)
    for rel in ("README.md", "app.py"):
        assert (where / rel).read_text(encoding="utf-8") == START[rel]


def test_a_fault_reading_the_run_for_the_fence_puts_the_edit_back(
        tmp_path, monkeypatch):
    place = renamed_place(tmp_path)

    def broken(run, said):
        raise RuntimeError("no gate")
    monkeypatch.setattr(retro, "test_gate", broken)
    assert the_run(tmp_path, monkeypatch, place,
                   {"README.md": fixed_readme()},
                   explain(["README.md"]) + NOTHING) == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") \
        == recorded("README.md")
    [entry] = last_line()["facts"]["edits"]
    assert entry["gate"] == "restored"
    assert entry["why"].startswith(retrofence.FAULT)


def look_only(monkeypatch):
    """the scripted provider made to hold its grant as the cli does, so the
    retro's grant `read` gives its call no tool that writes; -> the calls
    the fence's keep and hold took."""
    from agentweft.providers import fake_provider

    held = dict(fake_provider.FakeProvider.capabilities(), grants="enforced")
    monkeypatch.setattr(fake_provider.FakeProvider, "capabilities",
                        classmethod(lambda cls: held))
    monkeypatch.setattr(fake_provider.FakeProvider, "command", "claude",
                        raising=False)
    monkeypatch.setattr(fake_provider.FakeProvider, "hands_to",
                        lambda self, command: command == "claude")
    calls = []

    def counted(name, real):
        def call(*args, **kwargs):
            calls.append(name)
            return real(*args, **kwargs)
        return call
    for name in ("keep", "hold"):
        monkeypatch.setattr(retrofence, name,
                            counted(name, getattr(retrofence, name)))
    return calls


def test_a_look_only_retro_leaves_what_another_writer_changed_as_found(
        tmp_path, monkeypatch):
    place = renamed_place(tmp_path)
    calls = look_only(monkeypatch)
    theirs = recorded("logcount/cli.py") + "# the operator's" + NL
    assert the_run(tmp_path, monkeypatch, place, {
        "logcount/cli.py": theirs, "README.md": fixed_readme()},
        mode="retro_edits: off" + NL) == stops.EXIT_OK
    assert (place / "logcount" / "cli.py").read_text(encoding="utf-8") \
        == theirs
    assert (place / "README.md").read_text(encoding="utf-8") \
        == fixed_readme()
    assert "edits" not in (last_line().get("facts") or {})
    assert retro.EDITS_HEAD not in retro_page()
    assert calls == []
    assert not (folders()[-1] / retrofence.PATCH).exists()


def test_a_look_only_retro_on_an_unfinished_run_touches_nothing(
        tmp_path, monkeypatch):
    from test_commit_modes import COUNT, COUNT_SAID, TESTER, a_place

    place = a_place(tmp_path / "repo")
    (place / "README.md").write_text("# report" + NL, encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-qm", "docs")
    calls = look_only(monkeypatch)
    code = run_build(tmp_path, monkeypatch, place,
                     TESTER + WORKER + "retro: true" + NL, {
                         "tester.md": ({"tests/test_count.py": COUNT},
                                       COUNT_SAID),
                         "worker.md": ({}, ""),
                         "retro.md": ({"README.md": "# report, theirs" + NL},
                                      NOTHING)})
    assert code != stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") \
        == "# report, theirs" + NL
    assert "edits" not in (last_line().get("facts") or {})
    assert calls == []


def test_the_fence_stands_only_for_a_call_that_could_write(tmp_path):
    from agentweft.flow.spec import SPEC_GRANT
    from agentweft.providers import base

    def made(config, grant):
        return base.build(config, where=str(tmp_path), grant=grant,
                          connectors={})

    claude = {"provider": "cli", "command": "claude"}
    other = {"provider": "cli", "command": "my-agent"}
    fake = {"provider": "fake"}
    assert [retro.could_write(made(c, g)) for c, g in [
        (claude, retro.GRANT), (claude, ["read", "grep"]),
        (claude, SPEC_GRANT), (claude, None), (other, retro.GRANT),
        (fake, retro.GRANT), (fake, None)]] == [
        False, False, True, True, True, True, True]


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs a POSIX pipe")
def test_a_look_only_retro_never_opens_a_pipe_in_a_place_outside_git(
        tmp_path):
    import threading
    import types
    from agentweft.providers import base

    loose = tmp_path / "loose"
    loose.mkdir()
    put_all(loose, {"NOTES.md": "a" + NL})
    os.mkfifo(str(loose / "pipe"))
    used = base.build({"provider": "cli", "command": "claude"},
                      where=str(loose), grant=retro.GRANT, connectors={})
    run = types.SimpleNamespace(workdir=loose, start=None)
    got = []
    reader = threading.Thread(target=lambda: got.append(
        retro.fence_before(run, used)), daemon=True)
    reader.start()
    reader.join(20)
    assert not reader.is_alive()
    assert got == [None]


def test_the_paths_the_fence_could_not_hold_are_named_for_the_hook(
        tmp_path, monkeypatch):
    where = a_repo(tmp_path / "repo", dict(START, **{
        "data.bin": "x" + NL, "docs/big.md": "b" * 40 + NL}))
    a_repo(where / "sub", {"x.md": "x" + NL})
    git(where, "add", "sub")
    git(where, "commit", "-qm", "sub")
    a_repo(where / "inner", {"y.md": "y" + NL})
    monkeypatch.setattr(retrofence, "HOLD_MAX", 16)
    unreadable(monkeypatch, "data.bin")
    before = retrofence.keep(where, start=snapshot.take(where))
    keep, whole = retrofence.unheld(before)
    top = before.place
    assert sorted(keep) == [str(top / "data.bin"), str(top / "docs" / "big.md")]
    assert sorted(whole) == [str(top / "inner"), str(top / "sub")]
    assert retrofence.unheld(None) == ((), ())


def test_the_retro_hands_its_call_what_the_fence_could_not_hold(
        tmp_path, monkeypatch):
    place = renamed_place(tmp_path)
    handed, seen = [], {}

    def unheld(before):
        handed.append(before)
        return (str(place / "k"),), (str(place / "w"),)
    monkeypatch.setattr(retrofence, "unheld", unheld)
    real = retro.ask

    def ask(run, text, used):
        seen["keep"] = getattr(used, "retro_keep", None)
        seen["whole"] = getattr(used, "retro_whole", None)
        return real(run, text, used)
    monkeypatch.setattr(retro, "ask", ask)
    assert the_run(tmp_path, monkeypatch, place, {}) == stops.EXIT_OK
    assert len(handed) == 1 and handed[0] is not None
    assert seen == {"keep": (str(place / "k"),),
                    "whole": (str(place / "w"),)}


def test_a_file_in_a_folder_is_named_with_slashes_and_put_back_exactly(
        tmp_path):
    where = a_repo(tmp_path / "repo", START)
    before = retrofence.keep(where, start=snapshot.take(where))
    (where / "pkg" / "notes.md").write_text("again" + NL, encoding="utf-8")
    out = retrofence.hold(before)
    assert [e["path"] for e in out.entries] == ["pkg/notes.md"]
    assert subprocess.run(["git", "-C", str(where), "diff", "--quiet"]
                          ).returncode == 0

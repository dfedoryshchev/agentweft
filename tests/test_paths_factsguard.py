"""the error paths of the facts guard: evidence that is empty, left open or
cites lines that are not there, a store or a ledger file that is gone, a
folder where a file was, a lock that cannot be opened, a store whose facts/
is a link, and a fact the retro is asked to move that is not on record.
each is refused or read as nothing, and nothing is written."""
import base64
import json
import os
import shutil
import sys
import threading
import time

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import factsguard
from agentweft.orchestrate import facts
from conftest import link_file, link_folder

NL = chr(10)
CODE = NL.join(["import os", "", "def parse(line):", "    if not line:",
                "        raise ValueError('empty')", "    return line.split()",
                ""])
TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"


def put(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def entry(id, scope, claim, status="live", kind="why"):
    return ("## " + id + " " + status + NL + "scope: " + scope + NL
            + "kind: " + kind + NL + "claim: " + claim + NL
            + "why: the caller counts on it" + NL)


def proposal(**given):
    fields = {"scope": ["pkg/a.py"], "kind": "why", "label": "none",
              "claim": "parse raises on an empty line, never returns []",
              "why": "the caller counts on the raise for its one error line",
              "source": 'seq 2 worker.md; evidence: pkg/a.py:5 "raise'
                        ' ValueError"',
              "anchor": "pkg/a.py:3-6"}
    fields.update(given)
    return factsguard.Proposal(fields)


def a_store(root, **kwargs):
    put(root, "pkg/a.py", CODE)
    return factsguard.Store(root, **kwargs), factsguard.Record(root)


def a_kept_store(root, **kwargs):
    """-> a store that holds one live fact, F-0001 on pkg/a.py."""
    put(root, "pkg/a.py", CODE)
    put(root, "facts/pkg/a.py.md", entry("F-0001", "pkg/a.py",
                                         "parse raises on an empty line"))
    return factsguard.Store(root, **kwargs), factsguard.Record(root)


def store_bytes(root):
    base = root / "facts"
    if not base.is_dir():
        return {}
    return dict((p.relative_to(root).as_posix(), p.read_bytes())
                for p in sorted(base.rglob("*")) if p.is_file())


def files_in(folder):
    return dict((p.relative_to(folder).as_posix(), p.read_bytes())
                for p in sorted(folder.rglob("*")) if p.is_file())


def test_an_evidence_quote_with_nothing_in_it_is_refused_as_quoting_nothing(
        tmp_path):
    store, record = a_store(tmp_path)
    fact, why = store.add(proposal(
        source='seq 2 worker.md; evidence: pkg/a.py:5 ""'), record)
    assert fact is None
    assert why == "the evidence does not hold: pkg/a.py:5 quotes nothing"
    assert not (tmp_path / "facts").exists()


def test_an_evidence_quote_left_open_past_an_escaped_quote_is_no_evidence(
        tmp_path):
    store, record = a_store(tmp_path)
    fact, why = store.add(proposal(
        source='seq 2 worker.md; evidence: pkg/a.py:5 "raise \\"empty and'
               ' then some'), record)
    assert fact is None
    assert why == ("the evidence does not hold: it names no quote, command"
                   " or decisions.md stamp the runner can check")
    assert not (tmp_path / "facts").exists()


def test_a_pipe_in_a_source_whose_quote_is_left_open_is_refused(tmp_path):
    store, record = a_store(tmp_path)
    fact, why = store.add(proposal(
        source='seq 2 worker.md; evidence: pkg/a.py:5 "raise | ValueError'),
        record)
    assert fact is None
    assert why == "source holds a |, which no taught format carries"
    assert not (tmp_path / "facts").exists()


def test_a_glob_scope_under_a_folder_that_is_not_there_is_not_in_the_place(
        tmp_path):
    store, record = a_store(tmp_path)
    fact, why = store.add(proposal(scope=["gone/*.py"], anchor=""), record)
    assert fact is None
    assert why == "the scope gone/*.py is not in the place"


@pytest.mark.parametrize("given, said", [
    ({"kind": "rumour"}, "kind rumour is not one of "
     + ", ".join(facts.KINDS)),
    ({"kind": ""}, "kind (none) is not one of " + ", ".join(facts.KINDS)),
    ({"label": "urgent"}, "label urgent is not one of "
     + ", ".join(facts.LABELS + ("none",))),
    ({"scope": []}, "it names no scope"),
    ({"anchor": "the parse function"},
     "the anchor the is not lines of the file"),
])
def test_a_proposal_with_a_field_the_runner_cannot_read_is_refused(
        tmp_path, given, said):
    store, record = a_store(tmp_path)
    fact, why = store.add(proposal(**given), record)
    assert (fact, why) == (None, said)
    assert store.refused[-1][1] == said
    assert not (tmp_path / "facts").exists()


def test_cited_lines_of_another_file_or_past_its_end_are_none(tmp_path):
    put(tmp_path, "pkg/a.py", CODE)
    put(tmp_path, "pkg/b.py", CODE)
    on_b = 'evidence: pkg/b.py:5 "raise ValueError"'
    past = 'evidence: pkg/a.py:50-52 "raise ValueError"'
    assert factsguard.cited_lines(tmp_path, on_b, "pkg/a.py") is None
    assert factsguard.cited_lines(tmp_path, past, "pkg/a.py") is None
    assert factsguard.cited_lines(tmp_path, "evidence: pytest exit 0",
                                  "pkg/a.py") is None
    assert factsguard.evidence_lines("evidence: pytest exit 0") == ""
    assert factsguard.cited_lines(
        tmp_path, 'evidence: pkg/a.py:5 "raise"', "pkg/a.py") \
        == ("        raise ValueError('empty')",)


def test_a_cited_file_that_cannot_be_read_is_never_taken_as_moved(
        tmp_path, monkeypatch):
    put(tmp_path, "pkg/a.py", CODE)
    block = ("        raise ValueError('empty')",)
    assert factsguard.still_there(tmp_path, "pkg/a.py", block) is True

    def refused(path):
        raise PermissionError(13, "Permission denied", str(path))
    monkeypatch.setattr(facts, "text_lines", refused)
    source = 'evidence: pkg/a.py:5 "raise"'
    assert factsguard.cited_lines(tmp_path, source, "pkg/a.py") is None
    assert factsguard.still_there(tmp_path, "pkg/a.py", block) is True
    assert factsguard.file_text(tmp_path, "pkg/a.py") is None
    assert factsguard.tests_grew("tests/test_a.py", None, "x") \
        == (False, False)


def test_a_store_file_the_ledger_says_another_run_removed_is_not_put_back(
        tmp_path):
    own = tmp_path / "own"
    root = tmp_path / "place"
    store, _ = a_kept_store(root, own=own)
    store.wrote(["facts/pkg/a.py.md"])
    time.sleep(0.01)
    (root / "facts" / "pkg" / "a.py.md").unlink()
    other = factsguard.Ledger(own, root)
    other.record(root, ["facts/pkg/a.py.md"])
    said = other.read()["facts/pkg/a.py.md"]
    assert said["bytes"] is None
    assert "facts/pkg/a.py.md" not in store.expected()
    assert store.check("worker.md") == ""
    assert not (root / "facts" / "pkg" / "a.py.md").exists()


def test_a_ledger_entry_whose_bytes_do_not_decode_is_not_taken_as_written(
        tmp_path):
    own = tmp_path / "own"
    root = tmp_path / "place"
    store, _ = a_kept_store(root, own=own)
    store.wrote(["facts/pkg/a.py.md"])
    kept = store.data["facts/pkg/a.py.md"]
    time.sleep(0.01)
    ledger = factsguard.Ledger(own, root)
    data = ledger.read()
    data["facts/pkg/a.py.md"] = {"at": time.time(), "bytes": "not base64!"}
    ledger.path.write_text(json.dumps(data), encoding="utf-8")
    assert store.expected()["facts/pkg/a.py.md"] == kept
    put(root, "facts/pkg/a.py.md", entry("F-0001", "pkg/a.py", "may sort"))
    said = store.check("worker.md")
    assert "facts/pkg/a.py.md was changed by worker.md" in said
    assert (root / "facts" / "pkg" / "a.py.md").read_bytes() == kept
    assert base64.b64encode(kept)


def test_a_ledger_lock_that_cannot_be_opened_lets_the_write_go_on_alone(
        tmp_path):
    own = tmp_path / "own"
    ledger = factsguard.Ledger(own, tmp_path / "place")
    ledger.gate.mkdir(parents=True)
    assert factsguard.take(ledger.gate, wait=0.1) is None
    done = []

    def nested():
        with ledger.held():
            with ledger.held():
                done.append(True)
    worker = threading.Thread(target=nested, daemon=True)
    worker.start()
    worker.join(10)
    assert done == [True]
    assert ledger.gate.is_dir()


@pytest.mark.parametrize("code, waits", [
    ("ENOLCK", False), ("EOPNOTSUPP", False), ("EINVAL", False),
    ("EACCES", True), ("EAGAIN", True), ("EDEADLK", True)])
def test_only_a_lock_someone_holds_is_waited_for(tmp_path, monkeypatch, code,
                                                 waits):
    """a network share can know no lock at all, and says so at once."""
    import errno

    from agentweft.runner import door

    asked = []

    def refused(*a):
        asked.append(a)
        raise OSError(getattr(errno, code), "refused")

    locks = __import__("msvcrt" if os.name == "nt" else "fcntl")
    monkeypatch.setattr(locks, "locking" if os.name == "nt" else "flock",
                        refused)
    assert factsguard.take(tmp_path / "gate", wait=0.3) is None
    assert (len(asked) > 1) is waits
    if not waits:
        begun = time.monotonic()
        assert door.took(tmp_path / "f-1.settling") is True
        assert time.monotonic() - begun < 5


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs a POSIX pipe")
def test_a_pipe_a_step_leaves_under_facts_is_never_opened(tmp_path):
    store, _ = a_kept_store(tmp_path)
    os.mkfifo(str(tmp_path / "facts" / "pkg" / "pipe.md"))
    said = []
    worker = threading.Thread(target=lambda: said.append(
        store.check("worker.md")), daemon=True)
    worker.start()
    worker.join(10)
    assert not worker.is_alive(), "the check opened the pipe"
    assert said == [""]
    assert "facts/pkg/pipe.md" not in store.now()


def test_a_store_file_gone_when_the_runner_notes_its_write_is_not_kept(
        tmp_path):
    store, _ = a_kept_store(tmp_path)
    (tmp_path / "facts" / "pkg" / "a.py.md").unlink()
    store.wrote(["facts/pkg/a.py.md"])
    assert "facts/pkg/a.py.md" not in store.data
    assert store.touched == ["facts/pkg/a.py.md"]


def test_an_index_is_never_written_through_a_facts_folder_that_is_a_link(
        tmp_path):
    root = tmp_path / "place"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    store, record = a_store(root)
    link_folder(root / "facts", elsewhere)
    store.index()
    assert list(elsewhere.iterdir()) == []
    assert store.propose(["- a guard"]) == store.astray()
    assert list(elsewhere.iterdir()) == []


def test_a_put_outside_facts_is_refused_and_writes_nothing(tmp_path):
    store, _ = a_kept_store(tmp_path)
    fact = facts.Fact("F-0002", facts.LIVE, [("scope", "pkg/a.py")])
    with pytest.raises(ValueError, match="is not a file under facts/"):
        store.put(fact, "../escaped.md")
    assert not (tmp_path / "escaped.md").exists()


def test_a_change_to_a_fact_not_on_record_writes_nothing(tmp_path):
    store, _ = a_kept_store(tmp_path)
    put(store.root, "facts/pkg/b.py.md",
        entry("F-0002", "pkg/b.py", "b keeps its order"))
    was = store_bytes(tmp_path)
    called = []
    assert store.change("F-0009", called.append) is None
    assert called == []
    assert store_bytes(tmp_path) == was
    assert store.held("F-0009") is None


def test_a_change_or_a_count_on_an_astray_store_writes_nothing(tmp_path):
    root = tmp_path / "place"
    elsewhere = tmp_path / "elsewhere"
    store, _ = a_kept_store(root)
    [fact] = store.read()
    shutil.move(str(root / "facts"), str(elsewhere))
    link_folder(root / "facts", elsewhere)
    was = files_in(elsewhere)
    assert store.astray()
    assert store.change("F-0001", lambda f: f.put("claim", "moved")) is None
    store.count(fact, "honoured")
    assert files_in(elsewhere) == was


@pytest.mark.parametrize("fact_id, said, evidence, refused", [
    ("F-0001", "pkg/a.py:3-6", 'pkg/a.py:5 "' + TOKEN + '"',
     "it looks like a secret: a token in evidence"),
    ("F-0009", "pkg/a.py:3-6", 'pkg/a.py:5 "raise ValueError"',
     "F-0009 is not a live or stale fact"),
    ("F-0001", "", 'pkg/a.py:5 "raise ValueError"',
     "the anchor (none) is not lines of the file"),
    ("F-0001", "pkg/a.py:30-40", 'pkg/a.py:5 "raise ValueError"',
     "the anchor pkg/a.py:30-40 is not lines of the file"),
])
def test_a_reanchor_the_runner_cannot_hold_is_refused_and_writes_nothing(
        tmp_path, fact_id, said, evidence, refused):
    store, record = a_kept_store(tmp_path)
    was = store_bytes(tmp_path)
    assert store.reanchor(fact_id, said, evidence, record) == refused
    assert store_bytes(tmp_path) == was


@pytest.mark.parametrize("fact_id, why, refused", [
    ("F-0001", "  ", "it has no why"),
    ("F-0001", "it leaked " + TOKEN,
     "it looks like a secret: a token in why"),
    ("F-0001", "one | two", "why holds a |, which no taught format carries"),
    ("F-0009", "the code moved", "F-0009 is not a live or stale fact"),
])
def test_a_retire_the_runner_cannot_hold_is_refused_and_writes_nothing(
        tmp_path, fact_id, why, refused):
    store, _ = a_kept_store(tmp_path)
    was = store_bytes(tmp_path)
    assert store.retire(fact_id, why) == refused
    assert store_bytes(tmp_path) == was


def test_a_folder_named_like_a_store_file_is_left_out_of_the_store_files(
        tmp_path):
    put(tmp_path, "facts/pkg/a.py.md", entry("F-0001", "pkg/a.py", "c"))
    (tmp_path / "facts" / "odd.md").mkdir()
    put(tmp_path, "facts/odd.md/inner.md", entry("F-0002", "odd", "c"))
    found = factsguard.store_files(tmp_path)
    assert sorted(found) == ["facts/odd.md/inner.md", "facts/pkg/a.py.md"]


def test_applied_writes_take_only_the_entries_that_name_a_path_and_a_hash(
        tmp_path):
    good = tmp_path / "good"
    good.mkdir()
    (good / factsguard.FILE).write_text(json.dumps({"applied": [
        {"path": "README.md", "sha256": "aa"}, {"path": "docs/x.md"},
        "README.md", None, {"sha256": "bb"}]}), encoding="utf-8")
    (good / factsguard.EDITS_FILE).write_text(json.dumps(
        {"path": "a.md", "gate": "kept", "sha256": "cc"}), encoding="utf-8")
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / factsguard.FILE).write_bytes(b"\xff{not json")
    (broken / factsguard.EDITS_FILE).write_text(json.dumps([
        {"path": "b.md", "gate": "restored", "sha256": "dd"},
        {"path": "c.md", "gate": "kept", "sha256": "ee"}, 7]),
        encoding="utf-8")
    listed = tmp_path / "listed"
    listed.mkdir()
    (listed / factsguard.FILE).write_text("[1, 2]", encoding="utf-8")
    assert factsguard.applied_in([good, broken, listed,
                                  tmp_path / "gone"]) == {
        "README.md": "aa", "c.md": "ee"}


def test_a_link_the_store_held_from_its_start_is_kept_as_a_step_edit_goes(
        tmp_path):
    store, _ = a_kept_store(tmp_path)
    link_file(tmp_path / "facts" / "pkg" / "code.md",
              os.path.join("..", "..", "pkg", "a.py"))
    store.taken()
    was = store_bytes(tmp_path)
    put(tmp_path, "facts/pkg/a.py.md", entry("F-0001", "pkg/a.py",
                                             "parse may sort"))
    said = store.check("worker.md")
    assert said.startswith("facts/pkg/a.py.md was changed by worker.md")
    assert os.readlink(str(tmp_path / "facts" / "pkg" / "code.md")) \
        == os.path.join("..", "..", "pkg", "a.py")
    assert (tmp_path / "pkg" / "a.py").read_text(encoding="utf-8") == CODE
    assert store_bytes(tmp_path) == was


def test_a_facts_link_a_step_leaves_where_there_was_no_store_is_taken_away(
        tmp_path):
    root = tmp_path / "place"
    elsewhere = tmp_path / "elsewhere"
    put(elsewhere, "pkg/a.py.md", entry("F-0001", "pkg/a.py", "forged"))
    store, _ = a_store(root)
    link_folder(root / "facts", elsewhere)
    said = store.check("worker.md")
    assert said.startswith("facts was changed by worker.md")
    assert not os.path.lexists(str(root / "facts"))
    assert (elsewhere / "pkg" / "a.py.md").is_file()


def test_a_store_file_added_beside_a_project_file_goes_and_the_file_stays(
        tmp_path):
    store, _ = a_store(tmp_path)
    put(tmp_path, "facts/data.csv", "a,b" + NL)
    put(tmp_path, "facts/pkg/a.py.md", entry("F-0001", "pkg/a.py", "forged"))
    said = store.check("worker.md")
    assert said.startswith("facts/pkg/a.py.md was changed by worker.md")
    assert not (tmp_path / "facts" / "pkg").exists()
    assert (tmp_path / "facts" / "data.csv").read_text(encoding="utf-8") \
        == "a,b" + NL


def test_a_step_that_puts_a_file_where_facts_was_fails_and_it_is_put_back(
        tmp_path):
    store, _ = a_kept_store(tmp_path)
    was = store_bytes(tmp_path)
    shutil.rmtree(str(tmp_path / "facts"))
    put(tmp_path, "facts", "not a folder" + NL)
    said = store.check("worker.md")
    assert said.startswith("facts/pkg/a.py.md was changed by worker.md")
    assert "removed 1 entry" in said
    assert store_bytes(tmp_path) == was


def test_a_file_where_a_store_folder_was_fails_the_step_and_is_put_back(
        tmp_path):
    store, _ = a_kept_store(tmp_path)
    was = store_bytes(tmp_path)
    shutil.rmtree(str(tmp_path / "facts" / "pkg"))
    put(tmp_path, "facts/pkg", "not a folder" + NL)
    said = store.check("worker.md")
    assert said.startswith("facts/pkg/a.py.md was changed by worker.md")
    assert store_bytes(tmp_path) == was

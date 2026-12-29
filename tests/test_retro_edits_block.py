"""every edit the retro keeps carries its why, its gap and its evidence in
an EDITS block; an edit nobody explained is put back, and so is one whose
evidence the record does not hold."""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import factsguard, retrofence, snapshot
from agentweft.runner import retro, stops, upkeep
from test_retro_changes import folders
from test_retro_fence import (START, a_repo, fixed_readme, put_all,
                              recorded, renamed_place, the_run)
from test_retro_maintains import block

NL = chr(10)
WHY = "the run renamed --file to --output in logcount/cli.py"
GAP = "no step was handed README.md: the docs lookup keys on file names"
CITE = 'logcount/cli.py:7 "if \\"--output\\" in argv:"'


def edits_block(*entries, end=True):
    out = ["EDITS"]
    for path, why, gap, evidence in entries:
        out.append("edit: " + path)
        out.extend(("  " + k + ": " + v) for k, v in (
            ("why", why), ("gap", gap), ("evidence", evidence)) if v)
    if end:
        out.append("END EDITS")
    return NL.join(out) + NL


def said(*entries, end=True):
    return "## change first" + NL + "- none" + NL + NL \
        + edits_block(*entries, end=end)


def edits():
    text = (folders()[-1] / "steps.jsonl").read_text(encoding="utf-8")
    return json.loads(text.strip().split(NL)[-1])["facts"]["edits"]


def page():
    return (folders()[-1] / retro.FILE).read_text(encoding="utf-8")


def test_the_block_reads_each_entry_and_a_windows_separator():
    entries, why = upkeep.edits_of(said(
        ("docs\\usage.md", WHY, GAP, CITE), ("./README.md", WHY, "", CITE)))
    assert why == ""
    assert entries == [
        {"path": "docs/usage.md", "why": WHY, "gap": GAP, "evidence": CITE},
        {"path": "README.md", "why": WHY, "gap": "", "evidence": CITE}]


def test_no_block_is_none_and_a_block_with_no_end_does_not_parse():
    assert upkeep.edits_of("## change first" + NL + "- none" + NL) \
        == (None, "")
    assert upkeep.edits_of(said(("README.md", WHY, GAP, CITE), end=False)) \
        == (None, "no END EDITS line")
    assert upkeep.edits_of("EDITS" + NL + "what: x" + NL + "END EDITS")[0] \
        is None


def test_blank_lines_and_fences_are_passed_over_and_a_field_said_twice_keeps_the_first():
    entries, why = upkeep.edits_of(NL.join([
        "EDITS", "~~~", "edit: README.md", "", "  why: " + WHY,
        "  why: a second why", "  gap: " + GAP, "  evidence: " + CITE, "~~~",
        "END EDITS"]))
    assert why == ""
    assert entries == [{"path": "README.md", "why": WHY, "gap": GAP,
                        "evidence": CITE}]


def test_a_field_that_is_not_an_edits_field_does_not_parse():
    entries, why = upkeep.edits_of(NL.join([
        "EDITS", "edit: README.md", "  because: " + WHY, "END EDITS"]))
    assert entries is None
    assert why.startswith('"because: ')


def test_an_explained_doc_edit_stays_with_its_why_and_gap(tmp_path,
                                                         monkeypatch):
    place = renamed_place(tmp_path)
    assert the_run(tmp_path, monkeypatch, place,
                   {"README.md": fixed_readme()},
                   said(("README.md", WHY, GAP, CITE))) == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") \
        == fixed_readme()
    [entry] = edits()
    assert (entry["gate"], entry["because"], entry["gap"]) \
        == ("kept", WHY, GAP)
    assert "- kept README.md (+1 -1), a doc: " + WHY + "; gap: " + GAP \
        in page()


def test_an_edit_the_block_does_not_name_is_put_back(tmp_path, monkeypatch):
    place = renamed_place(tmp_path)
    notes = "# notes" + NL + NL + "--output names the file." + NL
    assert the_run(tmp_path, monkeypatch, place,
                   {"README.md": fixed_readme(), "docs/notes.md": notes},
                   said(("README.md", WHY, GAP, CITE))) == stops.EXIT_OK
    assert not (place / "docs" / "notes.md").exists()
    said_of = dict((e["path"], (e["gate"], e.get("why"))) for e in edits())
    assert said_of == {"README.md": ("kept", None),
                       "docs/notes.md": ("restored", retrofence.UNEXPLAINED)}


def test_an_entry_for_a_file_not_changed_is_one_dropped_line(tmp_path,
                                                             monkeypatch):
    place = renamed_place(tmp_path)
    assert the_run(tmp_path, monkeypatch, place,
                   {"README.md": fixed_readme()},
                   said(("README.md", WHY, GAP, CITE),
                        ("docs/gone.md", WHY, GAP, CITE))) == stops.EXIT_OK
    assert "- dropped the EDITS entry for docs/gone.md: " \
        + retrofence.NOT_CHANGED in page()
    assert [e["path"] for e in edits()] == ["README.md"]


def test_evidence_the_record_does_not_hold_puts_the_edit_back(tmp_path,
                                                              monkeypatch):
    place = renamed_place(tmp_path)
    wrong = 'logcount/cli.py:7 "if \\"--out\\" in argv:"'
    assert the_run(tmp_path, monkeypatch, place,
                   {"README.md": fixed_readme()},
                   said(("README.md", WHY, GAP, wrong))) == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") \
        == recorded("README.md")
    [entry] = edits()
    assert entry["gate"] == "restored"
    assert entry["why"].startswith(retrofence.NO_EVIDENCE)


def test_a_block_with_no_end_puts_every_edit_back(tmp_path, monkeypatch):
    place = renamed_place(tmp_path)
    assert the_run(tmp_path, monkeypatch, place,
                   {"README.md": fixed_readme()},
                   said(("README.md", WHY, GAP, CITE), end=False)) \
        == stops.EXIT_OK
    [entry] = edits()
    assert (entry["gate"], entry["why"]) == (
        "restored", "the EDITS block did not parse: no END EDITS line")


def test_an_empty_gap_is_kept_and_said(tmp_path, monkeypatch):
    place = renamed_place(tmp_path)
    assert the_run(tmp_path, monkeypatch, place,
                   {"README.md": fixed_readme()},
                   said(("README.md", WHY, "", CITE))) == stops.EXIT_OK
    [entry] = edits()
    assert entry["gate"] == "kept" and "gap" not in entry
    assert "; gap: not said" in page()


def test_an_entry_with_no_why_or_no_evidence_puts_its_edit_back(tmp_path):
    where = a_repo(tmp_path / "repo", START)
    start = snapshot.take(where)
    before = retrofence.keep(where, start=start)
    put_all(where, {"README.md": "# x, again" + NL,
                    "docs/b.md": "b" + NL})
    record = factsguard.Record(where, start=start)
    out = retrofence.hold(before, explained=(
        [{"path": "README.md", "why": "", "gap": "g",
          "evidence": 'README.md:1 "# x"'},
         {"path": "docs/b.md", "why": "w", "gap": "g", "evidence": ""}], ""),
        record=record)
    said_of = dict((e["path"], e["why"]) for e in out.entries)
    assert said_of == {"README.md": "its EDITS entry has no why",
                       "docs/b.md": "its EDITS entry has no evidence"}


@pytest.mark.parametrize("head,end", [
    ("**EDITS**", "**END EDITS**"), ("**EDITS:**", "END EDITS."),
    ("`EDITS`:", "`END EDITS`"), ("## **EDITS**", "## END EDITS:")])
def test_an_edits_block_in_bold_or_code_is_read_as_the_plain_one(head, end):
    entries, why = upkeep.edits_of(NL.join([
        "what i changed:", "", head, "edit: README.md", "  why: it was wrong",
        end, "that is all."]))
    assert why == ""
    assert [(e["path"], e["why"]) for e in entries] == [
        ("README.md", "it was wrong")]


def test_a_marked_edits_heading_with_no_block_is_no_block():
    assert upkeep.edits_of("**EDITS**" + NL + NL + "none this time") == (
        None, "")
    assert upkeep.edits_of(NL.join([
        "EDITS", "edit: a.md", "END EDITS", "", "**EDITS**", "none more"])) \
        == ([{"path": "a.md", "why": "", "gap": "", "evidence": ""}], "")

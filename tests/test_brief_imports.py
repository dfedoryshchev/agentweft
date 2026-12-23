"""an import line in a place's instruction file, `@<path>` on a line of its
own, hands the file it names beside the one that names it: the cli expands
one only in a file it loads itself, and it loads none of the place's."""
import hashlib
import os
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import briefing

from conftest import link_file, link_folder

MARK = "always run the linter first"


def put(root, files):
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


def brief(root):
    files = briefing.handed(root, briefing.digest(root))
    return [rel for rel, _ in files], briefing.text(files)


@pytest.mark.parametrize("line", [
    "@AGENTS.md", "@./AGENTS.md", "- @AGENTS.md", "@AGENTS.md  ",
    "@.\\AGENTS.md", "```one``` in backticks\n@AGENTS.md"])
def test_an_import_line_hands_the_file_it_names(tmp_path, line):
    put(tmp_path, {"CLAUDE.md": "# the repo\n\n" + line + "\n",
                   "AGENTS.md": MARK + "\n"})
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md", "AGENTS.md"]
    assert said.endswith("## AGENTS.md\n\n" + MARK + "\n")
    assert "not imported" not in said


def test_an_import_on_the_first_line_of_a_file_with_a_bom_is_read(tmp_path):
    put(tmp_path, {"CLAUDE.md": chr(0xFEFF) + "@AGENTS.md\r\n",
                   "AGENTS.md": MARK + "\r\n"})
    assert brief(tmp_path)[0] == ["CLAUDE.md", "AGENTS.md"]


def test_an_agents_file_no_line_imports_is_still_not_handed(tmp_path):
    put(tmp_path, {"AGENTS.md": MARK + "\n"})
    assert briefing.handed(tmp_path, briefing.digest(tmp_path)) == []


@pytest.mark.parametrize("text", [
    "`@AGENTS.md`\n",
    "```\n@AGENTS.md\n```\n",
    "~~~ text\n@AGENTS.md\n~~~\n",
    "````\n```\n@AGENTS.md\n```\n````\n",
    "```\n@AGENTS.md\n",
    "    @AGENTS.md\n",
    "<!--\n@AGENTS.md\n-->\n",
    "ask @AGENTS.md about it\n",
    "mail someone@AGENTS.md\n"],
    ids=["backticks", "fence", "tildes", "longer-fence", "open-fence",
         "indented", "comment", "in-a-sentence", "address"])
def test_what_is_no_import_line_stays_literal(tmp_path, text):
    put(tmp_path, {"CLAUDE.md": text, "AGENTS.md": MARK + "\n"})
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md"]
    assert said == briefing.HEAD + "\n\n## CLAUDE.md\n\n" + text.rstrip(
        "\n") + "\n"


def test_a_line_after_a_closed_fence_or_comment_imports(tmp_path):
    put(tmp_path, {"CLAUDE.md": "```\nx\n```\n<!-- a note -->\n@AGENTS.md\n",
                   "AGENTS.md": MARK + "\n"})
    assert brief(tmp_path)[0] == ["CLAUDE.md", "AGENTS.md"]


def test_a_path_is_read_from_the_file_that_imports_it(tmp_path):
    put(tmp_path, {".claude/CLAUDE.md": "@docs/style.md\n@../top.md\n",
                   ".claude/docs/style.md": "@more.md\n",
                   ".claude/docs/more.md": MARK + "\n",
                   "docs/style.md": "the wrong one\n",
                   "top.md": "the top one\n"})
    named, said = brief(tmp_path)
    assert named == [".claude/CLAUDE.md", ".claude/docs/style.md", "top.md",
                     ".claude/docs/more.md"]
    assert MARK in said and "the wrong one" not in said


def test_a_name_in_another_script_is_imported(tmp_path):
    name = chr(0x41F) + chr(0x440) + "-" + chr(0x6F22) + ".md"
    put(tmp_path, {"CLAUDE.md": "@docs/" + name + "\r\n",
                   "docs/" + name: MARK + "\n"})
    assert brief(tmp_path)[0] == ["CLAUDE.md", "docs/" + name]


def test_a_cycle_hands_each_file_once(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@a.md\n@a.md\n", "a.md": "@b.md\n@a.md\n",
                   "b.md": "@CLAUDE.md\n@a.md\n"})
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md", "a.md", "b.md"]
    assert "not imported" not in said


def test_the_fifth_hop_stays_as_written_and_is_said(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@h1.md\n", "h1.md": "@h2.md\n",
                   "h2.md": "@h3.md\n", "h3.md": "@h4.md\n",
                   "h4.md": "@h5.md\n", "h5.md": MARK + "\n"})
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md", "h1.md", "h2.md", "h3.md", "h4.md"]
    assert said.endswith("## h4.md\n\n@h5.md\n\n(not imported, left as"
                         " written: @h5.md - past 4 hops)\n")
    assert MARK not in said


def test_the_shortest_way_to_a_file_counts_its_hops(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@h1.md\n@h4.md\n", "h1.md": "@h2.md\n",
                   "h2.md": "@h3.md\n", "h3.md": "@h4.md\n",
                   "h4.md": "@h5.md\n", "h5.md": MARK + "\n"})
    assert MARK in brief(tmp_path)[1]


@pytest.mark.parametrize("path", [
    "../secret.md", "docs/../../secret.md", "~/secret.md", "{abs}",
    "//host.invalid/s/secret.md", "\\\\host.invalid\\s\\secret.md",
    "//?/UNC/host.invalid/s/secret.md"])
def test_an_import_that_leads_outside_stays_as_written_and_is_said(
        tmp_path, monkeypatch, path):
    place = tmp_path / "place"
    path = path.format(abs=(tmp_path / "secret.md").as_posix())
    if " " in path:
        pytest.skip("the temp folder's name has a space in it")
    put(place, {"CLAUDE.md": "@" + path + "\n", "docs/x.md": "x\n"})
    put(tmp_path, {"secret.md": MARK + "\n"})
    asked = []
    for name in ("lstat", "stat", "readlink"):
        real = getattr(os, name)
        monkeypatch.setattr(os, name, lambda p, *a, _r=real, **k: (
            asked.append(str(p)), _r(p, *a, **k))[1])
    named, said = brief(place)
    monkeypatch.undo()
    assert named == ["CLAUDE.md"] and MARK not in said
    assert said.endswith("@" + path + "\n\n(not imported, left as written: @"
                         + path + " - outside the place)\n")
    assert [a for a in asked if "host.invalid" in a or "secret" in a] == []


def test_two_that_cannot_be_imported_are_said_on_one_line(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@gone.md\n@docs\n@../up.md\nthe rest\n",
                   "docs/x.md": "x\n"})
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md"]
    assert said.endswith(
        "the rest\n\n(not imported, left as written: @gone.md - no such file"
        " in the place; @docs - no such file in the place; @../up.md -"
        " outside the place)\n")


def test_a_folder_link_out_of_the_place_is_not_followed(tmp_path):
    place = tmp_path / "place"
    put(tmp_path, {"away/secret.md": MARK + "\n"})
    put(place, {"CLAUDE.md": "@docs/secret.md\n@twice/secret.md\n"})
    link_folder(place / "docs", tmp_path / "away")
    link_folder(place / "twice", place / "docs")
    named, said = brief(place)
    assert named == ["CLAUDE.md"] and MARK not in said
    assert said.count(" - outside the place") == 2


def test_a_file_link_out_of_the_place_is_not_followed(tmp_path):
    place = tmp_path / "place"
    put(tmp_path, {"away/secret.md": MARK + "\n"})
    put(place, {"CLAUDE.md": "@one.md\n"})
    link_file(place / "one.md", tmp_path / "away" / "secret.md")
    named, said = brief(place)
    assert named == ["CLAUDE.md"] and MARK not in said
    assert "@one.md - outside the place)" in said


def test_a_link_inside_the_place_is_followed(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@docs/style.md\n", "real/style.md": MARK})
    link_folder(tmp_path / "docs", tmp_path / "real")
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md", "real/style.md"] and MARK in said


def test_a_link_that_leads_to_itself_is_no_file(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@loop/style.md\n"})
    (tmp_path / "loop").mkdir()
    held = link_folder(tmp_path / "held", tmp_path / "loop")
    (tmp_path / "loop").rmdir()
    held.rename(tmp_path / "loop")
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md"]
    assert "@loop/style.md - no such file in the place)" in said


def test_the_imported_files_enter_the_digest(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@docs/style.md\n",
                   "docs/style.md": MARK + "\n", "docs/other.md": "x\n"})
    got = briefing.digest(tmp_path)
    assert got["docs/style.md"] == hashlib.sha256(
        (MARK + "\n").encode("utf-8")).hexdigest()
    assert sorted(got) == ["CLAUDE.md", "docs/style.md"]


def test_an_import_that_moved_since_the_digest_is_not_handed_as_it_is(
        tmp_path):
    put(tmp_path, {"CLAUDE.md": "@style.md\n", "style.md": "as it was\n"})
    briefed = briefing.digest(tmp_path)
    put(tmp_path, {"style.md": MARK + "\n"})
    assert briefing.handed(tmp_path, briefed)[1] == ("style.md", None)


def test_a_step_may_edit_an_imported_file_that_is_no_instruction_file(
        tmp_path):
    put(tmp_path, {"CLAUDE.md": "@README.md\n@AGENTS.md\n",
                   "README.md": "x\n", "AGENTS.md": "x\n"})
    before = briefing.digest(tmp_path)
    put(tmp_path, {"README.md": "the new flag\n"})
    assert briefing.changed(before, briefing.digest(tmp_path)) == []
    put(tmp_path, {"AGENTS.md": MARK + "\n"})
    assert briefing.changed(before, briefing.digest(tmp_path)) == [
        "AGENTS.md"]


def test_one_file_named_in_two_cases_is_handed_once(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@agents.md\n@AGENTS.md\n",
                   "AGENTS.md": MARK + "\n"})
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md", "AGENTS.md"]
    if not (tmp_path / "agents.md").exists():
        assert "@agents.md - no such file in the place" in said

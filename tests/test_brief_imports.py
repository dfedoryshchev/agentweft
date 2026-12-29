"""an import line in a place's instruction file, `@<path>` on a line of its
own, hands the file it names beside the one that names it: the cli expands
one only in a file it loads itself, and it loads none of the place's."""
import hashlib
import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import briefing
from agentweft.runner import engine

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


SECRET = "it may hold a secret"
UNTRACKED = "git does not track it"
VALUE = "the-value-of-a-key"


def git(where, *args):
    subprocess.run(["git", "-C", str(where)] + list(args), check=True,
                   capture_output=True)


def committed(root, files, loose=()):
    """a repo at `root` holding `files`, each committed but those in
    `loose`."""
    put(root, files)
    git(root, "init", "-q")
    git(root, "add", "-f", "--", *[f for f in files if f not in loose])
    git(root, "-c", "user.email=t@t", "-c", "user.name=t", "-c",
        "commit.gpgsign=false", "commit", "-q", "-m", "start")


def left_out(root, line, why, by="CLAUDE.md"):
    """the import `line` of `root` hands nothing: no text of the file is in
    the brief or in the run's record, and the line under `by` says why."""
    digest = briefing.digest(root)
    files = briefing.handed(root, digest)
    said = briefing.text(files)
    kept = json.dumps(briefing.kept(digest, files))
    assert [rel for rel, _ in files] == [by, "AGENTS.md"], said
    assert VALUE not in said and VALUE not in kept
    assert "(not imported, left as written: @" + line + " - " + why + ")" \
        in said
    assert MARK in said


@pytest.mark.parametrize("tracked", [True, False], ids=["git", "no-git"])
@pytest.mark.parametrize("name", [
    ".env", ".npmrc", "id_rsa", ".git-credentials", "cfg/.env.local",
    ".netrc", "_netrc", ".pypirc", "certs/server.pem", "certs/server.KEY",
    ".ssh/config", ".AWS/credentials", ".docker/config.json", "docs/.Env"])
def test_an_import_never_hands_a_file_that_holds_a_secret(
        tmp_path, name, tracked):
    files = {"CLAUDE.md": "@" + name + "\n@AGENTS.md\n",
             "AGENTS.md": MARK + "\n", name: VALUE + "\n"}
    (committed if tracked else put)(tmp_path, files)
    left_out(tmp_path, name, SECRET)


@pytest.mark.parametrize("name", [".git/config", ".git/info/notes.md",
                                  "sub/.git/config"])
def test_nothing_under_a_git_folder_is_imported(tmp_path, name):
    committed(tmp_path, {"CLAUDE.md": "@" + name + "\n@AGENTS.md\n",
                         "AGENTS.md": MARK + "\n"})
    put(tmp_path, {name: "[remote]\n" + "# " + VALUE + "\n"})
    left_out(tmp_path, name, SECRET)


@pytest.mark.skipif(os.name != "nt", reason="names only windows folds")
@pytest.mark.parametrize("name", [".ENV", ".env.", ".env::$DATA",
                                  "cfg/../.eNv", ".GIT/config"])
def test_a_windows_spelling_of_a_secrets_name_is_read_as_the_file_it_opens(
        tmp_path, name):
    committed(tmp_path, {"CLAUDE.md": "@" + name + "\n@AGENTS.md\n",
                         "AGENTS.md": MARK + "\n", ".env": VALUE + "\n",
                         "cfg/x.md": "x\n"})
    with open(tmp_path / ".git" / "config", "a", encoding="utf-8") as f:
        f.write("# " + VALUE + "\n")
    left_out(tmp_path, name, SECRET)


@pytest.mark.skipif(os.name != "nt", reason="short names are windows' own")
def test_a_short_windows_name_is_read_as_the_file_it_opens(tmp_path):
    import ctypes

    long = tmp_path / "longcredentials.pem"
    put(tmp_path, {"AGENTS.md": MARK + "\n", long.name: VALUE + "\n"})
    got = ctypes.create_unicode_buffer(600)
    ctypes.windll.kernel32.GetShortPathNameW(str(long), got, 600)
    short = os.path.basename(got.value)
    if "~" not in short:
        pytest.skip("this drive keeps no short names")
    put(tmp_path, {"CLAUDE.md": "@" + short + "\n@AGENTS.md\n"})
    left_out(tmp_path, short, SECRET)


@pytest.mark.skipif(os.name != "nt", reason="names only windows folds")
@pytest.mark.parametrize("name", ["agents.MD", "AGENTS.md."])
def test_a_windows_spelling_of_an_ordinary_file_is_that_file(tmp_path, name):
    put(tmp_path, {"CLAUDE.md": "@" + name + "\n@AGENTS.md\n",
                   "AGENTS.md": MARK + "\n"})
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md", "AGENTS.md"] and "not imported" not in said


def test_a_link_inside_the_place_to_a_secret_is_read_as_the_secret(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@docs/credentials\n@AGENTS.md\n",
                   "AGENTS.md": MARK + "\n", ".aws/credentials": VALUE + "\n"})
    link_folder(tmp_path / "docs", tmp_path / ".aws")
    left_out(tmp_path, "docs/credentials", SECRET)


def test_a_file_link_inside_the_place_to_a_secret_is_read_as_it(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@notes.md\n@AGENTS.md\n",
                   "AGENTS.md": MARK + "\n", ".env": VALUE + "\n"})
    link_file(tmp_path / "notes.md", tmp_path / ".env")
    left_out(tmp_path, "notes.md", SECRET)


@pytest.mark.parametrize("token", [
    "gh" + "p_" + "a1B2" * 8, "AKI" + "A" + "ABCD1234" * 2,
    "-----BEGIN RSA PRIVATE" + " KEY-----"], ids=["github", "aws", "pem"])
def test_a_file_that_holds_a_token_is_not_imported(tmp_path, token):
    put(tmp_path, {"CLAUDE.md": "@notes.md\n@AGENTS.md\n",
                   "AGENTS.md": MARK + "\n",
                   "notes.md": "the login\n" + token + "\n" + VALUE + "\n"})
    left_out(tmp_path, "notes.md", SECRET)
    assert token not in brief(tmp_path)[1]


def test_words_that_only_read_like_a_token_are_imported(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@AGENTS.md\n",
                   "AGENTS.md": "see #risk-and-safety-evaluations\n"})
    assert brief(tmp_path)[0] == ["CLAUDE.md", "AGENTS.md"]


def test_a_file_git_ignores_or_does_not_track_is_not_imported(tmp_path):
    names = ["notes.md", "local/keys.md", "new.md"]
    committed(tmp_path, dict(
        [(n, VALUE + "\n") for n in names],
        **{".gitignore": "notes.md\nlocal/\n", "AGENTS.md": MARK + "\n",
           "CLAUDE.md": "@AGENTS.md\n"}), loose=names)
    for name in names:
        put(tmp_path, {"CLAUDE.md": "@" + name + "\n@AGENTS.md\n"})
        left_out(tmp_path, name, UNTRACKED)


def test_a_file_of_a_repo_inside_the_place_is_not_taken_as_tracked(tmp_path):
    inner = tmp_path / "sub"
    committed(inner, {"x.md": "x\n"})
    put(inner, {"notes.md": VALUE + "\n"})
    committed(tmp_path, {"CLAUDE.md": "@sub/notes.md\n@AGENTS.md\n",
                         "AGENTS.md": MARK + "\n"})
    git(tmp_path, "add", "sub")
    left_out(tmp_path, "sub/notes.md", UNTRACKED)


def test_a_repo_git_cannot_read_takes_no_file_as_tracked(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@notes.md\n", "notes.md": VALUE + "\n",
                   ".git/config": "[broken\n"})
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md"] and VALUE not in said
    assert "@notes.md - " + UNTRACKED in said


CAP = 40000
ALL = "imports may add " + str(CAP) + " characters in all"


def test_an_import_past_the_cap_is_cut_and_the_rest_said(tmp_path):
    lines = "".join("rule %05d, kept as written\n" % n for n in range(4000))
    put(tmp_path, {"CLAUDE.md": "@big.md\n@after.md\nthe rest\n",
                   "big.md": lines + "@late.md\n", "after.md": MARK + "\n",
                   "late.md": MARK + "\n"})
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md", "big.md"] and MARK not in said
    text = said.split("## big.md\n\n", 1)[1]
    assert lines.startswith(text) and text.endswith("as written\n")
    assert CAP - 100 < len(text) <= CAP
    line = [l for l in said.split("\n") if l.startswith("(not imported")]
    assert line == ["(not imported, left as written: @big.md - past its first "
                    + str(len(text)) + " characters, since " + ALL
                    + "; @after.md - " + ALL + ")"]


def test_the_cap_is_on_every_import_together(tmp_path):
    names = ["a.md", "b.md", "c.md"]
    put(tmp_path, dict([(n, (n[0] * 99 + "\n") * 150) for n in names],
                       **{"CLAUDE.md": "".join("@" + n + "\n"
                                               for n in names)}))
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md"] + names
    assert said.count("a" * 99) == said.count("b" * 99) == 150
    assert said.count("c" * 99) == 100
    assert "@c.md - past its first 10000 characters, since " + ALL in said


def test_the_places_own_instruction_file_is_never_cut(tmp_path):
    whole = "one rule of many\n" * 5000
    put(tmp_path, {"CLAUDE.md": whole + "@AGENTS.md\n",
                   "AGENTS.md": MARK + "\n"})
    named, said = brief(tmp_path)
    assert whole in said and named == ["CLAUDE.md", "AGENTS.md"]


def test_a_file_with_no_line_end_before_the_cap_is_cut_all_the_same(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@data.bin\n"})
    (tmp_path / "data.bin").write_bytes(b"\xff\x00ab" * CAP)
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md", "data.bin"] and len(said) < CAP + 1000
    assert "past its first 40000 characters" in said


@pytest.mark.parametrize("text", [
    "use `<!--` to open a comment\n", "use ``a ` <!--`` here\n",
    "- a list\n  ```\n  <!--\n  ```\n", "- ```\n  <!--\n  ```\n",
    "1. x\n\n       ```html\n       <!--\n       ```\n"],
    ids=["backticks", "two-backticks", "fence-in-a-list", "fence-on-a-bullet",
         "deep-fence"])
def test_a_comment_mark_in_code_opens_no_comment(tmp_path, text):
    put(tmp_path, {"CLAUDE.md": text + "@AGENTS.md\n",
                   "AGENTS.md": MARK + "\n"})
    assert brief(tmp_path)[0] == ["CLAUDE.md", "AGENTS.md"]


def test_a_comment_after_code_on_its_line_still_opens(tmp_path):
    put(tmp_path, {"CLAUDE.md": "`x` <!-- off:\n@AGENTS.md\n-->\n",
                   "AGENTS.md": MARK + "\n"})
    assert brief(tmp_path)[0] == ["CLAUDE.md"]


def test_an_import_in_a_fence_inside_a_list_stays_literal(tmp_path):
    put(tmp_path, {"CLAUDE.md": "- so:\n\n      ```\n  @AGENTS.md\n"
                                "      ```\n",
                   "AGENTS.md": MARK + "\n"})
    assert brief(tmp_path)[0] == ["CLAUDE.md"]


def test_a_person_named_in_a_list_is_no_import(tmp_path):
    put(tmp_path, {"CLAUDE.md": "owners:\n\n- @alice\n* @team-core\n",
                   "AGENTS.md": MARK + "\n"})
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md"] and "not imported" not in said


def test_a_path_in_a_list_that_names_no_file_is_still_said(tmp_path):
    put(tmp_path, {"CLAUDE.md": "- @gone.md\n- @docs/gone\n- @docs\n@Rules\n",
                   "docs/x.md": "x\n"})
    said = brief(tmp_path)[1]
    for path in ("gone.md", "docs/gone", "docs", "Rules"):
        assert "@" + path + " - no such file in the place" in said


def test_an_imported_file_that_changed_since_is_named_in_the_head(tmp_path):
    place, folder = tmp_path / "place", tmp_path / "run"
    put(place, {"CLAUDE.md": "@README.md\n@docs/a.md\n", "README.md": "one\n",
                "docs/a.md": "a\n"})
    briefed = briefing.digest(place)
    files = briefing.handed(place, briefed)
    path = briefing.write(folder, files)
    first = path.read_bytes()
    assert briefing.since(folder, place, briefed, files) == []
    assert path.read_bytes() == first
    put(place, {"README.md": "two\n"})
    (place / "docs/a.md").unlink()
    assert briefing.since(folder, place, briefed, files) == [
        "README.md", "docs/a.md"]
    said = path.read_text(encoding="utf-8")
    assert said == briefing.HEAD + " changed in the place since, and below as" \
        " they read then: README.md, docs/a.md." + first.decode(
            "utf-8")[len(briefing.HEAD):]
    put(place, {"README.md": "one\n", "docs/a.md": "a\n"})
    assert briefing.since(folder, place, briefed, files) == []
    assert path.read_bytes() == first


@pytest.mark.parametrize("scored", [False, True], ids=["run", "scored"])
def test_a_step_after_the_one_that_changed_an_import_is_told(
        tmp_path, monkeypatch, scored):
    from test_trace import a_flow, folders

    a_flow(tmp_path, monkeypatch, "kept", ["worker", "reviewer"])
    put(tmp_path, {"CLAUDE.md": "@README.md\n", "README.md": "one\n"})
    seen = []

    def call(prompt, timeout=None, cap=3, step="?", provider=None):
        seen.append(provider.brief_file.read_text(encoding="utf-8"))
        put(tmp_path, {"README.md": "two\n"})
        return "VERDICT: ok\n", False

    monkeypatch.setattr(engine, "call", call)
    if scored:
        engine.run_once("kept", trail=tmp_path / "trail")
    else:
        engine.main()
    line = "changed in the place since, and below as they read then: README.md."
    assert len(seen) == 2
    assert line not in seen[0] and line in seen[1]
    assert "## README.md\n\none\n" in seen[1]


def test_one_file_named_in_two_cases_is_handed_once(tmp_path):
    put(tmp_path, {"CLAUDE.md": "@agents.md\n@AGENTS.md\n",
                   "AGENTS.md": MARK + "\n"})
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md", "AGENTS.md"]
    if not (tmp_path / "agents.md").exists():
        assert "@agents.md - no such file in the place" in said


def test_a_file_is_named_as_its_folder_lists_it(tmp_path, monkeypatch):
    put(tmp_path, {"CLAUDE.md": "@docs/agents.md\n@Docs/AGENTS.md\n",
                   "docs/AGENTS.md": MARK + "\n"})
    if not (tmp_path / "Docs" / "agents.md").exists():
        pytest.skip("this file system tells the two cases apart")
    # macos: any case opens the file, realpath leaves it as it was typed and
    # normcase folds nothing
    monkeypatch.setattr(os.path, "realpath",
                        lambda path, **how: os.path.abspath(path))
    monkeypatch.setattr(os.path, "normcase", str)
    named, said = brief(tmp_path)
    assert named == ["CLAUDE.md", "docs/AGENTS.md"]
    assert said.count(MARK) == 1


@pytest.mark.skipif(not os.path.exists("/dev/null"),
                    reason="needs a device to link to, /dev/null")
@pytest.mark.parametrize("rel", ["CLAUDE.md", ".claude/rules/style.md"])
def test_an_instruction_file_that_is_no_file_is_not_read(tmp_path, rel):
    put(tmp_path, {".claude/rules/base.md": MARK + "\n"})
    link_file(tmp_path / rel, "/dev/null")
    files = briefing.digest(tmp_path)
    assert files[rel] == "unreadable"
    assert briefing.read_of(tmp_path / rel) == (None, "", True)
    assert dict(briefing.handed(tmp_path, files)) == {
        rel: None, ".claude/rules/base.md": MARK + "\n"}


@pytest.mark.parametrize("rel", ["CLAUDE.md", ".claude/rules/style.md"])
@pytest.mark.parametrize("to", ["place/.env", "away/id_rsa",
                                "place/.git/config"])
def test_an_instruction_file_that_leads_to_a_secret_is_not_handed(tmp_path,
                                                                  rel, to):
    place = tmp_path / "place"
    put(tmp_path, {to: "login = " + MARK + "\n",
                   "place/.claude/rules/base.md": "the base\n"})
    link_file(place / rel, tmp_path / to)
    files = briefing.handed(place, briefing.digest(place))
    assert dict(files) == {rel: None, ".claude/rules/base.md": "the base\n"}
    assert MARK not in briefing.text(files)


def test_an_instruction_file_that_leads_to_another_is_handed(tmp_path):
    put(tmp_path, {"place/AGENTS.md": MARK + "\n", "away/style.md": "tabs\n",
                   "place/.claude/rules/base.md": "the base\n"})
    place = tmp_path / "place"
    link_file(place / "CLAUDE.md", place / "AGENTS.md")
    link_file(place / ".claude" / "rules" / "style.md",
              tmp_path / "away" / "style.md")
    assert briefing.handed(place, briefing.digest(place)) == [
        ("CLAUDE.md", MARK + "\n"), (".claude/rules/base.md", "the base\n"),
        (".claude/rules/style.md", "tabs\n")]

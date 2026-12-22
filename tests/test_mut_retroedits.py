"""which files the retro may hand as docs and edit, held exactly: each case
here kills a mutant the retro's edit rules' own tests let through."""
import pytest

from agentweft.guardrails import retroedits


@pytest.mark.parametrize("rel, doc", [
    ("docs/a.md", True), ("README", True), ("readme.rst", True),
    ("readme.py", False), ("notes.py", False), ("requirements.txt", False)],
    ids=["a markdown file", "a bare readme", "a readme with a doc suffix",
         "a readme in code", "code", "a manifest"])
def test_a_doc_by_its_name(rel, doc):
    assert retroedits.is_doc(rel) is doc


@pytest.mark.parametrize("rel, read", [
    ("rules/style.md", True), ("docs/rules.md", False)],
    ids=["under rules", "a file named for rules"])
def test_a_file_a_model_reads_as_its_instructions(rel, read):
    assert retroedits.is_instruction(rel) is read


@pytest.mark.parametrize("rel", [".env", "keys/id_rsa"],
                         ids=["an env file", "a key"])
def test_a_secret_is_never_a_doc_to_hand(tmp_path, rel):
    assert retroedits.place_refusal(tmp_path, rel, None).startswith(
        "it looks like a secret")


def test_a_file_ships_with_the_nearest_package_above_it(tmp_path):
    (tmp_path / "pkg" / "sub").mkdir(parents=True)
    (tmp_path / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "pkg" / "sub" / "__init__.py").write_text("",
                                                          encoding="utf-8")
    assert retroedits.packaged(tmp_path, "pkg/sub/notes.md") == "pkg/sub"
    assert retroedits.packaged(tmp_path, "pkg/notes.md") == "pkg"
    assert retroedits.packaged(tmp_path, "pkg/sub/README.md") == ""
    assert retroedits.packaged(tmp_path, "pkg/plain/notes.md") == "pkg"
    assert retroedits.packaged(tmp_path, "other/notes.md") == ""

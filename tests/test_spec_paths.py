"""which files are tests and which are spec files, by their paths alone, as
`docs/gates.md` defines them."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import snapshot


@pytest.fixture(autouse=True)
def default_globs(monkeypatch):
    monkeypatch.delenv("AGENTWEFT_SPEC_GLOBS", raising=False)
    monkeypatch.setattr(snapshot, "project_globs", None)


@pytest.mark.parametrize("path", ["docs/spec/rules.md", "docs/spec/api/v1.md",
                                  "docs/specs/rules.md", "docs/spec.md"])
def test_a_file_under_docs_spec_is_a_spec_file_and_no_test(path):
    assert snapshot.is_spec(path)
    assert not snapshot.is_test(path)


@pytest.mark.parametrize("path", ["spec/models/user_spec.rb",
                                  "app/spec/x_spec.rb", "docs/spec/test_x.py",
                                  "docs/spec/tests/a.md"])
def test_a_spec_folder_no_spec_glob_names_still_holds_tests(path):
    assert snapshot.is_test(path)
    assert not snapshot.is_spec(path)


@pytest.mark.parametrize("path", ["pkg/calc_test.go", "calc_test.go",
                                  "internal/x/y_test.go"])
def test_a_go_test_beside_its_code_is_a_test(path):
    assert snapshot.is_test(path)


def test_a_go_file_not_named_like_a_test_is_product():
    assert not snapshot.is_test("pkg/calc.go")
    assert not snapshot.is_test("pkg/test.go")

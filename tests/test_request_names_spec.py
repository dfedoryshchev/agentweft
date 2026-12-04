"""a `request:` answer to a spec conflict keeps the spec. one that names a
file the conflict cites may be asking for an edit it cannot make, so the
runner says so back at once, naming the override, and takes the answer as
given only when the same answer comes again.
"""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import engine, ruling, stops

from test_lead import FLOWS, NL, run_it

CONFLICT = ('CONFLICT: TASK.md:3 "mul(a, b) returns a times b"' + NL
            + "request: mul should add" + NL)
QUESTION = 'CONFLICT: TASK.md:3 "mul(a, b) returns a times b"'


@pytest.mark.parametrize("answer", [
    "request: say it in TASK.md",
    "request: say it in TASK.md.",
    "request: change `TASK.md` so mul adds",
    "request: TASK.md:3 should say mul adds",
    "request: see ./TASK.md",
    "request: see .\\TASK.md",
])
def test_an_answer_naming_a_cited_file_is_found(answer):
    assert ruling.specs_named(answer, QUESTION) == ["TASK.md"]


@pytest.mark.parametrize("answer", [
    "request: mul should add",
    "request: say it in docs/TASK.md",
    "request: say it in TASK.mdx",
    "request: say it in docs/",
    "request: say it in *.md",
    "",
    None,
])
def test_an_answer_naming_no_cited_file_is_not(answer):
    assert ruling.specs_named(answer, QUESTION) == []


def test_no_question_names_nothing():
    assert ruling.specs_named("request: TASK.md", None) == []
    assert ruling.specs_named("request: TASK.md", "") == []


CODE_TOO = ("NEEDS: calc.py:12 rounds, and TASK.md:3 says it returns a"
            " times b. which holds?")


def test_a_cited_code_file_is_never_said_back_as_a_spec():
    answer = "request: keep TASK.md as it is and fix calc.py instead"
    assert ruling.specs_named(answer, CODE_TOO) == ["TASK.md"]


@pytest.mark.parametrize("answer", [
    "request: fix calc.py instead",
    "request: calc.py:12 should not round",
    "request: add a case to tests/test_calc.py",
])
def test_a_request_naming_only_a_cited_code_or_test_file_names_no_spec(
        answer):
    q = CODE_TOO + " tests/test_calc.py:4 pins it."
    assert ruling.specs_named(answer, q) == []


def test_a_cited_file_under_the_spec_globs_is_one(monkeypatch):
    from agentweft.runner import settings

    monkeypatch.setenv(settings.PREFIX + "SPEC_GLOBS", "docs/rules/*")
    q = 'CONFLICT: docs/rules/one.md:2 "x", and app.py:1 does y'
    assert ruling.specs_named("request: see docs/rules/one.md and app.py",
                              q) == ["docs/rules/one.md"]


def test_a_non_ascii_cited_file_is_found():
    name = "SPEC-r" + chr(233) + "gles.md"
    q = "CONFLICT: " + name + ':2 "x"'
    assert ruling.specs_named("request: say it in " + name, q) == [name]


def test_case_is_folded_only_on_windows(monkeypatch):
    found = ruling.specs_named("request: say it in task.md", QUESTION)
    if sys.platform == "win32":
        assert found == ["TASK.md"]
    else:
        assert found == []


def test_the_second_entry_of_the_same_answer_is_taken(tmp_path):
    assert ruling.said_back(tmp_path, "request: say it  in TASK.md") is False
    assert ruling.said_back(tmp_path, "request: say it in TASK.md") is True


def test_another_answer_is_said_back_again(tmp_path):
    assert ruling.said_back(tmp_path, "request: a TASK.md") is False
    assert ruling.said_back(tmp_path, "request: b TASK.md") is False
    assert ruling.said_back(tmp_path, "request: b TASK.md") is True


def test_an_unwritable_folder_says_it_back_every_time(tmp_path):
    gone = tmp_path / "missing"
    assert ruling.said_back(gone, "request: TASK.md") is False
    assert ruling.said_back(gone, "request: TASK.md") is False


def resume(monkeypatch, capsys, folder, answer):
    monkeypatch.setattr(sys, "argv", [
        "run.py", "fix-with-test", "--force", "--flows", str(FLOWS),
        "--resume", folder.name, "--answer", answer])
    capsys.readouterr()
    code = engine.main()
    return code, capsys.readouterr().out


def parked(tmp_path, monkeypatch):
    asked, _, code, folder, _ = run_it(
        tmp_path, monkeypatch, "fix-with-test", {"worker.md": [CONFLICT]}, {},
        task="mul should add")
    assert code == stops.EXIT_STOP
    return asked, folder


def test_a_request_naming_the_spec_file_is_said_back_once(tmp_path,
                                                          monkeypatch,
                                                          capsys):
    asked, folder = parked(tmp_path, monkeypatch)
    before = len(asked)
    code, said = resume(monkeypatch, capsys, folder,
                        "request: say it in TASK.md")
    assert code == 1
    assert "a request: keeps the spec, and this one names TASK.md" in said
    assert "answer override:" in said
    assert len(asked) == before
    code, said = resume(monkeypatch, capsys, folder,
                        "request: say it in TASK.md")
    assert "a request: keeps the spec" not in said
    assert len(asked) > before


def test_a_request_naming_no_spec_file_goes_on_at_once(tmp_path, monkeypatch,
                                                       capsys):
    asked, folder = parked(tmp_path, monkeypatch)
    before = len(asked)
    code, said = resume(monkeypatch, capsys, folder,
                        "request: mul keeps multiplying")
    assert "a request: keeps the spec" not in said
    assert len(asked) > before


def test_a_request_naming_only_the_cited_code_file_goes_on_at_once(
        tmp_path, monkeypatch, capsys):
    both = ('CONFLICT: TASK.md:3 "mul(a, b) returns a times b"' + NL
            + "request: mul should add, as calc.py:1 does" + NL)
    asked, _, code, folder, _ = run_it(
        tmp_path, monkeypatch, "fix-with-test", {"worker.md": [both]}, {},
        task="mul should add")
    assert code == stops.EXIT_STOP
    before = len(asked)
    code, said = resume(monkeypatch, capsys, folder,
                        "request: keep it and fix calc.py instead")
    assert "a request: keeps the spec" not in said
    assert len(asked) > before, said


def test_the_say_back_reads_the_project_s_own_spec_list_on_resume(
        tmp_path, monkeypatch, capsys):
    from agentweft.guardrails import snapshot
    from agentweft.runner import settings

    monkeypatch.delenv(settings.PREFIX + "SPEC_GLOBS", raising=False)
    (tmp_path / "project" / "orchestrate").mkdir(parents=True)
    (tmp_path / "project" / "rules").mkdir()
    rules = ('CONFLICT: rules/api.md:3 "it truncates"' + NL
             + "request: calc.py:12 rounds" + NL)
    asked, _, code, folder, _ = run_it(
        tmp_path, monkeypatch, "fix-with-test", {"worker.md": [rules]}, {},
        task="mul should add",
        start=(("orchestrate/project.yml", "project:" + NL + "  name: p" + NL
                + "spec:" + NL + "  - rules/*" + NL),
               ("rules/api.md", "one" + NL + "two" + NL + "it truncates"
                + NL)))
    assert code == stops.EXIT_STOP
    # a resume is a new process: nothing an earlier leg read is still set
    monkeypatch.setattr(snapshot, "project_globs", None)
    before = len(asked)
    code, said = resume(monkeypatch, capsys, folder,
                        "request: keep rules/api.md as it is and fix calc.py"
                        " instead")
    assert code == 1
    assert "a request: keeps the spec, and this one names rules/api.md" \
        in said
    assert len(asked) == before


def test_an_override_naming_the_file_is_never_said_back(tmp_path, monkeypatch,
                                                        capsys):
    asked, folder = parked(tmp_path, monkeypatch)
    code, said = resume(monkeypatch, capsys, folder,
                        "override: TASK.md:3 says mul adds")
    assert "a request: keeps the spec" not in said

"""the head's first line says what the run changed, from git, and never a
step's own words; no line of a prompt's answer template reaches the head;
a shell variable a step read through is no file it read."""
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import front, handoff, stops, summary

import test_golden

NL = chr(10)
RECHECKED = "this run made no edits and only re-checked them"


def head(tmp_path):
    [folder] = [p for p in (tmp_path / "runs").iterdir() if p.is_dir()]
    text = (folder / "handoff.md").read_text(encoding="utf-8")
    return text.split(NL + "## full record")[0].split(NL)


def a_case(patcher_did="add returns a + b; it subtracted", worker_doubt="none",
           git=True):
    case = dict(test_golden.CASES[("fix-with-test", "pass")])
    worker, patcher = case["answers"]["worker.md"][0], \
        case["answers"]["patcher.md"][0]
    case["answers"] = {
        "worker.md": [dict(worker, say=worker["say"].replace(
            "DOUBTS:\n- none", "DOUBTS:\n- " + worker_doubt))],
        "patcher.md": [dict(patcher, say=patcher["say"].replace(
            "add returns a + b; it subtracted", patcher_did))]}
    case["git"] = git
    return case


def test_the_title_says_what_git_shows_changed_never_the_last_step_s_words(
        tmp_path, monkeypatch, capsys):
    test_golden.replay("fix-with-test", a_case(RECHECKED), tmp_path,
                       monkeypatch, capsys)
    top = head(tmp_path)
    assert top[0].endswith(": done - changed calc.py, test_calc.py"), top[0]
    assert RECHECKED not in top[0]


def test_a_place_that_is_no_git_checkout_heads_with_the_outcome_alone(
        tmp_path, monkeypatch, capsys):
    test_golden.replay("fix-with-test", a_case(RECHECKED, git=False),
                       tmp_path, monkeypatch, capsys)
    assert head(tmp_path)[0].endswith(": done")


def test_the_title_names_three_files_and_counts_the_rest():
    files = [("src\\a.py", 1, 0), ("b.py", 1, 0), ("c.py", 1, 0),
             ("d.py", 1, 0), ("e.py", 1, 0)]
    assert summary.title({"git": True, "files": files}) == \
        "changed src/a.py, b.py, c.py and 2 more"
    assert summary.title({"git": True, "files": []}) == "no file changed"
    assert summary.title({"git": False}) == ""
    accented = "caf" + chr(0xE9) + ".py"
    assert summary.title({"git": True, "files": [(accented, 1, 0)]}) == \
        "changed " + accented


def test_a_stopped_run_heads_with_where_it_stopped_as_before():
    lines = summary.build("f-1", "f", "t", [], {"git": True, "files": [
        ("a.py", 1, 0, "uncommitted")], "commits": []}, [], "1 call",
        stopped={"cause": stops.GATE, "why": "a gate said no",
                 "at": "worker.md"})
    assert lines[0] == "# f f-1: stopped: gate failed at worker.md - a gate" \
        " said no"
    assert "changed a.py" not in lines[0]


TEMPLATE_DOUBT = "<something you are not sure is right, with the options you see>"


def test_a_template_line_a_step_handed_back_is_not_on_the_head(
        tmp_path, monkeypatch, capsys):
    test_golden.replay("fix-with-test", a_case(worker_doubt=TEMPLATE_DOUBT),
                       tmp_path, monkeypatch, capsys)
    assert not any("not sure is right, with the options" in l
                   for l in head(tmp_path))


def test_a_real_doubt_beside_it_is_still_on_the_head(tmp_path, monkeypatch,
                                                    capsys):
    test_golden.replay("fix-with-test",
                       a_case(worker_doubt="usage: calc <file> may need a"
                              " check of its own"), tmp_path, monkeypatch,
                       capsys)
    assert any("usage: calc <file> may need a check of its own" in l
               for l in head(tmp_path))


def found(text, kind="needs"):
    return {"text": text, "kind": kind, "roles": ["worker"], "count": 1,
            "refs": ["TASK.md:3"], "rec": "", "size": "", "options": []}


def test_templated_reads_taught_placeholders_and_lines_of_only_placeholders():
    spans = front.taught()
    assert front.templated('<file>:<line> "<the spec line, word for word>"',
                           spans)
    assert front.templated("<what you did not check> - <why>", spans)
    assert front.templated('<file>:<line> "<the line>"', spans)
    assert front.templated("worker: <what you did not check> - <why>", spans)
    assert not front.templated("usage: calc <file> prints the sum", spans)
    assert not front.templated("the tag <div> is left open in page.html",
                               spans)
    assert not front.templated("no placeholder here", spans)
    assert not front.templated("", spans)


def test_a_templated_question_a_run_waits_on_is_said_so_never_dropped():
    lines = front.view(["# f f-1: needs the operator: ruling at worker.md"],
                       [found('<file>:<line> "<the line>"'),
                        found("<the case, and what the spec leaves open>",
                              "question")],
                       [], [], [], spans=front.taught())
    text = NL.join(lines)
    assert front.TEMPLATED in text
    assert "what the spec leaves open" not in text
    assert "<the line>" not in text


def test_a_flow_s_own_placeholder_is_taught_too(tmp_path):
    (tmp_path / "worker.md").write_text(
        "answer `TEST: <the file the new test is in>`" + NL, encoding="utf-8")
    assert "the file the new test is in" in front.taught([tmp_path])
    assert "the file the new test is in" not in front.taught()


def test_a_shell_variable_read_through_is_no_file_read():
    said = handoff._shell_reads('for f in calc.py test_calc.py; do echo "== $f";'
                                ' cat "$f"; done')
    assert said == []
    assert handoff._shell_reads("cat ${f} `ls` %F% calc.py") == \
        [("calc.py", "")]
    assert handoff._shell_reads("head -n 5 $x calc.py") == [("calc.py", "1-5")]

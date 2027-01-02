"""the head's first line says what the run changed, from git, and never a
step's own words; no line of a prompt's answer template reaches the head;
a shell variable a step read through is no file it read."""
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import snapshot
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


def test_what_the_last_product_step_did_is_under_why_and_no_part_of_the_title(
        tmp_path, monkeypatch, capsys):
    test_golden.replay("fix-with-test", a_case(), tmp_path, monkeypatch,
                       capsys)
    top = head(tmp_path)
    assert "subtracted" not in top[0]
    assert top[0].endswith(", nothing staged, 0 commits"), top[0]
    assert top[top.index("patcher did:") + 1] == "- add returns a + b; it" \
        " subtracted"
    assert any(l.startswith("changed: 2 files (calc.py, test_calc.py),")
               for l in top[:6]), top


def test_a_template_did_line_is_not_said_to_be_what_was_done(
        tmp_path, monkeypatch, capsys):
    test_golden.replay("fix-with-test", a_case("<what you changed and why>"),
                       tmp_path, monkeypatch, capsys)
    assert not any("<what you changed" in l for l in head(tmp_path))


def test_a_place_that_is_no_git_checkout_still_says_what_was_done(
        tmp_path, monkeypatch, capsys):
    test_golden.replay("fix-with-test", a_case(RECHECKED, git=False),
                       tmp_path, monkeypatch, capsys)
    top = head(tmp_path)
    assert "staged" not in top[0] and "commit" not in top[0], top[0]
    assert "- " + RECHECKED in top
    assert ("changed: not a git checkout, so what changed is not recorded"
            " here.") in top[:6]


def product_pass(did, changed, outcome="ok", step="worker.md"):
    p = {"step": step, "writes": "product", "outcome": outcome,
         "block": {"did": [did], "state": handoff.PRESENT}, "facts": {}}
    if changed is not None:
        p["facts"]["changed"] = changed
    return p


BUILT = "`--since` and the `top` command are built"
ONE_TEST = "the case the review named has a test. no product code changed"


@pytest.mark.parametrize("passes, said", [
    # a later pass that only answers a review, whatever its line says of the
    # tree: a pass that wrote one test did change it
    ([(BUILT, True), (ONE_TEST, True)], BUILT),
    ([(BUILT, True), (ONE_TEST, False)], BUILT),
    ([(BUILT, None), (ONE_TEST, None)], BUILT),
    # one that changed nothing built nothing
    ([("read the code", False), (BUILT, True)], BUILT),
    # one its gates refused, or that asked, is not the state the run went on
    ([("a first try", True, "gate failed"), (BUILT, True)], BUILT),
    ([("a guess", True, "asked"), (BUILT, True), (ONE_TEST, True)], BUILT),
    ([("a first try", True, "redo"), (BUILT, True)], BUILT),
    # one its gates passed, though something found beside it sent the run on
    ([(BUILT, True, "routed"), ("the search is in order too", True)], BUILT),
    ([("a first try", True, "gate failed"), (BUILT, True, "routed"),
      (ONE_TEST, True)], BUILT),
    ([("read the code", False, "routed"), (BUILT, True)], BUILT),
    # none got through: the newest that changed the tree
    ([("a first try", True, "gate failed"), (BUILT, True, "asked")], BUILT)])
def test_what_was_built_is_of_the_pass_that_built_not_the_last_one(passes,
                                                                   said):
    got = summary.built_by([product_pass(*p) for p in passes])
    assert got["step"] == "worker.md" and got["block"]["did"] == [said]


def test_what_was_built_is_of_the_last_product_step_of_a_flow_with_two():
    passes = [product_pass("the store", True, step="back.md"),
              product_pass("the page", True, step="page.md"),
              product_pass(ONE_TEST, True, step="page.md")]
    assert summary.built_by(passes) is passes[1]
    assert summary.built_by([]) is None


def a_repo(where):
    (where / "calc.py").write_text("def add(a, b):" + NL + "    return a + b"
                                   + NL, encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "s"]):
        subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a",
                        "-C", str(where)] + args, check=True,
                       capture_output=True)


@pytest.mark.parametrize("ingit", [True, False])
@pytest.mark.parametrize("rel", [
    "__pycache__/calc.cpython-311.pyc", "sub/__pycache__/m.cpython-311.pyc",
    "calc.pyc", ".coverage", ".coverage.host.1234",
    ".pytest_cache/v/cache/lastfailed", ".hypothesis/examples/x"])
def test_what_a_test_run_writes_on_its_own_leaves_the_fingerprint(
        tmp_path, rel, ingit):
    if ingit:
        a_repo(tmp_path)
    else:
        (tmp_path / "calc.py").write_text("x = 1" + NL, encoding="utf-8")
    before = snapshot.fingerprint(tmp_path)
    (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / rel).write_bytes(b"\0data")
    assert snapshot.fingerprint(tmp_path) == before
    (tmp_path / "calc.py").write_text("x = 2" + NL, encoding="utf-8")
    assert snapshot.fingerprint(tmp_path) != before


@pytest.mark.parametrize("rel, ingit", [
    (".coveragerc", True), (".coveragerc", False),
    ("src/not__pycache__helper.py", True), ("__pycache__x.py", True),
    ("src/calc.pyc.txt", True), ("src/calc.pyc.txt", False),
    (".coverage-notes.md", True), (".coverage-notes.md", False)])
def test_a_runner_config_or_a_name_holding_a_litter_word_moves_the_fingerprint(
        tmp_path, rel, ingit):
    if ingit:
        a_repo(tmp_path)
    else:
        (tmp_path / "calc.py").write_text("x = 1" + NL, encoding="utf-8")
    assert not snapshot.is_litter(rel)
    before = snapshot.fingerprint(tmp_path)
    (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / rel).write_text("[report]" + NL + "fail_under = 100" + NL,
                                encoding="utf-8")
    assert snapshot.fingerprint(tmp_path) != before


def test_a_tracked_bytecode_file_a_step_changes_moves_the_fingerprint(
        tmp_path):
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "x.pyc").write_bytes(b"\0one")
    a_repo(tmp_path)
    before = snapshot.fingerprint(tmp_path)
    (tmp_path / "__pycache__" / "x.pyc").write_bytes(b"\0two")
    assert snapshot.fingerprint(tmp_path) != before


def test_a_change_moves_the_fingerprint_where_git_names_files_from_the_folder(
        tmp_path):
    place = tmp_path / "sub"
    place.mkdir()
    a_repo(tmp_path)
    (place / "own.py").write_text("x = 1" + NL, encoding="utf-8")
    a_repo(tmp_path)
    subprocess.run(["git", "-C", str(tmp_path), "config", "diff.relative",
                    "true"], check=True)
    (place / "own.py").write_text("x = 2" + NL, encoding="utf-8")
    before = snapshot.fingerprint(place)
    (place / "own.py").write_text("x = 3" + NL, encoding="utf-8")
    assert snapshot.fingerprint(place) != before


@pytest.mark.parametrize("rel, tooling", [
    ("src/x.pyo", False), ("src/x.pyc", False),
    ("src/__pycache__/x.cpython-312.pyc", False),
    (".pytest_cache/v/x.pyc", True), (".hypothesis/x.pyc", True),
    (".coverage", True), (".coveragerc", True), ("conftest.py", True),
    ("src/not__pycache__helper.py", False)])
def test_what_a_tests_only_step_may_write_is_not_the_litter_list(
        rel, tooling):
    """`is_tooling` (a tests-only step's writes, the red-first gate's and the
    commit order's product files) keeps its own list: bytecode a step
    committed outside the runner's caches is product, and bytecode inside
    them is the runner's, whatever the fingerprint leaves out."""
    assert snapshot.is_tooling(rel) is tooling


@pytest.mark.parametrize("rel, product", [
    (".pytest_cache/v/x.pyc", False), (".hypothesis/x.pyc", False),
    ("src/__pycache__/x.cpython-312.pyc", True), ("src/x.pyo", True)])
def test_the_commit_order_reads_committed_bytecode_by_the_tooling_list(
        monkeypatch, rel, product):
    import types

    from agentweft.runner import commits

    def git(where, *args, given=None):
        if args[0] == "rev-list":
            return 0, "a" * 40 + "\n", ""
        return 0, rel + "\0", ""

    monkeypatch.setattr(commits, "_git", git)
    c = commits.Committer.__new__(commits.Committer)
    c.branch, c.base = "agentweft/x", "b" * 40
    c.start = types.SimpleNamespace(root=".", from_place=lambda r: r)
    said = c.evidence()
    assert said.startswith("product code first") is product, said


def test_a_product_pass_whose_only_write_is_coverage_data_is_not_the_title(
        tmp_path, monkeypatch, capsys):
    g = test_golden
    built = g.MUL_BUILT + g.block("added mul to calc.py", "test_mul.py passes")
    again = g.MUL_BUILT + g.block("re-ran the suite, nothing to change",
                                  "test_mul.py passes")
    case = dict(g.CASES[("build-feature", "redo")])
    case["answers"] = dict(case["answers"], **{"worker.md": [
        g.say(built, {"calc.py": g.WITH_MUL}),
        g.say(again, {".coverage": "data"})]})
    g.replay("build-feature", case, tmp_path, monkeypatch, capsys)
    top = head(tmp_path)
    assert top[top.index("worker did:") + 1] == "- added mul to calc.py"


def test_the_second_line_names_three_files_and_counts_the_rest():
    files = [("src\\a.py", 1, 0, "committed"), ("b.py", 1, 0, "uncommitted"),
             ("c.py", 1, 0, "untracked"), ("d.py", 1, 0, "committed"),
             ("e.py", 1, 0, "committed")]
    assert summary.files_said({"git": True, "files": files}) == \
        "5 files (src/a.py, b.py, c.py and 2 more)"
    assert summary.files_said({"git": True, "files": []}) == \
        "nothing in the tree"
    accented = "caf" + chr(0xE9) + ".py"
    assert summary.files_said({"git": True, "files": [
        (accented, 1, 0, "committed")]}) == "1 file (" + accented + ")"


@pytest.mark.parametrize("rel", [
    "pkg/__pycache__/x.cpython-314.pyc", "calc.pyo", ".coverage",
    ".pytest_cache/v/cache/lastfailed"])
def test_what_a_test_run_writes_on_its_own_is_never_the_run_s_change(
        tmp_path, rel):
    a_repo(tmp_path)
    tree = summary.Tree(tmp_path)
    (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / rel).write_bytes(b"\0data")
    (tmp_path / "pkg").mkdir(exist_ok=True)
    (tmp_path / "pkg" / "mul.py").write_text("x = 1" + NL, encoding="utf-8")
    changes = tree.changes()
    assert [f[0] for f in changes["files"]] == ["pkg/mul.py"]
    assert summary.files_said(changes) == "1 file (pkg/mul.py)"
    assert not any(rel in k[0] for k in changes["ranges"])
    assert rel not in changes["names"]


def test_files_dirty_before_the_run_and_the_runner_s_records_are_not_counted():
    before = summary.BEFORE_RUN
    files = [("README.md", 1, 0, "uncommitted, " + before),
             ("notes.txt", 3, 0, "untracked, " + before),
             ("calc.py", 2, 1, "uncommitted"),
             ("decisions.md", 9, 0, "untracked")]
    changes = {"git": True, "files": files, "commits": []}
    assert summary.run_files(changes) == (["calc.py"], 2)
    assert summary.files_said(changes) == \
        "1 file (calc.py) (and 2 changed before the run)"
    lines = summary.build("f-1", "f", "t", [], changes, [], "1 call")
    assert lines[0] == "# f f-1: done - t. nothing staged, 0 commits"
    [said] = [l for l in lines[:6] if "decisions.md" in l]
    assert said == ("changed: 1 file (calc.py) (and 2 changed before the run),"
                    " 0 commits (from git, below)" + summary.OWN_FILES
                    + "decisions.md.")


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

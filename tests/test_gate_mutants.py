"""what the gates and their small helpers say, held exactly: each case
here kills a mutant the gates' own tests let through."""
import subprocess
import sys

sys.path.insert(0, ".")
from agentweft.guardrails import gates
from agentweft.guardrails.gates import redfirst_gate as rf

NL = "\n"


def git_tree(tmp_path, name, files, ignore=""):
    root = tmp_path / name
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for rel, body in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body if isinstance(body, bytes) else body.encode())
    if ignore:
        (root / ".gitignore").write_text(ignore)
    return root


def test_said_of_names_each_state_and_what_a_late_test_counts_as():
    def one(**more):
        return rf.said_of(dict({"test": "t.py::a", "after": "green"}, **more))
    assert one(before="red", kind="AssertionError") == (
        "t.py::a: red without the fix (AssertionError), green with it")
    assert one(before="red") == (
        "t.py::a: red without the fix (kind not read), green with it")
    assert one(before="red", red_on=rf.MISSING_NAME, kind="ImportError") == (
        "t.py::a: red without the fix on a missing name (ImportError),"
        " green with it")
    assert one(before="green") == (
        "t.py::a: green without the fix, green with it")
    assert one(before="error", kind="NameError") == (
        "t.py::a: errors without the fix (NameError), green with it")
    assert one(before="error") == (
        "t.py::a: errors without the fix (), green with it")
    assert one(before="skipped") == (
        "t.py::a: skipped without the fix, green with it")
    base = {"test": "t.py::a", "before": "green", "after": "green"}
    assert rf.said_of(dict(base, counts="coverage")).endswith(
        "green with it; added after green, coverage")
    assert rf.said_of(dict(base, counts="pin")).endswith(
        "green with it; added after green, pins current behaviour, not"
        " counted as coverage")
    assert rf.said_of(dict(base, counts="pin", pin_ok="planner: kept")) \
        .endswith("not counted as coverage (allowed by planner: kept)")


def test_pin_ok_and_unstarted_read_only_what_they_name():
    said = [("planner", "PIN OK: first" + NL + "other"),
            ("worker", "PIN OK: a worker cannot excuse its own pins"),
            ("architect", "  PIN OK:   second  " + NL),
            ("ba", "PIN OK:" + NL + "PIN OK:   ")]
    assert rf.pin_ok(said) == "architect: second"
    assert rf.pin_ok([("worker", "PIN OK: no")]) == ""
    assert rf.pin_ok([("ba", None)]) == ""
    assert rf.pin_ok([("ba", "pin ok: lower case is not the line")]) == ""
    assert rf.pin_ok([]) == ""
    assert rf.pin_ok([("ba", "PIN OK: one")]) == "ba: one"
    assert rf.unstarted("not on PATH")
    assert rf.unstarted("could not start python: no such file")
    assert not rf.unstarted("red")
    assert not rf.unstarted("it could not start")
    assert not rf.unstarted("not on PATH either")


def test_named_anywhere_reads_the_python_files_git_would_lay_out(tmp_path):
    (tmp_path / "a.py").write_text("def f():" + NL + "    x = 1" + NL,
                                   encoding="utf-8")
    (tmp_path / "b.py").write_text("class K:" + NL + "    pass" + NL
                                   + "async def g():" + NL + "    pass" + NL
                                   + "obj.attr = 2" + NL
                                   + "print(used, obj.read)" + NL,
                                   encoding="utf-8")
    for name in ("f", "x", "K", "g", "attr"):
        assert rf.named_anywhere(tmp_path, name) is True, name
    for name in ("used", "read", "print", "nothere"):
        assert rf.named_anywhere(tmp_path, name) is False, name

    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "a.py").write_text("def (" + NL, encoding="utf-8")
    (bad / "b.py").write_text("y = 1" + NL, encoding="utf-8")
    assert rf.named_anywhere(bad, "nothere") is None
    assert rf.named_anywhere(bad, "y") is True

    root = git_tree(tmp_path, "t", {"a.py": "x = 1\n",
                                    "build/gen.py": "def made(): pass\n"},
                    ignore="build/\n")
    assert rf.named_anywhere(root, "made") is False
    assert rf.named_anywhere(root, "x") is True

    root = git_tree(tmp_path, "u", {"a.py": b"# caf\xe9\ndef made(): pass\n"})
    assert rf.named_anywhere(root, "made") is True


def test_py_files_lists_what_git_sees_and_skips_what_it_ignores(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path)] + list(args), check=True,
                       capture_output=True)
    git("init", "-q")
    (tmp_path / ".gitignore").write_text("skip.py" + NL, encoding="utf-8")
    (tmp_path / "pkg").mkdir()
    for name in ("one.py", "skip.py", "pkg/two.py", "notes.txt"):
        (tmp_path / name).write_text("", encoding="utf-8")
    git("add", "one.py")
    found = sorted(p.relative_to(tmp_path).as_posix()
                   for p in rf.py_files(tmp_path))
    assert found == ["one.py", "pkg/two.py"]
    assert rf.py_files(tmp_path / "not-a-repo-at-all") == []


def test_attribute_added_needs_the_name_new_where_the_error_looked(tmp_path):
    said = "AttributeError: module 'pkg.mod' has no attribute 'made'"
    start = git_tree(tmp_path, "start", {"pkg/__init__.py": "",
                                         "pkg/mod.py": "x = 1\n",
                                         "other.py": "made = 1\n"})
    now = git_tree(tmp_path, "now", {"pkg/__init__.py": "",
                                     "pkg/mod.py": "x = 1\nmade = 2\n"})
    assert rf.attribute_added(said, start, now) is True
    there = git_tree(tmp_path, "there", {"pkg/__init__.py": "",
                                         "pkg/mod.py": "made = 1\n"})
    assert rf.attribute_added(said, there, now) is False
    elsewhere = git_tree(tmp_path, "elsewhere", {"pkg/__init__.py": "",
                                                 "pkg/mod.py": "x = 1\n",
                                                 "other.py": "made = 2\n"})
    assert rf.attribute_added(said, start, elsewhere) is False
    assert rf.attribute_added(said, start, start) is False

    said = "AttributeError: 'Thing' object has no attribute 'made'"
    start = git_tree(tmp_path, "ostart", {"a.py": "class Thing: pass\n"})
    now = git_tree(tmp_path, "onow", {"a.py": "class Thing:\n"
                                             "    def made(self): pass\n"})
    assert rf.attribute_added(said, start, now) is True
    assert rf.attribute_added(said, now, now) is False
    assert rf.attribute_added(said, start, start) is False


def project_yml(where, yml):
    (where / "orchestrate").mkdir(exist_ok=True)
    (where / "orchestrate" / "project.yml").write_text(yml, encoding="utf-8")
    return where


def test_the_length_gate_holds_each_limit_alone_and_says_the_count():
    def run(opts, text):
        return gates.build(dict(opts, gate="length")).run(text)
    three = "a" + NL + "b" + NL + "c"
    r = run({"min_lines": 2}, three)
    assert r and r.ran and r.detail == "3 lines"
    assert run({"min_lines": 2}, "a" + NL + "b")
    r = run({"min_lines": 2}, "a")
    assert not r and r.detail == "1 lines, wanted 2"
    assert run({"max_lines": 0, "min_lines": 2}, three)
    r = run({"max_lines": "2"}, three)
    assert not r and r.detail == "3 lines, cap is 2"
    assert run({"max_lines": 1}, "one line of three words")
    r = run({"max_lines": -1}, three)
    assert not r and r.broke
    assert r.detail == "max_lines: -1 is not a count of lines"
    r = run({}, three)
    assert r.broke and r.detail == ("no max_lines or min_lines, so nothing"
                                    " is checked")
    assert run({"max_lines": 2}, "").detail == "the step answered nothing"


def test_the_regex_gate_reads_each_line_and_says_why_it_did_not_hold():
    def run(opts, text):
        return gates.build(dict(opts, gate="regex")).run(text)
    assert run({"pattern": "^DONE"}, "work" + NL + "DONE")
    r = run({"pattern": "("}, "x")
    assert not r and r.broke and r.detail.startswith("pattern (: ")
    assert run({}, "x").detail == "no pattern, so nothing is checked"
    assert run({"pattern": "z"}, "x").detail == "no match for z"
    assert run({"pattern": "x", "present": False}, "x").detail == (
        "matched x and should not have")
    assert run({"pattern": "x"}, " ").detail == "the step answered nothing"


def test_the_verdict_gate_hands_back_unproven_lines_on_a_fail_too():
    def run(text, **opts):
        return gates.build(dict(opts, gate="verdict")).run(text)
    r = run("PASS a" + NL + "UNSURE b" + NL + "FAIL c")
    assert not r and r.unproven == ["UNSURE b"]
    assert r.detail == "a FAIL line: FAIL c"
    long = "FAIL " + "x" * 300
    assert run(long).detail == "a FAIL line: " + long[:160]
    r = run("PASS a" + NL + "UNSURE b", passes=3)
    assert not r and r.unproven == ["UNSURE b"]
    assert r.detail == "1 PASS line, 1 unproven, wanted 3"
    assert run("PASS a" + NL + "PASS b", passes=4).detail == (
        "2 PASS lines, wanted 4")
    r = run("UNSURE b")
    assert not r and r.unproven == ["UNSURE b"]
    r = run("PASS a" + NL + "UNSURE b")
    assert r and r.detail == "1 PASS, 1 unproven, no FAIL"
    assert run("PASS a", passes=0).detail == "passes: 0 is not a count of lines"


def test_the_quote_gate_checks_a_three_word_quote_against_a_single_file(
        tmp_path):
    (tmp_path / "src.txt").write_bytes(b"the quick brown fox, caf\xe9,"
                                       b" jumps over the dog\n")
    def run(text):
        return gates.build({"gate": "quote", "source": "src.txt"},
                           where=str(tmp_path)).run(text)
    r = run('they said "quick brown fox" and "jumps over the"')
    assert r and r.ran and r.detail == "2 quoted, all in src.txt"
    r = run('they said "lazy dog sleeps"')
    assert not r and r.detail == '"lazy dog sleeps" is in no file under src.txt'
    r = run('only "two words" here')
    assert r and r.ran is False and r.detail == "nothing quoted"
    r = gates.build({"gate": "quote", "source": "gone.txt"},
                    where=str(tmp_path)).run('"three words here"')
    assert r.broke and r.detail == "gone.txt is not there to hold the quotes to"
    assert r.needs == str(tmp_path / "gone.txt")


def test_the_coverage_gate_counts_only_the_files_it_was_given(tmp_path):
    project_yml(tmp_path, "project:" + NL + "  name: p" + NL + "coverage:"
                + NL + "  overall: 50" + NL + "  critical: 100" + NL)
    report = tmp_path / "coverage.xml"
    def run(**opts):
        return gates.build(dict(opts, gate="coverage"),
                           where=str(tmp_path)).run("x")
    r = run()
    assert not r and r.issue == ("could not read the coverage report: there"
                                 " is none at " + str(report))
    report.write_text(
        "<coverage><packages><package><classes>"
        "<class><lines><line number=\"9\" hits=\"0\"/></lines></class>"
        "<class filename=\"x.py\"><lines><line number=\"1\" hits=\"0\"/>"
        "</lines></class>"
        "<class filename=\"a.py\"><lines><line number=\"1\" hits=\"-1\"/>"
        "<line number=\"2\" hits=\"1\"/><line number=\"3\"/></lines></class>"
        "</classes></package></packages></coverage>", encoding="utf-8")
    r = run(floor="critical", paths=["a.py"])
    assert not r and r.detail == "33% of 3 lines, critical floor is 100"
    assert run(floor="critical").detail == (
        "critical needs paths, the report does not know which files are"
        " critical")
    r = gates.build({"gate": "project", "name": "tests"},
                    where=str(tmp_path)).run("x")
    assert r.broke and r.detail == "project.yml has no gate tests"
    project_yml(tmp_path, "project: [" + NL)
    for gate in ({"gate": "coverage"}, {"gate": "reject"},
                 {"gate": "project", "name": "tests"}):
        r = gates.build(gate, where=str(tmp_path)).run("x")
        assert not r and r.broke and r.detail.startswith("project.yml: "), \
            (gate, r.detail)

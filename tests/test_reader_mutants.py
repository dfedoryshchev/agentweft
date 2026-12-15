"""what the result readers make of each shape of pytest output, held
exactly: each case here kills a mutant the readers' own tests let through."""
import json
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, ".")
from agentweft.guardrails import testlog, testread
from agentweft.guardrails.testread import Case

NL = "\n"
T = "tests/test_a.py::test_one"


def lines(*said):
    return NL.join(said) + NL


def test_read_exit_reads_a_passed_or_failed_run_by_its_lines():
    assert testread.read_exit(0, "1 passed", T) == Case(
        "PASSED", "call", "", "1 passed")
    console = lines("FAILED " + T + " - assert 1 == 2",
                    "FAILED " + T + " - a second line")
    assert testread.read_exit(1, console, T) == Case(
        "FAILED", "call", "assert 1 == 2", console)
    other = lines("FAILED tests/test_a.py::test_two - x")
    assert testread.read_exit(1, other, T) == Case("FAILED", "", "", other)
    assert testread.read_exit(4, other, T) is None
    assert testread.read_exit(2, other, T, expect=2) == Case(
        "FAILED", "", "", other)
    assert testread.read_exit(1, None, T) == Case("FAILED", "", "", "")
    assert testread.failed_in_call(1, console, T)
    assert not testread.failed_in_call(2, console, T)
    assert not testread.failed_in_call(1, other, T)


def test_read_exit_reads_an_error_by_its_phase_and_a_broken_file():
    setup = lines("ERROR " + T + " - fixture 'db' not found")
    assert testread.read_exit(1, setup, T) == Case(
        "ERROR", "setup", "fixture 'db' not found", setup)
    torn = lines("____ ERROR at teardown of test_one ____",
                 "ERROR " + T + " - boom")
    assert testread.read_exit(1, torn, T) == Case(
        "ERROR", "teardown", "boom", torn)
    both = lines("FAILED " + T + " - assert 0", "ERROR " + T + " - boom")
    assert testread.read_exit(1, both, T).state == "FAILED"
    broken = lines("ERROR tests/test_a.py - ImportError: no x")
    assert testread.read_exit(2, broken, T) == Case(
        "ERROR", "collection", "ImportError: no x", broken)
    assert testread.read_exit(2, broken, "tests/test_a.py") == Case(
        "ERROR", "collection", "ImportError: no x", broken)


def test_read_exit_reads_the_tally_only_when_no_line_names_a_test():
    failed = lines("=== 1 failed in 0.12s ===")
    assert testread.read_exit(1, failed, T) == Case(
        "FAILED", "call", "", failed)
    errored = lines("1 failed, 2 errors in 0.12s")
    assert testread.read_exit(1, errored, T) == Case(
        "ERROR", "", "", errored)
    assert testread.read_exit(1, lines("1 error in 3s"), T).state == "ERROR"
    assert testread.read_exit(3, failed, T) is None


def test_named_reads_what_a_line_says_of_one_test():
    assert testread.named(T, T) == ""
    assert testread.named(T + " - it broke ", T) == "it broke"
    assert testread.named(T + "[a-b] - x - y", T) == "x - y"
    assert testread.named(T + "[a - b]", T) == ""
    assert testread.named("tests/test_a.py::test_one2", T) is None
    assert testread.named("tests/test_a.py::test_two - m", T) is None
    f = "tests/test_a.py"
    assert testread.named(f + "::test_two - m", f) == "m"
    assert testread.named(f + "::test_two[p] - m", f) == "m"
    assert testread.named(f + "::test_two[a - b", f) == ""
    assert testread.named(f + " - ImportError", f) == "ImportError"
    assert testread.named(T + "[p] - m", T + "[q]") is None


def element(xml):
    return ET.fromstring(xml)


def test_case_of_reads_each_child_junit_writes():
    def case(child, classname="tests.test_a"):
        return testread.case_of(element(
            '<testcase classname="' + classname + '" name="test_one">'
            + child + "</testcase>"))
    assert case("") == Case("PASSED", "call", "", "")
    assert case('<failure message="assert 1&#10;more">trace</failure>'
                '<failure message="second"/>') == Case(
        "FAILED", "call", "assert 1", "trace")
    assert case('<error message="failed on setup with &quot;E boom&quot;">'
                "tb</error>") == Case("ERROR", "setup", "E boom", "tb")
    assert case('<error message="failed on teardown with &quot;x&quot;"/>') \
        == Case("ERROR", "teardown", "x", "")
    assert case('<error message="plain">t</error>') == Case(
        "ERROR", "setup", "plain", "t")
    assert case('<skipped type="pytest.xfail" message="later">t</skipped>') \
        == Case("XFAIL", "call", "later", "")
    assert case('<skipped type="pytest.skip" message="no db">t</skipped>') \
        == Case("SKIPPED", "call", "no db", "t")
    assert case('<skipped type="pytest.skip" message="">why&#10;'
                "more</skipped>", classname="") == Case(
        "SKIPPED", "collection", "why", "why" + NL + "more")
    trace = ("tests/test_a.py:1: in &lt;module&gt;&#10;E   x = 1&#10;"
             "E   ModuleNotFoundError: No module named 'q'&#10;")
    assert case('<error message="collection failure">' + trace + "</error>",
                classname="").said == "ModuleNotFoundError: No module named 'q'"
    assert case('<error message="m">E   just this&#10;</error>',
                classname="").said == "just this"
    assert case('<error message="m">first&#10;last line&#10;</error>',
                classname="").said == "last line"
    assert case('<error message="m"></error>', classname="").said == ""
    assert case('<failure message="#x1B[31mred#x1B[0m">'
                "#x1B[1mt#x1B[0m</failure>") == Case(
        "FAILED", "call", "red", "t")


def test_a_case_is_placed_on_the_id_pytest_gave_it():
    files = ["tests/test_a.py", "tests\\sub\\test_b.py::test_x", "notes.txt",
             "tests/./sub/../test_c.py"]
    assert testread.modules(files) == {"tests.test_a": "tests/test_a.py",
                                       "tests.sub.test_b": "tests/sub/test_b.py",
                                       "tests.test_c": "tests/test_c.py"}
    assert testread.place("tests.test_a", "test_one", files) == T
    assert testread.place("tests.test_a.TestK.Inner", "t[x::y]", files) == (
        "tests/test_a.py::TestK::Inner::t[x::y]")
    assert testread.place("", "tests.sub.test_b", files) == (
        "tests/sub/test_b.py")
    assert testread.place("", "other", files) == "other"
    assert testread.place("pkg.mod", "t", files) == "pkg.mod::t"
    assert testread.place("tests.test_ab", "t", files) == "tests.test_ab::t"
    nested = ["tests/test_a.py", "tests/test_a/test_b.py"]
    assert testread.place("tests.test_a.test_b", "t", nested) == (
        "tests/test_a/test_b.py::t")
    assert testread.dotted("a\\b/./c.py") == "a.b.c"
    assert testread.first_line("  \n  one  \ntwo") == "one"
    assert testread.first_line(None) == ""


def test_read_keeps_the_first_red_case_of_an_id(tmp_path):
    path = tmp_path / "r.xml"
    path.write_text(
        '<testsuites><testsuite tests="many">'
        '<testcase classname="tests.test_a" name="test_one">'
        '<failure message="first"/></testcase>'
        '<testcase classname="tests.test_a" name="test_one">'
        '<error message="failed on teardown with &quot;second&quot;"/>'
        "</testcase>"
        '<testcase classname="tests.test_a" name="test_two"/>'
        '<testcase classname="tests.test_a" name="test_two">'
        '<failure message="later red"/></testcase>'
        "</testsuite></testsuites>", encoding="utf-8")
    found = testread.read(path, ["tests/test_a.py"])
    assert found[T] == Case("FAILED", "call", "first", "")
    assert found["tests/test_a.py::test_two"].said == "later red"
    path.write_text("<testsuites><testsuite", encoding="utf-8")
    assert testread.read(path, ["tests/test_a.py"]) is None
    assert testread.read(tmp_path / "none.xml", []) is None


def test_of_finds_every_case_that_ran_a_named_test():
    one, two, p1 = Case("PASSED", "call", "", ""), Case("FAILED", "call",
                                                        "", ""), \
        Case("PASSED", "call", "p", "")
    broke = Case("ERROR", "collection", "ImportError", "")
    found = {T: one, "tests/test_a.py::test_two": two,
             "tests/test_a.py::test_two[1]": p1, "tests/test_a.py": broke,
             "tests/test_b.py::test_one": one}
    assert testread.of(found, "tests/./test_a.py::test_two") == (
        [two, p1], broke)
    assert testread.of(found, "tests/test_a.py::test_two[1]") == ([p1], broke)
    assert testread.of(found, "tests\\test_a.py") == ([one, two, p1], broke)
    assert testread.of(found, "tests/test_b.py") == ([one], None)
    found["tests/test_b.py"] = Case("SKIPPED", "collection", "", "")
    assert testread.of(found, "tests/test_b.py::test_one") == ([one], None)
    assert testread.fixture_missing(Case(
        "ERROR", "setup", "", "E       fixture 'db' not found")) == "db"
    assert testread.fixture_missing(Case(
        "ERROR", "call", "fixture 'db' not found", "")) == ""
    assert testread.fixture_missing(None) == ""
    assert testread.never_ran("t", "db") == "t never ran: fixture 'db' not found"
    assert testread.enforced() is (testread.SETUP_ERRORS == testread.ENFORCE)


def test_kept_runs_are_named_in_order_and_hide_what_could_be_secret(
        tmp_path, monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", "-x --token abc --key=v "
                       "--index-url=https://u:pw@host/simple -p no:x")
    monkeypatch.setenv("PY_COLORS", "1")
    monkeypatch.delenv("NO_COLOR", raising=False)
    kept = testlog.Kept(tmp_path)
    results = tmp_path / "r.xml"
    results.write_text("<testsuites/>", encoding="utf-8")
    assert kept.to("red-first", "without")("the console", str(results)) is None
    kept.keep("start-tests", "with", None, str(tmp_path / "missing.xml"))
    where = tmp_path / "results"
    assert sorted(p.name for p in where.iterdir()) == [
        "001-red-first-without.txt", "001-red-first-without.xml",
        "002-start-tests-with.txt"]
    head, _, rest = (where / "001-red-first-without.txt").read_text(
        encoding="utf-8").partition(NL)
    assert rest == "the console"
    said = json.loads(head[len("shell: "):])
    assert said["PYTEST_ADDOPTS"] == ("-x --token <hidden> --key=<hidden>"
                                      " --index-url=https://u:<hidden>@host"
                                      "/simple -p no:x")
    assert said["PY_COLORS"] == "1" and said["NO_COLOR"] is None
    assert (where / "001-red-first-without.xml").read_text(
        encoding="utf-8") == "<testsuites/>"
    assert testlog.masked(None) is None
    assert testlog.masked("--auth -x") == "--auth -x"
    assert testlog.Kept(None).keep("r", "s", "c") is None
    assert testlog.capped("Bearer abcdefgh1234") == b"Bearer <hidden>"
    monkeypatch.setattr(testlog, "CAP", 20)
    assert testlog.capped("x" * 25) == b"x" * 20 + testlog.CUT.encode("utf-8")
    assert testlog.capped("x" * 20) == b"x" * 20
    monkeypatch.setenv("AGENTWEFT_KEEP_RESULTS", " 0 ")
    assert testlog.asked() is False
    monkeypatch.setenv("AGENTWEFT_KEEP_RESULTS", "1")
    assert testlog.asked() is True


def test_the_edges_a_reader_meets_once_in_a_while(monkeypatch):
    setup = Case("ERROR", "setup", "fixture 'db' not found", "")
    assert testread.fixture_missing(setup) == "db"
    assert testread.fixture_missing(Case("ERROR", "setup", "boom",
                                         "E   boom")) == ""
    a, b = Case("PASSED", "call", "", ""), Case("FAILED", "call", "", "")
    found = {"t.py::f[1]": a, "t.py::f[2]": b, "t.py::g": a, "t.py": b,
             "u.py::f": a}
    assert testread.cases(found, "t.py::f") == [("t.py::f[1]", a),
                                                ("t.py::f[2]", b)]
    assert testread.cases(found, "t.py") == [("t.py::f[1]", a),
                                             ("t.py::f[2]", b), ("t.py::g", a)]
    assert testread.cases(found, "t.py::f[2]") == [("t.py::f[2]", b)]
    assert testread.cases(found, "t.py::C::f") == []
    monkeypatch.setattr(testlog, "CAP", 3)
    assert testlog.capped("ab" + chr(0xE9)) == b"ab" + testlog.CUT.encode("utf-8")
    monkeypatch.delenv("AGENTWEFT_KEEP_RESULTS", raising=False)
    assert testlog.asked() is True

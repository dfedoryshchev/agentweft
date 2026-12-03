"""a conftest.py over a proved test is read by its code, as a proved test
is: a comment or a reflow leaves the red proof standing. a change to its
code is observed first: the proof is kept, and the handoff's line on the
order says the proof would be dropped and why, until a run reads those
drops true; enforced, it drops the proof as before."""
import subprocess
import sys

sys.path.insert(0, ".")
from agentweft.guardrails import redorder, snapshot
from agentweft.guardrails.snapshot import _sha

NL = chr(10)
TEST = "tests/test_a.py"
CONFTEST = "tests/conftest.py"
FIXTURE = ("import pytest" + NL + NL + NL + "@pytest.fixture" + NL
           + "def value():" + NL + "    return 1" + NL)


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def an_order(tmp_path, conftest_then=FIXTURE):
    place = tmp_path / "place"
    (place / "tests").mkdir(parents=True)
    (place / "a.py").write_text("X = 1" + NL, encoding="utf-8")
    if conftest_then is not None:
        (place / CONFTEST).write_text(conftest_then, encoding="utf-8")
    git(place, "init", "-q")
    git(place, "add", "-A")
    git(place, "commit", "-qm", "start")
    start = snapshot.take(place)
    (place / TEST).write_text("def test_a(value):" + NL + "    assert value"
                              " == 2" + NL, encoding="utf-8")
    order = redorder.Order(start)
    order.proof = {"how": "gate", "step": "tester.md", "gate": "red-test",
                   "tests": {TEST: _sha((place / TEST).read_bytes())}}
    order.proof["conftests"] = order.conftests(order.proof["tests"])
    return place, order


def test_a_comment_in_the_conftest_keeps_the_proof(tmp_path):
    place, order = an_order(tmp_path)
    (place / CONFTEST).write_text("# the value the tests share" + NL
                                  + FIXTURE, encoding="utf-8")
    assert order.recheck() == ""
    assert order.proof is not None
    assert "would" not in order.said()


def test_a_reflowed_conftest_the_proof_did_not_keep_holds_it_too(tmp_path):
    place, order = an_order(tmp_path)
    del order.proof["conftests"]
    (place / CONFTEST).write_text(FIXTURE.replace("return 1", "return (1)")
                                  + NL + "# kept" + NL, encoding="utf-8")
    assert order.recheck() == ""
    assert order.proof is not None


def test_a_code_change_is_observed_and_the_proof_kept(tmp_path):
    place, order = an_order(tmp_path)
    (place / CONFTEST).write_text(FIXTURE.replace("return 1", "return 2"),
                                  encoding="utf-8")
    assert order.recheck() == ""
    assert order.proof is not None
    assert order.said().endswith(
        "; would drop it, observed only: " + CONFTEST + " is not as the"
        " proof found it")


def test_enforced_a_code_change_drops_the_proof(tmp_path, monkeypatch):
    monkeypatch.setattr(redorder, "CONFTESTS", redorder.ENFORCE)
    place, order = an_order(tmp_path)
    (place / CONFTEST).write_text(FIXTURE.replace("return 1", "return 2"),
                                  encoding="utf-8")
    assert CONFTEST in order.recheck()
    assert order.proof is None


def test_a_conftest_that_does_not_parse_is_read_by_its_bytes(tmp_path):
    place, order = an_order(tmp_path)
    (place / CONFTEST).write_text(FIXTURE + "def (" + NL, encoding="utf-8")
    assert order.recheck() == ""
    assert "would drop it" in order.said()


def test_a_kept_conftest_hash_says_its_form():
    assert redorder.code_sha(FIXTURE.encode("utf-8")).startswith("code:")
    assert redorder.code_sha(b"def (").startswith("bytes:")
    assert redorder.code_sha(None) is None


def kept_by_bytes(place, order):
    order.proof["conftests"] = {CONFTEST: _sha((place / CONFTEST)
                                               .read_bytes())}


def test_a_proof_kept_before_the_code_read_holds_an_unmoved_conftest(tmp_path):
    """a proof record from before conftests were read by their code keeps
    their bytes' hash, unmarked: read by bytes, an untouched conftest is no
    would-drop."""
    place, order = an_order(tmp_path)
    kept_by_bytes(place, order)
    assert order.recheck() == ""
    assert order.would_drop == []
    assert "would" not in order.said()


def test_a_proof_kept_before_the_code_read_sees_a_byte_change(tmp_path):
    place, order = an_order(tmp_path)
    kept_by_bytes(place, order)
    (place / CONFTEST).write_text("# a comment" + NL + FIXTURE,
                                  encoding="utf-8")
    assert order.recheck() == ""
    assert order.would_drop == [CONFTEST]


def test_a_proved_test_file_that_moved_still_drops_the_proof(tmp_path):
    place, order = an_order(tmp_path)
    (place / TEST).write_text("def test_b():" + NL + "    assert True" + NL,
                              encoding="utf-8")
    assert TEST in order.recheck()
    assert order.proof is None

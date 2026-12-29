"""no record a run keeps on disk holds the text of a file that may hold a
secret, the way the start snapshot holds none (`test_start_secrets.py`), and a
leg that picks the run up goes on without that text."""
import base64
import json
import re
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import redorder, snapshot
from test_commit_modes import COUNT_SAID, TESTER, WORKER, a_place, read
from test_commits_never import code_written, leg
from test_red_order import a_flow

NL = chr(10)
MARK = "marker-of-a-login"
LOGIN = "DSN = 'postgres://app:" + MARK + "@db/x'" + NL
REL = "tests/test_count.py"
ID = REL + "::test_count"
RED = ("import report" + NL + LOGIN + NL + NL + "def helped():" + NL
       + "    return hasattr(report, 'count')" + NL + NL + NL
       + "def test_count():" + NL + "    assert helped()" + NL)
CODED = re.compile(rb"[A-Za-z0-9+/]{40,}={0,2}")


def holders(folder):
    """-> the files under `folder` that hold MARK, plain or in base64."""
    out = []
    for p in sorted(folder.rglob("*")):
        data = p.read_bytes() if p.is_file() else b""
        blobs = [base64.b64decode(m + b"=" * (-len(m) % 4))
                 for m in CODED.findall(data)]
        if any(MARK.encode() in d for d in [data] + blobs):
            out.append(p.relative_to(folder).as_posix())
    return out


@pytest.fixture
def place(tmp_path):
    where = a_place(tmp_path / "repo")
    (where / REL).write_text(LOGIN, encoding="utf-8")
    a_flow(tmp_path, "build", TESTER + WORKER)
    return where


def red_written(place):
    (place / REL).write_text(RED, encoding="utf-8")
    return COUNT_SAID


def proved(place, folder):
    """-> the order holding the red proof of RED, as `folder` kept it."""
    order = redorder.Order(snapshot.take(place))
    red_written(place)
    nodes = order.nodes({REL: ""}, [ID])
    order.proof = {
        "how": "gate", "step": "tester.md", "gate": "red-test",
        "source": "written", "nodes": nodes, "text": order.texts(nodes),
        "tests": {REL: snapshot._sha((place / REL).read_bytes())}}
    order.save(folder)
    return order


def resumed(place, folder):
    order = redorder.Order(snapshot.take(place))
    _, order.proof = redorder.load(folder)
    order.recheck()
    return order


def test_the_red_proof_on_disk_holds_no_text_of_a_file_with_a_login(tmp_path,
                                                                    place):
    order = proved(place, tmp_path / "run")
    assert holders(tmp_path / "run") == []
    _, held = redorder.load(tmp_path / "run")
    assert held["nodes"] == order.proof["nodes"] and held["text"] == {}
    # the leg that showed it still has the text to compare with
    assert MARK in order.proof["text"][REL]


def test_a_proof_moved_to_a_rewritten_test_holds_none_either(tmp_path, place):
    order = proved(place, tmp_path / "run")
    order.proof["again"] = dict((k, order.proof[k]) for k in (
        "step", "gate", "tests", "nodes", "text"))
    order.save(tmp_path / "run")
    assert holders(tmp_path / "run") == []
    order.dropped, order.proof = order.proof, None
    order.save(tmp_path / "run")
    assert holders(tmp_path / "run") == []


def test_a_later_leg_reads_the_text_from_the_file_as_it_was_proved(tmp_path,
                                                                   place):
    proved(place, tmp_path / "run")
    order = resumed(place, tmp_path / "run")
    assert order.stands() == []
    (place / REL).write_text(RED.replace("hasattr(report, 'count')", "True"),
                             encoding="utf-8")
    assert order.stands() == [(ID, redorder.BESIDE)]


def test_a_file_changed_between_two_legs_is_held_by_its_tests_code(tmp_path,
                                                                   place):
    proved(place, tmp_path / "run")
    (place / REL).write_text(RED + NL + NL + "def test_more():" + NL
                             + "    assert True" + NL, encoding="utf-8")
    order = resumed(place, tmp_path / "run")
    assert order.proof and order.stands() == []
    (place / REL).write_text(RED.replace("assert helped()", "assert True"),
                             encoding="utf-8")
    assert order.stands() == [(ID, redorder.MOVED)]


def test_a_proof_of_a_plain_test_file_keeps_its_text(tmp_path, place):
    plain = RED.replace(LOGIN, "")
    order = redorder.Order(snapshot.take(place))
    (place / REL).write_text(plain, encoding="utf-8")
    nodes = order.nodes({REL: ""}, [ID])
    order.proof = {"how": "gate", "nodes": nodes, "text": order.texts(nodes),
                   "tests": {REL: ""}}
    order.save(tmp_path / "run")
    assert redorder.load(tmp_path / "run")[1]["text"] == {REL: plain}


def test_the_red_proof_of_a_run_and_of_the_leg_that_picks_it_up_hold_none(
        tmp_path, monkeypatch, place):
    _, _, first = leg(tmp_path, monkeypatch, place, {
        "tester.md": red_written, "worker.md": lambda p: ""})
    _, _, second = leg(tmp_path, monkeypatch, place, {
        "worker.md": code_written}, "--resume", first.name)
    for folder in (first, second):
        assert json.loads(read(folder / redorder.FILE))["proof"]["nodes"]
        assert redorder.FILE not in holders(folder)

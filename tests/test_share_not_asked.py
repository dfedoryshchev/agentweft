"""a path on a share a step's answer names is judged on its words: windows
asks the host for it as soon as anything resolves it, so a TEST line and a
handoff's cite on a share the place is not on are answered as any path outside
the place is, with no call that names the host."""
import os
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails.gates.redtest_gate import RedTestGate
from agentweft.runner import handoff, summary

NL = chr(10)
SHARES = ["//badhost/s/test_a.py", "\\\\badhost\\s\\test_a.py",
          "//?/UNC/badhost/s/test_a.py",
          "//badhost/s/caf" + chr(0xE9) + "/test_a.py"]
ON_WINDOWS = pytest.mark.skipif(os.name != "nt", reason="a share is a windows"
                                " path")


@pytest.fixture
def asked(monkeypatch):
    """-> each path naming the host an os call was handed, none let out."""
    seen = []

    def names(p):
        said = os.fspath(p) if isinstance(p, (str, bytes, os.PathLike)) else ""
        said = said.decode("utf-8") if isinstance(said, bytes) else said
        return "badhost" in said

    def watch(owner, name, answer):
        real = getattr(owner, name)

        def call(p, *a, **k):
            if not names(p):
                return real(p, *a, **k)
            seen.append(name + " " + str(p))
            return answer(p)
        monkeypatch.setattr(owner, name, call)

    def missing(p):
        raise FileNotFoundError(str(p))

    watch(os.path, "realpath", lambda p: os.path.abspath(os.fspath(p)))
    for name in ("isfile", "isdir", "exists"):
        watch(os.path, name, lambda p: False)
    for name in ("stat", "lstat", "open"):
        watch(os, name, missing)
    return seen


@ON_WINDOWS
@pytest.mark.parametrize("share", SHARES)
@pytest.mark.parametrize("red", [True, False])
def test_a_test_line_on_a_share_is_outside_the_place_and_asks_no_host(
        tmp_path, asked, share, red):
    gate = RedTestGate(command=["python", "{test}"], red=red)
    gate.where = str(tmp_path)
    r = gate.run(("FAILS: x" + NL if red else "") + "TEST: " + share + NL)
    assert not r.ok
    assert r.detail == share + " is outside " + str(tmp_path)
    assert asked == []


@ON_WINDOWS
@pytest.mark.parametrize("share", SHARES)
def test_a_share_named_whole_is_never_narrowed_by_asking_its_host(
        tmp_path, asked, share):
    class Start(object):
        hashed, root = True, tmp_path

    gate = RedTestGate(command=["python", "{test}"])
    gate.start = Start()
    assert gate.added_in(share, tmp_path) == share
    assert asked == []


@ON_WINDOWS
@pytest.mark.parametrize("share", SHARES[:2])
def test_a_cite_on_a_share_is_not_read_and_asks_no_host(tmp_path, asked,
                                                       share):
    block = handoff.parse(NL.join([
        "done", "", "HANDOFF", "DID:", "- fixed it, " + share + ":3",
        "END HANDOFF", ""]))
    assert handoff.cites(block)
    assert summary.past_end(block, str(tmp_path)) == []
    assert asked == []


def test_a_cite_in_the_long_share_form_is_cut_before_it_names_a_share():
    block = handoff.parse(NL.join([
        "done", "", "HANDOFF", "DID:", "- fixed it, " + SHARES[2] + ":3",
        "END HANDOFF", ""]))
    assert [path for path, _, _ in handoff.cites(block)] == [
        "/UNC/badhost/s/test_a.py"]


def test_a_path_outside_the_place_and_one_in_it_read_as_before(tmp_path):
    (tmp_path / "a.py").write_text("x = 1" + NL, encoding="utf-8")
    gate = RedTestGate(command=["python", "{test}"])
    gate.where = str(tmp_path)
    out = gate.run("FAILS: x" + NL + "TEST: ../b.py" + NL)
    assert out.detail == "../b.py is outside " + str(tmp_path)
    block = handoff.parse(NL.join([
        "done", "", "HANDOFF", "DID:", "- fixed it, a.py:3", "- see ../b.py:3",
        "END HANDOFF", ""]))
    assert [f["cite"] for f in summary.past_end(block, str(tmp_path))] == [
        "a.py:3"]

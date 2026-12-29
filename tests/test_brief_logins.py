"""a line the brief quotes goes into every later prompt and onto disk, so one
that holds a connection string with its password is left out as a line with a
token is, whatever its file is called."""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import brief
from test_red_first_gate import a_repo, git
from test_start_secrets import MARK, WITH_LOGIN, WITH_NONE

NL = chr(10)


def quoted(tmp_path, line):
    """-> the lines the brief quotes of a tracked file holding `line`."""
    place = a_repo(tmp_path / "repo")
    (place / "store.py").write_text("first" + NL + line + NL + "last" + NL,
                                    encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-qm", "store")
    return brief.Brief(place).quote("store.py", 1, 9)


@pytest.mark.parametrize("name", [n for n in WITH_LOGIN
                                  if n != "a private key"])
def test_a_line_with_a_login_is_not_quoted(tmp_path, name):
    out = quoted(tmp_path, WITH_LOGIN[name])
    assert out[0] == "    1: first" and MARK not in "".join(out)
    assert out[1] == "    2: " + brief.NOT_QUOTED


@pytest.mark.parametrize("name", WITH_NONE)
def test_a_line_that_only_speaks_of_a_password_is_quoted(tmp_path, name):
    assert [line.split(": ", 1)[1] for line in quoted(
        tmp_path, WITH_NONE[name])] == [
            "first"] + WITH_NONE[name].split(NL) + ["last"]

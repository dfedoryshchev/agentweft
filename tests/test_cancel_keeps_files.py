"""a cancel never takes a file from the place that the operator had before
the run, tracked or untracked: a run whose step is writing into an
untracked test file the operator kept is cancelled mid-step, and every file
the place started with is still there, holding what it held at the start or
that plus what the step wrote. the leg is a process of its own on a fake
provider."""
import json
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import door
from test_budget_pause import a_flow
from test_door import NL, fake, legs, until  # noqa: F401

pytestmark = pytest.mark.usefixtures("operator_home_for_legs")

KEPT = "def test_kept():" + NL + "    assert 1 == 1" + NL
ADDED = "def test_added():" + NL + "    assert mul(2, 3) == 6" + NL


def git(place, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t",
                    "-c", "commit.gpgsign=false"] + list(args), cwd=place,
                   check=True, capture_output=True)


def a_place_with_a_kept_file(root):
    place = root / "place"
    place.mkdir()
    (place / "calc.py").write_text("def add(a, b):" + NL
                                   + "    return a + b" + NL,
                                   encoding="utf-8")
    git(place, "init", "-q")
    git(place, "add", "calc.py")
    git(place, "commit", "-q", "-m", "start")
    (place / "test_calc.py").write_bytes(KEPT.encode("utf-8"))
    (place / "notes.txt").write_bytes(b"mine" + NL.encode("utf-8"))
    return place


def a_step_writing_into(root, target, marker):
    """-> the gate lines of a step that appends a test to `target`, says so
    in `marker`, then blocks: a step cut by the cancel mid-write."""
    script = root / "writes.py"
    script.write_text(
        "import time" + NL
        + "with open(" + json.dumps(str(target)) + ", 'a',"
        + " encoding='utf-8', newline='') as f:" + NL
        + "    f.write(" + json.dumps(ADDED) + ")" + NL
        + "open(" + json.dumps(str(marker)) + ", 'w').close()" + NL
        + "time.sleep(60)" + NL, encoding="utf-8")
    return ["gates:", "  - gate: command",
            "    command: [" + json.dumps(sys.executable).replace("\\\\", "/")
            + ", " + json.dumps(str(script)).replace("\\\\", "/") + "]"]


def test_a_cancel_mid_step_keeps_every_file_the_place_started_with(
        legs, monkeypatch):
    place = a_place_with_a_kept_file(legs)
    marker = legs / "writing"
    a_flow(legs, monkeypatch, "f",
           [("tester", a_step_writing_into(legs, place / "test_calc.py",
                                           marker)),
            ("worker", [])],
           tail=fake({"tester.md": ["done tester"],
                      "worker.md": ["done worker"]}))
    before = dict((p.name, p.read_bytes()) for p in place.iterdir()
                  if p.is_file())
    got = door.start("f", place=place, detached=True)
    assert until(lambda: marker.exists(), 60), "the step never wrote"
    found = door.cancel(got["run"])
    assert found["status"] == "cancelled"
    assert until(lambda: door.alive(got["pid"]) is False, 30)
    for name, start in before.items():
        path = place / name
        assert path.is_file(), name + " is gone after the cancel"
        now = path.read_bytes()
        assert now in (start, start + ADDED.encode("utf-8")), name
    assert (place / "test_calc.py").read_bytes() == \
        (KEPT + ADDED).encode("utf-8")

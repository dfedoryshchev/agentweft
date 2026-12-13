"""a stand-in leg never waits forever: past its bound it notes what it
waited for and ends its whole process loudly, from the main thread or any
other."""
import subprocess
import sys
from pathlib import Path

HERE = str(Path(__file__).resolve().parent)


def waited(tmp_path, in_thread):
    notes = tmp_path / "notes"
    notes.write_text("", encoding="utf-8")
    call = "wait_for(%r, 'window', secs=0.3)" % str(notes)
    if in_thread:
        call = ("import threading, time\n"
                "threading.Thread(target=lambda: " + call + ","
                " daemon=True).start()\ntime.sleep(60)")
    code = "import sys\nsys.path.insert(0, %r)\nfrom leg_stub import " \
        "wait_for\n%s\n" % (HERE, call)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True,
                       encoding="utf-8", timeout=120)
    return r, notes.read_text(encoding="utf-8")


def test_a_wait_past_its_bound_ends_the_stub_naming_what_it_waited_for(
        tmp_path):
    r, said = waited(tmp_path, False)
    assert r.returncode == 3
    assert "never window" in said and "never window" in r.stderr


def test_a_ready_thread_past_its_bound_ends_the_whole_stub(tmp_path):
    r, said = waited(tmp_path, True)
    assert r.returncode == 3 and "never window" in said

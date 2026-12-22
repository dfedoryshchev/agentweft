"""the suite under a machine's own locale: what a case sets for its child is
what the child gets, whatever locale the run itself was started in."""
import os
import subprocess
import sys

import pytest

from test_pytest_shapes import ENVS, case_env


@pytest.mark.parametrize("name", sorted(ENVS))
def test_a_shapes_case_under_locale_c_hands_its_child_utf_8_file_names(
        name):
    outer = dict(os.environ, LC_ALL="C", LANG="C")
    outer.pop("PYTHONUTF8", None)
    outer.pop("PYTHONIOENCODING", None)
    r = subprocess.run([sys.executable, "-c",
                        "import sys; print(sys.getfilesystemencoding())"],
                       capture_output=True, text=True, encoding="utf-8",
                       env=case_env(outer, name), timeout=60)
    assert r.stdout.strip() == "utf-8", (name, r.stdout, r.stderr)

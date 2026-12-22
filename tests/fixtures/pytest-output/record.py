"""re-records the pytest runs under tests/fixtures/pytest-output.

run it with the python of a venv that holds the pytest to record, from the
repo's root:

    <venv>/bin/python tests/fixtures/pytest-output/record.py

it writes the sample project below into a scratch folder, runs each recorded
shape there with that pytest, and writes <pytest version>/<name>.xml (the
junit file) and <name>.txt (the console, then a line EXIT <code>). the bytes
are pytest's own, colour escapes and non-ASCII included; only the scratch
folder's path is written as /place, so a re-recording differs in timings
alone.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
NL = chr(10)
# the sample's own marker, split as tests/test_no_expected_failure.py splits
# it: this suite marks nothing to fail, the sample project it records does
XF = "@pytest.mark.xfa" + "il"

SAMPLE = NL.join([
    "import sys",
    "import unittest",
    "",
    "import pytest",
    "",
    "",
    "@pytest.mark.parametrize(\"v\", [\"a b\", \"a-b\", \"[x]\", \"a::b\","
    " \"caf\\u00e9\", \"line\\nbreak\", \"x\" * 5000])",
    "def test_ids(v):",
    "    assert v != \"a-b\"",
    "",
    "",
    "class TestOuter:",
    "    def test_in_class(self):",
    "        assert True",
    "",
    "    class TestInner:",
    "        def test_nested(self):",
    "            assert 1 == 2",
    "",
    "",
    "class Case(unittest.TestCase):",
    "    def test_unit_ok(self):",
    "        self.assertEqual(1, 1)",
    "",
    "    def test_unit_bad(self):",
    "        self.assertEqual(1, 2)",
    "",
    "",
    "@pytest.fixture",
    "def broken_setup():",
    "    raise RuntimeError(\"setup broke\")",
    "",
    "",
    "@pytest.fixture",
    "def broken_teardown():",
    "    yield",
    "    raise RuntimeError(\"teardown broke\")",
    "",
    "",
    "def test_setup_error(broken_setup):",
    "    pass",
    "",
    "",
    "def test_after_setup_error():",
    "    pass",
    "",
    "",
    "def test_teardown_error(broken_teardown):",
    "    pass",
    "",
    "",
    "def test_fail_and_teardown(broken_teardown):",
    "    assert False",
    "",
    "",
    "@pytest.mark.skip(reason=\"marked skip\")",
    "def test_skip():",
    "    pass",
    "",
    "",
    "@pytest.mark.skipif(True, reason=\"marked skipif\")",
    "def test_skipif():",
    "    pass",
    "",
    "",
    "def test_skip_in_call():",
    "    pytest.skip(\"skipped in the call\")",
    "",
    "",
    XF + "(reason=\"known\")",
    "def test_xfail():",
    "    assert False",
    "",
    "",
    XF + "(reason=\"strict\", strict=True)",
    "def test_xpass_strict():",
    "    pass",
    "",
    "",
    XF + "(reason=\"loose\")",
    "def test_xpass_loose():",
    "    pass",
    "",
    "",
    "def test_output():",
    "    print(\"to stdout\")",
    "    print(\"to stderr\", file=sys.stderr)",
    "    assert False, \"\\x1b[31mred caf\\u00e9\\x1b[0m message\"",
    "",
])

FILE = "tests/test_shapes.py"
COLOUR = {"PY_COLORS": "1"}

# name: (pytest arguments after the junit option, extra environment)
SHAPES = {
    "colour-test_unit_bad": ([FILE + "::Case::test_unit_bad"], COLOUR),
    "colour-test_setup_error": ([FILE + "::test_setup_error"], COLOUR),
    "suite-none": ([FILE], {}),
    "suite-pycolors": ([FILE], COLOUR),
    "plan-setup_plan": (["--setup-plan", FILE], {}),
    "skip-test_skip": ([FILE + "::test_skip"], {}),
    "skip-test_skip_in_call": ([FILE + "::test_skip_in_call"], {}),
    "xfail-test_xfail": ([FILE + "::test_xfail"], {}),
    "rN-test_fail_and_teardown": (["-rN", FILE + "::test_fail_and_teardown"],
                                  {}),
    "tbno-test_teardown_error": (["--tb=no", FILE + "::test_teardown_error"],
                                 {}),
}

DROPPED = ("PY_COLORS", "NO_COLOR", "FORCE_COLOR", "PYTEST_ADDOPTS",
           "PYTEST_PLUGINS", "PYTEST_XDIST_AUTO_NUM_WORKERS")


def env(extra):
    out = {k: v for k, v in os.environ.items() if k not in DROPPED}
    out.update({"COLUMNS": "80", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
                "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"})
    out.update(extra)
    return out


def record(place, name, args, extra, into):
    junit = place / "results.xml"
    if junit.exists():
        junit.unlink()
    r = subprocess.run([sys.executable, "-m", "pytest", "-p",
                        "no:cacheprovider", "--junitxml=" + str(junit)]
                       + args, cwd=str(place), env=env(extra),
                       capture_output=True)
    console = (r.stdout + r.stderr).replace(str(place).encode(), b"/place")
    (into / (name + ".txt")).write_bytes(
        console + b"EXIT " + str(r.returncode).encode() + b"\n")
    (into / (name + ".xml")).write_bytes(junit.read_bytes()
                                         .replace(str(place).encode(),
                                                  b"/place"))


def main():
    into = HERE / pytest.__version__
    into.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        place = Path(tmp) / "place"
        (place / "tests").mkdir(parents=True)
        (place / FILE).write_text(SAMPLE, encoding="utf-8")
        for name, (args, extra) in SHAPES.items():
            record(place, name, args, extra, into)
            shutil.rmtree(place / "tests" / "__pycache__",
                          ignore_errors=True)
    print("recorded", len(SHAPES), "runs into", into)


if __name__ == "__main__":
    main()

"""every package the tests import is one that `pip install -e . -r
requirements-dev.txt`, the install ci and CONTRIBUTING.md use, puts there:
a test file whose import is in no requirements file fails to collect, and
pytest then stops the whole run."""
import ast
import pathlib
import re
import sys

ROOT = pathlib.Path(".").resolve()
TESTS = ROOT / "tests"

# a distribution whose import name is not its own
IMPORTED_AS = {"pyyaml": "yaml"}


def required():
    names = set()
    for name in ("requirements.txt", "requirements-dev.txt"):
        for line in (ROOT / name).read_text(encoding="utf-8").splitlines():
            got = re.match(r"\s*([A-Za-z0-9_.-]+)", line.split("#")[0])
            if got:
                dist = got.group(1).lower().replace("_", "-")
                names.add(IMPORTED_AS.get(dist, dist.replace("-", "_")))
    return names


def local():
    names = {p.stem for p in ROOT.glob("*.py")}
    names |= {p.name for p in ROOT.iterdir() if p.is_dir()}
    names |= {p.stem for p in TESTS.rglob("*.py")}
    return names | {p.name for p in TESTS.rglob("*") if p.is_dir()}


def imported():
    """-> {top-level module: the test files that import it} for every module
    neither the standard library nor this checkout has."""
    mine = local()
    found = {}
    for path in sorted(TESTS.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level \
                    and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                if top not in sys.stdlib_module_names and top not in mine:
                    found.setdefault(top, set()).add(
                        path.relative_to(ROOT).as_posix())
    return found


def test_the_dev_extra_and_requirements_dev_txt_are_one_list():
    said = re.search(r"(?ms)^dev = (\[.*?\])$", (ROOT / "pyproject.toml")
                     .read_text(encoding="utf-8"))
    listed = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert sorted(ast.literal_eval(said.group(1))) == sorted(
        line.strip() for line in listed.splitlines() if line.strip())


def test_the_tests_import_pytest_and_yaml():
    assert {"pytest", "yaml"} <= set(imported())


def test_every_package_a_test_imports_is_a_requirement():
    missing = {name: sorted(files) for name, files in imported().items()
               if name not in required()}
    assert not missing, missing

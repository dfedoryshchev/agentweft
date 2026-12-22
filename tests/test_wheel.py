import os
import pathlib
import shutil
import subprocess
import sys
import zipfile

import pytest

pytest.importorskip("setuptools", minversion="77")

ROOT = pathlib.Path(".").resolve()


def data_files():
    """every file under the package that is not python: the prompts the
    resolver reads at run time."""
    pkg = ROOT / "agentweft"
    # state/ holds what local runs wrote; it is ignored by git and never shipped
    return sorted(p.relative_to(ROOT).as_posix() for p in pkg.rglob("*")
                  if p.is_file() and p.suffix not in (".py", ".pyc")
                  and "__pycache__" not in p.parts
                  and p.relative_to(pkg).parts[0] != "state")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    # built from a copy so build/ and the egg-info land in the temp dir and
    # not in the checkout
    src = tmp_path_factory.mktemp("src")
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy(ROOT / name, src / name)
    shutil.copytree(ROOT / "agentweft", src / "agentweft",
                    ignore=shutil.ignore_patterns("__pycache__"))
    out = tmp_path_factory.mktemp("dist")
    subprocess.run(
        [sys.executable, "-c",
         "import sys, setuptools.build_meta as b; b.build_wheel(sys.argv[1])",
         str(out)],
        cwd=src, check=True, capture_output=True)
    made = list(out.glob("*.whl"))
    assert len(made) == 1, made
    return made[0]


@pytest.fixture(scope="module")
def wheel(built):
    with zipfile.ZipFile(built) as z:
        return set(z.namelist())


def test_the_package_has_prompts_to_ship():
    files = data_files()
    assert "agentweft/roles/library/reviewer.md" in files
    assert "agentweft/fragments/header.md" in files
    assert "agentweft/skills/output-rules/SKILL.md" in files


def test_the_wheel_carries_every_prompt_the_package_reads(wheel):
    missing = [f for f in data_files() if f not in wheel]
    assert not missing, missing


def test_the_wheel_carries_the_phase_file_and_its_seats(wheel):
    assert "agentweft/orchestrate/workflow.yaml" in wheel
    assert "agentweft/orchestrate/lead.md" in wheel
    assert "agentweft/orchestrate/agents/architect.md" in wheel
    assert "agentweft/orchestrate/project.example.yml" in wheel


@pytest.fixture(scope="module")
def installed(built, tmp_path_factory):
    """a fresh venv outside the checkout with the wheel installed in it; its
    dependencies are read from this interpreter's site-packages by path, so
    no index is needed and the checkout's own editable install is not."""
    import site
    import venv

    import httpx
    import yaml

    home = tmp_path_factory.mktemp("venv")
    # linked, not copied, on posix: a copied relocatable python 3.10 does not
    # find its standard library
    venv.EnvBuilder(with_pip=True, symlinks=os.name != "nt").create(home)
    bin_dir = home / ("Scripts" if os.name == "nt" else "bin")
    python = bin_dir / ("python.exe" if os.name == "nt" else "python")
    subprocess.run([str(python), "-m", "pip", "install", "--no-deps",
                    "--no-index", "--quiet", str(built)],
                   check=True, capture_output=True)
    purelib = subprocess.run(
        [str(python), "-c", "import sysconfig; print(sysconfig.get_paths()"
         "['purelib'])"], check=True, capture_output=True,
        text=True).stdout.strip()
    # where this host keeps them, a user's own folder included
    folders = site.getsitepackages() + [
        str(pathlib.Path(m.__file__).parent.parent) for m in (yaml, httpx)]
    # a plain path line runs none of the .pth files in those folders, so the
    # checkout's editable finder stays out
    pathlib.Path(purelib, "outer.pth").write_text(
        "\n".join(dict.fromkeys(folders)) + "\n", encoding="utf-8")
    return bin_dir


def run_installed(bin_dir, tmp_path, *args):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(exist_ok=True)
    return subprocess.run([str(bin_dir / "agentweft"), *args],
                          cwd=str(elsewhere), capture_output=True, text=True,
                          encoding="utf-8", env=env)


def test_the_installed_package_is_the_one_run(installed, tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    bin_dir = installed
    python = bin_dir / ("python.exe" if os.name == "nt" else "python")
    got = subprocess.run([str(python), "-c",
                          "import agentweft; print(agentweft.__file__)"],
                         cwd=str(tmp_path), capture_output=True, text=True,
                         encoding="utf-8", env=env, check=True)
    assert pathlib.Path(got.stdout.strip()).resolve().is_relative_to(
        bin_dir.parent.resolve()), got.stdout


@pytest.mark.parametrize("command", ["workflow", "vocab"])
def test_an_install_without_a_clone_prints_the_phases(installed, tmp_path,
                                                      command):
    got = run_installed(installed, tmp_path, command)
    assert got.returncode == 0, got.stdout + got.stderr
    assert got.stdout.strip() and not got.stderr, got.stderr

"""every command a run prints names the installed `agentweft`, so the
README's quick path installs it: a reader who follows it from a clone and
parks a run can type the carry-on line the handoff prints."""
import re
import sys
from pathlib import Path

sys.path.insert(0, ".")

README = Path(__file__).resolve().parent.parent / "README.md"


def section(text, title):
    out, inside = [], False
    for line in text.split("\n"):
        if line.startswith("## "):
            inside = line == "## " + title
            continue
        if inside:
            out.append(line)
    return out


def commands(lines):
    return [l.strip() for l in lines if l.startswith("    ")]


def test_the_five_minutes_install_the_command_before_using_it():
    lines = commands(section(README.read_text(encoding="utf-8"),
                             "five minutes"))
    installs = [n for n, l in enumerate(lines) if l == "pip install -e ."]
    uses = [n for n, l in enumerate(lines) if l.startswith("agentweft ")]
    assert installs and uses and installs[0] < uses[0], lines


def ignored():
    text = (README.parent / ".gitignore").read_text(encoding="utf-8")
    return {l.strip() for l in text.split("\n")
            if l.strip() and not l.startswith("#")}


def test_the_five_minutes_leave_git_status_clean():
    """venv writes its own .gitignore only from Python 3.13 on, and
    `python -m build` leaves dist/ beside build/."""
    lines = commands(section(README.read_text(encoding="utf-8"),
                             "five minutes"))
    [venv] = [l.split()[-1] for l in lines if l.startswith("python -m venv ")]
    assert {venv.rstrip("/") + "/", "build/", "dist/", "*.egg-info/"} \
        <= ignored()


def test_no_command_in_the_readme_is_one_a_reader_could_not_type():
    lines = commands(README.read_text(encoding="utf-8").split("\n"))
    assert [l for l in lines if l.startswith("python run.py")] == []


def docs():
    repo = README.parent
    yield README
    yield repo / "examples" / "README.md"
    yield from sorted((repo / "docs").rglob("*.md"))
    yield from sorted(p for p in (repo / "agentweft" / "integrations").rglob(
        "*") if p.is_file())


def test_no_doc_names_the_retired_provider_command(capsys):
    from agentweft.runner import cli

    assert cli.cmd_provider() == 1
    assert "agentweft doctor" in capsys.readouterr().out
    named = [str(p) for p in docs() if re.search(
        r"(run\.py|agentweft)`?\s+`?provider\b",
        p.read_text(encoding="utf-8"))]
    assert named == []

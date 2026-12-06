"""every command a run prints names the installed `agentweft`, so the
README's quick path installs it: a reader who follows it from a clone and
parks a run can type the carry-on line the handoff prints."""
from pathlib import Path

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


def test_no_command_in_the_readme_is_one_a_reader_could_not_type():
    lines = commands(README.read_text(encoding="utf-8").split("\n"))
    assert [l for l in lines if l.startswith("python run.py")] == []

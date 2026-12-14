"""every command agentweft prints names the installed command, and each one
is a command the entry point takes: run with --help it prints the usage and
starts nothing."""
import ast
import re
import runpy
import shlex
import sys
from pathlib import Path

import pytest

from agentweft.runner import cli, engine, ending

ROOT = Path(__file__).resolve().parent.parent
LEGS = ROOT / "tests" / "fixtures" / "front-1205" / "records" / ".legs"
PRINTED = re.compile(r"^\s+(?:python run\.py|agentweft) (.+)$")


def usage_text(capsys):
    cli.cmd_help()
    return capsys.readouterr().out


def usage_commands(text):
    out = []
    for line in text.splitlines():
        first = re.split(r"\s{2,}", line.strip())[0]
        if not first.startswith("agentweft "):
            continue
        words = []
        for w in first.split()[1:]:
            if w.startswith("["):
                break
            words.append(w)
        verbs = words[0].split("|") if words else [""]
        for verb in verbs:
            out.append([verb] + words[1:])
    return out


def carried_on():
    out = []
    for path in sorted(LEGS.glob("*.out")):
        for line in path.read_text(encoding="utf-8").splitlines():
            found = PRINTED.match(line)
            if found:
                out.append(shlex.split(found.group(1)))
    return out


@pytest.fixture
def no_run(monkeypatch):
    started = []

    def main(*a, **kw):
        started.append(list(sys.argv))
        return 99

    monkeypatch.setattr(engine, "main", main)
    return started


def helped(argv, capsys, no_run, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["agentweft"] + argv)
    code = cli.entrypoint()
    out = capsys.readouterr().out
    assert no_run == [], argv
    assert code == 0, (argv, out)
    assert out.startswith("usage:"), (argv, out)


def test_no_printed_usage_line_names_python_run_py(capsys):
    text = usage_text(capsys)
    assert "python run.py" not in text
    assert len(usage_commands(text)) > 15


def test_a_flow_given_help_prints_the_usage_and_starts_no_run(
        capsys, no_run, monkeypatch):
    helped(["fix-with-test", "--help"], capsys, no_run, monkeypatch)
    helped(["build-feature", "--task", "x", "-h"], capsys, no_run,
           monkeypatch)


def test_help_given_as_a_flag_value_is_that_value(capsys, no_run,
                                                  monkeypatch):
    monkeypatch.setattr(sys, "argv", ["agentweft", "fix-with-test", "--task",
                                      "--help"])
    assert cli.entrypoint() == 99
    assert no_run == [["agentweft", "fix-with-test", "--task", "--help"]]


def test_every_usage_command_takes_help(capsys, no_run, monkeypatch):
    found = usage_commands(usage_text(capsys))
    assert len(found) > 15
    for argv in found:
        if argv[0] == "init":
            continue
        helped(argv + ["--help"], capsys, no_run, monkeypatch)


def test_init_help_is_its_own_part(capsys, no_run, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["agentweft", "init", "--help"])
    assert cli.entrypoint() == 0
    assert "--yes" in capsys.readouterr().out and no_run == []


def test_every_recorded_carry_on_command_takes_help(capsys, no_run,
                                                    monkeypatch):
    found = carried_on()
    assert len(found) >= 3
    for argv in found:
        helped(argv + ["--help"], capsys, no_run, monkeypatch)


def flags_in(text):
    return set(re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", text))


def test_every_flag_a_recorded_carry_on_line_uses_is_in_the_usage(capsys):
    text = usage_text(capsys)
    used = set(w for argv in carried_on() for w in argv
               if w.startswith("--"))
    assert "--answer" in used
    assert sorted(used - flags_in(text)) == []


def test_every_flag_the_parser_takes_a_value_for_is_in_the_usage(capsys):
    assert sorted(set(cli.VALUED) - flags_in(usage_text(capsys))) == []


PKG = ROOT / "agentweft"
ARGV_NAMES = ("argv", "given", "rest", "words", "args")


def flag_of(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str) \
            and re.match(r"^--[a-z][a-z-]*$", node.value):
        return node.value
    return None


def reads_argv(node):
    text = ast.unparse(node)
    return "argv" in text or (isinstance(node, ast.Name)
                              and node.id in ARGV_NAMES)


def flags_read(path):
    """-> every flag literal `path` reads off a command line: `"--x" in
    argv`, `value("--x")` / `valued(..., "--x")`, `argv.index("--x")`, and a
    module-level `X = "--x"` or `X_FLAGS = ("--x", ...)`. an argument list
    built for git, rg or claude is none of these."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and flag_of(node.left) and any(
                isinstance(op, (ast.In, ast.NotIn)) for op in node.ops) \
                and any(reads_argv(c) for c in node.comparators):
            out.add(flag_of(node.left))
        elif isinstance(node, ast.Call):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else (
                f.attr if isinstance(f, ast.Attribute) else "")
            if name in ("value", "valued") or (
                    name == "index" and reads_argv(f.value)):
                out.update(flag_of(a) for a in node.args if flag_of(a))
    for node in tree.body:
        if not isinstance(node, ast.Assign) or not all(
                isinstance(t, ast.Name) for t in node.targets):
            continue
        names = [t.id for t in node.targets]
        if flag_of(node.value):
            out.add(flag_of(node.value))
        elif isinstance(node.value, ast.Tuple) and any(
                n.endswith("FLAGS") for n in names):
            out.update(flag_of(e) for e in node.value.elts if flag_of(e))
    return out


def flags_under(folder, *names):
    found = {}
    for path in sorted(folder.glob("*.py")):
        if not names or path.name in names:
            for flag in flags_read(path):
                found.setdefault(flag, path.name)
    return found


def test_the_flag_scan_finds_every_form_it_reads(tmp_path):
    src = tmp_path / "x.py"
    src.write_text(
        "import sys\nFORCE = \"--one\"\nMY_FLAGS = (\"--two\", \"--three\")\n"
        "def f(argv, given):\n"
        "    a = \"--four\" in sys.argv\n"
        "    b = value(\"--five\")\n"
        "    c = valued(argv, \"--six\")\n"
        "    d = argv.index(\"--seven\")\n"
        "    e = \"--eight\" not in given\n"
        "    git = [\"git\", \"--no-pager\", \"log\"]\n"
        "    return \"--nine\" in git\n", encoding="utf-8")
    assert flags_read(src) == {"--one", "--two", "--three", "--four",
                               "--five", "--six", "--seven", "--eight"}


def test_every_flag_the_runner_reads_is_in_the_usage(capsys):
    found = flags_under(PKG / "runner")
    assert {"--answer", "--resume", "--goal", "--relayed"} <= set(found)
    missing = sorted(f + " (" + found[f] + ")" for f in
                     set(found) - flags_in(usage_text(capsys)))
    assert missing == []


def test_every_flag_bench_reads_is_in_the_usage_it_prints(capsys):
    from agentweft.bench import __main__ as bench

    found = flags_under(PKG / "bench")
    assert {"--pairs", "--twin", "--mutants", "--out"} <= set(found)
    assert sorted(set(found) - flags_in(bench.USAGE)) == []
    assert cli.COMMANDS["bench"]() == 1
    assert capsys.readouterr().out.startswith(bench.USAGE)
    assert "`agentweft bench` alone prints every form of it and its flags" \
        in " ".join(usage_text(capsys).split())


def test_every_flag_evals_reads_is_in_the_usage_it_prints(capsys,
                                                         monkeypatch):
    from agentweft.evals import __main__ as evals

    found = flags_under(PKG / "evals", "__main__.py")
    assert {"--record", "--case", "--accept"} <= set(found)
    monkeypatch.setattr(sys, "argv", ["agentweft.evals"])
    assert evals.main() == 1
    assert sorted(set(found) - flags_in(capsys.readouterr().out)) == []


HELP_WORDS = ("help", "--help", "-h")
RETIRED = ("provider",)


def test_every_command_the_entry_point_takes_is_in_the_usage(capsys):
    listed = set(argv[0] for argv in usage_commands(usage_text(capsys)))
    taken = set(cli.COMMANDS) - set(HELP_WORDS) - set(RETIRED)
    assert "mcp" in taken
    assert sorted(taken - listed) == []


def test_run_py_given_help_prints_the_usage_and_starts_no_run(
        capsys, monkeypatch):
    import agentweft.runner as runner

    started = []
    monkeypatch.setattr(runner, "main", lambda: started.append(1) or 99)
    monkeypatch.setattr(sys, "argv", ["run.py", "fix-with-test", "--help"])
    with pytest.raises(SystemExit) as ended:
        runpy.run_path(str(ROOT / "run.py"), run_name="__main__")
    assert ended.value.code == 0 and started == []
    assert capsys.readouterr().out.startswith("usage:")


def test_the_carry_on_command_names_the_installed_command(monkeypatch):
    """a resume reads no schedule, so the schedule's `--force` is not
    carried on: there it would only skip the record, flow and connectors
    checks."""
    monkeypatch.setattr(sys, "argv", ["agentweft", "demo", "--force"])
    assert ending.resume_command("demo", "demo-1") == \
        "agentweft demo --resume demo-1"

"""odd words thrown at the command line's readers: a run's flags (cli.py
and begin.py read them), the door verbs (doorcli.py) and the other verbs.
whatever the words, the command ends in an exit code and says what is wrong
in its own words; it never ends in a traceback. a cap is taken only as a
whole number, and a run id that names no one folder is refused by every
door verb.

the words are those a shell can pass: no NUL, and no word past the 255
bytes a file name takes. left out, as still open (15 Dec bug hunt,
runner-cli): `--since` with a digit that is no decimal digit (item 13),
`step` on a flow or step that is not there (item 7) and `verify` of a name
that is no run id (item 12); and `--flows` given last with no folder, as
listed with this file's findings.
"""
import io
import os
import sys
import traceback
from contextlib import redirect_stderr, redirect_stdout

import pytest
from hypothesis import HealthCheck, given, note, seed, settings
from hypothesis import strategies as st

sys.path.insert(0, ".")
from agentweft.runner import begin, cli, doorcli, engine, prompts

SEED = 20261221
RUNS = settings(max_examples=300, deadline=30000, derandomize=False,
                suppress_health_check=[HealthCheck.function_scoped_fixture,
                                       HealthCheck.too_slow])
# a cap that is taken runs the flow, a step at a time
STARTS = settings(RUNS, max_examples=60)

ODD = ["", " ", "-1", "-0", "1.5", "99999999999999999999", "\u0661",
       "\uff15", "1e3", "0x10", "+5", "5 ", "inf", "true", '"5"', "1_0",
       "0", "--force", "--json", "-h", "..", ".", "../x", "/", "~",
       "a=b,a=c", "=", ",", "a=", "=b", "a\nb", "a\rb", "a b", "x" * 200,
       "caf\u00e9", "\u202e", "keep", "revert-tests", "json"]


def shell_word(word):
    return "\x00" not in word and len(
        word.encode("utf-8", "surrogatepass")) <= 255 and not any(
        "\ud800" <= c <= "\udfff" for c in word)


words = st.one_of(st.sampled_from(ODD), st.text(max_size=10)) \
    .filter(shell_word)


def drive(argv, monkeypatch):
    """-> (the exit code, what was printed, the traceback or None)."""
    monkeypatch.setattr(sys, "argv", list(argv))
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    out = io.StringIO()
    code, tb = None, None
    try:
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = cli.entrypoint()
    except SystemExit as e:
        code = e.code
    except BaseException:
        tb = traceback.format_exc()
    return code, out.getvalue(), tb


@pytest.fixture
def here(tmp_path, monkeypatch):
    flow = tmp_path / "flows" / "f"
    flow.mkdir(parents=True)
    (flow / "a.md").write_text("you are a. {TASK}\n", encoding="utf-8")
    (flow / "flow.yaml").write_text(
        "name: f\nsteps:\n  - role: a\n    prompt: a.md\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setattr(engine, "call", lambda prompt, timeout=None, cap=3,
                        step="?", provider=None: ("done\n", False))
    return tmp_path


RUN_FLAGS = ["--flows", "--workdir", "--task", "--task-file", "--connector",
             "--connector-for", "--tier-for", "--model-for", "--effort-for",
             "--skip-tests", "--continue", "--max-calls", "--max-tokens",
             "--on-stop", "--target", "--output-format", "--force-owner",
             "--answer", "--answer-file", "--relayed", "--skip", "--goal",
             "--goal-file", "--resume", "--worktree", "--keep-warm"]


@seed(SEED)
@RUNS
@given(flag=st.sampled_from(RUN_FLAGS),
       given_=st.lists(st.one_of(st.none(), words), min_size=1, max_size=2))
def test_a_run_flag_with_any_value_ends_in_an_exit_code(here, monkeypatch,
                                                        flag, given_):
    argv = ["agentweft", "f", "--force"] + (
        [] if flag == "--task" else ["--task", "t"])
    for word in given_:
        argv += [flag] + ([] if word is None else [word])
    if argv[-1] == "--flows":
        argv.append("flows")
    code, out, tb = drive(argv, monkeypatch)
    note(out)
    assert tb is None, tb
    assert isinstance(code, int) and out.strip(), (code, out)


@seed(SEED)
@STARTS
@given(flag=st.sampled_from(["--max-calls", "--max-tokens"]), word=words)
def test_a_cap_is_taken_only_as_a_whole_number(here, monkeypatch, flag,
                                               word):
    code, out, tb = drive(["agentweft", "f", "--force", "--task", "t", flag,
                           word], monkeypatch)
    assert tb is None, tb
    if code == 0:
        assert word.isdigit(), (word, out)
    if not word.isdigit():
        assert code == 1 and out.strip().splitlines()[-1] == (
            flag + " needs a whole number, 0 for no cap"), out


VERBS = ["status", "events", "questions", "answer", "cancel", "report",
         "resume"]
run_ids = st.one_of(st.sampled_from(["", "-x", "a\nb", "..", ".", "a/..",
                                     "/tmp", "a\\b", "a\x7f", "~", "a b",
                                     "\u0661", "x" * 201, "x" * 150]),
                    st.text(max_size=12)).filter(shell_word)
extras = st.lists(st.one_of(st.sampled_from(
    ["--json", "--since", "--option", "--text", "--file", "--question",
     "--relayed", "raise", "go", "1", "-1", "", "..", "a\nb"]), words),
    max_size=3).filter(lambda ws: not any(
        w.isdigit() and not w.isdecimal() for w in ws))


@seed(SEED)
@RUNS
@given(verb=st.sampled_from(VERBS), run=run_ids, rest=extras)
def test_a_door_verb_with_any_words_ends_in_an_exit_code(here, monkeypatch,
                                                         verb, run, rest):
    code, out, tb = drive(["agentweft", verb, run] + rest, monkeypatch)
    note(out)
    assert tb is None, tb
    assert isinstance(code, int) and out.strip(), (code, out)
    if run and not run.startswith("-") and begin.no_name(run) \
            and not cli.asks_help(["agentweft", verb, run] + rest):
        assert code == 1 and " is not a run id: " in out, out


@seed(SEED)
@RUNS
@given(verb=st.sampled_from(["show", "list", "size", "worktree", "client",
                             "spend", "workflow", "vocab", "settings",
                             "provider", "help"]),
       rest=st.lists(st.one_of(st.sampled_from(
           ["f", "a", "--json", "--brief", "--resolved", "--workdir",
            "--flows", "flows", "remove", "--force", "guard", "ready",
            "claude-code", "--since", "--flow", "--ranking", "--model-for",
            "a=x", "--connector", "..", "", "a\nb", "--tier-for", "a=light",
            "--effort-for", "a=max", "nosuch"]), words), max_size=4))
def test_any_other_verb_with_any_words_ends_in_an_exit_code(
        here, monkeypatch, verb, rest):
    if rest and rest[-1] == "--flows":
        rest = rest + ["flows"]
    code, out, tb = drive(["agentweft", verb] + rest, monkeypatch)
    note(out)
    assert tb is None, tb
    assert isinstance(code, int), code


@seed(SEED)
@RUNS
@given(argv=st.lists(st.one_of(st.sampled_from(
    sorted(cli.VALUED) + ["--help", "-h", "init", "f"]), words), max_size=6))
def test_help_is_asked_only_by_a_help_word_that_is_no_flag_s_value(argv):
    asked = cli.asks_help(["agentweft"] + argv)
    for n, word in enumerate(argv):
        if word in cli.HELP and not (n and argv[n - 1] in cli.VALUED) \
                and not (n > 1 and argv[n - 2] == "--skip"):
            assert asked, argv
            return
    assert not asked, argv


@seed(SEED)
@RUNS
@given(argv=st.lists(words, max_size=5), flag=st.sampled_from(
    ["--since", "--text", "--file", "--option", "--question", "--relayed"]))
def test_a_door_flag_s_value_is_the_word_after_it(argv, flag):
    said = doorcli.value(flag, ["agentweft"] + argv)
    if flag not in argv:
        assert said is None
        return
    i = argv.index(flag)
    assert said == (argv[i + 1] if i + 1 < len(argv) else "")

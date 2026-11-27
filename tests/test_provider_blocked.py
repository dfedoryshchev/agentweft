"""a step the provider answered without the model running (a prompt hook
or a policy in the operator's own settings refused the prompt: 0 turns, 0
output tokens) stops the run under its own cause, `provider blocked`, with
its own outcome word, no traceback, no send-back and no retro: the provider
is what is broken, and a retro would meet the same block."""
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import loop, stops

import test_golden
from test_not_the_models_answer import FIRST, NOTICE

BLOCKED = "provider blocked"
# the recorded blocked page's shape (scrubbed): success, not an error, the
# notice and the prompt echoed under it as the result, no turn, no token
BLOCKED_PAGE = {"say": "", "writes": {}, "exit": 0, "error": {
    "type": "result", "subtype": "success", "is_error": False,
    "result": NOTICE, "num_turns": 0, "total_cost_usd": 0,
    "duration_ms": 62, "stop_reason": None,
    "usage": {"input_tokens": 0, "output_tokens": 0,
              "cache_read_input_tokens": 0,
              "cache_creation_input_tokens": 0},
    "modelUsage": {}}}


def blocked_run(tmp_path, monkeypatch, capsys):
    printed = []
    monkeypatch.setattr(loop.traceback, "print_exc",
                        lambda *a, **kw: printed.append("traceback"))
    case = test_golden.ending("fix-with-test", [BLOCKED],
                              [BLOCKED_PAGE])
    got = test_golden.replay("fix-with-test", case, tmp_path, monkeypatch,
                             capsys)
    return got, printed


def test_a_blocked_step_stops_under_its_own_cause_with_no_traceback(
        tmp_path, monkeypatch, capsys):
    got, printed = blocked_run(tmp_path, monkeypatch, capsys)
    assert printed == []
    assert got["exit"] == stops.EXIT_STOP
    head = got["handoff"][0]
    assert ": stopped: provider blocked at worker.md" in head, head
    assert "Fatal" not in head and "tool fault" not in head
    assert FIRST in head
    [line] = [s for s in got["steps"] if s["step"] == "worker.md"]
    assert (line["cause"], line["outcome"]) == (BLOCKED, "blocked")


def test_a_blocked_run_is_not_sent_back_and_runs_no_retro(
        tmp_path, monkeypatch, capsys):
    got, _ = blocked_run(tmp_path, monkeypatch, capsys)
    assert [s["step"] for s in got["steps"]] == ["worker.md"]
    assert any("retro not run: the run stopped on provider blocked" in l
               for l in got["printed"])


def test_the_head_says_what_the_operator_does_about_it(tmp_path, monkeypatch,
                                                      capsys):
    got, _ = blocked_run(tmp_path, monkeypatch, capsys)
    top = "\n".join(got["handoff"])
    assert "recommendation: change the setting that blocked the prompt" in top


def test_a_crash_of_the_runner_s_own_still_prints_its_traceback(
        tmp_path, monkeypatch, capsys):
    printed = []
    monkeypatch.setattr(loop.traceback, "print_exc",
                        lambda *a, **kw: printed.append("traceback"))
    case = test_golden.ending("fix-with-test", [stops.EXCEPTION],
                              [test_golden.fatal()])
    test_golden.replay("fix-with-test", case, tmp_path, monkeypatch, capsys)
    assert printed == ["traceback"]

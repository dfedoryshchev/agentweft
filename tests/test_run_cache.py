"""what a run keeps of the answers it got, and when a failed go is tried
again."""
import json
import sys

import httpx
import pytest

sys.path.insert(0, ".")
from agentweft.evals import harness
from agentweft.providers import cli_provider
from agentweft.providers.base import Provider, Reply
from agentweft.roles import resolver
from agentweft.runner import engine, errors, prompts, state

CLAUDE = "provider:\n  provider: cli\n  command: claude\n  model: m-small\n"
FAKE = "provider:\n  provider: fake\n"


def answer(text):
    return (0, json.dumps({"type": "result", "is_error": False,
                           "result": text, "session_id": "s-1",
                           "usage": {"input_tokens": 5, "output_tokens": 1}})
            .encode("utf-8"), b"")


def a_flow(tmp_path, monkeypatch, name, steps, tail=FAKE):
    d = tmp_path / "flows" / name
    d.mkdir(parents=True)
    body = "name: " + name + "\nsteps:\n"
    for role in steps:
        body = body + "  - role: " + role + "\n    prompt: " + role + ".md\n"
        (d / (role + ".md")).write_text("# " + role + "\n\ndo it.\n",
                                        encoding="utf-8")
    (d / "flow.yaml").write_text(body + tail, encoding="utf-8")
    (d / "instructions.md").write_text("the " + name + " flow.\n",
                                       encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(sys, "argv", ["run.py", name, "--force"])


def run_for(name):
    spec = engine.config(name)
    by_role = resolver.resolve(spec.raw, prompts.flow_path(name))
    return engine.Run(name, spec, by_role)


class Scripted(Provider):
    """hands back the replies it was given, in order, the last one for good."""

    name = "scripted"

    def __init__(self, *replies):
        Provider.__init__(self)
        self.replies = list(replies)
        self.asked = 0

    def ask(self, prompt, timeout=None):
        self.asked += 1
        return self.replies.pop(0) if len(self.replies) > 1 \
            else self.replies[0]


def slept_through(monkeypatch):
    slept = []
    real = engine.retry
    monkeypatch.setattr(engine, "retry",
                        lambda fn, cap=3: real(fn, cap, sleep=slept.append))
    return slept


# the cache


def test_two_runs_on_different_providers_each_get_their_own_answer(
        tmp_path, monkeypatch):
    a_flow(tmp_path, monkeypatch, "same", ["worker"])
    first, _, _ = engine.run_once("same", provider={"provider": "fake",
                                                    "reply": "from a\n"})
    second, budget, _ = engine.run_once("same", provider={"provider": "fake",
                                                          "reply": "from b\n"})
    assert (first, second) == ("from a\n", "from b\n")
    assert budget.calls == 1


def test_two_runs_on_the_same_provider_do_not_share_answers(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, "twice", ["worker"], tail=CLAUDE)
    cli = fake_cli(answer("first\n"), answer("second\n"))
    first, _, _ = engine.run_once("twice")
    second, budget, _ = engine.run_once("twice")
    assert (first, second) == ("first\n", "second\n")
    assert len(cli.calls) == 2 and budget.calls == 1


def test_a_redo_inside_one_run_still_comes_from_the_cache(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, "again", ["worker"],
           tail=CLAUDE + "continue: fresh\n")
    cli = fake_cli(answer("done\n"))
    run = run_for("again")
    run.step("worker.md")
    again = run.step("worker.md")
    assert again.meta["cached"] is True and len(cli.calls) == 1


def test_a_go_that_carries_its_session_on_is_asked_again(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, "again", ["worker"], tail=CLAUDE)
    cli = fake_cli(answer("done\n"), answer("done\n"))
    run = run_for("again")
    run.step("worker.md")
    again = run.step("worker.md")
    assert not again.meta.get("cached") and len(cli.calls) == 2


def test_the_same_prompt_to_two_providers_in_one_run_is_asked_of_both(
        tmp_path, monkeypatch):
    a_flow(tmp_path, monkeypatch, "pair", ["worker"])
    run = run_for("pair")
    a, b = Scripted(Reply("from a")), Scripted(Reply("from b"))
    assert run.ask("p", "worker.md", a) == ("from a", False)
    assert run.ask("p", "worker.md", b) == ("from b", False)
    assert run.ask("p", "worker.md", a) == ("from a", True)
    assert (a.asked, b.asked) == (1, 1)


def test_an_answer_given_up_on_is_not_cached(tmp_path, monkeypatch,
                                            fake_cli):
    a_flow(tmp_path, monkeypatch, "flaky", ["worker"], tail=CLAUDE)
    slept_through(monkeypatch)
    run = run_for("flaky")
    cli = fake_cli(*([(1, b"", b"overloaded")] * run.retries
                     + [answer("done\n")]))
    assert not run.step("worker.md")
    later = run.step("worker.md")
    assert (later.output, later.meta["cached"]) == ("done\n", False)
    assert len(cli.calls) == run.retries + 1


def test_a_call_with_no_cache_keeps_nothing():
    p = Scripted(Reply("one"), Reply("two"))
    assert engine.call("p", provider=p) == ("one", False)
    assert engine.call("p", provider=p) == ("two", False)


def test_the_process_holds_no_answers_of_its_own():
    assert not hasattr(engine, "CACHE")


def test_two_eval_cases_on_one_flow_do_not_share_answers(monkeypatch):
    case = harness.load_case(harness.cases_for("weekly-digest")[0])
    # a case with a recording replays it and never asks the provider set here
    case["recording"] = None
    seen = []
    for word in ("first", "second"):
        case["provider"] = {"provider": "fake", "reply": (
            "VERDICT: ok\n\n## what changed\n- a.md | changed | " + word
            + "\n\n## needs me\n- b.md | needs-me | y\n"),
            "replies": {"planner.md": "TASK: a.md\nFILES:\n- a.md\n\n"
                                      "TASK: b.md\nFILES:\n- b.md\n"}}
        out, budget, _ = harness.run_flow_for("weekly-digest", case)
        seen.append((out, budget.calls))
    assert seen[0][0] != seen[1][0]
    assert seen[0][1] == seen[1][1]


# going again


def test_the_last_failed_go_is_not_followed_by_a_wait():
    slept = []
    assert engine.retry(lambda: (False, ""), cap=3, sleep=slept.append) == ""
    assert slept == [2, 4]


def test_a_go_that_answers_second_waits_once():
    slept = []
    goes = iter([(False, ""), (True, "yes")])
    assert engine.retry(lambda: next(goes), cap=3, sleep=slept.append) == "yes"
    assert slept == [2]


def test_a_cap_of_one_never_waits():
    slept = []
    engine.retry(lambda: (False, ""), cap=1, sleep=slept.append)
    assert slept == []


def test_a_reply_marked_not_retryable_is_asked_once(monkeypatch):
    slept = slept_through(monkeypatch)
    # the words would read as a timeout; the field says otherwise
    p = Scripted(Reply("", detail="timed out talking to it", retryable=False))
    with pytest.raises(errors.Fatal):
        engine.call("p", provider=p)
    assert p.asked == 1 and slept == []


def test_a_reply_marked_retryable_is_tried_again_whatever_it_says(
        monkeypatch):
    slept_through(monkeypatch)
    p = Scripted(Reply("", detail="401 unauthorized", retryable=True),
                 Reply("done"))
    assert engine.call("p", provider=p) == ("done", False)
    assert p.asked == 2


def test_the_field_is_read_before_the_words():
    assert errors.kind_of(Reply("", detail="timed out",
                                retryable=False)) is errors.Fatal
    assert errors.kind_of(Reply("", detail="not found",
                                retryable=True)) is errors.Transient
    assert errors.kind_of(Reply("", detail="not found")) is errors.Fatal
    assert errors.kind_of(Reply("", detail="limit", retryable=True,
                                outage="unknown")) is errors.Outage


def test_a_command_that_is_not_there_is_asked_once(tmp_path, monkeypatch,
                                                  fake_cli):
    a_flow(tmp_path, monkeypatch, "missing", ["worker"], tail=CLAUDE)
    slept = slept_through(monkeypatch)
    cli = fake_cli((FileNotFoundError(), b"", b""))
    run = run_for("missing")
    with pytest.raises(errors.Fatal, match="not on PATH"):
        run.step("worker.md")
    assert len(cli.calls) == 1 and slept == []


def test_a_go_that_failed_for_good_is_still_charged(tmp_path, monkeypatch,
                                                    fake_cli):
    """a go that may have reached a model (its transcript was written) is
    charged an estimate; one that left no transcript and printed nothing is
    a call at 0 tokens. both are calls."""
    from agentweft.providers import cli_provider

    a_flow(tmp_path, monkeypatch, "refused", ["worker"], tail=CLAUDE)
    slept_through(monkeypatch)
    fake_cli((1, b"", b"overloaded"), (1, b"", b"invalid api key"))
    run = run_for("refused")
    with pytest.raises(errors.Fatal):
        run.step("worker.md")
    assert run.budget.calls == 2
    assert run.budget.unworked == {"transient": 1, "fatal": 1}
    assert run.budget.unreported == {}

    monkeypatch.setattr(cli_provider, "no_transcript", lambda *a, **k: False)
    fake_cli((1, b"", b"overloaded"), (1, b"", b"invalid api key"))
    run = run_for("refused")
    with pytest.raises(errors.Fatal):
        run.step("worker.md")
    assert run.budget.calls == 2
    assert run.budget.unreported == {"transient": 1, "fatal": 1}


def test_the_api_provider_with_no_key_is_not_retried(monkeypatch):
    from agentweft.providers.api_provider import ApiProvider

    monkeypatch.delenv("API_KEY", raising=False)
    assert ApiProvider().ask("p").retryable is False


@pytest.mark.parametrize("raised, again", [
    (httpx.UnsupportedProtocol("missing an 'http://' or 'https://'"), False),
    (httpx.RemoteProtocolError("server disconnected"), True),
    (httpx.ConnectError("connection refused"), True),
])
def test_an_api_call_that_never_got_an_answer_says_whether_to_go_again(
        monkeypatch, raised, again):
    from agentweft import providers

    monkeypatch.setenv("API_KEY", "k")
    monkeypatch.setenv("MODEL", "m")

    def fails(*a, **kw):
        raise raised

    monkeypatch.setattr(httpx, "post", fails)
    p = providers.build({"provider": "api", "url": "example.invalid"})
    assert p.ask("x").retryable is again


# characters no file or program takes


def test_half_a_character_in_an_answer_does_not_lose_the_answer(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, "half", ["worker", "notes"], tail=CLAUDE)
    cli = fake_cli(answer("found \ud800 here\n"), answer("noted\n"))
    assert engine.main() == 0
    [folder] = [p for p in state.RUNS.iterdir() if p.is_dir()]
    assert (folder / "worker.md").read_text(encoding="utf-8") == \
        "found \ufffd here\n"
    assert "found \ufffd here" in cli.calls[1]["stdin"].decode("utf-8")


def test_a_nul_in_an_answer_does_not_stop_the_step_after_it(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, "nulls", ["worker", "notes"],
           tail=CLAUDE.replace("claude", "mytool"))
    # one in the step's own file, or in a line a brief quotes, is no better
    (tmp_path / "flows" / "nulls" /"notes.md").write_text("note\0 it.\n",
                                                         encoding="utf-8")
    cli = fake_cli((0, b"found \0 here\n\nHANDOFF\nVERIFIED:\n"
                    b"- a\0.py:1 \"the line\"\n  cmd: Read a.py\n  saw: x\n"
                    b"END HANDOFF\n", b""), (0, b"noted\n", b""))
    assert engine.main() == 0
    # a command that is not claude is handed the prompt as an argument, and
    # no system starts a program with a NUL in one
    assert "found \ufffd here" in cli.calls[1]["argv"][2]
    assert "\0" not in cli.calls[1]["argv"][2]


@pytest.mark.parametrize("words", ["invalid api key \ud83d",
                                   "session limit reached, resets \ud83d"],
                         ids=["fatal", "outage"])
def test_half_a_character_in_why_a_call_failed_still_ends_with_a_handoff(
        tmp_path, monkeypatch, fake_cli, words):
    a_flow(tmp_path, monkeypatch, "cut", ["worker"], tail=CLAUDE)
    fake_cli((1, json.dumps({"type": "result", "is_error": True,
                             "result": words, "session_id": "s-1"})
              .encode("utf-8"), b""))
    assert engine.main() == 2
    [folder] = [p for p in state.RUNS.iterdir() if p.is_dir()]
    said = words.replace("\ud83d", "\ufffd")
    assert said in (folder / "handoff.md").read_text(encoding="utf-8")
    assert json.loads((folder / "manifest.json").read_text(
        encoding="utf-8"))["state"] == "stopped"


# what the record says was spent while the run goes on


def spent_on_record():
    [folder] = [p for p in state.RUNS.iterdir() if p.is_dir()]
    return json.loads((folder / "manifest.json").read_text(
        encoding="utf-8"))["spend"].get("calls")


def test_each_answered_task_of_a_fan_is_on_record_as_spent_before_the_next(
        tmp_path, monkeypatch, fake_cli):
    """a run killed in the fan is carried on with the tasks it finished, so
    what they cost has to be in what it carries on from."""
    a_flow(tmp_path, monkeypatch, "wide", ["planner", "worker", "merge"],
           tail=CLAUDE)
    flow = tmp_path / "flows" / "wide" / "flow.yaml"
    flow.write_text(flow.read_text(encoding="utf-8").replace(
        "prompt: worker.md\n", "prompt: worker.md\n    fanout: true\n"
        "    workers: 1\n"), encoding="utf-8")
    cli = fake_cli(answer("".join("TASK: look at " + n + "\nFILES:\n- " + n
                                  + ".py\n\n" for n in "abc")),
                   answer("looked\n"), answer("looked\n"), answer("looked\n"),
                   answer("joined\n"))
    spent, real = [], cli_provider.call

    def seen(argv, **kw):
        spent.append(spent_on_record())
        return real(argv, **kw)

    monkeypatch.setattr(cli_provider, "call", seen)
    assert engine.main() == 0
    assert len(cli.calls) == 5
    assert [n for n in spent if n is not None][-5:] == [0, 1, 2, 3, 4]

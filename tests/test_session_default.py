"""every step carries its own session on by default.

a step that says nothing about `continue:` resumes its own earlier session
in the run; `continue: fresh` on the step, or on the flow for every step,
asks it with the whole prompt every time, and a fanned-out step never
carries one on. sessions are kept per step, so the two reviewers of a flow
never share one. a call the runner makes itself after a step (the retro, a
consult, the acceptance checks) carries no step's session on.

each go that keeps a session leaves the advice for the next: resume, or
fresh once the session is past the size line's edge, with the size it holds
and how long its cache lives. it is observed only, and the size line is not
measured.
"""
import sys

import pytest

sys.path.insert(0, ".")
import test_continue
from agentweft.flow import spec
from agentweft.providers import fake_provider
from agentweft.runner import warm
from test_continue import FIRST, NOTES, REDO, WORKER, flag, lines, replay

assert replay

STEPS = [{"role": "planner"}, {"role": "worker"},
         {"role": "worker", "prompt": "fan.md", "fanout": True}]


def test_a_step_carries_on_unless_it_or_its_flow_says_fresh():
    raw = {"name": "x", "steps": STEPS}
    assert [spec.continues(s, raw) for s in STEPS] == [True, True, False]
    raw["continue"] = "fresh"
    assert [spec.continues(s, raw) for s in STEPS] == [False, False, False]
    own = dict(STEPS[1], **{"continue": "resume"})
    assert spec.continues(own, raw) is True
    assert spec.continues(dict(STEPS[1], **{"continue": "fresh"}),
                          {"steps": STEPS}) is False


def test_the_flow_s_continue_is_fresh_or_resume():
    assert spec.check({"name": "x", "steps": STEPS[:2],
                       "continue": "fresh"}) == []
    assert spec.check({"name": "x", "steps": STEPS[:2],
                       "continue": "again"}) == [
        "continue should be one of fresh, resume"]


def test_the_size_line_is_two_counts_aim_under_edge():
    raw = {"name": "x", "steps": STEPS[:2]}
    assert spec.check(dict(raw, session_size={"aim": 300000,
                                              "edge": 500000})) == []
    assert spec.check(dict(raw, session_size={"aim": 700000,
                                              "edge": 500000})) == [
        "session_size: aim should be no more than edge"]
    [said] = spec.check(dict(raw, session_size={"aim": "big"}))
    assert said.startswith("session_size: aim should be a whole number")
    [said] = spec.check(dict(raw, session_size={"top": 1}))
    assert said.startswith("session_size: unknown key top")


def test_a_step_that_says_nothing_carries_its_session_on(replay):
    cli = replay({"worker.md": [FIRST, NOTES],
                  "reviewer.md": [REDO, "VERDICT: ok\n\n" + NOTES]},
                 worker_keys="")
    first, second = [c["argv"] for c in cli.of("worker.md")]
    assert flag(second, "--resume") == flag(first, "--session-id")
    assert WORKER not in cli.of("worker.md")[1]["stdin"]


def test_a_step_that_says_fresh_starts_fresh_every_go(replay):
    cli = replay({"worker.md": [FIRST, NOTES],
                  "reviewer.md": [REDO, "VERDICT: ok\n\n" + NOTES]},
                 worker_keys="    continue: fresh\n")
    assert all("--resume" not in c["argv"] for c in cli.of("worker.md"))
    assert WORKER in cli.of("worker.md")[1]["stdin"]


def test_a_flow_that_says_fresh_carries_no_session_on(replay, monkeypatch):
    made = test_continue.a_flow

    def fresh(root, worker_keys=""):
        made(root, worker_keys)
        yml = root / "resumer" / "flow.yaml"
        yml.write_text(yml.read_text(encoding="utf-8") + "continue: fresh\n",
                       encoding="utf-8")

    monkeypatch.setattr(test_continue, "a_flow", fresh)
    cli = replay({"worker.md": [FIRST, NOTES],
                  "reviewer.md": [REDO, "VERDICT: ok\n\n" + NOTES]},
                 worker_keys="")
    for c in cli.calls:
        assert "--resume" not in c["argv"]
        assert "--session-id" not in c["argv"]


def two_reviewers(root, worker_keys=""):
    flow = root / "resumer"
    flow.mkdir(parents=True)
    (flow / "flow.yaml").write_text(
        "name: resumer\nretro: true\nsteps:\n"
        "  - role: worker\n    prompt: worker.md\n"
        "  - role: reviewer\n    prompt: reviewer.md\n    on_redo: worker\n"
        "  - role: reviewer\n    prompt: reviewer-b.md\n    on_redo: worker\n"
        "timeout: 300\nretries: 1\n", encoding="utf-8")
    (flow / "instructions.md").write_text("write the notes, then review "
                                          "them.\n", encoding="utf-8")
    (flow / "worker.md").write_text(WORKER + "\n", encoding="utf-8")
    for name in ("reviewer.md", "reviewer-b.md"):
        (flow / name).write_text("review the notes. first line: VERDICT: ok"
                                 " or VERDICT: redo.\n", encoding="utf-8")


USED = []


@pytest.fixture
def reviewed(replay, monkeypatch):
    """the two-reviewer flow over the scripted cli; a call the runner makes
    itself is answered under its own name, not the last step's."""
    from agentweft.runner import engine

    made = []
    USED[:] = []
    base = test_continue.Cli

    class Named(base):
        def __init__(self, *a, **kw):
            base.__init__(self, *a, **kw)
            made.append(self)

    real = engine.Run.ask

    def ask(self, prompt, step, used):
        made[-1].step = step
        USED.append(used)
        return real(self, prompt, step, used)

    monkeypatch.setattr(test_continue, "Cli", Named)
    monkeypatch.setattr(engine.Run, "ask", ask)
    monkeypatch.setattr(test_continue, "a_flow", two_reviewers)
    return replay({"worker.md": [FIRST, NOTES],
                   "reviewer.md": [REDO, "VERDICT: ok\n\n" + NOTES],
                   "reviewer-b.md": ["VERDICT: ok\n\n" + NOTES],
                   "retro.md": [fake_provider.NOTHING_TO_KEEP]},
                  worker_keys="")


def test_each_reviewer_carries_on_its_own_session_never_the_other_s(reviewed):
    own = [c["argv"] for c in reviewed.of("reviewer.md")]
    other = [c["argv"] for c in reviewed.of("reviewer-b.md")]
    assert len(own) == 2 and other
    assert flag(own[1], "--resume") == flag(own[0], "--session-id")
    assert "--resume" not in other[0]
    ids = [flag(a, "--session-id") for a in own]
    for before, after in zip(other, other[1:]):
        assert flag(after, "--resume") == flag(before, "--session-id")
    assert not set(flag(a, "--session-id") for a in other) & set(ids)
    assert not set(flag(a, "--resume") for a in other) & set(ids)


def test_no_provider_object_is_left_holding_a_step_s_session(reviewed):
    """a run that pins one provider object for every call (an eval's
    recording) hands the consult, the retro and the acceptance checks the
    object the last step went on: none may still carry its session."""
    assert USED
    assert [u for u in USED if getattr(u, "carry", None)] == []


def test_the_retro_carries_no_step_s_session_on(reviewed):
    retros = [c["argv"] for c in reviewed.of("retro.md")]
    assert retros
    for argv in retros:
        assert "--resume" not in argv
        assert "--fork-session" not in argv


def test_each_kept_session_leaves_its_advice_on_the_step_line(reviewed):
    worker = [l for l in lines() if l["step"] == "worker.md"]
    assert [bool(l.get("continued")) for l in worker] == [False, True]
    for line in worker:
        said = line["session_advice"]
        assert said["measured"] is False
        assert said["aim"] == warm.AIM and said["edge"] == warm.EDGE
    fresh, carried = (l["session_advice"] for l in worker)
    assert fresh["next"] == "resume" and fresh["context"] > 0
    assert carried["next"] is None and carried["context"] is None
    assert carried["why"] == warm.UNKNOWN_SIZE


class Said(object):
    def __init__(self, turns, requests=None):
        from agentweft.providers.base import Usage

        self.turns = turns
        self.usage = Usage.of({"input_tokens": 2000,
                               "cache_read_input_tokens": 1180000,
                               "cache_creation_input_tokens": 18000,
                               "output_tokens": 6000}, requests=requests)


def test_a_go_s_size_is_read_off_its_known_turns():
    assert warm.context_of(Said(20)) == 126000
    assert warm.advice(warm.context_of(Said(20)), 300)["next"] == "resume"


def test_a_carried_go_whose_turns_are_unknown_is_never_read_as_one_turn():
    assert warm.context_of(Said(None), carried=True) is None
    said = warm.advice(None, 300)
    assert said["next"] is None and said["context"] is None
    assert said["why"] == warm.UNKNOWN_SIZE


def test_a_carried_go_that_made_one_request_is_read_off_that_request():
    assert warm.context_of(Said(None, requests=1), carried=True) == 1206000


@pytest.mark.parametrize("context,lifetime,want", (
    (1000, 300, "resume"),
    (warm.AIM, 3600, "resume"),
    (warm.EDGE, 300, "fresh"),
    (warm.EDGE + 1, None, "fresh"),
))
def test_the_advice_reads_the_size_against_the_line(context, lifetime, want):
    said = warm.advice(context, lifetime)
    assert said["next"] == want
    assert said["context"] == context
    assert said["within"] == lifetime
    assert said["measured"] is False
    assert ("edge" in said["why"]) is (context >= warm.AIM)


def test_the_advice_reads_the_flow_s_own_size_line():
    said = warm.advice(250000, 300, aim=100000, edge=200000)
    assert said["next"] == "fresh"
    assert (said["aim"], said["edge"]) == (100000, 200000)


def test_no_shipped_flow_starts_a_step_fresh_without_its_reason_beside_it():
    from pathlib import Path

    for yml in sorted(Path("flows").glob("*/flow.yaml")):
        for line in yml.read_text(encoding="utf-8").split("\n"):
            if "continue:" in line and "fresh" in line:
                assert "#" in line.split("fresh", 1)[1], (yml, line)

"""a run's events add no fact: on replays of both shipped coding flows, the
step events are the steps.jsonl lines one for one, the questions are the
parks, and the end is the manifest's outcome."""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import chain, events, manifest, question, taskstate
from test_golden import CASES, replay

ENDS = ["pass", "ruling-resume", "conflict", "interrupted", "capped-resume",
        "gate-fail", "provider-blocked", "fresh-asked"]
WHICH = [(f, p) for f in ("fix-with-test", "build-feature") for p in ENDS
         if (f, p) in CASES]


def legs(tmp_path):
    runs = tmp_path / "runs"
    return sorted((p for p in runs.iterdir()
                   if p.is_dir() and manifest.load(p) is not None),
                  key=lambda p: p.name)


@pytest.mark.parametrize("flow,path", WHICH,
                         ids=[f + "/" + p for f, p in WHICH])
def test_the_events_of_a_replay_are_its_records(flow, path, tmp_path,
                                                monkeypatch, capsys):
    monkeypatch.setenv(events.ON, "1")
    events._KNOWN.clear()
    replay(flow, CASES[(flow, path)], tmp_path, monkeypatch, capsys)
    seqs = []
    for folder in legs(tmp_path):
        record = manifest.load(folder)
        said = events.read(folder)
        seqs.extend(e["seq"] for e in said)
        assert all(e["v"] == 1 and e["run"] == record.origin
                   and e["type"] in events.TYPES for e in said)
        lines = chain.raw(folder)
        steps = [e for e in said if e["type"] == events.STEP_FINISHED]
        assert [(e["data"]["line"], e["data"]["digest"]) for e in steps] == \
            [(n, events.digest(t)) for n, t in enumerate(lines, 1)], folder
        assert [e["step"] for e in steps] == \
            [json.loads(t)["step"] for t in lines]
        state, reason = taskstate.of_record(record)
        asked = [e for e in said if e["type"] == events.QUESTION_ASKED]
        if state == taskstate.INPUT:
            q = question.of_stop(record.data["stopped"], record.run,
                                 question=record.question)
            assert [a["data"]["question"]["kind"] for a in asked] == \
                [q["kind"]]
            assert asked[0]["data"]["question"]["text"] == q["text"]
        else:
            assert asked == []
        [ended] = [e for e in said if e["type"] == events.LEG_ENDED]
        assert (ended["data"]["state"], ended["data"]["reason"],
                ended["data"]["outcome"]) == (state, reason,
                                              record.data["outcome"])
        run_ended = [e for e in said if e["type"] == events.RUN_ENDED]
        if state in (taskstate.COMPLETED, taskstate.FAILED,
                     taskstate.CANCELLED):
            assert [e["data"]["state"] for e in run_ended] == [state]
        else:
            assert run_ended == []
        started = [e["type"] for e in said[:2]]
        assert started == ([events.RUN_STARTED, events.LEG_STARTED]
                           if not record.resumes else
                           [events.LEG_STARTED, said[1]["type"]])
        gates = (folder / "gates.jsonl")
        n = len([t for t in gates.read_text(encoding="utf-8").split("\n")
                 if t.strip()]) if gates.is_file() else 0
        assert len([e for e in said if e["type"] == events.GATE_RESULT]) == n
    assert seqs == list(range(1, len(seqs) + 1)), "one numbering, no gaps"


def test_an_answer_is_an_event_of_the_leg_that_takes_it(tmp_path, monkeypatch,
                                                        capsys):
    monkeypatch.setenv(events.ON, "1")
    monkeypatch.setenv(events.ANSWER_BY, "relayed:some-client")
    events._KNOWN.clear()
    replay("fix-with-test", CASES[("fix-with-test", "ruling-resume")],
           tmp_path, monkeypatch, capsys)
    first, second = legs(tmp_path)[:2]
    [asked] = [e for e in events.read(first)
               if e["type"] == events.QUESTION_ASKED]
    [answered] = [e for e in events.read(second)
                  if e["type"] == events.QUESTION_ANSWERED]
    assert answered["data"]["question"] == asked["data"]["question"]["id"] \
        == first.name
    assert answered["data"]["by"] == "relayed:some-client"
    given = [leg for leg in CASES[("fix-with-test", "ruling-resume")]["legs"]
             if "--answer" in leg][0]
    assert answered["data"]["answer"] == \
        given[given.index("--answer") + 1].strip()
    assert [e["seq"] for e in events.of_run(first.name)] == \
        [e["seq"] for e in events.of_run(second.name)]


def test_a_hand_back_taken_as_carrying_on_is_no_answer(tmp_path, monkeypatch,
                                                       capsys):
    from agentweft.runner import engine, ruling
    from test_resume_owner import NL, a_flow, folders, run

    monkeypatch.setenv(events.ON, "1")
    events._KNOWN.clear()
    d = a_flow(tmp_path, monkeypatch, "paused", ["a", "b"])
    (d / "flow.yaml").write_text(
        (d / "flow.yaml").read_text(encoding="utf-8").replace(
            "prompt: a.md", "prompt: a.md" + NL + "    pause: user"),
        encoding="utf-8")
    monkeypatch.setattr(engine, "call",
                        lambda prompt, timeout=None, cap=3, step="?",
                        provider=None: ("done by " + step + NL, False))
    run(monkeypatch, "paused", "--force")
    [first] = folders(tmp_path)
    assert manifest.load(first).question is None
    run(monkeypatch, "paused", "--force", "--resume", first.name, "--answer",
        ruling.YOU_DECIDE)
    assert "taken as carrying it on" in capsys.readouterr().out
    [second] = [f for f in folders(tmp_path) if f != first]
    said = events.read(second)
    assert [e for e in said if e["type"] == events.QUESTION_ANSWERED] == []
    [started] = [e for e in said if e["type"] == events.LEG_STARTED]
    assert started["data"]["how"] == "resume"


def test_a_run_on_the_text_face_writes_no_events(tmp_path, monkeypatch,
                                                 capsys):
    monkeypatch.delenv(events.ON, raising=False)
    replay("fix-with-test", CASES[("fix-with-test", "pass")], tmp_path,
           monkeypatch, capsys)
    assert not list((tmp_path / "runs").rglob(events.FILE))


@pytest.mark.parametrize("value, wrong", [
    ("operator:cli", ""), ("operator:typed", "x"), ("window-model", "x"),
    ("agent:codex", ""), ("agent:", "x"), ("lead", "x"), ("", "x"),
    (None, "x")])
def test_who_wrote_a_task_is_one_of_a_closed_set(value, wrong):
    assert bool(events.task_by_wrong(value)) == bool(wrong)


@pytest.mark.parametrize("value, wrong", [
    ("operator:dialog", ""), ("operator:dialog-hooked", ""),
    ("operator:typed", "x"), ("operator:cli", ""), ("lead", ""),
    ("relayed:codex", ""), ("relayed:", "x"), ("agent:codex", "x"),
    ("operator", "x"), (None, "x")])
def test_how_an_answer_came_is_one_of_a_closed_set(value, wrong):
    assert bool(events.answer_by_wrong(value)) == bool(wrong)


def test_a_cut_last_line_is_read_past(tmp_path):
    (tmp_path / events.FILE).write_text(
        json.dumps({"seq": 1, "type": "run.started"}) + "\n{\"seq\": 2, \"ty",
        encoding="utf-8")
    assert [e["seq"] for e in events.read(tmp_path)] == [1]
    assert events.read(tmp_path / "none") == []


def test_a_line_nested_too_deep_for_json_is_read_past(tmp_path):
    (tmp_path / events.FILE).write_bytes(
        b"[" * 200000 + b"\n"
        + json.dumps({"seq": 1, "type": "run.started"}).encode("utf-8")
        + b"\n")
    assert [e["seq"] for e in events.read(tmp_path)] == [1]


def followed(monkeypatch, stdout, slept):
    """-> the exit of `events f-1 --follow` printing to `stdout`, on a run
    that has said one event and works on; `slept` is called between looks."""
    from agentweft.runner import cli, door, doorcli, taskstate

    monkeypatch.setattr(sys, "argv", ["agentweft", "events", "f-1",
                                      "--follow"])
    monkeypatch.setattr(events, "legs_of", lambda run: ["f-1"])
    monkeypatch.setattr(door, "of_events", lambda run, since: [
        {"seq": 1, "type": "run.started"}] if since < 1 else [])
    monkeypatch.setattr(door, "status", lambda run: {
        "status": taskstate.WORKING, "alive": True})
    monkeypatch.setattr(doorcli.time, "sleep", slept)
    monkeypatch.setattr(sys, "stdout", stdout)
    return cli.entrypoint()


class Enough(Exception):
    pass


def test_events_followed_through_a_pipe_come_as_they_happen(monkeypatch):
    import io

    raw = io.BytesIO()
    seen = []

    def slept(secs):
        seen.append(raw.getvalue())
        raise Enough

    with pytest.raises(Enough):
        followed(monkeypatch, io.TextIOWrapper(raw, encoding="utf-8"), slept)
    assert b"run.started" in seen[0]


def test_events_nobody_reads_any_more_are_not_followed_on(monkeypatch):
    import os

    read, write = os.pipe()
    os.close(read)
    looks = []

    def slept(secs):
        looks.append(secs)
        if len(looks) > 3:
            raise Enough

    with open(write, "w", encoding="utf-8") as out:
        assert followed(monkeypatch, out, slept) == 0
    assert looks == []

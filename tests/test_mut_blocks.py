"""how the step-block plan reads a past run's tokens and calls, held exactly:
each case here kills a mutant the plan's own tests let through."""
import json

import pytest

from agentweft.guardrails import blocks


def test_a_role_with_no_share_of_its_own_takes_the_mean_share():
    mean = float(sum(blocks.SHARES.values())) / len(blocks.SHARES)
    assert blocks.share("nobody") == mean
    assert blocks.share("worker") == blocks.SHARES["worker"]


TOKENS = {"counted": True, "input": 100, "output": 30, "cache_read": 40}


@pytest.mark.parametrize("line, read", [
    ({"cached": True, "tokens": TOKENS}, 0),
    ({"tokens": TOKENS}, 90),
    ({"tokens": dict(TOKENS, counted=False)}, None),
    ({}, None)],
    ids=["a cached step", "input and output less the cache read",
         "uncounted", "no tokens"])
def test_what_the_token_cap_reads_for_one_line(line, read):
    assert blocks.capped(line) == read


@pytest.mark.parametrize("line, calls", [
    ({"cached": True}, 0), ({"calls": 0}, 0), ({}, 1),
    ({"tasks": ["a", "b", "c"]}, 3)],
    ids=["cached", "no calls", "one call", "a call a task"])
def test_the_calls_one_line_took(line, calls):
    assert blocks.calls_of(line) == calls


def test_a_runs_lines_are_summed_by_step_past_one_that_does_not_read(
        tmp_path):
    path = tmp_path / "steps.jsonl"
    lines = ["not json", json.dumps({"no": "step"}),
             json.dumps({"step": "a", "tokens": TOKENS}),
             json.dumps({"step": "b", "tokens": TOKENS, "tasks": [1, 2]}),
             json.dumps({"step": "a", "tokens": TOKENS}),
             json.dumps({"step": "b"})]
    path.write_text("\n".join(lines), encoding="utf-8")
    assert blocks.read(path) == {"a": [180, 2], "b": [None, 3]}


def a_run_with(runs, name, workdir, raw):
    d = runs / name
    d.mkdir(parents=True)
    (d / "workdir").write_text(str(workdir), encoding="utf-8")
    (d / "steps.jsonl").write_bytes(raw)


@pytest.mark.parametrize("bad", [
    b'{"step": "a.md", "said": "caf\xc3',
    json.dumps({"step": "a.md", "tokens": {"counted": True}}).encode(),
    json.dumps({"step": "a.md", "tokens": [1, 2]}).encode()],
    ids=["cut in a letter", "counted with no counts", "tokens a list"])
def test_a_line_a_killed_run_left_is_passed_over_by_the_estimate(
        tmp_path, bad):
    runs = tmp_path / "runs"
    good = json.dumps({"step": "a.md", "tokens": TOKENS}).encode()
    a_run_with(runs, "fix-2020-01-01-101010", tmp_path,
               good + b"\n" + bad)
    assert blocks.history(runs, "fix", tmp_path) == {"a.md": (90, 1)}

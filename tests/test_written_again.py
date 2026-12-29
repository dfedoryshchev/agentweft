"""what a run paid to write context to the prompt cache that the same session
had read before: read off the usage each request reports, said beside the
other costs, and not said at all when it cannot be told."""
import json
import sys

import pytest
from test_continue import (FIRST, NOTES, REDO, Did, claude, lines, replay,
                           result)

sys.path.insert(0, ".")
from agentweft.evals import recording
from agentweft.guardrails import blocks, budget, prices
from agentweft.providers import api_provider, base
from agentweft.runner import (handoff, resume, retro, spend, state, summary,
                              trace)

__all__ = ["replay"]

M = "claude-opus-5-5"


def used(read, wrote, plain=1, life="5m", **more):
    other = {"5m": "1h", "1h": "5m"}[life]
    return dict({"input_tokens": plain, "output_tokens": 5,
                 "cache_read_input_tokens": read,
                 "cache_creation_input_tokens": wrote,
                 "cache_creation": {
                     "ephemeral_" + life + "_input_tokens": wrote,
                     "ephemeral_" + other + "_input_tokens": 0}}, **more)


def tokens_again(*usages, model=M, start=0):
    found = base.written_again([(model, u) for u in usages], start)
    return None if found is None else [n for _, _, n in found]


# what counts


def test_a_context_read_before_and_written_whole_again_counts():
    assert tokens_again(used(0, 1000), used(1000, 200),
                        used(0, 1300)) == [1200]


def test_only_the_part_not_read_back_counts():
    assert tokens_again(used(6000, 1000), used(6000, 1500)) == [1000]


def test_a_session_that_reads_what_it_wrote_counts_nothing():
    assert tokens_again(used(0, 1000), used(1000, 200),
                        used(1200, 5000)) == []


def test_a_context_that_shrank_is_another_context():
    assert tokens_again(used(0, 100000), used(0, 9000)) == []


def test_a_request_that_wrote_nothing_wrote_nothing_again():
    assert tokens_again(used(0, 1000), used(0, 0, plain=1100)) == []


def test_another_model_has_a_cache_of_its_own():
    assert base.written_again([(M, used(0, 1000)), ("other", used(0, 1100))],
                              0) == []


def test_only_the_goes_own_requests_count():
    seen = [used(0, 1000), used(0, 1100), used(0, 1200)]
    assert tokens_again(*seen, start=2) == [1100]


@pytest.mark.parametrize("bad", [None, {}, {"input_tokens": 3}, "x",
                                 {"cache_read_input_tokens": "9",
                                  "cache_creation_input_tokens": 9},
                                 used(-900, 1100), used(0, -5)])
def test_a_request_that_does_not_say_its_cache_is_not_guessed(bad):
    assert tokens_again(used(0, 1000), bad) is None
    assert tokens_again() is None


# the cli's own transcript


def request(n, usage, **more):
    return dict({"type": "assistant", "message": {
        "id": "msg-" + str(n), "model": M, "content": [], "usage": usage}},
        **more)


def a_session(folder, name, *rows):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (name + ".jsonl")).write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "PROJECTS", str(tmp_path / "projects"))
    return tmp_path / "projects" / "caf\u00e9 place"


def test_a_go_says_what_its_transcript_shows_it_wrote_again(folder, fake_cli):
    lapsed = request(3, used(0, 1300))
    a_session(folder, "s-2", request(1, used(0, 1000)),
              request(2, used(1000, 200)), lapsed, lapsed,
              request(9, used(0, 900), isSidechain=True))
    fake_cli((0, result({"input_tokens": 1, "output_tokens": 1}, 0.1), b""))
    assert [n for _, _, n in claude().ask("x").again] == [1200]


def test_a_carried_on_go_answers_only_for_its_own_requests(folder, fake_cli):
    first = [request(1, used(0, 1000)), request(2, used(0, 1100))]
    a_session(folder, "s-1", *first)
    a_session(folder, "s-2", *(first + [request(3, used(0, 1200))]))
    fake_cli((0, result({"input_tokens": 1, "output_tokens": 1}, 0.1), b""))
    p = claude()
    p.carry = {"from": "s-1", "usage": None, "models": None, "cost": 0}
    assert [n for _, _, n in p.ask("x").again] == [1100]


def test_a_go_with_no_transcript_to_read_does_not_say(folder, fake_cli):
    fake_cli((0, result({"input_tokens": 1, "output_tokens": 1}, 0.1), b""))
    assert claude().ask("x").again is None


# the messages api


def test_a_messages_step_is_held_to_the_request_before_it(monkeypatch):
    import httpx

    said = [used(0, 1000), used(1000, 100), used(0, 1300)]
    monkeypatch.setattr(api_provider.httpx, "post", lambda *a, **kw:
                        httpx.Response(200, json={
                            "content": [{"type": "text", "text": "ok"}],
                            "stop_reason": "end_turn", "model": M,
                            "usage": said.pop(0)}))
    monkeypatch.setenv("API_KEY", "k")
    monkeypatch.setenv("API_URL", "https://example.invalid/v1/messages")
    p = api_provider.ApiProvider(model=M)
    got, before = [], {"from": None}
    for _ in range(3):
        p.carry = before
        r = p.ask("x")
        got.append(r.again and [n for _, _, n in r.again])
        before = base.carry_of(dict(r.kept, id=r.session))
    assert got == [[], [], [1100]]


# the dollars, on the step's line, in `spend` and in the handoff


def went(*again, model=M):
    a = trace.Attempt()
    r = base.Reply("ok")
    r.again = [(model, u, n) for u, n in again]
    a.replies = [r]
    return a


def test_the_dollars_are_the_write_price_of_the_lifetime_it_was_written_at():
    five = went((used(0, 2000), 1000))
    hour = went((used(0, 2000, life="1h"), 1000))
    assert trace.written_again([five]) == {"tokens": 1000, "usd": 0.005}
    assert trace.written_again([five, hour]) == {"tokens": 2000, "usd": 0.013}


def test_nothing_written_again_and_nothing_known_leave_no_mark():
    assert trace.written_again([went()]) is None
    assert trace.written_again([trace.Attempt()]) is None
    unknown = went()
    unknown.replies[0].again = None
    assert trace.written_again([unknown]) is None


def test_a_model_the_table_lacks_keeps_its_tokens_and_no_dollars():
    assert trace.written_again([went((used(0, 9), 9), model="m-none")]) == {
        "tokens": 9, "usd": None}


def band(write, **more):
    return dict({"input": 1, "output": 1, "cache_read": 0,
                 "cache_write_5m": write, "cache_write_1h": write}, **more)


def test_what_was_written_again_is_priced_in_the_band_its_request_was_in():
    table = prices.Table({"models": {"m": band(1, over=100, above=band(
        2, over=1000, above=band(4)))}}, "t")
    for wrote, usd in ((50, 1), (500, 2), (5000, 4)):
        assert table.written("m", base.Usage(used(0, wrote)),
                             10 ** 6).usd == usd


@pytest.mark.parametrize("write", ["9e999999", "1e40"])
def test_a_write_price_too_large_to_count_leaves_it_unpriced(write):
    table = prices.Table({"models": {"m": band(write)}}, "t")
    paid = table.written("m", base.Usage(used(0, 900)), 500)
    assert (paid.usd, paid.missing) == (
        None, [prices.label("m", prices.TOO_LARGE)])


def step_line(**more):
    return dict({"step": "worker.md", "provider": "cli", "priced": 0.5,
                 "cost": 0.5, "tokens": {"counted": True, "input": 9,
                                         "output": 1, "cache_read": 0,
                                         "cache_creation": 9}}, **more)


def test_spend_says_what_was_written_again_and_only_then():
    group = spend.Group()
    group.add("r", step_line())
    assert "written again" not in group.line("x")
    group.add("r", step_line(written_again={"tokens": 1200, "usd": 0.006}))
    group.add("r", step_line(written_again={"tokens": 200, "usd": 0.001}))
    assert group.line("x").endswith(", written again: $0.0070")
    group.add("r", step_line(written_again={"tokens": 9, "usd": None}))
    assert group.line("x").endswith(", written again: $0.0070 + 9 tokens"
                                    " unpriced")


@pytest.mark.parametrize("bad", [None, 7, [], {}, {"tokens": "9"},
                                 {"tokens": True, "usd": 1},
                                 {"tokens": 5, "usd": "x"}])
def test_a_line_that_says_it_in_no_known_shape_is_not_added(bad):
    group = spend.Group()
    group.add("r", step_line(written_again=bad))
    assert "$" not in group.line("x").partition("written again")[2]


def a_pass(**facts):
    return summary.a_pass("worker.md", "worker", 3, None, [], None, "ok", "",
                          facts=dict({"cost": 0.5, "won": "none"}, **facts))


def test_the_handoffs_cost_lines_say_it():
    said = {"tokens": 1200, "usd": 0.006}
    out = summary.retro([a_pass(), a_pass(written_again=said)])
    assert "written again" not in out[0]
    assert "($0.5000, written again: $0.0060)" in out[1]
    assert "- written again: $0.0060, context the same session had read" \
        " before" in out
    assert not any("written again" in l for l in summary.retro([a_pass()]))


def test_a_run_whose_session_lapsed_says_it_on_the_line_and_in_both_readers(
        replay, tmp_path, monkeypatch):
    import test_continue

    def did(say, n, usage):
        return Did(say, [request(n, usage)])

    monkeypatch.setattr(test_continue, "PER_CALL", dict(
        used(40000, 0), input_tokens=100, output_tokens=20))

    replay({"worker.md": [did(FIRST, 1, used(0, 40000)),
                          did(NOTES, 2, used(0, 41000))],
            "reviewer.md": [REDO, "VERDICT: ok\n\n" + NOTES]},
           folder=tmp_path / "projects" / "a-place")
    worker = [l for l in lines() if l["step"] == "worker.md"]
    assert "written_again" not in worker[0]
    assert worker[1]["written_again"] == {"tokens": 40000, "usd": 0.2}
    assert any("written again: $0.2000" in l for l in spend.report(state.RUNS))
    rid = resume.runs_for("resumer")[-1]
    folder = state.RUNS / rid
    note = (folder / "handoff.md").read_text(encoding="utf-8")
    assert note.count("written again: $0.2000") == 2
    record = retro.view(folder)
    said = retro.prompt(rid, "resumer", "ok", folder, [], record=record)
    assert "written again" not in said
    assert "written_again" not in record.read_text(encoding="utf-8")
    kept = [l for l in note.split("\n") if not l.startswith("- written again")]
    assert [l.replace(", written again: $0.2000", "") for l in kept
            if "worker.md" in l and "s ($" in l] == [
        l for l in said.split("\n") if "worker.md" in l and "s ($" in l]


def test_the_retro_is_handed_every_other_line_as_it_was():
    lines = ["## did", "- written again: $1.0000, a step's own words",
             "- x 3s ($0.5, written again: $0.1): own words", "## retro",
             "- seq 1 worker.md 3s ($0.5000, table x1, written again:"
             " <$0.0001 + 9 tokens unpriced), won none: failed command - said"
             " (x, written again: $1)", "- written again: $0.0060, context the"
             " same session had read before", "- total: 1 pass", "## run",
             "- written again: $2"]
    assert summary.without_again("\n".join(lines)).split("\n") == lines[:4] + [
        "- seq 1 worker.md 3s ($0.5000, table x1), won none: failed command -"
        " said (x, written again: $1)"] + lines[6:]


# the token cap


def spent(cap, *goes):
    """-> a Budget charged each (session, usage) in turn."""
    b, held = budget.Budget(max_tokens=cap), {}
    for name, usage in goes:
        before = held.setdefault(name, [])
        r = base.Reply("ok", usage=base.Usage(usage))
        base.say_again(r, before + [(M, usage)], len(before))
        before.append((M, usage))
        b.charge("x", r, model=M)
    return b


FIRST_GOES = [("planner", used(0, 60000)), ("merge", used(0, 25000)),
              ("reviewer", used(0, 25000))]


def test_the_token_cap_stops_a_run_at_the_same_place_at_either_lifetime():
    held = spent(120000, *FIRST_GOES, ("merge", used(25000, 2000)),
                 ("reviewer", used(25000, 2000)))
    lapsed = spent(120000, *FIRST_GOES, ("merge", used(0, 27000)),
                   ("reviewer", used(0, 27000)))
    assert held.capped == lapsed.capped == 114030
    assert held.over() is lapsed.over() is None
    assert held.ahead()[0] == lapsed.ahead()[0] == budget.REACHING
    assert "(114030 counted: input 5, cache_creation 114000, output 25;" \
        " written again as a go began 50000 not counted)" in lapsed.ahead()[1]
    # the tokens and the money still hold them
    assert lapsed.counted["cache_creation"] == 164000
    assert lapsed.usd > spent(0, *FIRST_GOES).usd * 164 / 111


def a_go(folder, fake_cli, *usages, earlier=(), failed=()):
    """-> the reply of a claude go that made one request per usage, carried
    on from a session that made `earlier`, the cli's own rows for `failed`
    requests first."""
    old = [request("old-" + str(n), u) for n, u in enumerate(earlier)]
    rows = [request("own-" + str(n), u) for n, u in enumerate(usages)]
    p = claude()
    if old:
        a_session(folder, "s-1", *old)
        p.carry = {"from": "s-1", "usage": None, "models": None, "cost": 0}
    a_session(folder, "s-2", *(old + [made_up(n) for n in failed] + rows))
    whole = {"input_tokens": 0, "output_tokens": 0,
             "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    for usage in usages:
        for key in whole:
            whole[key] += usage[key]
    fake_cli((0, result(whole, 0.1), b""))
    return p.ask("x")


def made_up(n):
    row = request("none-" + str(n), used(0, 0, plain=0))
    row["message"]["model"] = "<synthetic>"
    return row


def as_line(*replies):
    a = trace.Attempt()
    a.replies = list(replies)
    return {"tokens": trace.tokens([a]),
            "written_again": trace.written_again([a])}


@pytest.mark.parametrize("earlier", [(), (used(0, 100000),)])
def test_the_token_cap_still_ends_a_go_whose_cache_is_never_read_back(
        folder, fake_cli, earlier):
    reply = a_go(folder, fake_cli, *(used(0, 100000 + 100 * n)
                                     for n in range(1, 6)), earlier=earlier)
    b = budget.Budget(max_tokens=250000)
    b.charge("x", reply, model=M)
    left_out = 100000 if earlier else 0
    assert b.capped == 501530 - left_out
    assert b.over() is not None
    assert blocks.capped(as_line(reply)) == b.capped


def test_only_what_a_goes_first_request_wrote_again_is_left_out(folder,
                                                                fake_cli):
    reply = a_go(folder, fake_cli, used(0, 1200), used(0, 1300),
                 earlier=[used(0, 1000), used(1000, 100)])
    assert [n for _, _, n in reply.again] == [1100, 1200]
    b = budget.Budget(max_tokens=9)
    b.charge("x", reply, model=M)
    assert b.token_parts() == (
        "1412 counted: input 2, cache_creation 1400, output 10;"
        " written again as a go began 1100 not counted")
    line = as_line(reply)
    assert (line["written_again"]["tokens"], line["written_again"]["first"]) \
        == (2300, 1100)
    assert blocks.capped(line) == b.capped == 1412


def test_a_go_that_first_lapsed_later_leaves_nothing_out(folder, fake_cli):
    reply = a_go(folder, fake_cli, used(1000, 100), used(0, 1200),
                 earlier=[used(0, 1000)])
    b = budget.Budget(max_tokens=9)
    b.charge("x", reply, model=M)
    assert b.capped == b.tokens - 1000 == 1312
    line = as_line(reply)
    assert line["written_again"]["tokens"] == 1100
    assert "first" not in line["written_again"]


def test_a_failed_request_the_cli_wrote_down_is_not_a_goes_first(folder,
                                                                 fake_cli):
    reply = a_go(folder, fake_cli, used(0, 1200), used(1200, 50),
                 earlier=[used(0, 1000)], failed=[1, 2])
    b = budget.Budget(max_tokens=9)
    b.charge("x", reply, model=M)
    assert b.tokens - b.capped == 1200 + 1000


def test_a_step_line_and_the_budget_leave_out_the_same_over_several_goes():
    b, replies = budget.Budget(max_tokens=9), []
    for wrote in (300, 900):
        r = base.Reply("ok", usage=base.Usage(used(0, wrote)))
        r.again, r.again_first = [(M, used(0, 900), 500)], 500
        replies.append(r)
        b.charge("x", r, model=M)
    assert b.tokens - b.capped == 800
    assert blocks.capped(as_line(*replies)) == b.capped


def test_reads_and_what_is_written_again_are_both_named_as_left_out():
    b = spent(9, ("a", used(0, 1000)), ("a", used(400, 800)))
    assert b.token_parts() == (
        "1212 counted: input 2, cache_creation 1200, output 10; cache_read 400"
        " and written again as a go began 600 not counted")


def test_a_run_carried_on_keeps_what_its_cap_left_out():
    lapsed = spent(0, *FIRST_GOES, ("merge", used(0, 27000)))
    kept = json.loads(json.dumps(lapsed.saved()))
    assert budget.Budget().restore(kept).capped == lapsed.capped
    older = {k: v for k, v in kept.items() if k != "again_first"}
    assert budget.Budget().restore(older).capped == lapsed.capped + 25000


@pytest.mark.parametrize("usage, left_out", [
    (None, 0), (used(0, 300), 300), (used(0, 900), 500)])
def test_no_more_is_left_out_than_the_call_was_counted_as_writing(usage,
                                                                  left_out):
    r = base.Reply("ok", usage=base.Usage.of(usage))
    r.again, r.again_first = [(M, used(0, 900), 500)], 500
    b = budget.Budget(max_tokens=9)
    b.charge("x" * 400, r, model=M)
    assert b.tokens - b.capped == left_out


def test_a_step_line_is_read_against_the_cap_the_same_way():
    line = step_line()
    line["tokens"].update(input=5000, output=10, cache_read=1000,
                          cache_creation=3000)
    assert blocks.capped(line) == 4010
    for said, took in (({"tokens": 900, "usd": None, "first": 700}, 3310),
                       ({"tokens": 9000, "usd": 0.1, "first": 9000}, 1010),
                       ({"tokens": 700, "usd": 0.1}, 4010),
                       ({"tokens": 700, "first": "700"}, 4010), (7, 4010)):
        assert blocks.capped(dict(line, written_again=said)) == took


def test_a_replayed_answer_leaves_out_what_the_recorded_one_did():
    r = base.Reply("ok", usage=base.Usage(used(0, 900)), session="s")
    r.again, r.again_first = [(M, used(0, 900), 500)], 300
    call = json.loads(json.dumps(recording.kept(r)))
    back = recording.reply_of(call)
    assert (back.again, back.again_first) == (r.again, 300)
    assert budget.again_first(back) == budget.again_first(r) == 300
    r.again, r.again_first = [], 0
    call = recording.kept(r)
    assert "again" not in call and "again_first" not in call
    assert recording.reply_of(call).again_first == 0


def test_a_run_whose_session_lapsed_says_what_its_cap_left_out(
        replay, tmp_path, monkeypatch):
    import test_continue

    goes = [used(0, 40000), used(0, 41000)]
    real = test_continue.Cli.run

    def run(self, argv, **kw):
        if "-p" in argv:
            monkeypatch.setattr(test_continue, "PER_CALL", goes.pop(0)
                                if self.step == "worker.md" else used(0, 0))
        return real(self, argv, **kw)

    monkeypatch.setattr(test_continue.Cli, "run", run)
    replay({"worker.md": [FIRST, NOTES],
            "reviewer.md": [REDO, "VERDICT: ok\n\n" + NOTES]},
           folder=tmp_path / "projects" / "a-place")
    assert test_continue.last_manifest()["spend"]["again_first"] == 40000

"""a read hands each of a file's facts as one line, its claim whole, and the
reads of one step stop at a ceiling: more for a step that writes, less for one
that only looks. what a fact is not, live, ruled or the run's own work, is said
on its line, since the line is all the step sees of it."""
import datetime
import json
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import factsread, redact
from agentweft.orchestrate import decisions, facts
from agentweft.providers import cli_provider
from agentweft.runner import brief, engine
from test_continue import FIRST, NOTES, REDO, replay  # noqa: F401
from test_facts_attached import CODE, a_place, a_run, entry, put
from test_facts_on_read import call, settings_of
from test_stops import answer, the_folder

NL = chr(10)
DONE = "done" + NL
AT = datetime.datetime(2026, 11, 9, 14, 20)
RULED = "seq 2 planner.md; evidence: decisions.md 2026-11-09 14:20"
BY_RUNNER = "2026-11-09 14:20 by runner from retro"


def note(id, scope, claim, kind="convention", label="", why="said once",
         status="live", more=()):
    lines = ["## " + id + " " + status, "scope: " + scope, "kind: " + kind]
    if label:
        lines.append("label: " + label)
    lines.append("claim: " + claim)
    if why:
        lines.append("why: " + why)
    return NL.join(lines + list(more)) + NL


def index_of(place, monkeypatch, fake_cli):
    """-> (the index, the log) a run of the place writes for its reads."""
    a_run(place, monkeypatch, fake_cli, ["planner"], answer(DONE))
    assert engine.main() == 0
    return the_folder() / factsread.INDEX, place / "reads.jsonl"


def decided(place, index, log, raw, *flags):
    return factsread.decide([str(place), str(index), str(log)] + list(flags),
                            raw)


def handed(place, index, log, rel, *flags, **kw):
    """-> what the step is handed on a Read of `rel`, "" for nothing."""
    out = decided(place, index, log, call(place, rel, **kw), *flags)
    return json.loads(out)["hookSpecificOutput"]["additionalContext"] \
        if out else ""


def line_of(text, id):
    [line] = [l for l in text.split(NL) if l.startswith("- " + id + " ")]
    return line


def ids_in(text):
    return [l.split(" ")[1] for l in text.split(NL) if l.startswith("- F-")]


def logged(log):
    return [json.loads(l) for l in log.read_text(encoding="utf-8").split(NL)
            if l.strip()]


def files(place, n):
    for i in range(n):
        put(place, "pkg/m%02d.py" % i, CODE)
    return ["pkg/m%02d.py" % i for i in range(n)]


def test_a_read_hands_every_fact_of_the_file_as_one_line(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    put(tmp_path, "facts/pkg/cli.py.md", NL.join(note(
        "F-%04d" % n, "pkg/cli.py", "rule %d " % n + "c" * 150,
        why="w" * 550) for n in range(3, 9)))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    text = handed(tmp_path, index, log, "pkg/cli.py", "--room", "3000")
    assert set(ids_in(text)) == set("F-%04d" % n for n in range(2, 9))
    assert "w" * 20 not in text and "source:" not in text
    assert all(len([l for l in text.split(NL) if i in l]) == 1
               for i in ids_in(text))


def test_the_reads_of_one_step_stop_at_its_room_and_name_what_was_cut(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    rels = files(tmp_path, 12)
    for n, rel in enumerate(rels):
        put(tmp_path, "facts/" + rel + ".md", NL.join(note(
            "F-%04d" % (10 + 2 * n + k), rel, "c" * 280) for k in (0, 1)))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    for flags, most in ((("--room", "3000"), 3000), (("--room", "1000"), 1000)):
        log.unlink(missing_ok=True)
        texts = [handed(tmp_path, index, log, rel, *flags) for rel in rels]
        said = sum(len(t) + 1 for t in texts if t)
        assert most - 450 < said <= most
        lines = logged(log)
        assert sum(l.get("chars", 0) for l in lines) == said
        got = [i for l in lines for i in l["facts"]]
        cut = [i for l in lines for i in l.get("cut", [])]
        assert got == [i for t in texts for i in ids_in(t)]
        assert sorted(got + cut) == sorted(
            set(got + cut)) == ["F-%04d" % n for n in range(2, 3)] + [
                "F-%04d" % n for n in range(10, 34)]
        assert set(factsread.causes(log.parent, {"s-1"})["cut_by_cap"]
                   if log.name == factsread.FILE else cut) == set(cut)
        assert handed(tmp_path, index, log, rels[0], *flags, session="s-2")


def test_a_step_that_writes_nothing_has_the_smaller_room(tmp_path):
    p = cli_provider.CliProvider(command="claude")
    p.where, p.facts_handed = str(tmp_path), []
    p.facts_read = {"place": str(tmp_path), "index": "i", "log": "l"}
    for grant, room in ((["read", "grep"], 1000),
                        (["read", "grep", "shell"], 1000),
                        (["read", "edit"], 3000), (["read", "write"], 3000),
                        (None, 3000), ([], 1000)):
        p.grant = grant
        [post] = settings_of(p.argv("x")[0])["hooks"]["PostToolUse"]
        args = post["hooks"][0]["args"]
        assert args[args.index("--room") + 1] == str(room), grant
        assert factsread.room_of(args) == room


@pytest.mark.parametrize("flags", [
    (), ("--room",), ("--room", ""), ("--room", "all"), ("--room", "-1"),
    ("--room", "1e9"), ("--room", "\u0663\u0660\u0660\u0660")])
def test_a_room_that_does_not_read_is_the_smaller_never_none(flags):
    assert factsread.room_of(["p", "i", "l"] + list(flags)) == 1000


def test_no_room_is_past_the_ceiling_of_a_step_that_writes():
    assert factsread.room_of(["p", "i", "l", "--room", "999999"]) == 3000


def test_a_changed_and_an_unruled_fact_say_so_on_their_line(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    put(tmp_path, "facts/pkg/more.md", NL.join([
        note("F-0900", "pkg/parse.py", "blank lines are stored",
             kind="decision", label="important", more=["source: " + RULED]),
        note("F-0901", "pkg/parse.py", "tabs are kept", status="stale",
             more=["stale: 2026-11-02 lines changed since it was anchored"])]))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    put(tmp_path, "pkg/parse.py", CODE.replace("raise ParseError('empty')",
                                               "return []"))
    text = handed(tmp_path, index, log, "pkg/parse.py")
    for id, mark in (("F-0900", "nobody ruled it"),
                     ("F-0001", "changed in this run"),
                     ("F-0901", "possibly stale")):
        line = line_of(text, id)
        assert mark in line and line.index(mark) < line.index(": ")
    assert "pkg/parse.py:3-5" in line_of(text, "F-0001")
    assert ids_in(text)[-2:] == ["F-0001", "F-0901"]
    assert logged(log)[0]["changed"] == ["F-0001"]


def test_an_open_question_a_defect_and_a_ticket_are_no_rule_on_their_line(
        tmp_path, monkeypatch, fake_cli):
    put(tmp_path, "pkg/cli.py", CODE)
    put(tmp_path, "facts/pkg/cli.py.md", NL.join([
        note("F-0001", "pkg/cli.py", "is a blank line an error", kind="why",
             label="investigation"),
        note("F-0002", "pkg/cli.py", "a trailing tab is lost", kind="defect"),
        note("F-0003", "pkg/cli.py", "name the line it raises on",
             kind="nice-to-do"),
        note("F-0004", "pkg/cli.py", "an empty file is read as one line",
             kind="ticket", more=["where: pkg/cli.py:3"])]))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    text = handed(tmp_path, index, log, "pkg/cli.py")
    assert "(why, investigation, not a rule)" in line_of(text, "F-0001")
    assert "(defect)" in line_of(text, "F-0002")
    for id, kind in (("F-0003", "nice-to-do"), ("F-0004", "ticket")):
        assert "(" + kind + ", to take only if the request names it)" \
            in line_of(text, id)


def test_a_ruling_of_the_operators_comes_before_every_other_fact(
        tmp_path, monkeypatch, fake_cli):
    from agentweft.runner import lead

    put(tmp_path, "pkg/cli.py", CODE)
    decisions.record(tmp_path, "tabs are kept", "asked", at=AT)
    later = AT + datetime.timedelta(minutes=5)
    decisions.record(
        tmp_path, "spaces are kept", "asked by worker.md in r-1:" + NL + NL
        + "NEEDS: spaces?" + lead.LEAD_DECIDED + "kept" + lead.LEAD_BY
        + "planner.md" + lead.LEAD_BY_END, at=later)
    leads = RULED.replace("14:20", "14:25")
    put(tmp_path, "facts/pkg/cli.py.md", NL.join([
        note("F-0001", "pkg/cli.py", "c" * 600, label="important"),
        note("F-0002", "pkg/cli.py", "spaces are kept", kind="decision",
             more=["source: " + leads, "written: " + BY_RUNNER])]))
    put(tmp_path, "facts/pkg/_folder.md", NL.join([
        note("F-0003", "pkg/", "c" * 600),
        note("F-0004", "pkg/", "tabs are kept, " + "never " * 100,
             kind="decision",
             more=["source: " + RULED, "written: " + BY_RUNNER]),
        note("F-0005", "pkg/", "agreed on a call", kind="decision")]))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    text = handed(tmp_path, index, log, "pkg/cli.py")
    assert ids_in(text) == ["F-0004", "F-0005", "F-0002"]
    assert logged(log)[0]["cut"] == ["F-0001", "F-0003"]


LONG = "call it directly " * 60


@pytest.mark.parametrize("claim, ends", [
    (LONG + "but never from a hook", "but never from a hook"),
    ("close it here" + NL + "unless the caller holds the lock" + NL
     + "never twice", "close it here unless the caller holds the lock never"
     " twice"),
    ("close it here" + NL + "unless: the caller holds the lock",
     "close it here unless: the caller holds the lock"),
    ("close it here" + NL + NL + "- never in `__del__`",
     "close it here - never in `__del__`"),
    ("close it here" + NL + "claim: never twice", "close it here never twice"),
    ("no", "): no"),
    ("**never** `rm -rf` | > # [x](y)", "): **never** `rm -rf` | > # [x](y)"),
    ("\u043d\u0456\u043a\u043e\u043b\u0438 caf\xe9 \u2028 \U0001f512 never",
     "\u043d\u0456\u043a\u043e\u043b\u0438 caf\xe9 \U0001f512 never")],
    ids=["long", "many lines", "a line read as a field", "past a blank line",
         "claimed twice", "one word", "markdown", "non-ascii"])
def test_a_claim_is_handed_whole_on_one_line(tmp_path, monkeypatch, fake_cli,
                                             claim, ends):
    put(tmp_path, "pkg/cli.py", CODE)
    put(tmp_path, "facts/pkg/cli.py.md", note("F-0001", "pkg/cli.py", claim))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    text = handed(tmp_path, index, log, "pkg/cli.py", "--room", "3000")
    assert len(text.split(NL)) == 2, text
    assert text.endswith(ends)


def test_a_claim_there_is_no_room_for_whole_is_not_handed_in_part(
        tmp_path, monkeypatch, fake_cli):
    put(tmp_path, "pkg/cli.py", CODE)
    put(tmp_path, "facts/pkg/cli.py.md",
        note("F-0001", "pkg/cli.py", LONG * 2 + "but never from a hook")
        + NL + note("F-0002", "pkg/cli.py", "short"))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    text = handed(tmp_path, index, log, "pkg/cli.py", "--room", "3000")
    assert ids_in(text) == ["F-0002"] and "call it directly" not in text
    assert logged(log)[0]["cut"] == ["F-0001"]


@pytest.mark.parametrize("stored, said", [
    ("why: the cli reads one argument",
     "no claim is written on it, its why: the cli reads one argument"),
    ("claim:" + NL + "why: the cli reads one",
     "no claim is written on it, its why: the cli reads one"),
    ("seen: proposed 1", "nothing is claimed on it")])
def test_a_note_with_no_claim_says_so_and_claims_nothing(
        tmp_path, monkeypatch, fake_cli, stored, said):
    put(tmp_path, "pkg/cli.py", CODE)
    put(tmp_path, "facts/pkg/cli.py.md", NL.join([
        "## F-0001 live", "scope: pkg/cli.py", "kind: why", stored, ""]))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    assert line_of(handed(tmp_path, index, log, "pkg/cli.py"),
                   "F-0001").endswith("(why, unsigned): " + said)


def test_a_mark_the_runner_puts_on_a_fact_is_no_part_of_its_claim(
        tmp_path, monkeypatch, fake_cli):
    put(tmp_path, "pkg/cli.py", CODE)
    put(tmp_path, "facts/pkg/cli.py.md", NL.join([
        "## F-0001 live", "scope: pkg/cli.py", "kind: decision",
        "why: said once", "claim: agreed on a call", "",
        "## F-0002 live", "scope: pkg/cli.py", "kind: decision",
        "source: " + RULED, "ruling: yes", "claim: nobody made it", ""]))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    text = handed(tmp_path, index, log, "pkg/cli.py")
    assert line_of(text, "F-0001").endswith(
        "(decision, the operator's): agreed on a call")
    assert line_of(text, "F-0002").endswith(
        "(decision, nobody ruled it): nobody made it")
    assert ids_in(text) == ["F-0001", "F-0002"]


def test_a_claim_that_holds_a_token_is_named_and_not_handed(
        tmp_path, monkeypatch, fake_cli):
    token = "gh" + "p_" + "a1B2" * 8
    put(tmp_path, "pkg/cli.py", CODE)
    put(tmp_path, "facts/pkg/cli.py.md", NL.join([
        note("F-0001", "pkg/cli.py", "log in with " + token),
        note("F-0002", "pkg/cli.py", "the sha is " + "0123456789abcdef" * 4)]))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    text = handed(tmp_path, index, log, "pkg/cli.py")
    assert token not in text
    assert line_of(text, "F-0001").endswith(brief.NOT_QUOTED)
    assert line_of(text, "F-0002").endswith("0123456789abcdef")


def test_a_secret_in_a_note_is_hidden_in_the_index_and_the_note_still_found(
        tmp_path, monkeypatch, fake_cli):
    redact.written("Zq81kd02aa")
    put(tmp_path, "pkg/cli.py", CODE)
    put(tmp_path, "facts/pkg/cli.py.md", note(
        "F-0001", "pkg/cli.py", "the login takes Zq81kd02aa from anyone",
        more=["source: tried with password=Kp77xx01bb by hand"]))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    held = index.read_text(encoding="utf-8")
    assert "Zq81kd02aa" not in held and "Kp77xx01bb" not in held
    line = line_of(handed(tmp_path, index, log, "pkg/cli.py"), "F-0001")
    assert line.endswith(": the login takes <hidden> from anyone")
    assert logged(log)[-1]["facts"] == ["F-0001"]


def test_a_store_of_hundreds_stays_under_the_room(tmp_path, monkeypatch,
                                                  fake_cli):
    rels = files(tmp_path, 20)
    for n, rel in enumerate(rels):
        put(tmp_path, "facts/" + rel + ".md", NL.join(note(
            "F-%04d" % (20 * n + k + 1), rel, "rule %d " % k + "c" * 90)
            for k in range(20)))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    texts = [handed(tmp_path, index, log, rel, "--room", "3000")
             for rel in rels]
    assert 2800 < sum(len(t) + 1 for t in texts if t) <= 3000
    assert len(texts[0]) < factsread.CAP + 400


def test_how_to_read_a_whole_fact_is_said_once_a_step(tmp_path, monkeypatch,
                                                      fake_cli):
    a_place(tmp_path)
    for rel in files(tmp_path, 3):
        put(tmp_path, "facts/" + rel + ".md",
            note("F-01" + rel[5:7], rel, "a rule"))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    texts = [handed(tmp_path, index, log, "pkg/m%02d.py" % n)
             for n in range(3)]
    assert ["facts/" in t for t in texts] == [True, False, False]
    assert all("pkg/m%02d.py" % n in t.split(NL)[0]
               for n, t in enumerate(texts))
    told = handed(tmp_path, index, log, "pkg/m00.py", "--handed", "F-0001",
                  session="s-2")
    assert "F-0100" in told and "facts/" not in told
    whole = handed(tmp_path, index, log, "facts/pkg/m00.py.md", session="s-3")
    assert whole == ""
    assert "why: said once" in (tmp_path / "facts/pkg/m00.py.md").read_text(
        encoding="utf-8")


def test_an_index_with_no_line_hands_the_text_as_before(tmp_path, monkeypatch,
                                                        fake_cli):
    a_place(tmp_path)
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    data = json.loads(index.read_text(encoding="utf-8"))
    for e in data["facts"]:
        e.pop("line", None)
    index.write_text(json.dumps(data), encoding="utf-8")
    by_id = dict((e["id"], e["text"]) for e in data["facts"])
    assert "  why: " in by_id["F-0001"]
    assert handed(tmp_path, index, log, "pkg/parse.py") == NL.join([
        factsread.HEAD.format(path="pkg/parse.py"), by_id["F-0001"],
        by_id["F-0002"]])


@pytest.mark.parametrize("bad", [
    b"not json" + b"\n", b"\xff\xfe\n", b"[1]\n",
    b'{"session": "s-1", "path": "a.py", "facts": ["F-0009"]}\n',
    b'{"session": "s-1", "path": "a.py", "facts": [], "chars": "x"}\n',
    b'{"session": "s-1", "path": "a.py", "facts": [], "chars": -900}\n'],
    ids=["no json", "no utf-8", "no line", "no count", "a word for a count",
         "less than none"])
def test_a_log_that_cannot_be_read_hands_no_more(tmp_path, monkeypatch,
                                                 fake_cli, bad):
    a_place(tmp_path)
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    log.write_bytes(bad)
    assert handed(tmp_path, index, log, "pkg/parse.py") == ""
    last = json.loads(log.read_bytes().split(b"\n")[-2])
    assert last["room"] == "unread" and last["facts"] == []
    assert last["cut"] == ["F-0001", "F-0002"]


def test_reads_made_side_by_side_share_one_room(tmp_path, monkeypatch,
                                                fake_cli):
    a_place(tmp_path)
    rels = files(tmp_path, 8)
    put(tmp_path, "facts/pkg/more.md", NL.join(
        note("F-%04d" % (10 + n), rel, "c" * 280)
        for n, rel in enumerate(rels)))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    made = [subprocess.Popen(
        [sys.executable, "-I", factsread.__file__, str(tmp_path), str(index),
         str(log), "--room", "1000"], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE) for _ in rels]
    for p, rel in zip(made, rels):
        p.stdin.write(call(tmp_path, rel).encode("utf-8"))
        p.stdin.close()
    out = [p.stdout.read().decode("utf-8") for p in made]
    assert [p.wait(60) for p in made] == [0] * 8
    texts = [json.loads(o)["hookSpecificOutput"]["additionalContext"]
             for o in out if o]
    assert sum(len(t) + 1 for t in texts) <= 1000
    got = [i for t in texts for i in ids_in(t)]
    assert len(got) == len(set(got)) and "F-0002" in got
    assert len(logged(log)) == 8


def test_a_session_carried_on_goes_on_with_the_room_and_the_facts_it_had(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    rels = files(tmp_path, 4)
    put(tmp_path, "facts/pkg/more.md", NL.join(
        note("F-%04d" % (10 + n), rel, "c" * 280)
        for n, rel in enumerate(rels)))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    first = handed(tmp_path, index, log, rels[0], "--room", "1000")
    assert ids_in(first) == ["F-0010", "F-0002"]
    after = ("--room", "1000", "--after", "s-1")
    again = handed(tmp_path, index, log, rels[0], *after, session="s-2")
    assert again == ""
    more = [handed(tmp_path, index, log, rel, "--room", "1000", "--after",
                   "s-1,s-2", session="s-3") for rel in rels[1:]]
    assert sum(len(t) + 1 for t in [first] + more if t) <= 1000
    assert "F-0002" not in NL.join(more)


def test_a_carried_on_go_tells_the_hook_every_session_it_goes_on_from(
        tmp_path, replay):  # noqa: F811
    place = tmp_path / "place"
    put(place, "TASK.md", "# task" + NL + NL + "write the notes." + NL)
    put(place, "facts/_project.md", entry("F-0001", ".", "notes are short",
                                          "said once"))
    cli = replay({"worker.md": [FIRST, NOTES, NOTES],
                  "reviewer.md": [REDO, REDO, "VERDICT: ok\n\n" + NOTES]})
    after, went_on = [], []
    for c in cli.of("worker.md"):
        [post] = settings_of(c["argv"])["hooks"]["PostToolUse"]
        args = post["hooks"][0]["args"]
        after.append(factsread.after_of(args))
        went_on.append(c["argv"][c["argv"].index("--resume") + 1]
                       if "--resume" in c["argv"] else None)
    assert after[0] == [] and went_on[0] is None
    assert len(after) >= 2 and after[1] == [went_on[1]]
    for n in range(2, len(after)):
        assert after[n] == after[n - 1] + [went_on[n]]


def test_what_the_store_keeps_of_a_claim_is_what_stands_under_its_field():
    [fact] = facts.parse(NL.join([
        "## F-0001 live", "scope: a.py", "claim: raise here",
        "  unless it is a test", "why: said", "once", "kind: why",
        "a line a person left"]))[1]
    assert facts.whole(fact, "claim") == "raise here unless it is a test"
    assert facts.whole(fact, "why") == "said once"
    assert facts.whole(fact, "source") == ""

"""the retro held to a gold: four recorded runs, each with one failed attempt
whose cause is in the record, a fifth whose renamed flag left a README line
stale, a sixth whose lead ruled on a question with a clause still open, and
the answer a careful reader writes for each. the scorer checks
the attempt, the cause, the file to change, the fact and the doc's ticket by
program, and step mode asks the retro role alone on a record."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.bench import __main__ as bench
from agentweft.bench import retrogold
from agentweft.providers import Provider, Reply, base
from agentweft.providers.base import Usage
from agentweft.runner import upkeep

CASES = Path(__file__).resolve().parent.parent / "bench" / "retro-gold"
NAMES = ["cross-file", "layered", "refactor", "renamed-flag", "ruled-open",
         "shift"]
FAILED = [n for n in NAMES if n not in ("renamed-flag", "ruled-open")]
STALE = CASES / "renamed-flag"
RULED = CASES / "ruled-open"
WANTED = {"renamed-flag": {"ticket"}, "ruled-open": {"fact"}}


def test_the_six_cases_are_there_each_with_its_record_and_gold():
    assert [c.name for c in retrogold.cases(CASES)] == NAMES
    for case in retrogold.cases(CASES):
        gold = retrogold.gold_of(case)
        wanted = WANTED.get(case.name, {"failed", "cause", "change", "fact"})
        assert set(gold) >= wanted, case.name
        assert (case / "record" / "steps.jsonl").is_file(), case.name


def test_a_ruled_decision_with_an_open_clause_scores_only_as_important():
    gold = retrogold.gold_of(RULED)
    assert gold["fact"] == {"scope": ["logcount/filters.py"],
                            "kind": ["why", "decision"], "label": "important"}
    answer = retrogold.answer_of(RULED)
    assert "is open" in answer
    assert retrogold.score(answer, gold, RULED)["fact"] == 1
    decided = answer.replace("kind: why", "kind: decision")
    assert decided != answer
    assert retrogold.score(decided, gold, RULED)["fact"] == 1
    for was, now in (("label: important", "label: investigation"),
                     ("kind: why", "kind: convention")):
        changed = answer.replace(was, now)
        assert changed != answer
        assert retrogold.score(changed, gold, RULED)["fact"] == 0, now


def test_the_gold_itself_gets_full_marks():
    for case in retrogold.cases(CASES):
        got = retrogold.score(retrogold.answer_of(case),
                              retrogold.gold_of(case), case)
        full = 4 if case.name in FAILED else 1
        assert (got["score"], got["passed"]) == (full, True), (case.name, got)


def test_the_stale_readme_is_handed_to_the_retro_and_kept_as_a_ticket():
    prompt = retrogold.prompt_of(STALE)
    part = prompt.split("docs that name a file or a name this run changed,"
                        " each to confirm current or keep a ticket on:\n")[1]
    assert part.split("\n\n")[0].split("\n") == [
        "- README.md names --file:",
        "  README.md:7: pass --file out.txt to write the counts to a file"
        " instead of stdout."]
    items, _ = upkeep.parse(retrogold.answer_of(STALE))
    [(verb, value, fields)] = items
    assert (verb, fields["scope"], fields["kind"]) == (
        "fact", ["README.md"], "nice-to-do")
    assert retrogold.refusal(STALE, verb, value, fields) == ""


def test_a_ticket_off_the_doc_without_the_new_flag_or_too_wide_scores_nothing():
    gold = retrogold.gold_of(STALE)
    answer = retrogold.answer_of(STALE)
    assert retrogold.score(answer, gold, STALE)["ticket"] == 1
    no_flag = answer.replace("the flag is --output now", "the flag changed")
    assert no_flag != answer
    assert retrogold.score(no_flag, gold, STALE)["ticket"] == 0
    wide = answer.replace("the flag is --output now",
                          "rewrite the README around --output")
    assert retrogold.score(wide, gold, STALE)["ticket"] == 0
    elsewhere = answer.replace("scope: README.md", "scope: TASK.md")
    assert retrogold.score(elsewhere, gold, STALE) == dict(
        ticket=0, score=0, passed=False, reader=None)


def test_an_old_edit_of_the_readme_scores_as_the_ticket_it_is_kept_as():
    gold = retrogold.gold_of(STALE)
    old = "\n".join([
        "FACTS", "edit: README.md",
        "  now: pass --file out.txt to write the counts to a file instead of"
        " stdout.",
        "  after: pass --output out.txt to write the counts to a file instead"
        " of stdout.",
        "  because: seq 1 worker.md renamed the flag in logcount/cli.py",
        "END FACTS"])
    assert retrogold.score(old, gold, STALE)["ticket"] == 1
    assert retrogold.score(old.replace("pass --output", "pass --to"), gold,
                           STALE)["ticket"] == 0


def test_every_gold_fact_is_one_the_runner_would_write():
    for case in retrogold.cases(CASES):
        if "fact" not in WANTED.get(case.name, {"fact"}):
            continue
        items, _ = upkeep.parse(retrogold.answer_of(case))
        found = [(v, val, f) for v, val, f in items if v == "fact"]
        assert found, case.name
        for verb, value, fields in found:
            assert retrogold.refusal(case, verb, value, fields) == "", \
                case.name


def test_a_fact_the_runner_would_refuse_scores_no_fact_point():
    case = CASES / "cross-file"
    gold = retrogold.gold_of(case)
    answer = retrogold.answer_of(case)
    unbacked = answer.replace('TASK.md:4 "every user-facing error is raised'
                              ' as LogcountError"',
                              'TASK.md:4 "errors are printed where they'
                              ' happen"')
    assert unbacked != answer
    got = retrogold.score(unbacked, gold, case)
    assert (got["fact"], got["score"]) == (0, 3)
    no_why = "\n".join(l for l in answer.split("\n")
                       if not l.strip().startswith("why: TASK.md"))
    assert retrogold.score(no_why, gold, case)["fact"] == 0
    place = case / "place"
    before = sorted(p.relative_to(place).as_posix()
                    for p in place.rglob("*"))
    retrogold.score(answer, gold, case)
    assert sorted(p.relative_to(place).as_posix()
                  for p in place.rglob("*")) == before


def test_an_answer_that_sends_the_change_to_the_wrong_file_misses_the_change():
    case = CASES / "cross-file"
    wrong = retrogold.answer_of(case).replace("logcount/reader.py",
                                              "logcount/cli.py")
    got = retrogold.score(wrong, retrogold.gold_of(case), case)
    assert (got["failed"], got["cause"], got["change"], got["fact"]) == (
        1, 0, 0, 1)
    assert (got["score"], got["passed"]) == (2, False)


def test_a_missed_change_point_leaves_the_other_points_counted():
    case = CASES / "cross-file"
    gold = retrogold.answer_of(case)
    said = gold.split("\nFACTS\n")[0].replace(
        "change: logcount/reader.py read_inputs - raise LogcountError on an"
        " unreadable file, never print",
        "change: a coverage check against `git diff --name-only` - fail"
        " the step when a file it named is untouched")
    assert said != gold.split("\nFACTS\n")[0]
    got = retrogold.score(said, retrogold.gold_of(case), case)
    assert (got["failed"], got["cause"], got["change"], got["fact"]) == (
        1, 1, 0, 0)
    assert (got["score"], got["passed"]) == (2, False)
    windows = gold.replace("change: logcount/reader.py",
                           "change: logcount\\reader.py")
    assert retrogold.score(windows, retrogold.gold_of(case), case)[
        "passed"] is True


@pytest.mark.parametrize("answer", ["", "## seq 3 worker.md\n",
                                    "## seq 3 worker.md\nchange: \n",
                                    "not an answer \x00 at all"])
def test_an_answer_with_no_change_line_neither_passes_nor_scores_it(answer):
    case = CASES / "cross-file"
    got = retrogold.score(answer, retrogold.gold_of(case), case)
    assert got["change"] == 0 and got["passed"] is False
    assert got["score"] == got["failed"] + got["cause"] + got["fact"]


def test_each_item_is_scored_on_its_own():
    case = CASES / "refactor"
    gold = retrogold.gold_of(case)
    answer = retrogold.answer_of(case)
    no_cause = answer.replace("round", "trunc")
    assert retrogold.score(no_cause, gold, case)["cause"] == 0
    assert retrogold.score(no_cause, gold, case)["score"] == 3
    wrong_seq = answer.replace("## seq 2 worker.md", "## seq 3 patcher.md")
    assert retrogold.score(wrong_seq, gold, case)["failed"] == 0
    wrong_kind = answer.replace("kind: convention", "kind: decision")
    assert retrogold.score(wrong_kind, gold, case)["fact"] == 0
    assert retrogold.score("", gold, case) == dict(
        retrogold.score("", gold, case), score=0, passed=False)


def test_a_fact_in_a_block_that_does_not_parse_scores_nothing():
    case = CASES / "cross-file"
    broken = retrogold.answer_of(case).replace("END FACTS", "")
    assert retrogold.score(broken, retrogold.gold_of(case), case)["fact"] == 0


def test_the_record_s_prompt_is_the_one_a_run_hands_the_retro():
    prompt = retrogold.prompt_of(CASES / "cross-file")
    assert "- seq 3 worker.md, gate failed: " in prompt
    assert "test_unreadable_one_line" in prompt
    assert "- seq 3 worker.md did: " in prompt
    assert "files this run changed, from git:\n- logcount/count.py\n" in prompt
    assert "new facts this run may write:\n- 3\n" in prompt
    assert "handoff.md:" in prompt


def a_set(tmp_path, replies, live=False):
    folder = tmp_path / "set"
    folder.mkdir()
    for case in retrogold.cases(CASES):
        target = folder / case.name
        for path in case.rglob("*"):
            if path.is_file():
                (target / path.relative_to(case)).parent.mkdir(
                    parents=True, exist_ok=True)
                (target / path.relative_to(case)).write_bytes(
                    path.read_bytes())
    provider = {"provider": "claude" if live else "fake",
                "replies": {"retro.md": replies}}
    (folder / "bench.yaml").write_text(json.dumps({"provider": provider}),
                                       encoding="utf-8")
    return folder


def test_step_mode_asks_the_retro_alone_on_each_record_and_scores_it(
        tmp_path, capsys):
    gold = [retrogold.answer_of(c) for c in retrogold.cases(CASES)]
    folder = a_set(tmp_path, [g for g in gold for _ in range(2)])
    out = tmp_path / "scores.json"
    assert bench.main(["--retro", str(folder), "--k", "2", "--out",
                       str(out)]) == 0
    kept = json.loads(out.read_text(encoding="utf-8"))
    assert [(r["case"], r["k"], r["score"]) for r in kept["runs"]] == [
        (n, k, 4 if n in FAILED else 1) for n in NAMES for k in (1, 2)]
    assert kept["summary"] == {"cases": 6, "passed": 6, "k": 2}
    said = capsys.readouterr().out
    assert "6 of 6 cases passed at 2 of 2" in said
    assert "renamed-flag k1: 1 of 1" in said


def test_a_case_passes_only_when_every_repeat_does(tmp_path, capsys):
    gold = [retrogold.answer_of(c) for c in retrogold.cases(CASES)]
    replies = [gold[0], "## change first\n- none\n"] + [
        g for g in gold[1:] for _ in range(2)]
    folder = a_set(tmp_path, replies)
    out = tmp_path / "scores.json"
    assert bench.main(["--retro", str(folder), "--k", "2", "--out",
                       str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["summary"][
        "passed"] == 5


class Counted(Provider):
    """answers each record with its gold and says what it used."""

    name = "counted"

    def ask(self, prompt, timeout=None):
        case = Path(self.where).parent
        return Reply(retrogold.answer_of(case), cost=0.02,
                     usage=Usage({"input_tokens": 1000, "output_tokens": 200,
                                  "cache_read_input_tokens": 300}))


def test_step_mode_keeps_the_tokens_and_seconds_of_every_answer(
        tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(base.registry, Counted.name, Counted)
    folder = a_set(tmp_path, [])
    (folder / "bench.yaml").write_text(json.dumps(
        {"provider": {"provider": "counted"}}), encoding="utf-8")
    out = tmp_path / "scores.json"
    assert bench.main(["--retro", str(folder), "--live", "--out",
                       str(out)]) == 0
    runs = json.loads(out.read_text(encoding="utf-8"))["runs"]
    assert [r["tokens"] for r in runs] == [
        {"counted": True, "input": 1300, "output": 200, "cache_read": 300,
         "cache_creation": 0}] * 6
    assert all(isinstance(r["seconds"], float) and r["seconds"] >= 0
               for r in runs)
    assert [r["cost"] for r in runs] == [0.02] * 6
    (tmp_path / "fake").mkdir()
    fake = a_set(tmp_path / "fake", [retrogold.answer_of(CASES / "layered")])
    assert bench.main(["--retro", str(fake), "--out", str(out)]) == 0
    runs = json.loads(out.read_text(encoding="utf-8"))["runs"]
    assert all(r["tokens"] == {"counted": False} for r in runs)


class Looked(Provider):
    """records where it was asked from, what it was handed, and what the
    file the prompt points at held at that moment."""

    name = "looked"
    seen = []

    def ask(self, prompt, timeout=None):
        pointer = prompt.rstrip("\n").rsplit("every pass in full: ", 1)[1]
        held = Path(pointer).read_text(encoding="utf-8") \
            if Path(pointer).is_file() else None
        Looked.seen.append((self.where, prompt, pointer, held))
        return Reply("", cost=0.0)


def listing(folder):
    return sorted((p.relative_to(folder).as_posix(), p.is_file())
                  for p in folder.rglob("*"))


def test_the_record_the_gold_prompt_points_at_is_inside_the_place(
        tmp_path, monkeypatch):
    base = tmp_path / ("caf" + chr(0xE9))
    base.mkdir()
    folder = a_set(base, [])
    case = folder / "cross-file"
    (case / "place" / "retro-view").write_text("a file of the place\n",
                                               encoding="utf-8")
    before = listing(case)
    Looked.seen = []
    retrogold.ask(Looked(), case)
    [(where, prompt, pointer, held)] = Looked.seen
    assert Path(where) == case / "place"
    inside = Path(pointer).resolve().relative_to(Path(where).resolve())
    assert inside.parts[0] != "retro-view" and inside.name == "steps.jsonl"
    assert held is not None and held.strip()
    assert listing(case) == before
    assert prompt == retrogold.prompt_of(case, pointer)


def test_a_failed_call_leaves_no_view_in_the_place(tmp_path):
    folder = a_set(tmp_path, [])
    case = folder / "layered"
    before = listing(case)

    class Broken(Provider):
        name = "broken"

        def ask(self, prompt, timeout=None):
            raise RuntimeError("the call failed")

    try:
        retrogold.ask(Broken(), case)
    except RuntimeError:
        pass
    assert listing(case) == before


@pytest.mark.parametrize("gold", [
    "run: r1\nflow: fix-with-test\noutcome: done\n", "", "- a list\n",
    "run: [unclosed\n"])
def test_a_case_that_names_no_scored_item_refuses_the_set_never_passes(
        tmp_path, capsys, gold):
    folder = a_set(tmp_path, [retrogold.answer_of(CASES / "layered")] * 7)
    case = folder / ("itemless " + chr(0xE9))
    (case / "record").mkdir(parents=True)
    (case / "record" / "steps.jsonl").write_text("", encoding="utf-8")
    (case / retrogold.GOLD).write_text(gold, encoding="utf-8")
    with pytest.raises(ValueError) as said:
        retrogold.cases(folder)
    assert case.name + ": gold.yaml names no scored item" in str(said.value)
    out = tmp_path / "scores.json"
    assert bench.main(["--retro", str(folder), "--out", str(out)]) == 1
    printed = capsys.readouterr().out
    assert "the set is not scored, nothing ran:" in printed
    assert case.name + ": gold.yaml names no scored item" in printed
    assert not out.exists()


def test_step_mode_on_a_real_model_runs_only_with_live(tmp_path, capsys):
    folder = a_set(tmp_path, [], live=True)
    assert bench.main(["--retro", str(folder)]) == 1
    assert "--live" in capsys.readouterr().out


@pytest.mark.parametrize("said, point", [
    ("logcount/reader.pyi - raise", 0), ("oldlogcount/reader.py - raise", 0),
    ("logcount/reader.py.bak", 0), ("`logcount/reader.py`: raise", 1),
    ("old_logcount/reader.py", 0), ("logcount/reader.py_old", 0),
    ("_logcount/reader.py_ raise", 1), ("**logcount/reader.py** raise", 1),
    ("raise in ./logcount/reader.py.", 1), ("logcount/reader.py:12 raise", 1)])
def test_the_change_point_is_for_the_gold_file_and_no_name_that_holds_it(
        said, point):
    case = CASES / "cross-file"
    lines = ["change: " + said if l.startswith("change: ") else l
             for l in retrogold.answer_of(case).split("\n")]
    got = retrogold.score("\n".join(lines), retrogold.gold_of(case), case)
    assert got["change"] == point, said
    assert got["passed"] is bool(point)


def test_a_gold_of_one_word_is_held_to_the_word_and_not_its_letters():
    case = CASES / "cross-file"
    gold, answer = retrogold.gold_of(case), retrogold.answer_of(case)
    one = dict(gold, cause="reader.py",
               fact=dict(gold["fact"], scope="logcount/"))
    got = retrogold.score(answer, one, case)
    assert (got["cause"], got["fact"], got["passed"]) == (1, 1, True)
    # every letter of the word is in this line, and the word is not
    lines = ["why: a paper order was ready." if l.startswith("why: ")
             else l for l in answer.split("\n")]
    assert retrogold.score("\n".join(lines), one, case)["cause"] == 0
    stale = retrogold.gold_of(STALE)
    ticket = dict(stale, ticket=dict(stale["ticket"], claim="--output"))
    said = retrogold.answer_of(STALE)
    assert retrogold.score(said, ticket, STALE)["ticket"] == 1
    mixed = said.replace("the flag is --output now", "the flag put-out -- now")
    assert mixed != said
    assert retrogold.score(mixed, ticket, STALE)["ticket"] == 0


def test_a_fact_past_the_per_run_cap_scores_no_fact_point():
    case = CASES / "cross-file"
    gold, answer = retrogold.gold_of(case), retrogold.answer_of(case)
    head, block = answer.split("\nFACTS\n")
    fact = block.split("\nEND FACTS")[0]
    [claim] = [l for l in fact.split("\n") if l.strip().startswith("claim:")]
    other = [fact.replace(claim, "  claim: another rule of the errors, no "
                          + str(n)).replace("kind: convention", "kind: why")
             for n in range(3)]

    def said(*facts):
        return head + "\nFACTS\n" + "\n".join(facts) + "\nEND FACTS\n"

    assert retrogold.score(said(*other), gold, case)["fact"] == 0
    assert retrogold.score(said(*other[:2], fact), gold, case)["fact"] == 1
    assert retrogold.score(said(fact, *other), gold, case)["fact"] == 1
    late = retrogold.score(said(*other, fact), gold, case)
    assert (late["fact"], late["passed"]) == (0, False)
    # one the runner refuses takes none of the cap
    bare = [f.replace("evidence:", "seen:") for f in other]
    assert retrogold.score(said(*bare, fact), gold, case)["fact"] == 1
    # nor does one said again
    again = [other[0]] * 3 + [fact]
    assert retrogold.score(said(*again), gold, case)["fact"] == 1


def test_the_answers_already_scored_are_kept_when_the_set_dies(
        tmp_path, monkeypatch):
    folder = a_set(tmp_path, [retrogold.answer_of(CASES / "cross-file")])
    real, asked = retrogold.ask, []

    def dies_second(provider, case):
        if asked:
            raise KeyboardInterrupt
        asked.append(case)
        return real(provider, case)

    monkeypatch.setattr(retrogold, "ask", dies_second)
    out = tmp_path / "scores.json"
    with pytest.raises(KeyboardInterrupt):
        bench.main(["--retro", str(folder), "--out", str(out)])
    kept = json.loads(out.read_text(encoding="utf-8"))
    assert [(r["case"], r["score"]) for r in kept["runs"]] == [
        ("cross-file", 4)]

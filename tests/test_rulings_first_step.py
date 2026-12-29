"""a step is handed the rulings on record, a run's first one included: a step
with no handoff before it gets the list in the words a later step gets it, and
a place with none on record sends the prompt it always sent. each ruling says
the question it was asked, and one line under them that it answers that one."""
import datetime
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.orchestrate import decisions
from agentweft.runner import engine, lead, ruling
from test_facts_attached import a_run, asked, put
from test_stops import answer, the_folder

NL = chr(10)
HEAD = "rulings on record, in decisions.md:"
AT = datetime.datetime(2026, 12, 1, 9, 30)
RULED = "- 2026-12-01 09:30 keep three retries"
UNDER = ("a ruling answers the question it was asked, which may have been on"
         " another task; the question and the why are in decisions.md.")
DONE = "done" + NL


def block_of(prompt):
    """-> the lines of the rulings block, its header first, [] for none."""
    lines = prompt.split(NL)
    if HEAD not in lines:
        return []
    out = [HEAD]
    for line in lines[lines.index(HEAD) + 1:]:
        if not line.startswith("- "):
            assert line == UNDER
            break
        out.append(line)
    return out


def rule(root, decided="keep three retries", why="three spans the limit"):
    decisions.record(root, decided, why, at=AT)


def test_the_first_step_gets_the_rulings_in_a_later_steps_words(
        tmp_path, monkeypatch, fake_cli):
    rule(tmp_path)
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
                 answer(DONE), answer(DONE))
    assert engine.main() == 0
    first, second = asked(fake)
    assert block_of(second) == [HEAD, RULED]
    assert block_of(first) == [HEAD, RULED]
    assert first.count(HEAD) == second.count(HEAD) == 1


def test_a_ruling_the_lead_made_is_shown_as_the_leads(tmp_path, monkeypatch,
                                                      fake_cli):
    decided, why = lead.recorded("planner", "worker", "f-1", "NEEDS: which?",
                                 "a.py", "the spec names it")
    rule(tmp_path, decided, why)
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer(DONE))
    assert engine.main() == 0
    assert block_of(asked(fake)[0]) == [
        HEAD, "- 2026-12-01 09:30 planner decided for worker: a.py (asked:"
        " which?)"]


@pytest.mark.parametrize("asked_of, said", [
    ("NEEDS: drop the old table?", "asked: drop the old table?"),
    ("NEEDS: " + "drop it? " * 40, "asked: " + ("drop it? " * 40)[:160].rstrip()
     + "..."),
    ("", "asked in other-1")])
def test_a_ruling_of_another_task_says_what_it_was_asked(
        tmp_path, monkeypatch, fake_cli, asked_of, said):
    rule(tmp_path, "ruling for worker.md: 1. yes", "asked by worker.md in"
         " other-1:" + NL * 2 + asked_of + ruling.ANSWERED + "1. yes"
         + ruling.ANSWERED_BY + "someone" + ruling.ANSWERED_END)
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
                 answer(DONE), answer(DONE))
    assert engine.main() == 0
    for prompt in asked(fake):
        assert block_of(prompt) == [HEAD, "- 2026-12-01 09:30 ruling for"
                                    " worker.md: 1. yes (" + said + ")"]


@pytest.mark.parametrize("text", [None, "", "# decisions" + NL,
                                  "a note with no entry" + NL])
def test_a_place_with_no_ruling_sends_the_prompt_it_sent(
        tmp_path, monkeypatch, fake_cli, text):
    if text is not None:
        put(tmp_path, "decisions.md", text)
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer(DONE))
    assert engine.main() == 0
    [prompt] = asked(fake)
    assert "rulings on record" not in prompt
    ruled = tmp_path / "ruled"
    ruled.mkdir()
    monkeypatch.chdir(ruled)
    rule(ruled)
    fake = a_run(ruled, monkeypatch, fake_cli, ["planner"], answer(DONE))
    assert engine.main() == 0
    [more] = asked(fake)
    assert more.replace(NL * 2 + HEAD + NL + RULED + NL + UNDER + NL,
                        "") == prompt


def test_every_ruling_is_handed_oldest_first_however_many(
        tmp_path, monkeypatch, fake_cli):
    for n in range(300):
        rule(tmp_path, "ruling %d" % n)
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
                 answer(DONE), answer(DONE))
    assert engine.main() == 0
    first, second = asked(fake)
    assert len(block_of(first)) == 301
    assert block_of(first) == block_of(second)


def test_a_first_step_that_goes_on_after_an_answer_is_handed_it_on_record(
        tmp_path, monkeypatch, fake_cli):
    rule(tmp_path)
    a_run(tmp_path, monkeypatch, fake_cli, ["worker"],
          answer("NEEDS: which file?" + NL + "OPTIONS:" + NL + "- a.py" + NL
                 + "- b.py" + NL), head="lead: none" + NL)
    engine.main()
    fake = fake_cli(answer(DONE))
    monkeypatch.setattr(sys, "argv", ["run.py", "facts", "--force", "--resume",
                                      the_folder().name, "--answer", "a.py"])
    engine.main()
    prompt = asked(fake)[0]
    lines = block_of(prompt)
    assert lines[:2] == [HEAD, RULED] and len(lines) == 3
    assert lines[2].endswith(" ruling for worker.md: a.py (asked: which file?)")
    assert "NEEDS: which file?" in prompt[prompt.index(lines[2]):]

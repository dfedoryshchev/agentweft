"""what each go of a step considered of the project's facts is on record: every
fact the files it was handed reached, how near each holds and whether the brief
showed it or left it out. a record for a person: no run reads it back, and no
prompt, step line or exit changes with it."""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.orchestrate import facts
from agentweft.runner import engine, state
from test_continue import FIRST, NOTES, REDO, replay
from test_facts_attached import (CODE, a_place, a_run, asked, entry, put,
                                 read_line)
from test_stops import (answer, no_waiting, refused_by_the_limit, steps_of,
                        the_folder)

NL = chr(10)
FILE = "facts-considered.jsonl"
TASK = "make pkg/parse.py stricter"
PROJECT_RANK = 10 ** 6 + 1


def record(folder=None):
    path = (folder or the_folder()) / FILE
    assert path.is_file(), "no " + FILE + " in the run's folder"
    return [json.loads(l) for l in path.read_text(encoding="utf-8").split(NL)
            if l.strip()]


def many(first, last, scope, words=300):
    return NL.join(entry("F-%04d" % n, scope, "rule %d " % n + "x" * words,
                         "said once") for n in range(first, last))


def test_a_step_records_every_fact_its_files_reached_with_its_rank_and_what_became_of_it(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    put(tmp_path, "facts/_project.md", NL.join(
        entry("F-%04d" % n, ".", "project rule %d" % n, "said once")
        for n in range(3, 6)))
    put(tmp_path, "facts/other.py.md",
        entry("F-0006", "other.py", "nobody is handed other.py", "said once"))
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner"],
                 answer("done" + NL), task=TASK)
    assert engine.main() == 0
    [line] = record()
    assert line["facts"] == [
        ["F-0001", 0, "handed", "why"], ["F-0002", 1, "handed", "why"],
        ["F-0003", PROJECT_RANK, "handed", "why"],
        ["F-0004", PROJECT_RANK, "handed", "why"],
        ["F-0005", PROJECT_RANK, "project"]]
    assert line["files"] == [["pkg/parse.py", "task"], ["TASK.md", "spec"]]
    [step] = steps_of(the_folder())
    assert (line["seq"], line["step"], line["task"]) == (
        step["seq"], "planner.md", None)
    assert line["sessions"] == [step["session"]]
    assert (line["store"], line["brief"], line["sent"]) == (6, True, True)
    assert (line["files_more"], line["facts_more"], line["docs_more"]) == (
        0, 0, 0)
    assert [f[0] for f in line["facts"] if f[2] == "handed"] == \
        step["facts_attached"]
    [prompt] = asked(fake)
    assert line["prompt"] == len(prompt)
    assert 0 < line["chars"] < line["prompt"]


def test_a_file_an_earlier_step_named_is_recorded_as_the_steps(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
          answer(read_line("pkg/cli.py:3-4")), answer("done" + NL))
    assert engine.main() == 0
    first, second = record()
    assert first["files"] == [["TASK.md", "spec"]]
    assert second["files"] == [["TASK.md", "spec"], ["pkg/cli.py", "steps"]]
    assert second["facts"] == [["F-0002", 1, "handed", "why"]]


def test_a_fact_the_size_cap_cut_is_on_record_as_cut(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    put(tmp_path, "facts/pkg/more.md", many(3, 13, "pkg/parse.py"))
    a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer("done" + NL),
          task=TASK)
    assert engine.main() == 0
    [line] = record()
    became = dict((f[0], f[2]) for f in line["facts"])
    [step] = steps_of(the_folder())
    assert sorted(became) == ["F-%04d" % n for n in range(1, 13)]
    assert [i for i in became if became[i] == "handed"] == \
        step["facts_attached"]
    cut = [i for i in became if became[i] == "cut"]
    assert cut and len(cut) + len(step["facts_attached"]) == 12


def test_a_stale_fact_and_one_this_run_changed_the_lines_of_say_so(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    put(tmp_path, "facts/pkg/old.md", entry(
        "F-0003", "pkg/parse.py", "parse keeps tabs", "said once",
        status="stale"))
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
                 answer("done" + NL), task=TASK)
    was = fake.run

    def then_edited(argv, **kw):
        out = was(argv, **kw)
        if "-p" in argv:
            put(tmp_path, "pkg/parse.py", CODE.replace("ParseError", "Other"))
        return out

    fake.run = then_edited
    fake.install(monkeypatch)
    assert engine.main() == 0
    first, second = record()
    assert first["facts"] == [["F-0001", 0, "handed", "why"],
                              ["F-0002", 1, "handed", "why"],
                              ["F-0003", 0, "handed", "stale", "why"]]
    assert second["facts"] == [["F-0002", 1, "handed", "why"],
                               ["F-0001", 0, "handed", "changed", "why"],
                               ["F-0003", 0, "handed", "stale", "why"]]


def test_a_ticket_handed_by_name_has_no_rank(tmp_path, monkeypatch, fake_cli):
    put(tmp_path, "pkg/parse.py", CODE)
    put(tmp_path, "TASK.md", "# task" + NL + NL + "see pkg/parse.py." + NL)
    put(tmp_path, "facts/pkg/parse.py.md", entry(
        "F-0001", "pkg/parse.py", "split parse in two", "it is long").replace(
            "kind: convention", "kind: nice-to-do"))
    a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer("done" + NL))
    assert engine.main() == 0
    [line] = record()
    assert line["facts"] == [["F-0001", None, "handed", "by-name"]]


def test_a_step_whose_files_reach_no_fact_says_so_in_a_line(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer("done" + NL))
    assert engine.main() == 0
    [line] = record()
    assert (line["store"], line["brief"], line["facts"], line["chars"]) == (
        2, True, [], 0)
    assert line["files"] == [["TASK.md", "spec"]]
    assert "unread" not in line


def test_a_step_with_the_brief_off_says_it_looked_nothing_up(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer("done" + NL),
          task=TASK, head="brief: false" + NL)
    assert engine.main() == 0
    [line] = record()
    assert (line["store"], line["brief"], line["files"], line["facts"]) == (
        2, False, [], [])


def test_a_store_no_go_could_read_is_not_recorded_as_nothing_found(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer("done" + NL),
          task=TASK)

    def torn(*args, **kw):
        raise OSError("the store is held by another program")

    monkeypatch.setattr(facts, "handed", torn)
    assert engine.main() == 0
    [line] = record()
    assert (line["facts"], line["unread"]) == ([], True)


def test_a_go_the_provider_never_answered_keeps_what_it_considered(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    no_waiting(monkeypatch)
    a_run(tmp_path, monkeypatch, fake_cli, ["planner"], refused_by_the_limit(),
          task=TASK)
    assert engine.main() != 0
    [line] = record()
    [step] = steps_of(the_folder())
    assert step["outcome"] != "ok" and line["seq"] == step["seq"]
    assert [f[0] for f in line["facts"]] == ["F-0001", "F-0002"]


def test_a_carried_on_go_says_its_brief_was_not_sent_again(tmp_path, replay):
    place = tmp_path / "place"
    put(place, "TASK.md", "# task" + NL + NL + "write the notes." + NL)
    put(place, "facts/_project.md", entry("F-0001", ".", "notes are short",
                                          "said once"))
    cli = replay({"worker.md": [FIRST, NOTES],
                  "reviewer.md": [REDO, "VERDICT: ok\n\n" + NOTES]})
    lines = [l for l in record() if l["step"] == "worker.md"]
    assert [l["sent"] for l in lines] == [True, False]
    assert [l["prompt"] for l in lines] == [
        len(c["stdin"]) for c in cli.of("worker.md")]
    assert [f[0] for l in lines for f in l["facts"]] == ["F-0001", "F-0001"]


def test_each_task_of_a_fanned_step_has_a_line(tmp_path, monkeypatch,
                                               fake_cli):
    a_place(tmp_path)
    put(tmp_path, "facts/a.py.md", entry("F-0003", "a.py", "a holds a", "yes"))
    a_run(tmp_path, monkeypatch, fake_cli,
          ["planner", "worker\nfanout: true\nworkers: 2", "merge"],
          answer("TASK: look at a\nFILES:\n- a.py\n\n"
                 "TASK: look at b\nFILES:\n- pkg/b.py\n"), answer("done" + NL))
    assert engine.main() == 0
    mine = [l for l in record() if l["step"] == "worker.md"]
    assert [l["task"] for l in mine] == [1, 2]
    assert len(set(l["seq"] for l in mine)) == 1
    assert [l["files"][-1] for l in mine] == [["a.py", "own"],
                                              ["pkg/b.py", "own"]]
    assert [[f[0] for f in l["facts"]] for l in mine] == [["F-0003"],
                                                          ["F-0002"]]


@pytest.mark.parametrize("stored", ["", "## F-0001 retired" + NL
                                    + "scope: pkg/parse.py" + NL])
def test_a_place_with_no_facts_leaves_no_file(tmp_path, monkeypatch, fake_cli,
                                              stored):
    put(tmp_path, "pkg/parse.py", CODE)
    if stored:
        put(tmp_path, "facts/pkg/parse.py.md", stored)
    a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer("done" + NL),
          task=TASK)
    assert engine.main() == 0
    assert not (the_folder() / FILE).exists()


def test_every_prompt_is_the_same_bytes_with_the_record_and_without(
        tmp_path, monkeypatch, fake_cli):
    from agentweft.runner import considered

    said, folders = [], []
    for name in ("with", "without"):
        place = tmp_path / name
        a_place(place)
        fake = a_run(place, monkeypatch, fake_cli, ["planner", "worker"],
                     answer(read_line("pkg/cli.py:3-4")), answer("done" + NL),
                     task=TASK)
        if name == "without":
            monkeypatch.setattr(considered, "of", lambda *a, **kw: None)
        assert engine.main() == 0
        [folder] = [p for p in state.RUNS.iterdir()
                    if p.is_dir() and p not in folders]
        folders.append(folder)
        said.append((asked(fake), [
            (sorted(l), l["facts_attached"], l["outcome"])
            for l in steps_of(folder)]))
        assert (folder / FILE).exists() is (name == "with")
    assert said[0] == said[1]


def test_no_claim_and_no_word_of_the_task_is_in_the_record(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    put(tmp_path, "pkg/parse.py", CODE.replace("ParseError", "ValueError"))
    a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer("done" + NL),
          task=TASK)
    assert engine.main() == 0
    record()
    raw = (the_folder() / FILE).read_text(encoding="utf-8")
    for word in ("stricter", "ParseError", "raises", "stderr", "one-line",
                 "changed since", "do it"):
        assert word not in raw, word


def test_past_the_bounds_the_rest_are_counted(tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    put(tmp_path, "facts/pkg/more.md", many(3, 253, "pkg/parse.py", words=1))
    names = ["pkg/parse.py"] + ["pkg/zz%03d.py" % n for n in range(99)]
    for n in range(90):
        put(tmp_path, "docs/d%02d/%s.md" % (n, "guide"), "see pkg/parse.py")
    a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer("done" + NL),
          task="change " + " ".join(names))
    assert engine.main() == 0
    [line] = record()
    assert (len(line["files"]), line["files_more"]) == (64, 101 - 64)
    assert (len(line["facts"]), line["facts_more"]) == (200, 252 - 200)
    assert (len(line["docs_cut"]), line["docs_more"]) == (64, 87 - 64)


def test_the_docs_left_out_at_the_cap_are_named(tmp_path, monkeypatch,
                                                fake_cli):
    a_place(tmp_path)
    for n in range(5):
        put(tmp_path, "docs/g%d.md" % n, "see pkg/parse.py" + NL)
    a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer("done" + NL),
          task=TASK)
    assert engine.main() == 0
    [line] = record()
    assert line["docs_cut"] == ["docs/g3.md", "docs/g4.md"]
    assert steps_of(the_folder())[0]["docs_handed"] == [
        "docs/g0.md", "docs/g1.md", "docs/g2.md"]


def test_a_record_that_cannot_be_written_ends_no_run(
        tmp_path, monkeypatch, fake_cli, capsys):
    from agentweft.runner import trace

    a_place(tmp_path)
    a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
          answer("done" + NL), task=TASK)
    was = trace.appended

    def full(path, data):
        if path.name == FILE:
            raise OSError("no space left on device")
        return was(path, data)

    monkeypatch.setattr(trace, "appended", full)
    assert engine.main() == 0
    assert [l["outcome"] for l in steps_of(the_folder())] == ["ok", "ok"]
    out = capsys.readouterr().out
    assert out.count("no space left on device") == 1
    assert "facts: what a step considered is not on record" in out


def test_a_fault_in_the_record_of_a_go_ends_no_run(
        tmp_path, monkeypatch, fake_cli, capsys):
    from agentweft.runner import considered

    a_place(tmp_path)
    a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
          answer("done" + NL), task=TASK)

    def broken(*args):
        raise KeyError("near")

    monkeypatch.setattr(considered, "near", broken)
    assert engine.main() == 0
    assert [l["outcome"] for l in steps_of(the_folder())] == ["ok", "ok"]
    assert not (the_folder() / FILE).exists()
    assert capsys.readouterr().out.count("is not on record") == 1

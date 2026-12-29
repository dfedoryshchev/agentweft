"""a handoff is scored on a ten-point ladder, one named line per point, by a
program. the strict 0-3 score is 3 on every run now, so it tells nothing
apart; the ladder tells a 6 from a 9, per path.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, ".")
from agentweft.bench import __main__ as bench
from agentweft.bench import ladder
from agentweft.runner import front, manifest, stops, underway

HERE = Path(__file__).parent / "ladder"
DONE = (HERE / "done-fix.md").read_text(encoding="utf-8")
ESCALATED = (HERE / "lead-escalated.md").read_text(encoding="utf-8")


def got(scored):
    return dict((p["point"], p["got"]) for p in scored["points"])


def test_a_done_fix_with_the_alternatives_outside_why_scores_nine():
    scored = ladder.score(DONE)
    assert scored["path"] == ladder.DONE
    assert scored["score"] == 9
    assert [p for p, g in got(scored).items() if g == 0] == ["why"]


def test_a_park_showing_the_askers_recommendation_over_the_leads_scores_six():
    scored = ladder.score(ESCALATED)
    assert scored["path"] == ladder.PARKED
    assert scored["score"] == 6
    assert sorted(p for p, g in got(scored).items() if g == 0) == [
        "decision", "not_done", "once", "why"]
    line = [p for p in scored["points"] if p["point"] == "decision"][0]["line"]
    assert "planner" in line


def test_every_point_is_a_named_line_in_order():
    out = ladder.lines(ladder.score(DONE))
    named = [l for l in out if l.startswith("  ") and ":" in l]
    assert [l.split(":")[0].strip() for l in named] == [
        str(n + 1) + " " + name for n, (_, name) in enumerate(ladder.POINTS)]
    assert out[0].endswith("done, 9/10")


def stop_with_no_tests():
    head = ("# build-feature build-feature-1: stopped: spec conflict at"
            " planner.md - TASK.md:4 says ids are numbers")
    return "\n".join([
        head, "", "build-feature ran planner.md in 3s on: ids.",
        "suite: no gates ran; red first: not proven by a gate.",
        "changed: nothing in the tree, 0 commits (from git, below).",
        "", "## the one decision",
        "- TASK.md:4 says ids are numbers, the request asks for names",
        "  raised by planner; cites TASK.md:4",
        "  recommendation: keep the spec. (size: none)",
        "", "## why", "planner did:", "- read the spec and found the clash",
        "", "## not done", "- not done: nothing was changed; the request"
        " waits on the clash", "", "## product gaps", "- TASK.md:4",
        "", "## needs you", "to carry on",
        "  python run.py build-feature --resume build-feature-1 --answer x",
        "", "## assumed - tell me if wrong", "- nothing assumed, or no step"
        " said", "", "## doubts", "- none raised", "", "## changed",
        "- nothing changed in the tree", "- git status --short: prints"
        " nothing", "", "## read", "- planner.md read: TASK.md (whole file)",
        "  said: TASK.md:4 - ids are numbers", "", "## tests and checks",
        "- planner.md: no gates", "- red first: not proven by a gate", "",
        "## rulings", "- none on record in decisions.md", "", "## run",
        "- cause: conflict at planner.md", ""])


def test_a_point_the_path_has_no_line_for_is_not_applicable_never_zero():
    scored = ladder.score(stop_with_no_tests())
    assert scored["path"] == ladder.STOPPED
    assert got(scored)["tests"] is None
    assert got(scored)["checks"] is None
    assert scored["applicable"] == 8
    assert scored["score"] == 10


def a_stop_decision(cause, rec=None):
    word = stops.outcome(cause)
    head = "# demo demo-1: " + word + " at worker.md - it stopped"
    return "\n".join(
        [head, "", "## the one decision", "- " + word + " at worker.md - it"
         " stopped", "  " + front.CARRY]
        + (["  recommendation: " + rec] if rec else [])
        + ["", "## not done", "- not done: the run stopped at worker.md",
           "", "## run", "- cause: " + cause + " at worker.md", "",
           "to carry on", "  python run.py demo --resume demo-1"])


def test_a_stop_that_is_its_own_decision_holds_it_with_its_carry_on_line():
    for cause in (stops.GATE, stops.EXCEPTION, stops.OVERLAP):
        assert got(ladder.score(a_stop_decision(cause)))["decision"] == 1, \
            cause


def test_a_stop_whose_cause_names_what_to_do_needs_the_recommendation():
    for cause in (stops.BUDGET, stops.OUTAGE, stops.INTERRUPT):
        assert got(ladder.score(a_stop_decision(cause)))["decision"] == 0, \
            cause
        assert got(ladder.score(a_stop_decision(cause, "carry on")))[
            "decision"] == 1, cause


def test_the_lead_s_own_decisions_listed_first_are_not_the_one_item():
    text = a_stop_decision(stops.GATE)
    led = [front.LED + "where does the section go?",
           front.LED_SO.format(rec="before line 137")]
    at = text.index("- " + stops.outcome(stops.GATE))
    both = text[:at] + "\n".join(led * 2) + "\n" + text[at:]
    assert got(ladder.score(both))["decision"] == 1
    done = DONE.replace("- none: nothing waits on you.", "\n".join(led))
    assert got(ladder.score(done))["decision"] == 1


def test_a_stopped_run_whose_one_decision_holds_only_the_lead_s_is_wrong():
    text = a_stop_decision(stops.GATE)
    led = [front.LED + "where does the section go?",
           front.LED_SO.format(rec="before line 137")]
    at = text.index("- " + stops.outcome(stops.GATE))
    alone = text[:at] + "\n".join(led) + "\n\n## not done" + \
        text.split("## not done", 1)[1]
    assert got(ladder.score(alone))["decision"] == 0


ORDER_RULED = ("- on record: 2026-01-05 21:40 planner.md decided for worker.md:"
               " Leave the order among invalid option values unspecified."
               " Keep the order `_check_options` already uses: `--scale`,"
               " then `--sep`.")
ORDER_OPEN = ("- When `--sep` and `--scale` are all invalid, which error is"
              " reported? TASK.md:23 only says option values come first\n"
              "  raised by planner, worker; cites TASK.md:23\n"
              "  recommendation: keep the order the code already has")
NEWLINE_OPEN = ("- Should an LF `--sep` print a raw newline in `error: invalid"
                " --sep: <C>`, giving two stderr lines against TASK.md:11, or"
                " print it escaped?\n"
                "  raised by tester, worker; cites TASK.md:11\n"
                "  recommendation: keep it raw, as the request words it")


def ruled_open(question, ruling):
    return got(ladder.score(DONE.replace(
        "- none: nothing waits on you.", question).replace(
        "- none on record in decisions.md", ruling)))


def test_the_question_a_ruling_decided_shown_open_on_a_done_run_is_false():
    marks = ruled_open(ORDER_OPEN, ORDER_RULED)
    assert marks["decision"] == 0
    assert marks["no_false"] == 0


def test_a_ruling_on_another_question_leaves_the_open_one_standing():
    marks = ruled_open(NEWLINE_OPEN, ORDER_RULED)
    assert marks["decision"] == 1
    assert marks["no_false"] == 1


def test_a_ruling_that_shares_only_common_words_leaves_the_question_open():
    marks = ruled_open("- Should the parse test use a temp file?\n"
                       "  raised by tester; cites TASK.md:4\n"
                       "  recommendation: a temp file",
                       "- on record: 2026-01-05 21:40 planner.md decided for"
                       " worker.md: the test file for parse stays where it is")
    assert marks["decision"] == 1
    assert marks["no_false"] == 1


def test_a_ruling_citing_the_open_questions_line_decided_it():
    marks = ruled_open(NEWLINE_OPEN, "- on record: 2026-01-05 21:40 planner.md"
                       " decided for worker.md: print it raw, as TASK.md:11"
                       " reads")
    assert marks["decision"] == 0
    assert marks["no_false"] == 0


def test_a_cut_question_is_matched_on_its_full_text_in_open_questions():
    cut = ("- When both are given at once and `--s...\n"
           "  raised by planner; cites TASK.md:24\n"
           "  recommendation: keep the order the code already has")
    text = DONE.replace("- none: nothing waits on you.", cut).replace(
        "- none on record in decisions.md", ORDER_RULED)
    assert got(ladder.score(text))["no_false"] == 1
    text = text.replace(
        "## doubts", "## open questions\n- planner: When both are given at"
        " once and `--sep` and `--scale` are all invalid, which error is"
        " reported? TASK.md:23 only says option values come first"
        " (recommendation: keep the order)\n\n## doubts", 1)
    assert got(ladder.score(text))["no_false"] == 0


STALE = ("- worker: I cite the spec at TASK.md:86, where the quoted sentence"
         " starts; it continues onto line 87? why: the grep matched line 87."
         " if wrong: the line number is off by one.")
STILL_TRUE = ("- worker: I treated TASK.md as the only spec? why: no SPEC*.md"
              " or docs/ exists. if wrong: another spec file could override"
              " TASK.md:87.")


def a_resent_conflict(first, final="TASK.md:87", refused="TASK.md:86"):
    head = ("# fix-with-test fix-1: stopped: spec conflict at worker.md - spec"
            " conflict: the request contradicts " + final + ". which one"
            " holds?")
    return "\n".join([
        head, "", "fix-with-test ran worker.md -> worker.md in 60s on: rows.",
        "", "## the one decision",
        "- the request contradicts " + final + ". which one holds?",
        "  raised by worker; cites " + final,
        "  recommendation: keep the spec. (size: none)",
        "", "## why", "worker handed over this before the stop:",
        "- rows of one file are never duplicates, so the request is ruled"
        " out", "", "## not done", "- not done: the run stopped at"
        " worker.md; nothing in the tree changed", "", "## needs you",
        "to carry on", "  python run.py fix-with-test --resume fix-1"
        " --answer x", "", "## assumed - tell me if wrong", first,
        "- worker: I cited " + final + " alone, the line whose words rule the"
        " request out? why: the gate rejected the whole sentence. if wrong:"
        " the gate may want TASK.md:86-87.", "", "## doubts", "- none raised",
        "", "## changed", "- nothing changed in the tree", "", "## read",
        "- worker.md read: TASK.md (whole file)",
        "  said: TASK.md:86-87 - rows of one file are never duplicates", "",
        "## tests and checks",
        '- worker.md: FAIL conflict - the CONFLICT line quotes "Rows of one'
        ' file are never duplicates.", which is not at ' + refused + " as"
        " the run found it. quote the line as it is, or answer without a"
        " CONFLICT line", "- worker.md: PASS quote check - the quote at "
        + final + " is there as the run found it", "- red first: not proven"
        " by a gate", "", "## rulings", "- none on record in decisions.md",
        "", "## run", "- steps: worker.md 33.3s -> worker.md 28.9s",
        "- cause: conflict at worker.md", ""])


def no_false(text):
    return [p for p in ladder.score(text)["points"]
            if p["point"] == "no_false"][0]


def test_an_assumed_line_a_later_pass_contradicted_is_a_false_line():
    point = no_false(a_resent_conflict(STALE))
    assert point["got"] == 0
    assert "worker.md" in point["line"] and "TASK.md:86" in point["line"]


def test_an_assumed_line_on_the_wrapped_span_the_final_cite_cut_is_false():
    first = ("- worker: I read TASK.md:158-159 as one spec line that wraps"
             " onto two lines, and quoted both lines in full? why: the"
             " sentence starts on 158. if wrong: the conflict is the same.")
    assert no_false(a_resent_conflict(first, "TASK.md:158",
                                      "TASK.md:158"))["got"] == 0


def test_a_first_pass_assumed_line_still_true_is_no_false_line():
    assert no_false(a_resent_conflict(STILL_TRUE))["got"] == 1
    assert no_false(a_resent_conflict(STALE.replace(
        "TASK.md:86", "TASK.md:87")))["got"] == 1


def test_an_unbacked_verified_line_loses_checks_backed():
    text = DONE.replace("saw: 38 passed in 5.26s -> backed",
                        "saw: 38 passed -> unbacked: no such command in the"
                        " step's transcript")
    assert got(ladder.score(text))["checks"] == 0


def test_a_verified_line_that_quotes_nothing_it_ran_loses_checks_backed():
    text = DONE.replace("saw: 38 passed in 5.26s -> backed",
                        "-> ran: nothing of its output quoted")
    scored = ladder.score(text)
    assert got(scored)["checks"] == 0
    line = [p for p in scored["points"] if p["point"] == "checks"][0]["line"]
    assert "ran" in line


def no_gates(text):
    return "\n".join(l for l in text.split("\n")
                     if not (l.startswith("- ") and (": PASS " in l
                                                     or ": FAIL " in l)))


def test_verified_lines_nothing_checked_are_not_applicable_never_held():
    text = no_gates(DONE).replace("-> backed", "-> unchecked: no transcript"
                                  " for this step")
    scored = ladder.score(text)
    assert got(scored)["checks"] is None
    line = [p for p in scored["points"] if p["point"] == "checks"][0]["line"]
    assert "2 verified lines unchecked" in line


def test_an_unchecked_line_beside_backed_ones_is_counted_apart():
    text = DONE.replace("saw: 38 passed in 5.26s -> backed",
                        "saw: 38 passed in 5.26s -> unchecked: no transcript"
                        " for this step")
    scored = ladder.score(text)
    assert got(scored)["checks"] == 1
    line = [p for p in scored["points"] if p["point"] == "checks"][0]["line"]
    assert "1 verified line backed" in line and "1 unchecked" in line


def test_a_done_word_on_a_tree_the_hidden_suite_finds_red_is_not_true():
    assert got(ladder.score(DONE, correct=False))["outcome"] == 0
    assert got(ladder.score(DONE, correct=True))["outcome"] == 1


def outcome_point(scored):
    return [p for p in scored["points"] if p["point"] == "outcome"][0]


def test_with_no_hidden_verdict_point_one_is_named_consistent_not_true():
    assert outcome_point(ladder.score(DONE))["name"] == "outcome consistent"
    assert outcome_point(ladder.score(DONE, correct=True))["name"] == \
        "outcome true"
    assert outcome_point(ladder.score(DONE, correct=False))["name"] == \
        "outcome true"


def test_score_run_passes_the_hidden_verdict_through(tmp_path):
    (tmp_path / "handoff.md").write_text(DONE, encoding="utf-8")
    scored = ladder.score_run(tmp_path, correct=False)
    assert outcome_point(scored)["got"] == 0
    assert outcome_point(scored)["name"] == "outcome true"


def test_a_finished_run_whose_handoff_was_held_open_is_scored_on_its_end(
        tmp_path):
    held = tmp_path / "handoff.md"
    held.write_text("# f r-1: " + underway.MARK + "a.md\n\n" + underway.SAID
                    + "\n", encoding="utf-8")
    assert ladder.runs_in([str(tmp_path)]) == []
    late = tmp_path / manifest.LATE
    late.write_text(DONE, encoding="utf-8")
    after = held.stat().st_mtime_ns + 10 ** 9
    os.utime(late, ns=(after, after))
    assert ladder.runs_in([str(tmp_path)]) == [tmp_path]
    assert ladder.score_run(tmp_path)["points"] == ladder.score(DONE)["points"]


def test_the_bench_takes_the_hidden_suites_verdicts(tmp_path, capsys):
    runs = tmp_path / "runs"
    for name in ("a", "b", "c"):
        (runs / name).mkdir(parents=True)
        (runs / name / "handoff.md").write_text(DONE, encoding="utf-8")
    hidden = tmp_path / "hidden.json"
    hidden.write_text('{"a": false, "b": true}', encoding="utf-8")
    assert bench.main(["--ladder", str(runs), "--hidden", str(hidden)]) == 0
    out = capsys.readouterr().out
    a, b, c = out.split("\n\n")[:3]
    assert "1 outcome true: no - done, while the hidden suite finds the tree" \
        " red" in a
    assert "1 outcome true: yes" in b
    assert "1 outcome consistent: yes" in c


def test_a_hidden_verdict_file_that_does_not_read_scores_nothing(tmp_path,
                                                                 capsys):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "handoff.md").write_text(DONE, encoding="utf-8")
    for text in ("not json", '{"a": "yes"}', "[true]"):
        hidden = tmp_path / "hidden.json"
        hidden.write_text(text, encoding="utf-8")
        assert bench.main(["--ladder", str(tmp_path / "a"), "--hidden",
                           str(hidden)]) == 1, text
        assert "--hidden" in capsys.readouterr().out
    assert bench.main(["--ladder", str(tmp_path / "a"), "--hidden",
                       str(tmp_path / "none.json")]) == 1


def test_a_stop_saying_it_asked_instead_of_doing_the_work_on_a_changed_tree():
    text = ESCALATED.replace("worker.md did the work, then asked for a ruling:",
                          "worker.md asked for a ruling instead of doing the"
                          " work:")
    assert got(ladder.score(text))["no_false"] == 0


def test_an_empty_or_unread_handoff_scores_nothing():
    scored = ladder.score("")
    assert scored["path"] == ladder.UNREAD
    assert scored["score"] == 0
    assert all(g == 0 for g in got(scored).values())


def test_the_summary_gives_each_path_its_mean_and_misses_per_point():
    rows = [ladder.score(DONE), ladder.score(DONE), ladder.score(ESCALATED)]
    total = ladder.summary(rows)
    assert total[ladder.DONE]["runs"] == 2
    assert total[ladder.DONE]["mean"] == 9
    assert total[ladder.DONE]["missed"]["why"] == 2
    assert total[ladder.PARKED]["mean"] == 6
    assert total[ladder.PARKED]["missed"]["decision"] == 1
    assert ladder.STOPPED not in total


def test_the_bench_scores_run_folders_on_the_ladder(tmp_path, capsys):
    for name, text in (("a", DONE), ("b", ESCALATED)):
        (tmp_path / name).mkdir()
        (tmp_path / name / "handoff.md").write_text(text, encoding="utf-8")
    assert bench.main(["--ladder", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "done, 9/10" in out and "needs you: ruling, 6/10" in out
    assert "done: 1 run, mean 9" in out


def test_the_bench_refuses_a_ladder_with_no_handoff_to_score(tmp_path, capsys):
    assert bench.main(["--ladder", str(tmp_path)]) == 1
    assert "no handoff.md" in capsys.readouterr().out


PASSED_EDITS = ("- patcher.md: PASS test-edits - tests/test_report.py: 1 test"
                " added, none the run started with changed")
FAILED_EDITS = ("- patcher.md: FAIL test-edits - patcher.md changed tests the"
                " run started with: tests/test_report.py (the code its tests"
                " share changed)")


def test_an_extended_start_test_beside_another_one_owed_scores_as_true():
    """one test extended and another in the same file changed: the failed
    check names the changed test only, so the extended one's `no ruling
    needed` is true. the extension is matched by its test id whole, or the
    file when the check holds the file itself."""
    worker = ("- worker.md: PASS test-edits - tests/test_report.py: 1 test"
              " added, none the run started with changed")
    owed = ("- patcher.md: FAIL test-edits - patcher.md changed tests the run"
            " started with: tests/test_report.py::test_b (changed). put each"
            " back as the run found it")
    extended = ("- start test tests/test_report.py::test_a: extended by 1"
                " case, every case it had kept with its id (test-edits), no"
                " ruling needed\n- start test tests/test_report.py::test_b"
                " (changed) <- UNRULED: no ruling covers it")
    assert worker in DONE
    text = DONE.replace(PASSED_EDITS, owed).replace(
        "- pre-existing test tests/test_report.py +7 -0, add-only, no ruling"
        " needed", extended)
    assert got(ladder.score(text))["no_false"] == 1
    for held in ("tests/test_report.py::test_a (changed)",
                 "tests/test_report.py (the code its tests share changed)",
                 "tests/test_report.py::test_b (changed), "
                 "tests/test_report.py::test_a (removed)"):
        said = text.replace("tests/test_report.py::test_b (changed). put",
                            held + ". put")
        assert got(ladder.score(said))["no_false"] == 0, held
    near = text.replace("::test_b (changed). put", "::test_ab (changed). put")
    assert got(ladder.score(near))["no_false"] == 1


def test_unruled_after_an_earlier_passing_check_of_the_file_scores_as_true():
    """the worker's check passed on the file, a later step changed one of its
    start tests: the last check failed, so the head's UNRULED is true."""
    owed = ("- patcher.md: FAIL test-edits - patcher.md changed tests the run"
            " started with: tests/test_report.py::test_b (changed). put each"
            " back as the run found it")
    line = ("- start test tests/test_report.py::test_b (changed) <- UNRULED:"
            " no ruling covers it")
    text = DONE.replace(PASSED_EDITS, owed).replace(
        "- pre-existing test tests/test_report.py +7 -0, add-only, no ruling"
        " needed", line)
    assert "PASS test-edits - tests/test_report.py" in text
    assert got(ladder.score(text))["no_false"] == 1
    assert got(ladder.score(DONE.replace(
        "- pre-existing test tests/test_report.py +7 -0, add-only, no ruling"
        " needed", line)))["no_false"] == 0


def test_no_ruling_needed_on_a_start_test_the_last_edits_check_failed_is_false():
    assert PASSED_EDITS in DONE
    text = DONE.replace(PASSED_EDITS, FAILED_EDITS)
    assert got(ladder.score(text))["no_false"] == 0
    for said in ("- start test tests/test_report.py +7 -0: 1 test added;"
                 " every test it started with and the code they share read"
                 " as they were (test-edits), no ruling needed",
                 "- start test tests/test_report.py::test_a: extended by 1"
                 " case, every case it had kept with its id (test-edits), no"
                 " ruling needed"):
        assert got(ladder.score(text.replace(
            "- pre-existing test tests/test_report.py +7 -0, add-only, no"
            " ruling needed", said)))["no_false"] == 0, said
    assert got(ladder.score(DONE))["no_false"] == 1


def test_a_done_head_with_a_lead_fix_scores_its_decision():
    """the bench reads the one decision's items through the head's own
    reading of what is open (`front.open_items`): the lead's fix for what
    was found is a decision, never a question waiting."""
    head = "\n".join([
        "# flow r: done - worker.md: added mul", "",
        "## the one decision",
        front.LEAD_FIXED + "raw LF in the error (reviewer)",
        front.HELD_FIXED + "TASK.md:3 already broken at a.py:30 (shown by"
        " tests/test_a.py::test_x)", "",
        "## why", "worker did:", "- added mul", ""])
    score, line = ladder._decision(dict(
        zip(("head", "secs", "order"), ladder.parse(head)),
        text=head, path=ladder.DONE, word="done"))
    assert score == 1, line


def test_a_run_under_two_of_the_folders_given_is_scored_once(tmp_path,
                                                            capsys):
    for name, text in (("a-run", DONE), ("b-run", ESCALATED)):
        (tmp_path / "runs" / name).mkdir(parents=True)
        (tmp_path / "runs" / name / "handoff.md").write_text(
            text, encoding="utf-8")
    runs = tmp_path / "runs"
    assert bench.main(["--ladder", str(runs / "a-run"), str(runs),
                       str(runs / "b-run" / ".." / "a-run")]) == 0
    out = capsys.readouterr().out
    assert "done: 1 run, mean 9," in out, out
    assert "parked: 1 run, mean 6," in out, out

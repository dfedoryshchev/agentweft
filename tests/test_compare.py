import sys

sys.path.insert(0, ".")
from agentweft.orchestrate import compare, workflow


def a_workflow(phase):
    """a workflow with one phase in it, for asking what a vocabulary is."""
    return workflow.Workflow({"name": "x", "lead": "lead", "phases": [phase]})


def by_label(rows):
    return dict((r.label, r) for r in rows)


def test_the_flow_vocabulary_is_the_loaders_own_key_lists():
    words = compare.flow_vocabulary()
    assert "flow.max_calls" in words
    assert "step.role" in words
    assert "promises.invariants" in words
    # promises is a container, so its three keys stand in for it
    assert "flow.promises" not in words


def test_the_phase_vocabulary_is_whatever_the_file_happens_to_say():
    """the asymmetry itself: one side publishes its keys, the other is read."""
    words = compare.phase_vocabulary(a_workflow({"name": "p", "cadence": "weekly"}))
    assert "phase.cadence" in words
    assert "phase.gate" not in words


def test_every_key_on_both_sides_has_been_placed():
    assert compare.unmapped() == ([], [])


def test_a_key_nobody_has_compared_yet_shows_up_as_unmapped():
    flow_side, phase_side = compare.unmapped(
        a_workflow({"name": "p", "cadence": "weekly"}))
    assert flow_side == []
    assert phase_side == ["phase.cadence"]


def test_the_map_places_each_term_on_the_side_that_owns_it():
    flow_words = compare.flow_vocabulary()
    phase_words = compare.phase_vocabulary()
    for pair in compare.MAP:
        if pair.flow:
            assert pair.flow in flow_words, pair.flow
        if pair.phase:
            assert pair.phase in phase_words, pair.phase
        assert pair.flow or pair.phase


def test_the_sides_are_not_the_same_size():
    # the counts are the argument, so they move with it. the merge moved them
    # twice: `name` and `agents` became pairs when a phase started loading as
    # a flow spec, and `loop` and `sequential` stopped being pairs, because a
    # translation has to pick a flow word and for those two there is none.
    #
    # the tier moved them a third time, and in both columns at once. `model`
    # became the eighth pair, and reading it meant opening the agent files,
    # which is where the two words that pushed the phase-only side from 6 to 8
    # had been sitting all along.
    #
    # the grant is the fourth move and the first that only goes one way.
    # `tools` was one of those two words; it is the ninth pair now, so the
    # phase-only side gives it back and drops to 7. the flow side does not
    # grow: `step.tools` is a new key, but it arrives inside a pair.
    #
    # `reports` is the fifth and it is the flow side growing on its own.
    # nothing came across for it: the architect names the three reports it
    # judges in its own prose, so there is no phase key to pair with.
    #
    # `workdir` is the sixth, the same way: a phase names no place to work in.
    #
    # the seventh is the flow side shrinking: `temperature` and `note` were
    # keys the loader took and nothing read, and the loader refuses them now.
    #
    # `tiers` is the eighth, and grows it again: a tier per role, where each
    # agent file carries its own and there is no phase-wide word for it.
    #
    # `investigate` is one more, one way again: a phase that wants the cause
    # found first names an agent for it, and there is no switch to pair with.
    # the test levels and the step that writes tests are three more: a phase
    # asks for tests in prose, never as a value. what a step writes is one
    # more: a phase states the order in prose, where nothing holds it.
    #
    # `verify` is one more on the flow side: a switch for the judge steps,
    # where a phase's checks are agents and there is nothing to switch.
    #
    # `send_backs` grows it by one and is not `loop`'s pair: it counts trips
    # back, and `loop` counts rounds.
    #
    # `lead` grows it by one and is not the workflow's `lead`: the flow's is
    # a step that decides questions, the workflow's a prompt that runs it all.
    #
    # `on_stop` is one more on the flow side: what a stop does with the tests
    # the run wrote, and a phase has no word for a stop.
    #
    # `spec_files` is one more, one way: a phase asks for the spec to be
    # respected in prose, and nothing reads the file afterwards.
    #
    # `baseline` is one more, one way: the state of the suite a run was
    # handed, where a phase is handed a place and no word for its state.
    #
    # `efforts` and a step's `effort` are two more, one way: an agent file
    # names a tier and says nothing about how hard its model thinks.
    #
    # `commits` is one more, one way: a phase leaves its commits to whoever
    # runs it, and has no word for a run that must never make one.
    #
    # `worktree` is one more, one way, for the reason `workdir` was.
    #
    # `sacrifice` is one more, one way: a phase has no budget plan to cut.
    #
    # a step's `verbosity` is one more, one way: an agent says how long to be
    # in prose, if it says it at all.
    #
    # `retro` is one more, one way: a step after the last that reads the
    # run's own record, where a phase has no step after its last.
    #
    # a step's `continue` is one more, one way: an agent is one session from
    # start to end, so there is nothing for it to carry on.
    #
    # `brief`, on the flow and on a step, is two more, one way: an agent reads
    # for itself every time and has no word for what was found before it.
    #
    # `reviewers` and a step's `lens` are two more, one way: a phase seats
    # its reviewers as agents and says what each looks for in their prose.
    #
    # `facts_per_run` is one more, one way: a phase keeps no facts to cap,
    # `tickets_per_run` another: it keeps no tickets, and `lane`
    # another: it has none to turn off. `conformance` too: it has
    # no fact whose check a change could break. a step's `on_missed` one
    # more: a phase's review sends work back by verdict only.
    #
    # `small_reviewers` is one more, one way: a phase seats the agents it
    # names whatever the change is, and has no size to read.
    #
    # `on_fallback` is one more, one way: a phase reads no transcript, so it
    # never knows another model answered one of its agents.
    #
    # `connectors` is one more, one way: a phase names an agent and never
    # who answers it or with which credential.
    #
    # `consults` is one more, one way: a workflow has no lead that decides,
    # so nothing it could consult for.
    #
    # `red_proof` is one more, one way: a phase holds no proof that a test
    # was red before the code.
    #
    # `presets` is one more, one way: cut points on the sacrifice list, and a
    # phase has no list to cut.
    #
    # `step.mutants` is one more, one way: a phase has no word for a break
    # its tests let through.
    #
    # `acceptance` is one more, one way: a phase has no call after its last
    # step that checks each requested item on the start and the end state.
    #
    # `retro_timeout` is one more, one way: a phase has no retro to time.
    #
    # `test_stops` is one more, one way: a phase asks no test question.
    #
    # `retro_edits` is one more, one way: a phase writes no file after its
    # last step.
    #
    # the flow's `continue` and `session_size` are two more, one way: a phase
    # has no going again to carry a session through, and no session to size.
    #
    # `cache`, on the flow and on a step, is two more, one way: a phase makes
    # no call whose cache it could name a lifetime for.
    assert len(compare.pairs()) == 9
    assert len(compare.flow_only()) == 65
    assert len(compare.phase_only()) == 7


def test_two_words_mean_different_things_depending_on_the_file():
    found = dict((word, (left, right)) for word, left, right in compare.collisions())
    assert sorted(found) == ["gate", "lead", "name"]
    # a flow's lead is one of its steps, deciding the others' questions; a
    # workflow's is the prompt that runs every phase and implements nothing.
    assert found["lead"] == (["flow.lead"], ["workflow.lead"])
    # a step's gates are a program that fails the run; a phase's gate is a
    # person it waits for. same word, and only one of them checks anything.
    assert found["gate"] == (["step.gates"], ["phase.gate"])
    # `flow.name` is a phase's name now. what it stopped being is the name of
    # the whole sequence, which is why workflow.name is on the other side of
    # this collision instead of being the pair it used to be. `agent.name` is
    # the third: a file saying which role it is for, where the flow side's
    # answer is the file's own name and there is no key at all.
    assert found["name"] == (["flow.name"],
                             ["phase.name", "workflow.name", "agent.name"])


def test_one_word_used_by_both_sides_for_one_idea_is_agreement_not_collision():
    agreed = [compare.Pair("flow.name", "workflow.name")]
    assert compare.collisions(agreed) == []
    split = agreed + [compare.Pair("", "phase.name")]
    assert compare.collisions(split)[0][0] == "name"


def test_a_phase_word_paired_with_one_flow_spelling_of_it_is_no_collision():
    crossed = [compare.Pair("step.tier", "agent.tier"),
               compare.Pair("flow.tiers", "")]
    assert compare.collisions(crossed) == []


def test_a_plural_is_the_same_word():
    assert compare._stem("step.gates") == compare._stem("phase.gate")


def test_the_census_counts_what_is_in_the_repo():
    rows = by_label(compare.census())
    wf = workflow.load()
    assert rows["ordered units"].phase == str(len(wf.phases)) + " phases"
    assert rows["named jobs"].phase.endswith(str(len(wf.agents())) + " distinct")
    assert rows["conditions in prose"].flow == "22 invariants"


def test_the_census_says_how_much_of_it_is_prose():
    rows = by_label(compare.census())
    # most invariants are prose the checker shrugs at, and every entry and
    # exit line is
    assert rows["of those, something checks"].flow == "4 of 22"
    assert rows["of those, something checks"].phase == "none of 16"


def test_the_census_counts_the_grant_on_both_sides():
    """every seat declares one; of the steps, the reviewers do, because a
    reviewer that reproduces a finding has to be granted the shell it runs
    the command in, and build-feature's planner, which reads the repo through
    the shell and writes nothing."""
    rows = by_label(compare.census())
    assert rows["declares a tool grant"].flow == "9 of 24 steps"
    assert rows["declares a tool grant"].phase == "20 of 20 seats"


def test_the_census_counts_the_paths_a_prompt_names_itself():
    """the other row where the two sides are opposite, and this one is a

    defect rather than a gap: a flow's prompt names nothing outside itself, and
    17 of the 20 seats name a path that was true of one codebase. that count is
    what `project.yml` exists to take to zero, and nothing takes it there yet.
    """
    rows = by_label(compare.census())
    assert rows["names a path in its prose"].flow == "0 of 24 steps"
    assert rows["names a path in its prose"].phase == "17 of 20 seats"


def test_the_census_says_whether_a_seat_reads_its_pre_work_from_the_project():
    """zero said in words, because this repo ships no project.yml of its own.

    a bare 0 in that column reads as a wiring that is broken rather than as a
    repo that has nothing to answer yet.
    """
    rows = by_label(compare.census())
    assert rows["reads its pre-work"].phase == \
        "0 of 20 seats, no project.yml here"


def test_the_census_says_which_side_runs():
    rows = by_label(compare.census())
    assert rows["something executes it"].flow == "24 of 24 steps"
    assert rows["something executes it"].phase == "0 of 8 phases"
    assert rows["checks that are programs"].phase == "none"


def test_the_report_says_what_the_merge_carried_and_what_it_did_not():
    text = "\n".join(compare.report())
    assert "one idea, two names" in text
    assert "the same word for two things" in text
    assert "which side gave" in text
    # the report has to keep naming the price, not just the result
    assert "what the merge could not carry" in text
    labels = [line.strip().split("  ")[0].split(", ")
              for line in text.split("\n") if line.startswith("  ")]
    for miss in workflow.RESIDUE:
        for term in miss.terms:
            assert term in text, term
            assert sum(term in label for label in labels) == 1, term


def test_every_translated_word_has_a_note_and_every_note_a_word():
    """the pairs are read off the loader's table, so the only thing left to
    drift is the notes: a word the loader starts translating prints bare, and
    a note for a word it stopped translating prints nowhere."""
    translated = [phase for phase, _ in workflow.TRANSLATION]
    assert sorted(compare.CROSSED) == sorted(translated)
    for pair in compare.pairs():
        assert pair.note.strip(), pair.phase


def test_the_census_says_both_sides_load_as_the_same_thing():
    rows = by_label(compare.census())
    wf = workflow.load()
    assert rows["loaded as"].phase == str(len(wf.phases)) + " flow specs, translated"
    assert rows["loaded as"].flow.endswith("flow specs")

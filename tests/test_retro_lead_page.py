"""the lead reads the retro's kept edits on one page and answers each:
confirm keeps it, reject puts it back before any commit, `reject - later`
puts it back as a ticket, a push back puts it back with the lead's words
as a ticket, and a line that opens any other way decides nothing. a flow
with no lead says the edits were not reviewed by one."""
import json
import sys

sys.path.insert(0, ".")
from agentweft.guardrails import budget, retrofence
from agentweft.orchestrate import decisions, facts
from agentweft.runner import lead, retro, stops
from test_commit_modes import WORKER, WORKER_SAID, git, head
from test_red_order import a_flow
from test_retro_changes import folders, run_build
from test_retro_edits_block import CITE, GAP, WHY, said
from test_retro_fence import recorded, renamed_place

NL = chr(10)
TASKS_README = recorded("README.md") + NL + "see TASK.md for the spec." + NL
EDITED = TASKS_README.replace("--file", "--output")
PLANNER = ("  - role: planner" + NL + "    prompt: planner.md" + NL
           + "    writes: none" + NL)


class Goes(dict):
    """a step's answers, one per go, the last kept for any go after."""

    def get(self, step, default=None):
        got = dict.get(self, step)
        if isinstance(got, list):
            return got.pop(0) if len(got) > 1 else got[0]
        return default if got is None else got


def led(tmp_path, monkeypatch, decided, mode="", with_lead=True,
        edits="on"):
    """planner (the lead when `with_lead`), then the worker change cli.py
    and the README; the retro changes the README's flag line, and the lead's
    page is answered with `decided`."""
    place = renamed_place(tmp_path)
    a_flow(tmp_path, "build", (PLANNER if with_lead else "") + WORKER
           + "retro: true" + NL + "retro_edits: " + edits + NL
           + ("lead: planner" + NL if with_lead else "")
           + ("commits: " + mode + NL if mode else ""))
    (tmp_path / "flows" / "build" / "planner.md").write_text(
        "# planner" + NL + NL + "plan it." + NL, encoding="utf-8")
    does = Goes({
        "planner.md": [({}, "## plan" + NL + "- rename the flag" + NL),
                       ({}, decided)],
        "worker.md": ({"logcount/cli.py": recorded("logcount/cli.py"),
                       "README.md": TASKS_README}, WORKER_SAID),
        "retro.md": ({"README.md": EDITED}, said(("README.md", WHY, GAP,
                                                  CITE)))})
    code = run_build(tmp_path, monkeypatch, place, "", does, None,
                     "--skip-tests", "a flag renamed, no test asked")
    return code, place


def handoff():
    return (folders()[-1] / "handoff.md").read_text(encoding="utf-8")


def edit_entries():
    for line in reversed((folders()[-1] / "steps.jsonl").read_text(
            encoding="utf-8").strip().split(NL)):
        got = json.loads(line)
        if got.get("step") == retro.STEP:
            return got["facts"]["edits"]
    return None


def readme_tickets(place):
    return [f for f in facts.read(place) if f.kind == "nice-to-do"
            and f.scopes == ["README.md"]]


def test_a_confirmed_edit_is_kept_and_the_decision_is_on_record(
        tmp_path, monkeypatch):
    code, place = led(tmp_path, monkeypatch, "EDIT 1: confirm" + NL)
    assert code == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") == EDITED
    [entry] = edit_entries()
    assert (entry["gate"], entry["lead"]) == ("kept", lead.CONFIRMED)
    assert "- README.md (+1 -1): " + WHY + "; gap: " + GAP + "; lead: " \
        + lead.CONFIRMED in handoff()
    [ruled] = decisions.read(place)
    assert ruled.decided.startswith("planner.md decided for retro.md")
    assert "EDIT 1 README.md: " + lead.CONFIRMED in ruled.decided


def test_a_rejected_edit_is_put_back_before_the_commit_with_no_ticket(
        tmp_path, monkeypatch):
    why = "the README names the old flag on purpose"
    code, place = led(tmp_path, monkeypatch, "EDIT 1: reject - " + why + NL,
                      mode="wip")
    assert code == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") == TASKS_README
    assert git(place, "show", head(place) + ":README.md") == TASKS_README
    assert "retro: kept README.md" not in git(place, "log", "--format=%s")
    [entry] = edit_entries()
    assert (entry["gate"], entry["lead"]) == ("restored", lead.REJECTED)
    assert "- put back README.md (+1 -1): " + lead.REJECTED_BY + why \
        in handoff()
    assert readme_tickets(place) == []


def test_reject_later_puts_the_edit_back_as_a_ticket(tmp_path, monkeypatch):
    code, place = led(tmp_path, monkeypatch,
                      "EDIT 1: reject - later: after the release" + NL)
    assert code == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") == TASKS_README
    [entry] = edit_entries()
    assert entry["lead"] == lead.LATER_EDIT
    assert len(readme_tickets(place)) == 1


def test_under_observe_a_confirmed_edit_is_recorded_as_observed(
        tmp_path, monkeypatch):
    code, place = led(tmp_path, monkeypatch, "EDIT 1: confirm" + NL,
                      edits="observe")
    assert code == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") == TASKS_README
    [ruled] = decisions.read(place)
    assert "EDIT 1 README.md: " + lead.CONFIRMED + ", " + retro.OBSERVED_NOTE \
        in ruled.decided


def test_a_push_back_puts_the_edit_back_with_the_leads_words_as_a_ticket(
        tmp_path, monkeypatch):
    what = "name both spellings for one release"
    code, place = led(tmp_path, monkeypatch, "EDIT 1: push back - " + what
                      + NL)
    assert code == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") == TASKS_README
    [entry] = edit_entries()
    assert entry["lead"] == lead.PUSHED
    [fact] = readme_tickets(place)
    assert what in fact.claim + " " + (fact.get("why") or "")


def test_a_line_that_opens_any_other_way_keeps_the_edit_undecided(
        tmp_path, monkeypatch):
    code, place = led(tmp_path, monkeypatch, "looks fine to me" + NL
                      + "EDIT 1 confirm" + NL)
    assert code == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") == EDITED
    [entry] = edit_entries()
    assert entry["lead"] == lead.UNDECIDED
    assert "; lead: " + lead.UNDECIDED in handoff()


def test_a_flow_with_no_lead_says_the_edits_were_not_reviewed(
        tmp_path, monkeypatch):
    code, place = led(tmp_path, monkeypatch, "", with_lead=False)
    assert code == stops.EXIT_OK
    assert (place / "README.md").read_text(encoding="utf-8") == EDITED
    assert edit_entries()[0]["lead"] == lead.NO_LEAD
    assert retro.NOT_REVIEWED in handoff()


def test_the_page_names_each_kept_edit_with_its_hunk_and_the_form():
    entries = [{"path": "README.md", "because": WHY, "gap": GAP,
                "evidence": CITE, "class": retrofence.DOC}]
    page = lead.edits_page(entries, {"README.md": "-old" + NL + "+new" + NL})
    assert "EDIT 1: README.md" in page and WHY in page and GAP in page
    assert "+new" in page
    for form in ("EDIT <n>: confirm", "EDIT <n>: reject - <why>",
                 "EDIT <n>: reject - later", "EDIT <n>: push back - <what"):
        assert form in page


def test_the_page_says_a_confirm_stands_alone_and_where_its_reason_goes():
    """a reason on the confirm's own line leaves the edit undecided, so the
    page has to say so before the lead answers."""
    page = lead.edits_page([{"path": "README.md", "class": retrofence.DOC}], {})
    [line] = [l for l in page.split(NL) if l.startswith("- `EDIT <n>: confirm`")]
    assert line == ("- `EDIT <n>: confirm` keeps it. nothing else on that line:"
                    " a reason goes on the line right under it")
    reason = "The flag is spelled so in the code."
    assert lead.edits_read("EDIT 1: confirm" + NL + reason + NL, 1) == {
        1: (lead.CONFIRMED, reason)}
    assert lead.edits_read("EDIT 1: confirm - " + reason + NL, 1) == {}


def test_each_page_line_is_read_by_its_number_and_a_second_answer_decides_none():
    got = lead.edits_read("EDIT 1: confirm" + NL + "EDIT 2: reject - no" + NL
                          + "EDIT 3: reject" + NL + "EDIT 4: push back - x"
                          + NL + "EDIT 5: confirm" + NL + "EDIT 5: confirm"
                          + NL + "```" + NL + "EDIT 6: confirm" + NL + "```"
                          + NL, 6)
    assert got == {1: (lead.CONFIRMED, ""), 2: (lead.REJECTED, "no"),
                   4: (lead.PUSHED, "x")}
    assert lead.edits_read("", 2) == {}


def test_a_confirm_with_words_after_it_decides_nothing():
    for words in (" - only if the operator agrees", " - ok", ": yes", " it",
                  " -"):
        assert lead.edits_read("EDIT 1: confirm" + words + NL
                               + "EDIT 2: confirm." + NL, 2) == {
            2: (lead.CONFIRMED, "")}, words


# an answer a lead gave: the confirm ends its sentence and remarks follow it
REMARKS = (". The test pins the shared-inputs-only choice for the two options"
           " that would change the counted letters, and covers the `cannot"
           " write <path>` rule at TASK.md:31. All 3 cases pass on the current"
           " code. One small slip: the edit's evidence cites cli.py:66, but"
           " `_inputs(p)` is on line 65.")


def test_a_confirm_is_the_word_alone_and_whatever_follows_it_decides_nothing():
    for form in ("EDIT 1: confirm", "EDIT 1: Confirm.", "- **EDIT 1: confirm.**",
                 "  EDIT 1: `confirm`  "):
        assert lead.edits_read(form + NL, 1) == {1: (lead.CONFIRMED, "")}, form
    for form in ("EDIT 1: confirm" + REMARKS,
                 "- **EDIT 1: confirm.** It holds.",
                 "EDIT 1: Confirm. caf\xe9.py reads the same.",
                 "EDIT 1: confirm. This test is wrong: the spec says 4.",
                 "EDIT 1: confirm. It asserts nothing.",
                 "EDIT 1: confirm. Remove it, another test pins the order.",
                 "EDIT 1: confirm. Only once the operator agrees.",
                 "EDIT 1: confirm?", "EDIT 1: confirm, mostly"):
        assert lead.edits_read(form + NL, 1) == {}, form


def test_marks_around_the_word_of_an_answer_change_no_answer():
    for mark in ("`", "**", "_"):
        said = NL.join("EDIT " + str(n) + ": " + mark + verb + mark + rest
                       for n, (verb, rest) in enumerate((
                           ("confirm", ""), ("reject", " - no"),
                           ("push back", " - x"), ("confirm", " it")), 1))
        assert lead.edits_read(said + NL, 4) == {
            1: (lead.CONFIRMED, ""), 2: (lead.REJECTED, "no"),
            3: (lead.PUSHED, "x")}, mark


def test_the_line_under_a_confirm_is_its_reason():
    reason = "The test pins the order the task asks for."
    for under in (reason, "- " + reason, "  " + reason):
        assert lead.edits_read("EDIT 1: confirm." + NL + under + NL
                               + "EDIT 2: confirm" + NL, 2) == {
            1: (lead.CONFIRMED, reason), 2: (lead.CONFIRMED, "")}, under
    for under in ("", NL + "The page is read.", "EDIT 2 is fine",
                  "HANDOFF" + NL + "DID:" + NL + "- read" + NL + "END HANDOFF",
                  "```" + NL + "The page is read." + NL + "```"):
        assert lead.edits_read("EDIT 1: confirm" + NL + under + NL, 1) == {
            1: (lead.CONFIRMED, "")}, under


def test_a_reason_of_several_lines_is_read_whole():
    more = "It holds." + NL + "But not as it is spelled."
    for end in ("", NL + "- none", "EDIT 2: confirm", "```"):
        assert lead.edits_read("EDIT 1: confirm" + NL + more + NL + end, 1) \
            == {1: (lead.CONFIRMED, more.replace(NL, " "))}, end


def test_a_confirms_reason_is_recorded_beside_the_verdict(tmp_path,
                                                          monkeypatch):
    _, place = led(tmp_path, monkeypatch, "EDIT 1: confirm" + NL
                   + "The flag is spelled so in the code." + NL)
    assert (place / "README.md").read_text(encoding="utf-8") == EDITED
    [ruled] = decisions.read(place)
    assert "EDIT 1 README.md: " + lead.CONFIRMED + " - The flag is spelled so" \
        " in the code." in ruled.decided


def test_reject_later_is_read_whatever_its_case():
    for word in ("later", "Later", "LATER"):
        assert lead.edits_read("EDIT 1: reject - " + word + ": after the"
                               " release" + NL, 1) == {
            1: (lead.LATER_EDIT, "after the release")}, word


def test_a_lead_and_an_editing_retro_keep_two_calls_and_both_are_reached():
    b = budget.Budget(max_calls=5)
    b.retro = True
    assert b.kept() == 1
    b.lead_page = True
    assert b.kept() == 2
    for _ in range(3):
        assert b.ahead(1) is None
        b.calls += 1
    assert b.ahead(1) is not None
    assert b.ahead(1, retro=True) is None
    b.calls += 1
    assert b.ahead(1, retro=True) is None

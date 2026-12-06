"""a question the operator's answer closed is not listed again as open on a
later leg's head: what the parked step raised beside its question was shown
with it, and the step run again with the answer asks anew what it still
asks."""
import sys

sys.path.insert(0, ".")
import front1205
import test_head_across_legs as across
from test_fix_with_test_flow import NL
from test_head_across_legs import ASKED, answered_run


def one_decision(handoff):
    lines = handoff.split(NL)
    at = lines.index("## the one decision")
    block = lines[at + 1:]
    return block[:next((n for n, l in enumerate(block) if l.startswith("## ")),
                       len(block))]


def test_the_windows_second_head_listed_the_answered_park_again(tmp_path):
    at = front1205.load(tmp_path)
    later = one_decision((at.run(front1205.FIX_LEG) / "handoff.md").read_text(
        encoding="utf-8"))
    assert later[0].startswith("- the operator answered: NEEDS:")
    assert any(l.startswith("- should `total` on a non-empty list")
               for l in later)


def test_a_question_the_answer_closed_is_not_open_again(tmp_path, monkeypatch,
                                                        capsys):
    first, second, _, _ = answered_run(tmp_path, monkeypatch, capsys)
    shown = one_decision((first / "handoff.md").read_text(encoding="utf-8"))
    assert any(ASKED in l for l in shown)
    later = one_decision((second / "handoff.md").read_text(encoding="utf-8"))
    assert [l for l in later if ASKED in l] == [], later


def test_what_the_step_run_again_still_asks_is_open_once(tmp_path,
                                                        monkeypatch, capsys):
    monkeypatch.setattr(across, "DONE", across.DONE + NL + NL + "HANDOFF" + NL
                        + "DID:" + NL + "- `add` now adds." + NL
                        + "QUESTION: " + ASKED + NL
                        + "RECOMMEND: numbers only, until someone asks" + NL
                        + "SIZE: one test" + NL + "END HANDOFF")
    _, second, _, _ = answered_run(tmp_path, monkeypatch, capsys)
    later = one_decision((second / "handoff.md").read_text(encoding="utf-8"))
    assert len([l for l in later if ASKED in l]) == 1, later

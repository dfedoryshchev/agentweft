"""in the code-review flow nothing changes the diff, so the reviewer is told
that `VERDICT: redo` sends the review back, and that a defect in the diff is
a finding to keep under `VERDICT: ok`. the verdict reader is unchanged: a
`VERDICT: redo` first line is a redo whatever the words under it say."""
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner.config import verdict

import test_golden

NL = chr(10)
# the reviewer's answer as the recorded review-only run quotes it: a redo
# line over a body that agrees with the one finding
RECORDED = ("VERDICT: redo" + NL + NL + "Review stands: one defect, `add`"
            " returns `a - b` instead of `a + b`. Nothing was fixed, because I"
            " have no write access and this was a review only." + NL)
TOLD = "a defect in the diff is a finding, never a redo"


def test_the_recorded_answer_reads_as_a_redo_and_the_reader_stays_as_it_is():
    assert verdict(RECORDED, asked=True) == "redo"


def prompts_of(monkeypatch, tmp_path, capsys, case):
    made = []
    real = test_golden.Script.__init__

    def keep(self, *a, **kw):
        real(self, *a, **kw)
        made.append(self)
    monkeypatch.setattr(test_golden.Script, "__init__", keep)
    got = test_golden.replay("code-review", case, tmp_path, monkeypatch,
                             capsys)
    return got, [(step, prompt) for step, _, _, prompt in made[0].prompts]


def test_the_shipped_reviewer_is_told_what_redo_means_in_a_review_only_flow(
        tmp_path, monkeypatch, capsys):
    case = test_golden.CASES[("code-review", "pass")]
    got, sent = prompts_of(monkeypatch, tmp_path, capsys, case)
    reviewer = [p for step, p in sent if step == "reviewer.md"]
    assert reviewer and all(TOLD in " ".join(p.split()) for p in reviewer)
    workers = [p for step, p in sent if step == "worker.md"]
    assert workers and not any(TOLD in " ".join(p.split()) for p in workers)


def test_a_reviewer_that_keeps_the_finding_under_ok_ends_the_review_done(
        tmp_path, monkeypatch, capsys):
    case = dict(test_golden.CASES[("code-review", "pass")])
    case["answers"] = dict(case["answers"], **{"reviewer.md": [
        "VERDICT: ok" + NL + NL + "Review stands: "
        + test_golden.ONE_FINDING]})
    got, _ = prompts_of(monkeypatch, tmp_path, capsys, case)
    assert [s["outcome"] for s in got["steps"]
            if s["step"] == "reviewer.md"] == ["ok"]
    assert any(": done" in l for l in got["handoff"][:1])

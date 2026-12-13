"""under `commits: none` the run makes no commit, so a commit made during a
step is the step's own: the record names the step and the commit, and the
run carries on as it would have (the check observes; it stops nothing)."""
import sys

sys.path.insert(0, ".")
from agentweft.guardrails import snapshot
from agentweft.runner import commits
from test_commit_modes import a_place, git


def test_a_step_s_own_commit_under_none_is_named_in_the_record(tmp_path):
    place = a_place(tmp_path / "repo")
    c = commits.Committer(commits.NONE, snapshot.take(place))
    c.begin("run-1")
    assert c.step("a.md", "build") is None
    (place / "report.py").write_text("x = 2\n", encoding="utf-8")
    git(place, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam",
        "the step's own")
    sha = git(place, "rev-parse", "HEAD").strip()
    assert c.step("b.md", "build") is None
    said = c.said()
    assert "b.md" in said and sha[:12] in said and "a.md" not in said
    assert git(place, "rev-parse", "HEAD").strip() == sha


def test_under_none_with_no_step_commit_the_record_says_nothing(tmp_path):
    place = a_place(tmp_path / "repo")
    c = commits.Committer(commits.NONE, snapshot.take(place))
    c.step("a.md", "build")
    assert c.said() == ""


def test_under_none_outside_git_nothing_is_read(tmp_path):
    (tmp_path / "plain").mkdir()
    c = commits.Committer(commits.NONE, snapshot.take(tmp_path / "plain"))
    c.step("a.md", "build")
    assert c.said() == ""

"""a fact about lines the run itself changed is never handed as live: the
on-read hook hashes a live fact's anchored lines again when it hands it, and
a fact whose lines changed since the run began is handed marked so, after
the live ones, with the file as it is now named the truth. lines that only
moved, or a fact with no anchor, are handed as before."""
import json
import os
import subprocess
import sys

sys.path.insert(0, ".")
from agentweft.guardrails import factsread
from agentweft.orchestrate import facts
from agentweft.runner import engine
from conftest import FakeCli
from test_facts_attached import CODE, a_place, a_run, entry, put
from test_facts_on_read import call, said, settings_of
from test_stops import answer, steps_of, the_folder

NL = chr(10)
CHANGED = "changed in this run"


def an_index(place):
    a_place(place)
    found = facts.read(place)
    entries = [{"id": f.id, "scopes": list(f.scopes),
                "live": f.status == facts.LIVE, "important": False,
                "project_wide": False,
                "text": "- " + f.id + " " + ", ".join(f.scopes) + ": "
                + f.claim} for f in found]
    path = place / "run" / factsread.INDEX
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"facts": entries}), encoding="utf-8")
    return path, place / "run" / factsread.FILE


def test_a_fact_whose_anchored_lines_the_run_changed_is_handed_marked(
        tmp_path):
    index, log = an_index(tmp_path)
    put(tmp_path, "pkg/parse.py", CODE.replace("raise ParseError('empty')",
                                               "return []"))
    got = said(tmp_path, index, log, call(tmp_path, "pkg/parse.py"))
    text = got["additionalContext"]
    first = [l for l in text.split(NL) if "F-0001" in l][0]
    assert CHANGED in text, text
    assert text.index("F-0002") < text.index("F-0001")
    assert "F-0001" in first
    [line] = [json.loads(l) for l in log.read_text("utf-8").splitlines()]
    assert line["changed"] == ["F-0001"]
    assert line["facts"] == ["F-0002", "F-0001"]


def test_lines_that_only_moved_or_a_fact_with_no_anchor_are_handed_live(
        tmp_path):
    index, log = an_index(tmp_path)
    put(tmp_path, "pkg/parse.py", "# a new first line" + NL + CODE)
    text = said(tmp_path, index, log, call(tmp_path, "pkg/parse.py"))[
        "additionalContext"]
    assert "F-0001" in text and "F-0002" in text
    assert CHANGED not in text
    [line] = [json.loads(l) for l in log.read_text("utf-8").splitlines()]
    assert "changed" not in line


def test_a_non_ascii_file_opened_by_a_windows_path_is_checked_too(tmp_path):
    a_place(tmp_path)
    put(tmp_path, "pkg/caf\xe9.py", CODE)
    at = facts.anchored(tmp_path, "pkg/caf\xe9.py", 3, 5)
    put(tmp_path, "facts/pkg/caf\xe9.py.md",
        entry("F-0007", "pkg/caf\xe9.py", "caf\xe9 raises", "it did",
              anchor=str(at)))
    index, log = an_index(tmp_path)
    put(tmp_path, "pkg/caf\xe9.py", CODE.replace("raise", "return"))
    raw = json.dumps({"tool_name": "Read", "session_id": "s-1",
                      "cwd": str(tmp_path), "tool_input": {
                          "file_path": "pkg" + ("\\" if os.name == "nt"
                                                else "/") + "caf\xe9.py"}})
    text = said(tmp_path, index, log, raw)["additionalContext"]
    assert "F-0007" in text and CHANGED in text


def test_a_file_emptied_hands_the_fact_marked(tmp_path):
    index, log = an_index(tmp_path)
    put(tmp_path, "pkg/parse.py", "")
    text = said(tmp_path, index, log, call(tmp_path, "pkg/parse.py"))[
        "additionalContext"]
    assert CHANGED in text


def test_a_store_it_cannot_read_hands_every_live_fact_unchecked(
        tmp_path, monkeypatch):
    index, log = an_index(tmp_path)
    rules = factsread.scope_rules()

    def broken(root):
        raise OSError("unreadable")

    monkeypatch.setattr(rules, "read", broken)
    monkeypatch.setattr(factsread, "scope_rules", lambda: rules)
    text = said(tmp_path, index, log, call(tmp_path, "pkg/parse.py"))[
        "additionalContext"]
    assert text.count("not checked in this run") == 2


class EditsThenReads(FakeCli):
    """the first call edits the lines a fact is anchored on, as a step
    would; each later call runs the PostToolUse hook its --settings carry
    for a Read of pkg/parse.py, as the cli would."""

    def __init__(self, place, *answers):
        FakeCli.__init__(self, *answers)
        self.place, self.context, self.made = place, [], 0

    def run(self, argv, **kw):
        if "-p" in argv and "--settings" in argv:
            self.made = self.made + 1
            post = settings_of(argv).get("hooks", {}).get("PostToolUse")
            if self.made == 1:
                put(self.place, "pkg/parse.py", CODE.replace(
                    "raise ParseError('empty')", "return []"))
            elif post:
                hook = post[0]["hooks"][0]
                done = subprocess.run(
                    [hook["command"]] + hook["args"],
                    input=call(self.place, "pkg/parse.py").encode("utf-8"),
                    capture_output=True, timeout=60)
                self.context.append(done.stdout.decode("utf-8"))
        return FakeCli.run(self, argv, **kw)


class EditsFirst(FakeCli):
    """the first call edits the lines a fact is anchored on, as a step
    would."""

    def __init__(self, place, *answers):
        FakeCli.__init__(self, *answers)
        self.place, self.made = place, 0

    def run(self, argv, **kw):
        if "-p" in argv:
            self.made = self.made + 1
            if self.made == 1:
                put(self.place, "pkg/parse.py", CODE.replace(
                    "raise ParseError('empty')", "return []"))
        return FakeCli.run(self, argv, **kw)


def test_a_later_step_s_brief_hands_the_changed_fact_stale_never_live(
        tmp_path, monkeypatch):
    a_place(tmp_path)
    fake = a_run(tmp_path, monkeypatch,
                 lambda *a: EditsFirst(tmp_path, *a).install(monkeypatch),
                 ["planner", "worker"], answer("done" + NL),
                 answer("done" + NL), task="make pkg/parse.py stricter")
    engine.main()
    sent = [c["stdin"].decode("utf-8") for c in fake.calls]
    assert len(sent) == 2, sent
    first, later = sent
    assert "F-0001 pkg/parse.py" in first and CHANGED not in first
    assert "5:         raise ParseError('empty')" in first
    assert "F-0001 pkg/parse.py" in later
    assert factsread.CHANGED_SAID.format("pkg/parse.py:3-5").strip() in later
    assert "5:         return []" not in later
    assert later.index("F-0002") < later.index("F-0001")


def test_a_later_step_of_the_run_is_not_handed_the_fact_as_live(
        tmp_path, monkeypatch):
    a_place(tmp_path)
    fake = a_run(tmp_path, monkeypatch,
                 lambda *a: EditsThenReads(tmp_path, *a).install(monkeypatch),
                 ["planner", "worker"], answer("done" + NL),
                 answer("done" + NL), task="make pkg/cli.py stricter")
    engine.main()
    handed = [c for c in fake.context if "F-0001" in c]
    assert handed, (fake.made, fake.context, [
        (s.get("step"), s.get("outcome"), s.get("why"))
        for s in steps_of(the_folder())])
    text = json.loads(handed[0])["hookSpecificOutput"]["additionalContext"]
    assert CHANGED in text, text
    assert steps_of(the_folder())

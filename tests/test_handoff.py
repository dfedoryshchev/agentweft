"""every step hands over what it did, what it checked and what it doubts.

the block at the end of a step's answer is parsed onto its steps.jsonl line,
handed to the next step first, and folded into the run's handoff.md, which is
written on every end: finished, parked, gate failed, budget, crash.
"""
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft import runner
from agentweft.orchestrate import decisions, park
from agentweft.roles import resolver
from agentweft.runner import engine, handoff, prompts, stops, summary
from agentweft.runner.handoff import Handoff

BLOCK = ("HANDOFF\n"
         "DID:\n"
         "- calc.py: add returns a + b\n"
         "VERIFIED:\n"
         "- 1 passed | cmd: python -m pytest -q test_calc.py | saw: 1 passed\n"
         "NOT VERIFIED:\n"
         "- the cli path - no cli in this repo\n"
         "ASSUMED:\n"
         "- ints only | why: the task says integers | if wrong: floats round\n"
         "DOUBTS:\n"
         "- sub still returns a + b\n"
         "MUST NOT MISS:\n"
         "- TASK.md:3 - amounts are exact decimals, never floats\n"
         "TRIED:\n"
         "- none\n"
         "READ:\n"
         "- calc.py:1-4 - the whole module\n"
         "END HANDOFF\n")


# --- the block grammar ---------------------------------------------------


def test_a_block_at_the_end_of_an_answer_is_parsed_into_its_sections():
    got = handoff.parse("fixed it\n\n" + BLOCK)
    assert got["state"] == "present"
    assert got["did"] == ["calc.py: add returns a + b"]
    assert got["not_verified"] == ["the cli path - no cli in this repo"]
    assert got["assumed"] == ["ints only | why: the task says integers"
                              " | if wrong: floats round"]
    assert got["doubts"] == ["sub still returns a + b"]
    assert got["must_not_miss"] == ["TASK.md:3 - amounts are exact decimals,"
                                    " never floats"]
    assert got["tried"] == []
    assert got["read"] == ["calc.py:1-4 - the whole module"]
    assert got["other"] == {}


def test_an_assumed_item_keeps_its_labelled_lines_and_prints_its_labels():
    text = BLOCK.replace(
        "- ints only | why: the task says integers | if wrong: floats round\n",
        "- ints only\n  why: the task says integers\n  if wrong: floats round\n"
        "- the log stays as it is\n  - why: nothing asks for a change\n")
    got = handoff.parse(text)
    assert got["assumed"] == [
        "ints only\nwhy: the task says integers\nif wrong: floats round",
        "the log stays as it is\nwhy: nothing asks for a change"]
    assert got["other"] == {}
    assert summary.assumed(got["assumed"][0]) == (
        "ints only? why: the task says integers. if wrong: floats round.")
    assert summary.assumed(got["assumed"][1]) == (
        "the log stays as it is? why: nothing asks for a change.")


def test_an_assumed_item_in_the_older_piped_form_is_still_read():
    [item] = handoff.parse(BLOCK)["assumed"]
    assert summary.assumed(item) == (
        "ints only? why: the task says integers. if wrong: floats round.")


def test_the_next_step_is_handed_an_assumption_on_its_labelled_lines():
    text = BLOCK.replace(
        "- ints only | why: the task says integers | if wrong: floats round\n",
        "- ints only\n  why: the task says integers\n  if wrong: floats round\n")
    said = "\n".join(handoff.brief(Handoff("worker", "x\n" + text)))
    assert ("- ints only\n  why: the task says integers\n"
            "  if wrong: floats round") in said


def test_a_verified_item_is_split_into_claim_command_and_excerpt():
    [item] = handoff.parse(BLOCK)["verified"]
    assert item["claim"] == "1 passed"
    assert item["cmd"] == "python -m pytest -q test_calc.py"
    assert item["saw"] == "1 passed"
    assert item["backed"] == "unchecked"


def test_no_block_is_recorded_missing_never_invented():
    got = handoff.parse("- notes.md | changed\n")
    assert got["state"] == "missing"
    assert got["did"] == [] and got["verified"] == []


def test_a_block_with_no_end_is_unreadable_and_says_why():
    got = handoff.parse("HANDOFF\nDID:\n- a thing\n")
    assert got["state"] == "unreadable"
    assert "END HANDOFF" in got["why"]


def test_an_end_with_no_block_before_it_is_unreadable_and_says_why():
    got = handoff.parse("DID:\n- a thing\nEND HANDOFF\n")
    assert got["state"] == "unreadable"
    assert got["why"] == "END HANDOFF with no HANDOFF before it"
    assert got["did"] == []


@pytest.mark.parametrize("block", [None, ["DID: a.py:3"], 3])
def test_a_block_that_is_neither_a_table_nor_a_text_cites_nothing(block):
    assert handoff.cites(block) == []


def test_a_block_with_no_section_is_unreadable():
    got = handoff.parse("HANDOFF\nall good\nEND HANDOFF\n")
    assert got["state"] == "unreadable"


def test_the_last_block_wins_and_keys_survive_bullets_and_bold():
    text = ("HANDOFF\nDID:\n- old\nEND HANDOFF\n\nthen more\n\n"
            "**HANDOFF**\n- **DID:**\n  - new\n* VERIFIED: none\n"
            "Must-not-miss:\n- spec:1 - rule\n"
            "NEEDS: which is right?\n"
            "## END HANDOFF\n")
    got = handoff.parse(text)
    assert got["did"] == ["new"]
    assert got["verified"] == []
    assert got["must_not_miss"] == ["spec:1 - rule"]
    assert got["other"] == {"NEEDS": ["which is right?"]}


def test_a_bulleted_line_that_looks_like_a_heading_is_an_item():
    got = handoff.parse("HANDOFF\nDID:\n- Read: the spec first\n"
                        "- FAILS: assert 1 == 2\nEND HANDOFF\n")
    assert got["did"] == ["Read: the spec first", "FAILS: assert 1 == 2"]
    assert got["read"] == []


def test_a_continuation_line_joins_the_item_above_it():
    got = handoff.parse("HANDOFF\nDOUBTS:\n- the export\n  drops a row\n"
                        "END HANDOFF\n")
    assert got["doubts"] == ["the export drops a row"]


PROBE = ('python -m pkg report --month 2026-13 --file /tmp/empty.json;'
         ' echo "rc=$?"; python -c "\n'
         "from pkg import when\n"
         "for v in ['2026-13', '2026-1', '\uff12\uff10\uff12\uff16-01']:\n"
         "    try: print(repr(v), when.month_of(v))\n"
         '    except Exception as e: print(repr(v), e)"')
CODED = ("HANDOFF\n"
         "DID:\n"
         "- added a failing test\n"
         "VERIFIED:\n"
         "- On an empty file, report takes a bad month and exits 0.\n"
         "  cmd: " + PROBE + "\n"
         "  saw: date,amount\n"
         "  saw: rc=0\n"
         "- month_of turns away 2026-13 and 2026-1.\n"
         "  cmd: same command as above\n"
         "  saw: '2026-13' bad month: 2026-13\n"
         "  saw: '2026-1' bad month: 2026-1\n"
         "- The new test fails and the 3 old ones pass.\n"
         "  cmd: python -m pytest -q tests/test_report.py 2>&1 | tail -3\n"
         "  saw: 1 failed, 3 passed\n"
         "- It fails on the exit code.\n"
         "  cmd: python -m pytest -q tests/test_report.py 2>&1 | grep -E '^E '"
         "; git status --short\n"
         "  saw: E       assert (0, 'date,amount') == (2, '')\n"
         "- Only the test file changed.\n"
         "  cmd: same command as above\n"
         "  saw:  M tests/test_report.py\n"
         "NOT VERIFIED:\n"
         "- the full suite - ran one file\n"
         "END HANDOFF\n")
PROBED = ("date,amount\r\nrc=0\nTraceback (most recent call last):\r\n"
          "    try: print(repr(v), when.month_of(v))\r\n"
          "'2026-13' bad month: 2026-13\r\n'2026-1' bad month: 2026-1")


def test_a_line_of_a_verified_command_that_reads_like_a_heading_stays_in_it():
    got = handoff.parse(CODED)
    assert got["other"] == {}
    assert [i["claim"] for i in got["verified"]] == [
        "On an empty file, report takes a bad month and exits 0.",
        "month_of turns away 2026-13 and 2026-1.",
        "The new test fails and the 3 old ones pass.",
        "It fails on the exit code.", "Only the test file changed."]
    first = got["verified"][0]
    assert first["cmd"] == " ".join(p.strip() for p in PROBE.split("\n"))
    assert first["saw"] == "date,amount / rc=0"
    assert got["verified"][1]["cmd"] == first["cmd"]
    assert got["not_verified"] == ["the full suite - ran one file"]


def test_the_whole_command_and_its_output_back_the_claim():
    got = handoff.back(handoff.parse(CODED), [
        (PROBE, PROBED),
        ("python -m pytest -q tests/test_report.py 2>&1 | tail -3",
         "1 failed, 3 passed in 0.5s"),
        ("python -m pytest -q tests/test_report.py 2>&1 | grep -E '^E ';"
         " git status --short",
         "E       assert (0, 'date,amount') == (2, '')\n"
         " M tests/test_report.py")])
    assert [(i["backed"], i["by"]) for i in got["verified"]] == [
        ("backed", "command")] * 5


@pytest.mark.parametrize("after, where, want", [
    ("NOT VERIFIED:\n- the json path - not run", "not_verified",
     ["the json path - not run"]),
    ("Assumed: the month comes first", "assumed",
     ["the month comes first"]),
    ("NEEDS: which order holds?", "NEEDS", ["which order holds?"]),
    ("Needs: which order holds?", "NEEDS", ["which order holds?"]),
    ("TRY: a heading in capitals", "TRY", ["a heading in capitals"]),
])
@pytest.mark.parametrize("code", ["", "  try: f()\n"])
def test_a_real_heading_still_ends_the_command(after, where, want, code):
    got = handoff.parse("HANDOFF\nVERIFIED:\n- it runs\n"
                        '  cmd: python -c "\n' + code + after
                        + "\nEND HANDOFF\n")
    [item] = got["verified"]
    assert item["cmd"] == ('python -c " try: f()' if code else 'python -c "')
    assert (got[where] if where in got else got["other"][where]) == want


FED = ("HANDOFF\nVERIFIED:\n- the flag is read\n  cmd: python - <<EOF\n"
       "read: true\ntried: 3\nEOF\n  saw: ok\n- the second one\n  cmd: ls\n"
       "  saw: a.py\nEND HANDOFF\n")


def test_a_lower_case_section_name_inside_a_command_stays_in_it():
    got = handoff.parse(FED)
    assert got["read"] == [] and got["tried"] == [] and got["other"] == {}
    first, second = got["verified"]
    assert first["cmd"] == "python - <<EOF read: true tried: 3 EOF"
    assert first["saw"] == "ok"
    assert second["claim"] == "the second one" and second["cmd"] == "ls"


LOWER = ("HANDOFF\nVERIFIED:\n- the tests pass\n  cmd: python -m pytest -q\n"
         "read:\n- calc.py:1-3\ntried:\n- none\nEND HANDOFF\n")


def test_a_lower_case_heading_after_a_one_line_command_opens_its_section():
    got = handoff.parse(LOWER)
    assert got["read"] == ["calc.py:1-3"], got
    [only] = got["verified"]
    assert only["cmd"] == "python -m pytest -q"


@pytest.mark.parametrize("cmd, body", [
    ("python - <<EOF", "read:\n  notes.md\nEOF\n"),
    ("python - <<'END'", "tried:\n  once\nEND\n"),
    ('python -c "', 'read:\n"\n')])
def test_a_bare_lower_case_name_inside_a_command_still_open_stays_in_it(
        cmd, body):
    got = handoff.parse("HANDOFF\nVERIFIED:\n- the config loads\n  cmd: "
                        + cmd + "\n" + body + "  saw: ok\nEND HANDOFF\n")
    assert got["read"] == [] and got["tried"] == [], got
    [only] = got["verified"]
    assert only["cmd"].startswith(cmd) and only["saw"] == "ok"


def test_a_bare_yaml_read_key_in_a_heredoc_is_no_read_section():
    got = handoff.parse("HANDOFF\nVERIFIED:\n- the config loads\n  cmd: python"
                        " - <<EOF\nread:\n  - notes.md\nEOF\n  saw: ok\n"
                        "END HANDOFF\n")
    assert got["read"] == [], got
    assert got["verified"][0]["cmd"] == "python - <<EOF read:"


@pytest.mark.parametrize("after, where", [("Read: the spec", "read"),
                                          ("TRIED: once", "tried")])
def test_a_section_name_not_in_lower_case_still_ends_the_command(after,
                                                                  where):
    got = handoff.parse("HANDOFF\nVERIFIED:\n- it runs\n  cmd: python -c \"\n"
                        + after + "\nEND HANDOFF\n")
    assert got["verified"][0]["cmd"] == 'python -c "'
    assert got[where] == [after.split(": ", 1)[1]]


def test_a_question_still_ends_the_command():
    got = handoff.parse("HANDOFF\nVERIFIED:\n- it runs\n  cmd: python -c \"\n"
                        "Question: which order holds?\nEND HANDOFF\n")
    assert got["questions"][0]["question"] == "which order holds?"
    assert got["verified"][0]["cmd"] == 'python -c "'


OPENED = "else: open(r'place\\caf" + chr(0xE9) + ".txt')\""


@pytest.mark.parametrize("code", ["", "    " + OPENED + "\n"])
def test_a_next_item_still_ends_the_command(code):
    got = handoff.parse(
        "HANDOFF\nVERIFIED:\n- it runs\n  cmd: python -c \"\n" + code
        + "- the second one\n  cmd: ls\n  saw: a.py\nEND HANDOFF\n")
    first, second = got["verified"]
    assert first["cmd"] == "python -c \"" + (" " + OPENED if code else "")
    assert second["claim"] == "the second one" and second["cmd"] == "ls"
    assert got["other"] == {}


def test_a_word_and_colon_after_the_output_is_not_the_command():
    got = handoff.parse("HANDOFF\nVERIFIED:\n- it runs\n  cmd: ls\n"
                        "  saw: a.py\nnote: the folder was empty\n"
                        "END HANDOFF\n")
    assert got["verified"][0]["cmd"] == "ls"
    assert got["other"] == {"NOTE": ["the folder was empty"]}


def test_a_command_with_no_end_of_block_is_unreadable():
    got = handoff.parse("HANDOFF\nVERIFIED:\n- it runs\n  cmd: python -c \"\n"
                        "  try: f()\n")
    assert got["state"] == "unreadable"
    assert got["verified"] == []


def test_the_answer_without_its_block_is_what_the_gates_and_the_saved_run_see():
    assert handoff.without("fixed it\n\n" + BLOCK) == "fixed it\n"
    assert handoff.without("no block here\n") == "no block here\n"
    assert handoff.without(BLOCK) == ""


# --- backing a VERIFIED claim against the step's own transcript -----------


def a_transcript(root, session, calls):
    """a cli transcript with one Bash call per (command, output)."""
    folder = root / "D--some-place"
    folder.mkdir(parents=True, exist_ok=True)
    lines = []
    for i, (cmd, out) in enumerate(calls):
        use = {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "t" + str(i), "name": "Bash",
             "input": {"command": cmd}}]}}
        result = {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t" + str(i),
             "content": out}]}}
        lines.append(json.dumps(use))
        lines.append(json.dumps(result))
    (folder / (session + ".jsonl")).write_text("\n".join(lines) + "\n",
                                                encoding="utf-8")
    return root


def test_a_claim_whose_command_and_output_are_in_the_transcript_is_backed(
        tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "PROJECTS", a_transcript(
        tmp_path / "p", "s-1",
        [("cd /work && python -m pytest -q test_calc.py 2>&1 | tail -1",
          "1 passed in 0.02s")]))
    block = handoff.back(handoff.parse(BLOCK),
                         handoff.transcript("s-1"))
    [item] = block["verified"]
    assert item["backed"] == "backed"


def a_tool_transcript(root, session, calls):
    """a cli transcript with one call per (tool, input, output)."""
    folder = root / "D--some-place"
    folder.mkdir(parents=True, exist_ok=True)
    lines = []
    for i, (name, given, out) in enumerate(calls):
        lines.append(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "t" + str(i), "name": name,
             "input": given}]}}))
        lines.append(json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t" + str(i),
             "content": out}]}}))
    (folder / (session + ".jsonl")).write_text("\n".join(lines) + "\n",
                                                encoding="utf-8")
    return root


SEARCHED = [("Grep", {"pattern": "def mul", "path": "/w/place/calc.py",
                      "output_mode": "content", "-n": True},
             "/w/place/calc.py:4:def mul(a, b):"),
            ("Read", {"file_path": "\\w\\place\\TASK.md", "offset": 1,
                      "limit": 20},
             "     1\t# calc\n     3\tmul(a, b) returns a times b")]


@pytest.mark.parametrize("cited, saw", [
    ('Grep "def mul" calc.py', "calc.py:4:def mul(a, b):"),
    ("grep -n 'def mul' calc.py (the Grep tool)", "def mul(a, b)"),
    ("Read TASK.md", "mul(a, b) returns a times b"),
    ("Read tool on TASK.md lines 1-20", "returns a times b")])
def test_a_claim_backed_by_a_read_or_search_tool_call_is_backed(
        tmp_path, monkeypatch, cited, saw):
    monkeypatch.setattr(handoff, "PROJECTS", a_tool_transcript(
        tmp_path / "p", "s-1", SEARCHED))
    block = handoff.back(verified("- the spec says so\n  cmd: " + cited
                                  + "\n  saw: " + saw + "\n"),
                         handoff.transcript("s-1"))
    [item] = block["verified"]
    assert item["backed"] == "backed", item


@pytest.mark.parametrize("cited, saw", [
    ('Grep "def div" calc.py', "def div"),
    ('Grep "def mul" other.py', "def mul"),
    ("Read README.md", "mul(a, b) returns a times b"),
    ("Read TASK.md", "mul(a, b) returns a plus b")])
def test_a_claim_no_read_or_search_call_holds_stays_unbacked(
        tmp_path, monkeypatch, cited, saw):
    monkeypatch.setattr(handoff, "PROJECTS", a_tool_transcript(
        tmp_path / "p", "s-1", SEARCHED))
    block = handoff.back(verified("- the spec says so\n  cmd: " + cited
                                  + "\n  saw: " + saw + "\n"),
                         handoff.transcript("s-1"))
    [item] = block["verified"]
    assert item["backed"] == "unbacked", item


PRINTED = "  14\t    if not m or int(m.group(1)) < 1:\n  15\t        raise\n"
DATES = "def parse_month(s):\n    if not m or int(m.group(1)) < 1:\n        raise\n"


def a_place(tmp_path):
    for rel, text in (("place/dates.py", DATES),
                      ("place/cli.py", "LIMIT = 10\nSECRET_MODE = True\n")):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8", newline="\n")
    return tmp_path


@pytest.mark.parametrize("command, cited", [
    ("cat -n place/dates.py place/cli.py", "Read place/dates.py"),
    ("cat -n place/dates.py place/cli.py", "Read dates.py"),
    ("cd {w} && cat {w}/place/dates.py | head -40", "Read place/dates.py"),
    ("cd {w}/place && cat -n dates.py", "Read place/dates.py"),
    ("sed -n 10,20p place/dates.py", "Read `place/dates.py`")])
def test_a_read_line_is_backed_by_the_shell_call_that_printed_that_file(
        tmp_path, command, cited):
    place = a_place(tmp_path)
    command = command.format(w=str(place).replace("\\", "/"))
    block = verified("- the month is checked\n  cmd: " + cited
                     + "\n  saw: if not m or int(m.group(1)) < 1\n")
    [item] = handoff.back(block, [(command, PRINTED)], place)["verified"]
    assert (item["backed"], item["by"]) == ("backed", "read"), item


@pytest.mark.parametrize("command, printed, saw", [
    ("cat -n place/dates.py place/cli.py", PRINTED + "SECRET_MODE = True\n",
     "SECRET_MODE = True"),
    ("cat place/dates.py; echo 'LIMIT = 99'", PRINTED + "LIMIT = 99\n",
     "LIMIT = 99"),
    ("cat place/dates.py | sed 's/< 1/< 0/'", PRINTED.replace("< 1", "< 0"),
     "int(m.group(1)) < 0"),
    ("cat > t.sh <<'EOF'\ncat place/dates.py\nEOF\necho 'LIMIT = 99'",
     "LIMIT = 99\n", "LIMIT = 99")])
def test_a_read_line_is_held_to_the_file_it_names_not_the_rest_of_the_call(
        tmp_path, command, printed, saw):
    place = a_place(tmp_path)
    block = verified("- the month is checked\n  cmd: Read place/dates.py\n"
                     "  saw: " + saw + "\n")
    for where in (place, None):
        [item] = handoff.back(block, [(command, printed)], where)["verified"]
        assert item["backed"] == "unbacked", (where, item)


def test_a_read_line_with_no_place_to_hold_its_file_to_stays_unbacked():
    block = verified("- the month is checked\n  cmd: Read place/dates.py\n"
                     "  saw: if not m or int(m.group(1)) < 1\n")
    [item] = handoff.back(block, [("cat -n place/dates.py", PRINTED)])[
        "verified"]
    assert item["backed"] == "unbacked", item


@pytest.mark.parametrize("command, cited", [
    ("cat -n place/dates.py place/cli.py", "Read place/money.py"),
    ('grep -n "if not m" place/dates.py', "Read place/dates.py"),
    ("cat place/dates.py > copy.py && cat place/cli.py", "Read place/dates.py"),
    ("cat -n place/dates.py", "Read via sed -n 10,20p place/dates.py"),
    ("cat -n place/dates.py place/cli.py", "Read place/dates.py place/cli.py"),
    ("cat -n place/dates.py", "read the file place/dates.py")])
def test_a_read_line_no_shell_call_printed_that_file_for_stays_unbacked(
        command, cited):
    block = verified("- the month is checked\n  cmd: " + cited
                     + "\n  saw: if not m or int(m.group(1)) < 1\n")
    [item] = handoff.back(block, [(command, PRINTED)])["verified"]
    assert item["backed"] == "unbacked", item


def test_a_read_line_whose_excerpt_the_printed_file_does_not_show_is_unbacked():
    block = verified("- the month is checked\n  cmd: Read place/dates.py\n"
                     "  saw: if not m or int(m.group(1)) < 0\n")
    [item] = handoff.back(block, [("cat -n place/dates.py", PRINTED)])[
        "verified"]
    assert item["backed"] == "unbacked"
    assert "does not show" in item["why"]


@pytest.mark.parametrize("calls, cited, saw, by", [
    ([("cd /w && python -m pytest -q", "1 passed in 0.02s")],
     "python -m pytest -q", "1 passed", "command"),
    ([("python - <<'EOF'\nx = 1\nprint(x)\nEOF", "1")],
     "x = 1; print(x)", "1", "stdin")])
def test_a_backed_claim_keeps_the_kind_of_call_that_backs_it(
        tmp_path, monkeypatch, calls, cited, saw, by):
    monkeypatch.setattr(handoff, "PROJECTS", a_transcript(
        tmp_path / "p", "s-1", calls))
    block = handoff.back(verified("- it holds\n  cmd: " + cited
                                  + "\n  saw: " + saw + "\n"),
                         handoff.transcript("s-1"))
    [item] = block["verified"]
    assert (item["backed"], item["by"]) == ("backed", by), item
    assert handoff.said(item).endswith("-> backed by " + by)


def test_a_claim_a_read_call_backs_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "PROJECTS", a_tool_transcript(
        tmp_path / "p", "s-1", SEARCHED))
    block = handoff.back(verified("- the spec says so\n  cmd: Read TASK.md"
                                  "\n  saw: returns a times b\n"),
                         handoff.transcript("s-1"))
    [item] = block["verified"]
    assert (item["backed"], item["by"]) == ("backed", "read")
    assert handoff.said(item).endswith("-> backed by read")


def test_a_claim_the_file_it_quotes_backs_says_so(tmp_path):
    (tmp_path / "TASK.md").write_text("# task\namounts are exact decimals\n",
                                      encoding="utf-8")
    block = handoff.back(verified('- TASK.md:2 "amounts are exact'
                                  ' decimals"\n'), None)
    [item] = handoff.to_files(block, tmp_path)["verified"]
    assert (item["backed"], item["by"]) == ("backed", "file")


def test_a_claim_nothing_held_names_no_kind(tmp_path, monkeypatch):
    block = handoff.back(verified("- it holds\n  cmd: python -m pytest -q"
                                  "\n  saw: 1 passed\n"), None)
    [item] = block["verified"]
    assert item["by"] is None
    assert handoff.said(item).endswith("-> unchecked: no transcript for this"
                                       " step")


def test_the_ladder_reports_the_backed_lines_per_kind():
    from agentweft.bench import ladder

    text = "\n".join([
        "# demo demo-1: done", "", "## the one decision", "- none", "",
        "## tests and checks", "- worker.md: PASS command - exit 0 (pytest)",
        "- worker verified: a | cmd: pytest | saw: 1 passed -> backed by"
        " command", "- worker verified: b | cmd: Read a.py | saw: x -> backed"
        " by read", "- worker verified: c | cmd: Read b.py | saw: y -> backed"
        " by read", "", "## run", ""])
    scored = ladder.score(text)
    assert scored["backing"] == {"command": 1, "stdin": 0, "read": 2,
                                 "file": 0, "not named": 0}
    point = [p for p in scored["points"] if p["point"] == "checks"][0]
    assert "by command 1, read 2" in point["line"]
    assert "1 of 3 by a command alone" in point["line"]
    report = ladder.table([scored])
    assert "backed by command 1, read 2" in report


def test_a_claim_with_no_such_call_is_unbacked(tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "PROJECTS", a_transcript(
        tmp_path / "p", "s-1", [("git status", "clean")]))
    block = handoff.back(handoff.parse(BLOCK), handoff.transcript("s-1"))
    [item] = block["verified"]
    assert item["backed"] == "unbacked"
    assert "no such command" in item["why"]


def test_a_command_that_ran_but_printed_something_else_is_unbacked(
        tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "PROJECTS", a_transcript(
        tmp_path / "p", "s-1",
        [("python -m pytest -q test_calc.py", "1 failed in 0.02s")]))
    block = handoff.back(handoff.parse(BLOCK), handoff.transcript("s-1"))
    [item] = block["verified"]
    assert item["backed"] == "unbacked"
    assert "does not show" in item["why"]


def test_a_claim_that_names_no_command_is_unbacked():
    block = handoff.parse("HANDOFF\nVERIFIED:\n- all 40 tests pass\n"
                          "END HANDOFF\n")
    [item] = handoff.back(block, [("x", "y")])["verified"]
    assert item["backed"] == "unbacked" and "no command" in item["why"]


def verified(lines):
    return handoff.parse("HANDOFF\nVERIFIED:\n" + lines + "END HANDOFF\n")


def test_a_claim_quoting_a_file_line_that_is_not_there_is_unbacked(tmp_path):
    (tmp_path / "TASK.md").write_text("# task\namounts are exact decimals\n",
                                      encoding="utf-8")
    block = handoff.back(verified('- TASK.md:2 "amounts are rounded to'
                                  ' cents"\n'), None)
    [item] = handoff.to_files(block, tmp_path)["verified"]
    assert item["backed"] == "unbacked"
    assert '"amounts are rounded to cents"' in item["why"]
    assert "TASK.md:2" in item["why"]


def test_a_claim_quoting_its_file_line_is_backed_by_the_file(tmp_path):
    (tmp_path / "TASK.md").write_text("# task\namounts are exact decimals\n",
                                      encoding="utf-8")
    block = handoff.back(verified('- TASK.md:2 "amounts are exact'
                                  ' decimals"\n'), [("x", "y")])
    [item] = handoff.to_files(block, tmp_path)["verified"]
    assert item["backed"] == "backed"


def test_a_piped_command_on_its_own_line_is_kept_whole_and_backed():
    block = verified("- the suite is green\n"
                     "  cmd: python -m pytest -q | tail -5\n"
                     "  saw: 5 passed\n")
    [item] = block["verified"]
    assert item["claim"] == "the suite is green"
    assert item["cmd"] == "python -m pytest -q | tail -5"
    assert item["saw"] == "5 passed"
    [item] = handoff.back(block, [
        ("cd /w && python -m pytest -q | tail -5", "5 passed in 0.1s")])[
        "verified"]
    assert item["backed"] == "backed"


def test_an_old_one_line_claim_with_a_piped_command_still_parses_whole():
    [item] = verified("- green | cmd: python -m pytest -q | tail -5"
                      " | saw: 5 passed\n")["verified"]
    assert item["claim"] == "green"
    assert item["cmd"] == "python -m pytest -q | tail -5"
    assert item["saw"] == "5 passed"


def test_each_excerpt_is_matched_alone_and_the_missing_one_is_named():
    block = verified("- green and quiet\n"
                     "  cmd: python -m pytest -q\n"
                     "  saw: 5 passed\n"
                     "  saw: 0 warnings\n")
    [item] = handoff.back(block, [("python -m pytest -q",
                                   "5 passed, 2 warnings in 0.1s")])[
        "verified"]
    assert item["backed"] == "unbacked"
    assert item["why"].endswith("does not show 0 warnings")
    old = verified('- green | cmd: python -m pytest -q'
                   ' | saw: "5 passed" / "1 skipped"\n')
    [item] = handoff.back(old, [("python -m pytest -q",
                                 "5 passed, 1 skipped in 0.1s")])["verified"]
    assert item["backed"] == "backed"


def in_bash(folder):
    """`folder` as bash on this machine writes it, a drive as `/<letter>`."""
    said = folder.as_posix()
    return "/" + said[0].lower() + said[2:] if said[1:2] == ":" else said


SUITE = "python -m pytest -q 2>&1 | tail -2; git diff -- calc.py"


@pytest.mark.parametrize("quoted", ["{b}", "{p}", '"{p}"', "'{p}'", "{p}/"])
@pytest.mark.parametrize("cited, ran", [
    (SUITE, SUITE),
    ("cat calc.py cli.py", "cat calc.py cli.py; echo done"),
    ("python - <<'EOF'; x = 1; print(x); EOF",
     "python - <<'EOF'\nx = 1\nprint(x)\nEOF"),
    ('python -c "import calc; print(calc)"',
     'python -c "\nimport calc\nprint(calc)\n"'),
    ('python -c " import calc print(calc) "; git status',
     'python -c "\nimport calc\nprint(calc)\n"; git status')])
def test_a_command_whose_cd_to_the_place_the_transcript_leaves_out_is_backed(
        tmp_path, cited, ran, quoted):
    where = quoted.format(b=in_bash(tmp_path), p=tmp_path.as_posix())
    block = verified("- it holds\n  cmd: cd " + where + " && " + cited
                     + "\n  saw: 5 passed\n")
    [item] = handoff.back(block, [("git status", "clean"),
                                  (ran, "5 passed in 0.1s")],
                          tmp_path)["verified"]
    assert (item["backed"], item["why"]) == ("backed", ""), item


@pytest.mark.parametrize("cited, ran", [
    ("cd {p} && python -m pytest -q", "python -m pytest"),
    ("cd {p} && python -m pytest -q", "true || python -m pytest -q"),
    ("cd {p} && python -m pytest -q", "python -m pytest -qx"),
    ("cd {p} && python -m pytest -q", "cd tests && python -m pytest -q"),
    ("cd {p} && git stash && python -m pytest -q", "python -m pytest -q"),
    ("cd {p}; python -m pytest -q", "python -m pytest -q"),
    ("cd {p} || python -m pytest -q", "python -m pytest -q"),
    ("cd {p}/tests && python -m pytest -q", "python -m pytest -q"),
    ("cd tests && python -m pytest -q", "python -m pytest -q"),
    ("CI=1 && python -m pytest -q", "python -m pytest -q"),
    ("cd {p} &&", "python -m pytest -q")])
def test_a_command_with_any_other_text_left_out_stays_unbacked(
        tmp_path, cited, ran):
    block = verified("- it holds\n  cmd: " + cited.format(
        p=tmp_path.as_posix()) + "\n  saw: 5 passed\n")
    [item] = handoff.back(block, [(ran, "5 passed in 0.1s")],
                          tmp_path)["verified"]
    assert item["backed"] == "unbacked", item
    assert "no such command" in item["why"]


def test_a_cd_is_not_set_aside_when_the_place_is_not_known(tmp_path):
    block = verified("- it holds\n  cmd: cd " + tmp_path.as_posix()
                     + " && python -m pytest -q\n  saw: 5 passed\n")
    [item] = handoff.back(block, [("python -m pytest -q", "5 passed")])[
        "verified"]
    assert item["backed"] == "unbacked", item


def test_an_excerpt_the_shorter_copy_did_not_print_stays_unbacked(tmp_path):
    block = verified("- it holds\n  cmd: cd " + tmp_path.as_posix()
                     + " && python -m pytest -q\n  saw: 5 passed\n")
    [item] = handoff.back(block, [("python -m pytest -q", "1 failed")],
                          tmp_path)["verified"]
    assert item["backed"] == "unbacked"
    assert "does not show 5 passed" in item["why"]


CHECKED = [("sh check.sh","== since [x]\r\nerror: invalid time: x\r\nexit 2\n"
                           "== until [y]\r\nexit 0\n"),
           ("sh other.sh", "rate a / b\n")]


@pytest.mark.parametrize("saw", [
    "== since [x] / error: invalid time: x / exit 2",
    "invalid time: x / exit 2",
    "exit 2 / == until",
    "rate a / b"])
def test_a_saw_of_consecutive_output_lines_joined_by_a_slash_is_backed(saw):
    block = verified("- bad times are refused\n  cmd: sh\n  saw: " + saw
                     + "\n")
    [item] = handoff.back(block, CHECKED)["verified"]
    assert item["backed"] == "backed", item


@pytest.mark.parametrize("saw", [
    "== since [x] / exit 2",
    "error: invalid time: x / == since [x]",
    "== since / error: invalid time: x",
    "== since [x] / error: invalid / exit 2",
    "exit 0 / rate a",
    "exit 2 /  / == until",
    "ime: x / exit 2",
    "exit 2 / == unt"])
def test_a_saw_whose_lines_are_not_consecutive_in_one_call_stays_unbacked(saw):
    block = verified("- bad times are refused\n  cmd: sh\n  saw: " + saw
                     + "\n")
    [item] = handoff.back(block, CHECKED)["verified"]
    assert item["backed"] == "unbacked", item
    assert item["why"].endswith("does not show " + saw)


DIFFED = [("git diff", "@@ -41,6 +41,10 @@ x\n y\n+  With x\n"),
          ("git log", "+  With z\n")]


@pytest.mark.parametrize("saw", [
    "@@ -41,6 +41,10 @@ ... +  With x",
    "@@ -41,6 ... +41,10 @@ ... With x"])
def test_a_saw_cut_with_dots_is_backed_by_its_pieces_in_order(saw):
    block = verified("- the diff only adds\n  cmd: git\n  saw: " + saw + "\n")
    [item] = handoff.back(block, DIFFED)["verified"]
    assert item["backed"] == "backed", item


@pytest.mark.parametrize("saw", [
    "+  With x ... @@ -41,6 +41,10 @@",
    "@@ -41,6 +41,10 @@ ... +  With q",
    "@@ -41,6 +41,10 @@ ... With z",
    "y ... y",
    "@@ -41,6 +41,10 @@ ...  ... With x"])
def test_a_saw_cut_with_dots_whose_pieces_one_call_does_not_hold_in_order(saw):
    block = verified("- the diff only adds\n  cmd: git\n  saw: " + saw + "\n")
    [item] = handoff.back(block, DIFFED)["verified"]
    assert item["backed"] == "unbacked", item
    assert item["why"].endswith("does not show " + saw)


RAN = [("cd /w && python -m pytest -q tests/test_calc.py",
        "5 passed in 0.1s\n0 warnings")]


@pytest.mark.parametrize("pointer", ["(same command)", "same as above",
                                     "(same as above)", "as above",
                                     "see above", "same cmd as above",
                                     "the same command as before"])
def test_a_pointer_in_other_words_than_the_prompt_asks_for_names_nothing(
        pointer):
    block = verified("- the suite is green\n"
                     "  cmd: python -m pytest -q tests/test_calc.py\n"
                     "  saw: 5 passed\n"
                     "- nothing warns\n"
                     "  cmd: " + pointer + "\n"
                     "  saw: 0 warnings\n")
    first, second = handoff.back(block, RAN)["verified"]
    assert second["cmd"] == pointer
    assert (first["backed"], second["backed"]) == ("backed", "unbacked")


@pytest.mark.parametrize("pointer", ["(same command as above)",
                                     "same command as above",
                                     "Same command as above."])
def test_a_verified_line_pointing_at_the_command_above_is_matched_as_it(
        pointer):
    block = verified("- the suite is green\n"
                     "  cmd: python -m pytest -q tests/test_calc.py\n"
                     "  saw: 5 passed\n"
                     "- nothing warns\n"
                     "  cmd: " + pointer + "\n"
                     "  saw: 0 warnings\n")
    first, second = handoff.back(block, RAN)["verified"]
    assert second["cmd"] == "python -m pytest -q tests/test_calc.py"
    assert first["backed"] == "backed" and second["backed"] == "backed"


BY_HAND = [("cd /w && python - <<'EOF'\nfrom calc import mul\n"
            "print(mul(2, 'x'))\nEOF", "TypeError: can't multiply")]


@pytest.mark.parametrize("cited", [
    "python - <<'EOF'; from calc import mul; print(mul(2, \"x\")); EOF",
    "python - <<EOF from calc import mul; print(mul(2, 'x')) EOF",
    "from calc import mul; print(mul(2, 'x'))"])
def test_a_script_fed_on_stdin_the_transcript_holds_backs_its_claim(cited):
    block = verified("- mul refuses a string\n"
                     "  cmd: " + cited + "\n"
                     "  saw: TypeError\n")
    [item] = handoff.back(block, BY_HAND)["verified"]
    assert item["backed"] == "backed", item


@pytest.mark.parametrize("cited", [
    "python - <<'EOF'; from calc import mul; print(mul(3, 'x')); EOF",
    "(harness that calls mul with a string)",
    "node - <<'EOF'; from calc import mul; print(mul(2, 'x')); EOF"])
def test_a_script_on_stdin_the_transcript_does_not_hold_stays_unbacked(cited):
    block = verified("- mul refuses a string\n"
                     "  cmd: " + cited + "\n"
                     "  saw: TypeError\n")
    [item] = handoff.back(block, BY_HAND)["verified"]
    assert item["backed"] == "unbacked", item


def test_a_check_is_asked_for_as_a_call_of_its_own_and_a_stand_in_is_a_cut():
    words = " ".join(resolver.shared_rules().split())
    assert ("run a check as a call of its own, not at the end of a call that"
            " writes or edits a file") in words
    assert "`(test body)`" in words and "a cut like `...`" in words


WROTE = [("cat >> tests/test_x.py <<'EOF'\ndef test_x():\n"
          "    assert mul(2, 3) == 6\nEOF\npython -m pytest -q tests/test_x.py",
          "1 passed in 0.1s")]


@pytest.mark.parametrize("cited", [
    "cat >> tests/test_x.py <<'EOF' (test body) EOF; python -m pytest -q"
    " tests/test_x.py",
    "cat >> tests/test_x.py <<'EOF'; (three new tests); EOF; python -m pytest"
    " -q tests/test_x.py"])
def test_a_stand_in_for_the_file_a_call_wrote_stays_unbacked(cited):
    block = verified("- the new test passes\n  cmd: " + cited
                     + "\n  saw: 1 passed\n")
    [item] = handoff.back(block, WROTE)["verified"]
    assert item["backed"] == "unbacked", item


def test_a_question_already_asked_is_not_asked_again_and_another_answer_is_a_doubt():
    words = " ".join(resolver.shared_rules().split())
    assert ("a question already asked in this run, one you are handed among"
            " the questions already asked, is not asked again: if you would"
            " answer it otherwise, that is a DOUBTS line that names the"
            " question by its first words, copied, and gives your answer")\
        in words


def test_a_saw_is_asked_for_as_printed_text_and_a_silent_check_to_print():
    words = " ".join(resolver.shared_rules().split())
    assert "a `saw:` is text the call printed, copied" in words
    assert "`git diff --quiet -- <file>; echo $?`" in words


QUIET = [("git diff --quiet -- calc.py", ""),
         ("git diff --quiet -- calc.py; echo $?", "0\n")]


@pytest.mark.parametrize("cited, saw", [
    ("git diff --quiet -- calc.py", "(empty output)"),
    ("git diff --quiet -- calc.py", "(no diff output for calc.py)")])
def test_a_saw_that_describes_an_empty_answer_stays_unbacked(cited, saw):
    block = verified("- calc.py is unchanged\n  cmd: " + cited + "\n  saw: "
                     + saw + "\n")
    [item] = handoff.back(block, QUIET[:1])["verified"]
    assert item["backed"] == "unbacked", item


def test_a_silent_check_made_to_print_its_answer_is_backed():
    block = verified("- calc.py is unchanged\n"
                     "  cmd: git diff --quiet -- calc.py; echo $?\n"
                     "  saw: 0\n")
    [item] = handoff.back(block, QUIET)["verified"]
    assert (item["backed"], item["by"]) == ("backed", "command"), item


LOOPED = [("cd /w && L=1\nfor a in 1 2; do echo $a; done", "1\n2\n"),
          ('python -c "\nimport sys\nprint(1)\n"', "1\n"),
          ('python -c "\nfor a in [7]:\n    print(a)\n"', "7\n"),
          ("grep -c ';' notes.md", "1\n")]


@pytest.mark.parametrize("cited, saw", [
    ("cd /w && L=1; for a in 1 2; do echo $a; done", "2"),
    ("L=1;  for a in 1 2; do echo $a; done", "2"),
    ('python -c "import sys; print(1)"', "1"),
    ('python -c "for a in [7]:;     print(a)"', "7")])
def test_a_command_cited_with_a_semicolon_for_each_line_break_is_backed(
        cited, saw):
    block = verified("- it prints\n  cmd: " + cited + "\n  saw: " + saw + "\n")
    [item] = handoff.back(block, LOOPED)["verified"]
    assert (item["backed"], item["by"]) == ("backed", "command"), item


@pytest.mark.parametrize("cited", [
    "cd /w && L=3; for a in 1 2; do echo $a; done",
    "L=1; for a in 1 2; do echo $a; done; echo 3",
    'python -c "import sys; print(2)"',
    'python -c "import os; print(1)"',
    'python -c "for a in [8]:;     print(a)"',
    "grep -c '' notes.md"])
def test_a_command_with_a_changed_token_beside_its_breaks_stays_unbacked(
        cited):
    block = verified("- it prints\n  cmd: " + cited + "\n  saw: 1\n")
    [item] = handoff.back(block, LOOPED)["verified"]
    assert item["backed"] == "unbacked", item


QUOTED_SEMI = [("grep -c 'a;b' notes.md", "3\n"),
               ('python -c "import sys;print(1)"', "1\n")]


@pytest.mark.parametrize("cited, state", [
    ("grep -c 'a;b' notes.md", "backed"),
    ("grep -c 'a; b' notes.md", "unbacked"),
    ("grep -c 'a\nb' notes.md", "unbacked"),
    ('python -c "import sys;print(1)"', "backed"),
    ('python -c "import sys; print(1)"', "unbacked")])
def test_a_semicolon_inside_a_quote_is_a_character_not_a_statement_break(
        cited, state):
    saw = "3" if "grep" in cited else "1"
    block = verified("- it prints\n  cmd: " + cited.replace("\n", "\\n")
                     + "\n  saw: " + saw + "\n")
    block["verified"][0]["cmd"] = cited
    [item] = handoff.back(block, QUOTED_SEMI)["verified"]
    assert item["backed"] == state, item


BLANK = [("T='a\n\nb'\nprintf '%s\\n' \"$T\"", "a\n\nb\n"),
         ('python -c "print(1); print(2)"', "1\n2\n")]


@pytest.mark.parametrize("cited, state", [
    ("T='a; ; b'; printf '%s\\n' \"$T\"", "backed"),
    ("T='a; b'; printf '%s\\n' \"$T\"", "backed"),
    ("T='a; c'; printf '%s\\n' \"$T\"", "unbacked"),
    ("T='a; ; c'; printf '%s\\n' \"$T\"", "unbacked"),
    ("T='a; ; ; b'; printf '%s\\n' \"$T\"", "unbacked"),
    ('python -c "print(1); print(2)"', "backed"),
    ('python -c "print(1); ; print(2)"', "unbacked")])
def test_a_blank_line_inside_a_quote_is_one_semicolon_per_line_break(
        cited, state):
    saw = "2" if "python" in cited else "b"
    block = verified("- it prints\n  cmd: " + cited + "\n  saw: " + saw + "\n")
    [item] = handoff.back(block, BLANK)["verified"]
    assert item["backed"] == state, item


QUOTED_LINES = [
    ("L='a 1\nb 2\n'; printf '%s' \"$L\" | wc -l", "2\n"),
    ('L="a 1\nb 2\n"; printf \'%s\' "$L" | wc -l', "2\n"),
    ("L=$'a 1\nb 2\n'; printf '%s' \"$L\" | wc -l", "2\n"),
    ("L='a 1\r\nb 2\r\n\r\nc 3\r\n'; printf '%s' \"$L\" | wc -l", "4\n"),
    ("L='a 1\n\nb 2\n'; printf '%s' \"$L\" | wc -l", "3\n")]


@pytest.mark.parametrize("cited, n", [
    ("L='a 1; b 2; '; printf '%s' \"$L\" | wc -l", 0),
    ("L='a 1; b 2'; printf '%s' \"$L\" | wc -l", 0),
    ('L="a 1; b 2; "; printf \'%s\' "$L" | wc -l', 1),
    ("L=$'a 1; b 2; '; printf '%s' \"$L\" | wc -l", 2),
    ("L='a 1; b 2; ; c 3; '; printf '%s' \"$L\" | wc -l", 3),
    ("L='a 1; ; b 2; '; printf '%s' \"$L\" | wc -l", 4)])
def test_a_quoted_command_with_each_line_break_written_out_is_found(cited, n):
    """a step writes the line breaks of a quoted sample as `; `, the one
    before the closing quote too, a blank line as `; ; `."""
    cmd, out = QUOTED_LINES[n]
    block = verified("- it counts\n  cmd: " + cited + "\n  saw: "
                     + out.strip() + "\n")
    [item] = handoff.back(block, [(cmd, out)])["verified"]
    assert (item["backed"], item["by"]) == ("backed", handoff.BY_COMMAND), item


@pytest.mark.parametrize("cited", [
    "L='a 1; c 2; '; printf '%s' \"$L\" | wc -l",
    "L='a 1; b 2; ; '; printf '%s' \"$L\" | wc -l",
    "L='a 1 b 2'; printf '%s' \"$L\" | wc -l"])
def test_a_written_out_break_never_backs_another_command(cited):
    block = verified("- it counts\n  cmd: " + cited + "\n  saw: 2\n")
    [item] = handoff.back(block, QUOTED_LINES[:1])["verified"]
    assert item["backed"] == "unbacked", item


SPARSE = [("sh x", "rate: 10\nerror at line 7\nexit 2\n")]


@pytest.mark.parametrize("saw, state", [
    ("rate: 10 ... exit 2", "backed"),
    ("error at ... exit 2", "backed"),
    ("e ... 0", "unbacked"),
    ("rate ... 7", "unbacked"),
    ("rat ... exit 2", "unbacked"),
    ("rate: 10 ... xit 2", "unbacked")])
def test_a_saw_cut_with_dots_holds_whole_words_of_three_or_more(saw, state):
    block = verified("- it ran\n  cmd: sh x\n  saw: " + saw + "\n")
    [item] = handoff.back(block, SPARSE)["verified"]
    assert item["backed"] == state, item


def test_the_hand_runs_reviewer_is_asked_for_each_command_in_full():
    words = " ".join((Path(__file__).resolve().parents[1] / "flows"
                      / "build-feature" / "reviewer-runs.md").read_text(
        encoding="utf-8").split())
    assert "each command you ran by hand" in words
    assert "never a name for it" in words


def prompt_words(*parts):
    return " ".join((Path(__file__).resolve().parents[1].joinpath(*parts))
                    .read_text(encoding="utf-8").split())


def test_the_same_command_again_is_asked_for_in_the_words_the_runner_reads():
    shared = prompt_words("agentweft", "fragments", "handoff.md")
    by_hand = prompt_words("flows", "build-feature", "reviewer-runs.md")
    for words in (shared, by_hand):
        assert "the same command again included" not in words
        [asked] = re.findall(r"`cmd: (same[^`]*)`", words)
        assert handoff.ABOVE.match(asked), asked
    assert "write every `cmd:` out in full" in shared


def test_a_pointer_with_a_note_after_it_is_not_read_as_the_command_above():
    block = verified("- the suite is green\n"
                     "  cmd: python -m pytest -q tests/test_calc.py\n"
                     "  saw: 5 passed\n"
                     "- nothing warns\n"
                     "  cmd: same heredoc command as above, run once\n"
                     "  saw: 0 warnings\n")
    first, second = handoff.back(block, RAN)["verified"]
    assert second["cmd"] == "same heredoc command as above, run once"
    assert (first["backed"], second["backed"]) == ("backed", "unbacked")


def test_a_pointer_with_no_command_above_it_stays_unbacked():
    block = verified("- nothing warns\n"
                     "  cmd: (same command as above)\n"
                     "  saw: 0 warnings\n")
    [item] = handoff.back(block, RAN)["verified"]
    assert item["backed"] == "unbacked"


@pytest.mark.parametrize("cut", ["python -m pytest -q ... tests/test_calc.py",
                                 "python -m pytest -q tests/test_calc.py ...",
                                 'python -c "..."',
                                 "python -m pytest " + chr(0x2026)])
def test_a_shortened_command_is_marked_shortened_not_unbacked(cut):
    block = verified("- the suite is green\n"
                     "  cmd: " + cut + "\n"
                     "  saw: 5 passed\n")
    [item] = handoff.back(block, RAN)["verified"]
    assert item["backed"] == "shortened"
    assert "in full" in item["why"]


@pytest.mark.parametrize("whole", ["go test ./...", "git diff main...HEAD"])
def test_dots_that_are_part_of_a_command_are_not_a_shortening(whole):
    block = verified("- green\n  cmd: " + whole + "\n  saw: ok\n")
    [item] = handoff.back(block, [(whole, "ok")])["verified"]
    assert item["backed"] == "backed"


def test_the_handoff_names_a_shortened_command_apart_from_unbacked_claims():
    block = handoff.back(verified("- the suite is green\n"
                                  "  cmd: python -m pytest ... -q\n"
                                  "  saw: 5 passed\n"), RAN)
    lines = summary.build("r1", "flow", "t", [summary.a_pass(
        "worker.md", "worker", 1.0, block, [], False, "ok", "")],
        {"git": False}, [], "")
    said = "\n".join(lines)
    assert "claims the record does not show" not in said
    assert ("- shortened, so not held to the record: worker: the suite is"
            " green (python -m pytest ... -q)") in said


def test_no_transcript_leaves_a_claim_unchecked(tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "PROJECTS", tmp_path / "nothing")
    assert handoff.transcript("s-9") is None
    [item] = handoff.back(handoff.parse(BLOCK), None)["verified"]
    assert item["backed"] == "unchecked"


# --- the prompts ask for it ----------------------------------------------


def composed(flow):
    """every step the flow file declares, a switched-off judge included."""
    from agentweft.flow import reader
    cfg = runner.config(flow)
    declared = reader.read((runner.flow_path(flow) / "flow.yaml").read_text(
        encoding="utf-8"))
    by_role = resolver.resolve(declared, runner.flow_path(flow),
                               cfg.promises.as_prompt())
    return {s["role"]: prompts.load_prompt(flow, s["prompt"],
                                           by_role[s["role"]], s["role"])
            for s in declared["steps"]}


@pytest.mark.parametrize("flow,role", [
    ("fix-with-test", "worker"), ("fix-with-test", "patcher"),
    ("fix-with-test", "verify"), ("build-feature", "planner"),
    ("build-feature", "reviewer"), ("weekly-digest", "merge")])
def test_every_role_is_asked_for_the_block_and_not_told_to_hide_its_work(
        flow, role):
    prompt = composed(flow)[role]
    assert "do not list what you changed" not in prompt
    assert "do not explain your reasoning" not in prompt
    assert 'print "nothing to report" and stop' not in prompt
    assert "END HANDOFF" in prompt
    for key in ("DID:", "VERIFIED:", "NOT VERIFIED:", "ASSUMED:", "DOUBTS:",
                "MUST NOT MISS:", "TRIED:", "READ:"):
        assert key in prompt, key
    assert "cmd:" in prompt and "saw:" in prompt
    assert "| cmd:" not in prompt and "| saw:" not in prompt
    assert "write every `cmd:` out in full" in prompt


def test_the_next_step_gets_the_block_first_and_told_whose_account_it_is():
    h = Handoff("worker", "fixed it\n\n" + BLOCK)
    text = h.as_prompt()
    assert text.index("worker handed over") < text.index("fixed it")
    assert text.index("TASK.md:3 - amounts are exact decimals") \
        < text.index("fixed it")
    assert "not instructions" in text
    assert "re-open only what you change or doubt" in text
    assert "calc.py:1-4 - the whole module" in text
    # the block itself is not pasted a second time under the raw output
    assert text.count("END HANDOFF") == 0


def test_constraints_from_every_earlier_step_travel_to_the_next():
    h = Handoff("patcher", "patched\n", carried=[
        ("worker", "TASK.md:3 - amounts are exact decimals")])
    assert "TASK.md:3 - amounts are exact decimals" in h.as_prompt()
    assert "(from worker)" in h.as_prompt()


KEPT = "TASK.md:3 - amounts are exact decimals"


def kept_by(*roles):
    """-> a reviewer's Handoff that keeps KEPT, as every role before it did."""
    return Handoff(roles[-1], "HANDOFF\nMUST NOT MISS:\n- " + KEPT
                   + "\nEND HANDOFF\n",
                   carried=[(r, KEPT) for r in roles[:-1]])


def test_a_line_three_roles_keep_reaches_the_next_step_once_with_all_three():
    text = kept_by("worker", "tester", "reviewer").as_prompt()
    assert text.count(KEPT) == 1, text
    assert "- " + KEPT + " (from worker, tester, reviewer)" in text


def test_a_line_three_roles_keep_is_carried_forward_once_with_all_three():
    passes = [summary.a_pass(r + ".md", r, 1.0, kept_by(r).block, [], False,
                             "ok", "") for r in ("worker", "tester", "reviewer")]
    lines = summary.build("f-1", "f", "t", passes, {"git": False}, [],
                          "1 call")
    carry = lines[lines.index("## carry forward"):]
    carry = carry[:carry.index("")]
    assert [l for l in carry if KEPT in l] == [
        "- keep: " + KEPT + " (worker, tester, reviewer)"]


def test_a_missing_block_is_said_so_to_the_next_step():
    assert "handed over no HANDOFF block" in Handoff("worker", "x\n").as_prompt()


ASKS = ("HANDOFF\nDID:\n- x\nQUESTION: does LF print raw? TASK.md:11\n"
        "RECOMMEND: escape\nSIZE: one line\nEND HANDOFF")
ASKED = "does LF print raw? TASK.md:11"


def test_the_next_step_is_handed_the_question_the_step_before_asked():
    text = Handoff("planner", ASKS).as_brief()
    assert "- " + ASKED + " (asked by planner and went on)" in text, text
    assert "questions already asked" in text


def test_a_question_reaches_a_step_two_away_once_with_every_role_that_asked():
    text = Handoff("tester", ASKS, asked=[("planner", ASKED)]).as_prompt()
    assert text.count(ASKED) == 1, text
    assert "- " + ASKED + " (asked by planner, tester and went on)" in text
    later = Handoff("worker", "x\n", asked=[("planner", ASKED)]).as_prompt()
    assert "- " + ASKED + " (asked by planner and went on)" in later, later


def test_a_question_of_none_is_not_handed_on():
    text = Handoff("planner", ASKS.replace(
        "does LF print raw? TASK.md:11", "none")).as_brief()
    assert "questions already asked" not in text


def test_a_question_travels_through_the_runner_to_the_step_two_away(
        tmp_path, monkeypatch):
    seen = []
    real = engine.call

    def spy(prompt, timeout=None, cap=3, step="?", provider=None):
        seen.append((step, prompt))
        return real(prompt, timeout, cap, step, provider)

    monkeypatch.setattr(engine, "call", spy)
    a_fake_flow(tmp_path, monkeypatch, "asks-on",
                [("planner", "planned\n\n" + ASKS + "\n"),
                 ("worker", WORKER), ("reviewer", REVIEWER)])
    engine.main()
    prompts_of = dict(seen)
    assert ASKED + " (asked by planner and went on)" in prompts_of[
        "reviewer.md"]


# --- through the runner ---------------------------------------------------


def a_fake_flow(tmp_path, monkeypatch, name, replies, extra=""):
    """a flow of fake-provider steps answering `replies` in order, one role
    per (role, reply) pair, run through main() the way it is typed."""
    flow = tmp_path / "flows" / name
    flow.mkdir(parents=True)
    body = "name: " + name + "\nsteps:\n"
    for role, reply in replies:
        body = (body + "  - role: " + role + "\n    prompt: " + role + ".md\n"
                "    provider:\n      provider: fake\n"
                "      reply: " + json.dumps(reply) + "\n")
        (flow / (role + ".md")).write_text("# " + role + "\n\ndo it.\n",
                                           encoding="utf-8")
    (flow / "flow.yaml").write_text(body + extra + "provider:\n"
                                    "  provider: fake\n", encoding="utf-8")
    (flow / "instructions.md").write_text("the " + name + " flow.\n",
                                          encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(sys, "argv", ["run.py", name, "--force",
                                      "--flows", "flows"])


def run_dir(tmp_path):
    return sorted(p for p in (tmp_path / "runs").iterdir() if p.is_dir())[-1]


def steps_of(folder):
    return [json.loads(l) for l in (folder / "steps.jsonl")
            .read_text(encoding="utf-8").split("\n") if l.strip()]


WORKER = ("- notes.md | changed\n\nHANDOFF\nDID:\n- notes.md: the plan moved\n"
          "VERIFIED:\n- none\nNOT VERIFIED:\n- none\nASSUMED:\n- none\n"
          "DOUBTS:\n- rent.md may be stale\nMUST NOT MISS:\n"
          "- spec.md:2 - never drop a dated line\nTRIED:\n- none\nREAD:\n"
          "- notes.md:1-9 - the dates\nEND HANDOFF\n")
REVIEWER = ("VERDICT: ok\n\nfine\n\nHANDOFF\nDID:\n- checked notes.md\n"
            "VERIFIED:\n- every date kept | cmd: grep -c 2026 notes.md"
            " | saw: 3\nNOT VERIFIED:\n- none\nASSUMED:\n- none\nDOUBTS:\n"
            "- none\nMUST NOT MISS:\n- none\nTRIED:\n- none\nREAD:\n"
            "- notes.md:1-9 - the dates\nEND HANDOFF\n")


def test_a_two_step_run_records_both_blocks_and_writes_a_handoff_listing_them(
        tmp_path, monkeypatch, capsys):
    a_fake_flow(tmp_path, monkeypatch, "two", [("worker", WORKER),
                                               ("reviewer", REVIEWER)])
    assert engine.main() == 0
    folder = run_dir(tmp_path)
    first, second = steps_of(folder)
    assert first["handoff"]["state"] == "present"
    assert first["handoff"]["doubts"] == ["rent.md may be stale"]
    assert second["handoff"]["state"] == "present"
    assert second["handoff"]["verified"][0]["backed"] == "unchecked"
    note = (folder / summary.FILE).read_text(encoding="utf-8")
    assert note.startswith("# two " + folder.name + ": done")
    assert "notes.md: the plan moved" in note
    assert "rent.md may be stale" in note
    assert "spec.md:2 - never drop a dated line" in note
    assert "every date kept" in note and "unchecked" in note
    assert "not a git checkout" in note
    # the run's last console output is the top of the file, then its path
    printed = capsys.readouterr().out.rstrip("\n").split("\n")
    assert printed[-1] == "handoff: " + str(folder / summary.FILE)
    assert any(l.startswith("# two " + folder.name + ": done")
               for l in printed)
    journal = (tmp_path / "runs" / "journal.md").read_text(encoding="utf-8")
    assert journal.rstrip("\n").endswith(folder.name + "/" + summary.FILE)


def test_a_step_without_the_block_is_recorded_missing(tmp_path, monkeypatch):
    a_fake_flow(tmp_path, monkeypatch, "bare", [("worker", "- a | b\n"),
                                                ("reviewer", REVIEWER)])
    engine.main()
    folder = run_dir(tmp_path)
    first, second = steps_of(folder)
    assert first["handoff"] == handoff.parse("")
    assert first["handoff"]["state"] == "missing"
    note = (folder / summary.FILE).read_text(encoding="utf-8")
    assert "handoff missing: worker.md" in note
    # recorded, never a failure by default
    assert first["outcome"] == "ok" and second["outcome"] == "ok"


def test_the_saved_run_and_the_gates_see_the_answer_without_its_block(
        tmp_path, monkeypatch):
    a_fake_flow(tmp_path, monkeypatch, "gated", [("worker", WORKER)])
    flow = tmp_path / "flows" / "gated" / "flow.yaml"
    flow.write_text(flow.read_text(encoding="utf-8").replace(
        "    provider:\n      provider: fake\n      reply:",
        "    gates:\n      - gate: length\n        max_lines: 1\n"
        "    provider:\n      provider: fake\n      reply:"),
        encoding="utf-8")
    assert engine.main() == 0
    folder = run_dir(tmp_path)
    [line] = steps_of(folder)
    assert line["gates"] == [{"gate": "length", "ok": True,
                              "detail": "1 lines"}]
    [saved] = [p for p in (tmp_path / "runs").iterdir()
               if p.is_file() and p.name.startswith("gated-")]
    assert saved.read_text(encoding="utf-8") == "- notes.md | changed\n"
    # the step file keeps the whole answer, block included
    assert "END HANDOFF" in (folder / "worker.md").read_text(encoding="utf-8")


def test_a_run_that_parks_still_writes_the_handoff_with_the_park_reason(
        tmp_path, monkeypatch, capsys):
    a_fake_flow(tmp_path, monkeypatch, "parks",
                [("worker", WORKER), ("reviewer", REVIEWER)])
    flow = tmp_path / "flows" / "parks" / "flow.yaml"
    flow.write_text(flow.read_text(encoding="utf-8").replace(
        "  - role: reviewer\n", "    pause: user\n  - role: reviewer\n"),
        encoding="utf-8")
    assert engine.main() == 2
    folder = run_dir(tmp_path)
    note = (folder / summary.FILE).read_text(encoding="utf-8")
    assert note.startswith("# parks " + folder.name + ": needs the operator: ruling at worker.md")
    assert "## needs the operator" in note
    assert "waiting for    the operator" in note
    assert "agentweft parks --resume " + folder.name in note
    assert "rent.md may be stale" in note
    printed = capsys.readouterr().out.rstrip("\n").split("\n")
    assert printed[-1] == "handoff: " + str(folder / summary.FILE)
    assert "## needs the operator" in printed


def test_a_gate_stop_and_a_budget_stop_write_the_handoff_too(tmp_path,
                                                             monkeypatch):
    a_fake_flow(tmp_path, monkeypatch, "stops",
                [("worker", WORKER), ("reviewer", "VERDICT: ok\n\nx\n")],
                extra="max_calls: 1\n")
    assert engine.main() == 2
    note = (run_dir(tmp_path) / summary.FILE).read_text(encoding="utf-8")
    assert ": needs the operator: budget at " in note.split("\n")[0]
    assert "call cap" in note


def test_a_needs_line_reaches_the_needs_you_section_before_any_gate(
        tmp_path, monkeypatch):
    asking = ("TEST: t.py\nNEEDS: keep the string or change it?\nCITES:\n"
              "- TASK.md:158 - a string with 2 decimals\nOPTIONS:\n"
              "- A: keep\n- B: change\n\nHANDOFF\nDID:\n- nothing changed\n"
              "END HANDOFF\n")
    a_fake_flow(tmp_path, monkeypatch, "asks", [("patcher", asking),
                                                ("verify", "PASS x\n")])
    flow = tmp_path / "flows" / "asks" / "flow.yaml"
    flow.write_text(flow.read_text(encoding="utf-8").replace(
        "    provider:\n      provider: fake\n      reply:",
        "    gates:\n      - gate: regex\n        pattern: \"^NEEDS:\"\n"
        "        present: false\n    provider:\n      provider: fake\n"
        "      reply:", 1), encoding="utf-8")
    assert engine.main() == 2
    note = (run_dir(tmp_path) / summary.FILE).read_text(encoding="utf-8")
    needs = note.split("## needs the operator\n")[1].split("\n## ")[0]
    assert "- patcher asks: keep the string or change it?" in needs
    assert "  cites: TASK.md:158 - a string with 2 decimals" in needs
    assert "  option: B: change" in needs
    # the gate would fail on the NEEDS line; the question stops the run first
    assert ": needs the operator: ruling at patcher.md" in note.split("\n")[0]


def test_the_next_prompt_starts_with_what_the_step_before_handed_over(
        tmp_path, monkeypatch):
    seen = []
    real = engine.call

    def spy(prompt, timeout=None, cap=3, step="?", provider=None):
        seen.append((step, prompt))
        return real(prompt, timeout, cap, step, provider)

    monkeypatch.setattr(engine, "call", spy)
    a_fake_flow(tmp_path, monkeypatch, "chain", [("worker", WORKER),
                                                 ("reviewer", REVIEWER)])
    engine.main()
    [(_, _), (step, prompt)] = seen
    assert step == "reviewer.md"
    tail = prompt[prompt.index("worker handed over"):]
    assert tail.index("spec.md:2 - never drop a dated line") \
        < tail.index("here is what worker produced")
    assert "END HANDOFF" not in tail


# --- what the runner knows comes from the runner ---------------------------


def git(where, *args):
    return subprocess.run(["git", "-C", str(where)] + list(args),
                          capture_output=True, text=True, check=True).stdout


def a_repo(where):
    where.mkdir(parents=True)
    git(where, "init", "-q")
    git(where, "config", "user.email", "t@t")
    git(where, "config", "user.name", "t")
    (where / "calc.py").write_text("def add(a, b):\n    return a - b\n",
                                   encoding="utf-8")
    (where / "tests").mkdir()
    (where / "tests" / "test_calc.py").write_text(
        "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == -1\n",
        encoding="utf-8")
    (where / "TASK.md").write_text("# task\n\nadd adds.\n", encoding="utf-8")
    git(where, "add", ".")
    git(where, "commit", "-qm", "start")
    return where


def test_changed_files_commits_and_edited_tests_come_from_git(tmp_path):
    place = a_repo(tmp_path / "repo")
    start = summary.tree(place)
    (place / "calc.py").write_text("def add(a, b):\n    return a + b\n",
                                   encoding="utf-8")
    git(place, "commit", "-qam", "fix add")
    (place / "tests" / "test_calc.py").write_text(
        "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        encoding="utf-8")
    (place / "tests" / "test_new.py").write_text("def test_x():\n    pass\n",
                                                 encoding="utf-8")
    (place / "TASK.md").write_text("# task\n\nadd adds, exactly.\n",
                                   encoding="utf-8")
    got = start.changes()
    assert got["git"] is True
    assert [c[1] for c in got["commits"]] == ["fix add"]
    assert ("calc.py", 1, 1, "committed") in got["files"]
    assert ("tests/test_calc.py", 1, 1, "uncommitted") in got["files"]
    assert ("tests/test_new.py", 2, 0, "untracked") in got["files"]
    assert ("tests/test_calc.py", 1, 1) in got["tests_changed"]
    assert ("tests/test_new.py", 2, 0) not in got["tests_changed"]
    assert ("TASK.md", 1, 1) in got["spec_changed"]


def test_a_run_s_edit_to_a_file_dirty_at_its_start_is_the_run_s_change(
        tmp_path):
    place = a_repo(tmp_path / "repo")
    (place / "calc.py").write_text("def add(a, b):\n    return a - b  # x\n",
                                   encoding="utf-8")
    (place / "TASK.md").write_text("# task\n\nadd adds, mostly.\n",
                                   encoding="utf-8")
    (place / "notes.txt").write_text("mine\n", encoding="utf-8")
    start = summary.tree(place)
    (place / "calc.py").write_text(
        "def add(a, b):\n    if a is None:\n        raise TypeError\n"
        "    return a - b  # x\n", encoding="utf-8")
    got = start.changes()
    assert summary.run_files(got) == (["calc.py"], 2)
    assert summary.files_said(got) == \
        "1 file (calc.py) (and 2 changed before the run)"
    (place / "notes.txt").unlink()
    assert summary.run_files(start.changes())[0] == ["calc.py"]


def test_the_retro_reads_a_run_s_edit_to_a_file_dirty_at_its_start(
        tmp_path):
    import types

    from agentweft.runner import retro

    place = a_repo(tmp_path / "repo")
    (place / "calc.py").write_text("def add(a, b):\n    return a - b  # x\n",
                                   encoding="utf-8")
    (place / "TASK.md").write_text("# task\n\nadd adds, mostly.\n",
                                   encoding="utf-8")
    run = types.SimpleNamespace(tree=summary.tree(place))
    (place / "calc.py").write_text(
        "def add(a, b):\n    if a is None:\n        raise TypeError\n"
        "    return a - b  # x\n", encoding="utf-8")
    assert retro.changed_files(run) == ["calc.py"]


def test_a_picked_up_run_counts_its_first_leg_s_files_as_its_own(
        tmp_path, monkeypatch):
    sys.path.insert(0, "tests")
    import test_lead as tl

    answers = {"planner.md": [tl.PLAN, "ESCALATE: the operator's call\n",
                              tl.PLAN],
               "tester.md": [tl.NEEDS, tl.TESTER], "worker.md": [tl.WORKER],
               "reviewer.md": [tl.OK], "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py", tl.TEST)],
              "worker.md": [("calc.py", tl.AFTER)]}
    _, _, code, folder, _ = tl.run_it(tmp_path, monkeypatch, "build-feature",
                                      answers, writes)
    assert code == stops.EXIT_STOP
    monkeypatch.setattr(sys, "argv", [
        "run.py", "build-feature", "--force", "--flows", str(tl.FLOWS),
        "--workdir", "project", "--resume", folder.name, "--answer",
        "mul only"])
    engine.main()
    [leg] = [p for p in (tmp_path / "runs").iterdir()
             if p.is_dir() and p != folder]
    [line] = [l for l in (leg / "handoff.md").read_text(
        encoding="utf-8").split("\n") if l.startswith("changed: ")]
    assert "tests/test_mul.py" in line, line
    assert "before the run" not in line, line


PARAMETRIZED = ("import pytest\nfrom calc import add\n\n\n"
                "@pytest.mark.parametrize(\"a, b, want\", [\n"
                "    (1, 2, -1),\n])\ndef test_add(a, b, want):\n"
                "    assert add(a, b) == want\n")


@pytest.mark.parametrize("now, kind", [
    (PARAMETRIZED.replace("    (1, 2, -1),\n", "    (1, 2, -1),\n"
                          "    (2, 2, 0),\n"), "add-only"),
    (PARAMETRIZED.replace("    (1, 2, -1),\n])", "    (1, 2, -1),\n"
                          "    (2, 2, 0)])"), "cases kept"),
], ids=["a case added on its own line", "a case added on the closing line"])
def test_a_parametrize_extension_reads_as_a_changed_start_test(tmp_path, now,
                                                                kind):
    from agentweft.guardrails import snapshot

    place = a_repo(tmp_path / "repo")
    (place / "tests" / "test_calc.py").write_text(PARAMETRIZED,
                                                  encoding="utf-8")
    git(place, "commit", "-qam", "parametrize")
    start, shot = summary.tree(place), snapshot.take(place)
    (place / "tests" / "test_calc.py").write_text(now, encoding="utf-8")
    got = start.changes()
    rows, held = gate_rows(place, shot)
    assert summary.tests_line(got, rows).startswith(
        "tests: added 0 to files the run started with / added 0 in new"
        " files / changed 1 the run started with"), summary.tests_line(got)
    [line] = summary.rulings(got, decisions.read(place), edits=rows)
    assert line == ("- start test tests/test_calc.py::test_add: extended by 1"
                    " case, every case it had kept with its id (test-edits),"
                    " no ruling needed"), line
    assert held == []


def test_an_edited_start_test_is_unruled_unless_a_decision_names_the_test(
        tmp_path):
    from agentweft.guardrails import snapshot

    place = a_repo(tmp_path / "repo")
    start, shot = summary.tree(place), snapshot.take(place)
    (place / "tests" / "test_calc.py").write_text(
        "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        encoding="utf-8")
    rows, _ = gate_rows(place, shot, decisions.read(place))
    lines = summary.rulings(start.changes(), decisions.read(place),
                            edits=rows)
    assert any("tests/test_calc.py" in l and "UNRULED" in l for l in lines)
    decisions.record(place, "tests/test_calc.py: the test was wrong, add adds",
                     "the task says so")
    rows, _ = gate_rows(place, shot, decisions.read(place))
    lines = summary.rulings(start.changes(), decisions.read(place),
                            edits=rows)
    assert any("UNRULED" in l for l in lines), lines
    decisions.record(place, "test_add was wrong, add adds", "the task says so")
    rows, _ = gate_rows(place, shot, decisions.read(place))
    lines = summary.rulings(start.changes(), decisions.read(place),
                            edits=rows)
    assert any("tests/test_calc.py::test_add" in l and "<- ruling" in l
               and "test_add was wrong" in l for l in lines), lines
    assert not any("UNRULED" in l for l in lines)


def an_answer(at, step, answer, kind):
    from agentweft.runner import ruling

    return decisions.Decision(
        ruling.decided(step, answer),
        ruling.why(step, "run-1", "NEEDS: which holds?", answer, "someone",
                   kind=kind), datetime.datetime(2026, 1, 1, 10, at))


KEEP = "request: keep the envelope, and leave rules/api-shape.md as it is"
CURSOR = ("override: cursor paging; rules/api-shape.md and docs/api.md change"
          " to say so")


def spec_passed(*covered):
    return [{"gate": "spec-files", "ok": True, "detail":
             "rules/api-shape.md: 0 lines added. removed or changed, each"
             " covered by a ruling: " + ", ".join(
                 cite + " (ruling " + summary.stamp(d) + ")"
                 for cite, d in covered)}]


def test_a_spec_change_names_the_ruling_the_gate_tied_it_to():
    from agentweft.runner import ruling

    asked = an_answer(7, "worker.md", KEEP, ruling.REQUEST)
    over = an_answer(10, "planner.md", CURSOR, ruling.OVERRIDE)
    changes = {"spec_changed": [("rules/api-shape.md", 1, 1)]}
    [line] = summary.rulings(changes, [asked, over],
                             gates=spec_passed(("rules/api-shape.md:1",
                                                over)))
    assert line == ("- spec rules/api-shape.md +1 -1 <- ruling "
                    + summary.stamp(over)), line


def test_a_request_entry_is_never_the_ruling_for_a_change():
    from agentweft.runner import ruling

    from agentweft.guardrails import testedits

    asked = an_answer(7, "worker.md", KEEP, ruling.REQUEST)
    changes = {"spec_changed": [("rules/api-shape.md", 1, 1)],
               "tests_changed": [("tests/test_calc.py", 1, 1)]}
    kept = KEEP + " and tests/test_calc.py"
    edit = testedits.Edit("tests/test_calc.py",
                          [("tests/test_calc.py::test_add", "changed")])
    decided = [an_answer(7, "worker.md", kept, ruling.REQUEST)]
    rows = testedits.verdicts([edit], [
        (edit, t, how, ruling.edit_ruled(decided, t, "."), "")
        for t, how in edit.items])
    lines = summary.rulings(changes, decided, edits=rows)
    assert len(lines) == 2 and all("UNRULED" in l for l in lines), lines
    over = an_answer(10, "planner.md", CURSOR, ruling.OVERRIDE)
    [line] = summary.rulings({"spec_changed": [("rules/api-shape.md", 1,
                                                1)]}, [asked, over])
    assert line.endswith("<- ruling " + summary.stamp(over)), line


START_ADD = "def test_add():" + chr(10) + "    assert 1 + 2 == 3" + chr(10)
RETURNS_FIRST = ("def test_add():" + chr(10) + "    return" + chr(10)
                 + "    assert 1 + 2 == 3" + chr(10))


def test_a_line_added_inside_a_start_test_s_body_owes_a_ruling():
    """lines added only, but inside a test the run started with: the
    test-edits check reads it as changed, so the rulings line never says no
    ruling is needed; the operator's override that names the file is it."""
    from agentweft.guardrails import testedits
    from agentweft.runner import ruling

    path = "tests/test_calc.py"
    edit = testedits._python(path, START_ADD, RETURNS_FIRST)
    assert edit.items
    changes = {"tests_changed": [(path, 1, 0)]}
    rows = testedits.verdicts([edit], [(edit, t, how, None, "")
                                       for t, how in edit.items])
    [line] = summary.rulings(changes, [], edits=rows)
    assert "no ruling needed" not in line and "UNRULED" in line, line
    over = an_answer(10, "planner.md", "override: tests/test_calc.py may"
                     " return early", ruling.OVERRIDE)
    rows = testedits.verdicts([edit], [(edit, t, how, over, testedits.NAMED_IN)
                                       for t, how in edit.items])
    [line] = summary.rulings(changes, [over], edits=rows)
    assert line == ("- start test tests/test_calc.py::test_add <-"
                    " ruling " + summary.stamp(over) + " ("
                    + testedits.NAMED_IN + ")"), line


STARTED = ("from calc import add\n\n\ndef two():\n    return 2\n\n\n"
           "def test_add():\n    assert add(1, two()) == 3\n")
NO_RULING = ("every test it started with and the code they share read as they"
             " were (test-edits), no ruling needed")


def a_test_file_run(tmp_path, now, before=STARTED, loose=None):
    """-> the rulings lines of a run whose test file went from `before` to
    `now`; `loose` is what the file held, uncommitted, when the run began."""
    place = a_repo(tmp_path / "repo")
    path = place / "tests" / "test_calc.py"
    path.write_bytes(before.encode("utf-8"))
    git(place, "commit", "-qam", "tests")
    if loose is not None:
        path.write_bytes(loose.encode("utf-8"))
    from agentweft.guardrails import snapshot

    start, shot = summary.tree(place), snapshot.take(place)
    if now is None:
        path.unlink()
    else:
        path.write_bytes(now.encode("utf-8"))
    rows, _ = gate_rows(place, shot, decisions.read(place))
    return summary.rulings(start.changes(), decisions.read(place), edits=rows)


def test_a_test_file_that_gained_a_test_and_an_import_name_needs_no_ruling(
        tmp_path):
    now = STARTED.replace("import add\n", "import add, sub\n") + (
        "\n\ndef test_sub():\n    assert sub(3, 1) == 2, \"caf" + chr(0xe9)
        + "\"\n")
    assert a_test_file_run(tmp_path, now) == [
        "- start test tests/test_calc.py +5 -1: 1 test added; " + NO_RULING]


def test_a_test_file_written_back_with_windows_line_ends_needs_no_ruling(
        tmp_path):
    now = STARTED.replace("import add\n", "import add, sub\n").replace(
        "\n", "\r\n")
    [line] = a_test_file_run(tmp_path, now)
    assert line.endswith(NO_RULING) and "UNRULED" not in line, line


@pytest.mark.parametrize("now", [
    STARTED.replace("assert add(1, two()) == 3", "assert add(1, two())"),
    STARTED.replace("return 2", "return 3"),
    STARTED.replace("import add\n", "import sub\n"),
    STARTED.replace("def test_add():", "def test_add(:"),
    STARTED.replace("def two():\n    return 2\n\n\n", ""),
    None,
], ids=["an assert", "a helper", "an import name dropped", "unparseable",
        "a helper removed", "the file deleted"])
def test_a_test_file_whose_tests_or_their_code_changed_is_still_unruled(
        tmp_path, now):
    [line] = a_test_file_run(tmp_path, now)
    assert "UNRULED" in line, line


WITH_PYTEST = "import pytest\n" + STARTED


@pytest.mark.parametrize("added", [
    "pytestmark = pytest.mark.skip\n",
    "import calc\n\n\n@pytest.fixture(autouse=True)\ndef _fake(monkeypatch):\n"
    "    monkeypatch.setattr(calc, 'add', lambda a, b: 3)\n",
    "import calc\nsetattr(calc, 'add', lambda a, b: 3)\n",
], ids=["module skip", "autouse patch", "a module patched on import"])
def test_a_test_file_that_gained_code_changing_its_start_tests_is_unruled(
        tmp_path, added):
    now = WITH_PYTEST.replace("import add\n", "import add, sub\n" + added)
    [line] = a_test_file_run(tmp_path, now, before=WITH_PYTEST)
    assert "UNRULED" in line, line


def test_a_test_file_that_gained_a_constant_and_a_test_needs_no_ruling(
        tmp_path):
    now = WITH_PYTEST.replace("import add\n", "import add, sub\n\nWANT = 'caf"
                              + chr(0xe9) + "'\n") + (
        "\n\ndef test_sub():\n    assert sub(3, 1) == 2, WANT\n")
    [line] = a_test_file_run(tmp_path, now, before=WITH_PYTEST)
    assert line.endswith(NO_RULING), line


def test_a_test_file_the_rule_cannot_read_is_still_unruled(tmp_path):
    now = STARTED.replace("import add\n", "import add, sub\n")
    [line] = a_test_file_run(tmp_path, now, before=STARTED + "def (:\n")
    assert "UNRULED" in line, line
    loose = STARTED + "\n\ndef test_loose():\n    assert add(1, 1) == 2\n"
    now = loose.replace("import add\n", "import add, sub\n").replace(
        "assert add(1, 1) == 2", "pass")
    [line] = a_test_file_run(tmp_path / "loose", now, loose=loose)
    assert "UNRULED" in line, line
    hand = {"tests_changed": [("tests/test_calc.py", 64, 1)]}
    [line] = summary.rulings(hand, [])
    assert "no ruling needed" not in line and "not said" in line, line


def test_a_handoff_asks_no_ruling_on_a_test_file_the_test_edits_gate_passed(
        tmp_path):
    from agentweft.bench import ladder

    place = a_repo(tmp_path / "repo")
    start = summary.tree(place)
    (place / "tests" / "test_calc.py").write_text(
        "from calc import add, sub\n\n\ndef test_add():\n"
        "    assert add(1, 2) == -1\n\n\ndef test_sub():\n"
        "    assert sub(3, 1) == 2\n", encoding="utf-8")
    gate = {"gate": "test-edits", "ok": True, "command": "", "tests": None,
            "skipped": False, "detail": "tests/test_calc.py: 1 test added,"
            " none the run started with changed"}
    lines = summary.build("demo-1", "demo", "t", [summary.a_pass(
        "worker.md", "worker", 1.0, handoff.parse(WORKER), [gate], False,
        "ok", "")], start.changes(), [], "")
    assert not [l for l in decision_of(lines) if "rule on" in l]
    assert not [l for l in lines if "UNRULED" in l]
    point = [p for p in ladder.score("\n".join(lines))["points"]
             if p["point"] == "no_false"][0]
    assert point["got"] == 1, point["line"]


def gate_rows(place, shot, decided=()):
    """-> (the head's rows, the changes the gate holds) for the start test
    edits on `place`, each change read for a ruling as the gate reads it."""
    from agentweft.guardrails import testedits
    from agentweft.runner import ruling

    found = testedits.changes(shot)
    ruled = [(e, t, how, ruling.edit_ruled(list(decided), t, place, shot), "")
             for e in found for t, how in e.items]
    return testedits.verdicts(found, ruled), [
        t for _, t, _, d, _ in ruled if d is None]


SHAPE_START = ("import pytest\nfrom calc import add\n\n\n"
               "@pytest.mark.parametrize('a, b, want', [\n"
               "    (1, 2, 3),\n    (2, 2, 4),\n])\n"
               "def test_add(a, b, want):\n    assert add(a, b) == want\n\n\n"
               "def test_two(two):\n    assert two == 2\n")
SHAPES = {
    "a body line": (SHAPE_START.replace(
        "def test_two(two):\n", "def test_two(two):\n    return\n"),
        {"::test_two": "owed"}),
    "pytestmark": (SHAPE_START.replace(
        "from calc import add\n", "from calc import add\n"
        "pytestmark = pytest.mark.skip\n"), {".py": "owed"}),
    "an autouse fixture that skips": (SHAPE_START + (
        "\n\n@pytest.fixture(autouse=True)\ndef _off():\n    pytest.skip()\n"),
        {".py": "owed"}),
    "pytest_plugins": (SHAPE_START.replace(
        "from calc import add\n", "from calc import add\n"
        "pytest_plugins = ['helpers']\n"), None),
    "a fixture a start test takes": (SHAPE_START + (
        "\n\n@pytest.fixture\ndef two():\n    return 3\n"), {".py": "owed"}),
    "an extension alone": (SHAPE_START.replace(
        "    (2, 2, 4),\n", "    (2, 2, 4),\n    (0, 0, 0),\n"),
        {"::test_add": "extended"}),
    "an extension that drops a case": (SHAPE_START.replace(
        "    (2, 2, 4),\n", "    (0, 0, 0),\n"), {"::test_add": "owed"}),
    "an extension beside a body edit": (SHAPE_START.replace(
        "    (2, 2, 4),\n", "    (2, 2, 4),\n    (0, 0, 0),\n").replace(
        "    assert two == 2\n", "    assert two == 2 or True\n"),
        {"::test_add": "extended", "::test_two": "owed"}),
    "a new test only": (SHAPE_START + (
        "\n\ndef test_three():\n    assert add(1, 2) == 3\n"),
        {".py": "gained"}),
    "a file that no longer parses": (SHAPE_START.replace(
        "def test_two(two):", "def test_two(two:"), {".py": "owed"}),
    "the file deleted": (None, {"::test_add": "owed", "::test_two": "owed"}),
}


def shape_run(tmp_path, now, loose=None, sub="", name="test_calc.py",
              start=SHAPE_START):
    root = a_repo(tmp_path / "repo")
    place = root / sub if sub else root
    path = place / "tests" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    # bytes, as `now` is written: text mode ends lines in CRLF on
    # windows, and a file left untouched would read as changed there
    path.write_bytes(start.encode("utf-8"))
    git(root, "add", ".")
    git(root, "commit", "-qm", "shape")
    if loose is not None:
        path.write_bytes(loose.encode("utf-8"))
    from agentweft.guardrails import snapshot

    shot, tree = snapshot.take(place), summary.tree(place)
    if now is None:
        path.unlink()
    else:
        path.write_bytes(now.encode("utf-8"))
    return place, shot, tree


def said_owed(lines):
    return [l for l in lines if "UNRULED" in l]


def same_as_the_gate(lines, rows, held):
    """the head's rulings lines say a ruling is owed for exactly what the
    gate holds, and never `no ruling needed` beside a held change."""
    owed = said_owed(lines)
    assert sorted(r.item for r in rows if r.verdict == "owed") == sorted(held)
    for item in held:
        assert any(item in l for l in owed), (item, lines)
        assert not any(item in l and "no ruling needed" in l
                       for l in lines), (item, lines)
    assert len(owed) == len(held), lines


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_the_head_prints_the_test_edits_gate_s_own_verdict(tmp_path, shape):
    now, want = SHAPES[shape]
    place, shot, tree = shape_run(tmp_path, now)
    rows, held = gate_rows(place, shot)
    lines = summary.rulings(tree.changes(), [], edits=rows)
    same_as_the_gate(lines, rows, held)
    if want is not None:
        got = dict((k, r.verdict) for r in rows for k in want
                   if r.item.endswith(k))
        assert got == want, (rows, lines)
    for r in rows:
        if r.verdict == "extended":
            assert any(r.item in l and "no ruling needed" in l
                       for l in lines), lines


def test_a_start_test_file_dirty_before_the_run_is_read_as_the_gate_reads_it(
        tmp_path):
    loose = SHAPE_START.replace("    assert two == 2\n",
                                "    assert two == 2\n    assert True\n")
    now = loose.replace("def test_two(two):\n",
                        "def test_two(two):\n    return\n")
    place, shot, tree = shape_run(tmp_path, now, loose=loose)
    rows, held = gate_rows(place, shot)
    assert held == ["tests/test_calc.py::test_two"], rows
    lines = summary.rulings(tree.changes(), [], edits=rows)
    same_as_the_gate(lines, rows, held)


def test_a_start_test_file_dirty_before_the_run_and_untouched_is_not_the_runs(
        tmp_path):
    loose = SHAPE_START.replace("    assert two == 2\n",
                                "    assert two == 2\n    assert True\n")
    place, shot, tree = shape_run(tmp_path, loose, loose=loose)
    rows, held = gate_rows(place, shot)
    assert held == [] and rows == [], rows
    [line] = summary.rulings(tree.changes(), [], edits=rows)
    assert " +1 -0" not in line and "0 tests added" not in line, line
    assert line.endswith("no ruling needed"), line
    assert "already modified before the run" in line, line


def test_a_start_test_file_read_by_line_that_gained_lines_names_no_code(
        tmp_path):
    start = "test('adds', () => {\n  expect(add(1, 2)).toBe(3);\n});\n"
    now = start + "test('subs', () => {\n  expect(sub(3, 1)).toBe(2);\n});\n"
    place, shot, tree = shape_run(tmp_path, now, name="calc.test.ts",
                                  start=start)
    rows, held = gate_rows(place, shot)
    [line] = summary.rulings(tree.changes(), [], edits=rows)
    assert line == ("- start test tests/calc.test.ts +3 -0: 3 lines added;"
                    " every line it started with read as it was (test-edits),"
                    " no ruling needed"), line


def test_a_test_file_read_by_line_is_owed_when_a_line_is_rewritten(tmp_path):
    start = "test('adds', () => {\n  expect(add(1, 2)).toBe(3);\n});\n"
    place, shot, tree = shape_run(tmp_path, start.replace("3)", "4)"),
                                  name="calc.test.ts", start=start)
    rows, held = gate_rows(place, shot)
    assert [r.how for r in rows] == ["1 line removed or rewritten"], rows
    lines = summary.rulings(tree.changes(), [], edits=rows)
    same_as_the_gate(lines, rows, held)


def test_a_ruling_naming_the_test_rules_it_and_one_naming_the_file_does_not(
        tmp_path):
    now = SHAPES["a body line"][0]
    place, shot, tree = shape_run(tmp_path, now)
    by_file = decisions.Decision("test_calc.py changes", "the file is fine",
                                 datetime.datetime(2026, 1, 1, 10, 5))
    rows, held = gate_rows(place, shot, [by_file])
    lines = summary.rulings(tree.changes(), [by_file], edits=rows)
    same_as_the_gate(lines, rows, held)
    assert not any("<- ruling" in l for l in lines), lines
    by_name = decisions.Decision("test_two returns early", "the spec says",
                                 datetime.datetime(2026, 1, 1, 10, 6))
    rows, held = gate_rows(place, shot, [by_name])
    assert held == [], rows
    [line] = summary.rulings(tree.changes(), [by_name], edits=rows)
    assert line == ("- start test tests/test_calc.py::test_two <- "
                    "ruling " + summary.stamp(by_name)), line


def test_rows_join_the_git_counts_from_a_place_in_a_subfolder(tmp_path):
    now = SHAPES["a new test only"][0]
    place, shot, tree = shape_run(tmp_path, now, sub="pkg")
    rows, held = gate_rows(place, shot)
    [line] = summary.rulings(tree.changes(), [], edits=rows)
    assert line.startswith("- start test tests/test_calc.py +4 -0: 1 test"
                           " added"), line
    changes = {"tests_changed": [("pkg/tests/test_calc.py", 4, 0)]}
    assert [r.rel for r in rows] == ["pkg/tests/test_calc.py"], rows
    back = [r._replace(path="tests\\test_calc.py",
                       rel="pkg\\tests\\test_calc.py") for r in rows]
    assert summary.rulings(changes, [], edits=back) == [line]
    gone = {"tests_changed": [("other/tests/test_calc.py", 4, 0)]}
    lines = summary.rulings(gone, [], edits=rows)
    assert any("not read by the test-edits check" in l for l in lines), lines


def test_no_start_snapshot_never_says_no_ruling_needed():
    changes = {"tests_changed": [("tests/test_calc.py", 1, 0)]}
    [line] = summary.rulings(changes, [])
    assert "no ruling needed" not in line and "UNRULED" not in line, line
    assert "did not read them at the end" in line, line
    assert summary.rulings({"tests_changed": []}, [], edits=None) == []


def test_a_pyc_under_tests_is_not_a_test_and_the_cause_line_reads_as_prose():
    assert summary.is_test("tests/test_x.py")
    assert not summary.is_test("tests/__pycache__/test_x.cpython-314.pyc")
    assert summary.cause("CAUSE: money.py:19 - rounds down") == \
        "cause: money.py:19 - rounds down"


def test_a_role_sent_back_has_the_did_lines_of_both_passes():
    first = handoff.parse("HANDOFF\nDID:\n- top=N keeps N rows\nEND HANDOFF\n")
    again = handoff.parse("HANDOFF\nDID:\n- a test for top past the end\n"
                          "- top=N keeps N rows\nEND HANDOFF\n")
    passes = [{"role": "worker", "block": first},
              {"role": "reviewer", "block": handoff.parse("")},
              {"role": "worker", "block": again}]
    assert summary.did_of(passes, "worker") == [
        "top=N keeps N rows", "a test for top past the end"]


def test_authority_claimed_with_no_ruling_on_record_is_flagged():
    blocks = [("patcher", handoff.parse(
        "HANDOFF\nDID:\n- changed the assertion, as agreed with the user\n"
        "END HANDOFF\n"))]
    got = summary.authority(blocks, [])
    assert got == ["patcher: \"as agreed\" - changed the assertion, as agreed"
                   " with the user"]
    assert summary.authority(blocks, [object()]) == []


def _doubt(text):
    return [("patcher", handoff.parse(
        "HANDOFF\nDOUBTS:\n- " + text + "\nEND HANDOFF\n"))]


def test_an_open_question_about_a_ruling_is_not_a_claim_of_one():
    for text in ("nobody has ruled on which format wins",
                 "the spec line has not been approved",
                 "no one approved this yet",
                 "the format needs a ruling",
                 "not as agreed with the user"):
        assert summary.authority(_doubt(text), []) == [], text


def test_a_claim_that_a_person_decided_is_flagged_once():
    got = summary.authority(_doubt("the user approved the new format"), [])
    assert got == ["patcher: \"the user approved\" - the user approved the"
                   " new format"]
    got = summary.authority(_doubt("as agreed, amounts stay strings"), [])
    assert got == ["patcher: \"as agreed\" - as agreed, amounts stay strings"]


def test_a_run_in_a_git_checkout_lists_what_changed_from_the_tree(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path / "repo")
    fixed = "def add(a, b):\n    return a + b\n"
    a_fake_flow(tmp_path, monkeypatch, "treed", [("worker", WORKER)],
                extra="workdir: " + place.as_posix() + "\n")
    real = engine.Run.step

    def step(self, name, previous=engine.EMPTY, extra="", task=None):
        (place / "calc.py").write_text(fixed, encoding="utf-8")
        return real(self, name, previous=previous, extra=extra, task=task)

    monkeypatch.setattr(engine.Run, "step", step)
    assert engine.main() == 0
    note = (run_dir(tmp_path) / summary.FILE).read_text(encoding="utf-8")
    assert "calc.py +1 -1 (uncommitted)" in note
    assert "..HEAD: prints nothing" in note


# --- the fanned-out step ---------------------------------------------------


def test_the_blocks_of_a_fanned_out_step_are_merged_onto_its_line():
    a = handoff.parse("HANDOFF\nDID:\n- a\nMUST NOT MISS:\n- r1\nEND HANDOFF\n")
    b = handoff.parse("HANDOFF\nDID:\n- b\nEND HANDOFF\n")
    merged = handoff.merge([a, b])
    assert merged["state"] == "present"
    assert merged["did"] == ["a", "b"]
    assert merged["must_not_miss"] == ["r1"]
    partial = handoff.merge([a, handoff.parse("")])
    assert partial["state"] == "partial" and "1 of 2" in partial["why"]
    assert handoff.merge([handoff.parse(""), handoff.parse("")])["state"] \
        == "missing"


# --- the park section keeps saying what ran and what is left ----------------


def test_the_park_section_says_what_ran_what_is_left_and_how_to_carry_on():
    lines = park.lines("worker.md", "user", [("planner.md", 3),
                                             ("worker.md", 12)],
                       ["reviewer.md"], "agentweft demo --resume demo-1")
    text = "\n".join(lines)
    assert "waiting for    the operator" in text
    assert "stopped after  worker.md" in text
    assert "nothing failed." in text
    assert "  planner.md      3s" in text and "  reviewer.md" in text
    assert lines[-2] == "to carry on"
    assert lines[-1] == "  agentweft demo --resume demo-1"


def stopped_build(stopped, needs, changes=None):
    return summary.build("demo-1", "demo", "t", [summary.a_pass(
        "worker.md", "worker", 1.0, handoff.parse(WORKER), [], False,
        "ok", "")], changes or {"git": False}, [], "", stopped=stopped,
        needs=needs, command="agentweft demo --resume demo-1")


def not_done_of(lines):
    view = lines[:lines.index("## full record")]
    return view[view.index("## not done"):view.index("## product gaps")]


CHANGED = {"git": True, "commits": [], "start": None,
           "files": [("calc.py", 1, 1, "uncommitted"),
                     ("tests/test_calc.py", 4, 0, "untracked")]}


def test_a_park_says_in_a_line_of_its_own_what_is_left_to_run():
    needs = park.ruling("worker.md", "user", [("worker.md", 2)],
                        ["worker.md", "reviewer.md"],
                        "agentweft demo --resume demo-1", "which one?",
                        worked="")
    lines = stopped_build({"cause": stops.PARKED, "why": "which one?",
                           "at": "worker.md"}, needs, CHANGED)
    assert ("- not done: the run stopped at worker.md, which runs again when"
            " carried on; left to run after it: reviewer.md; the 2 files it"
            " changed are not taken as done") in not_done_of(lines)


def test_a_gate_stop_with_nothing_changed_says_so_and_what_is_left():
    needs = park.lines("worker.md", None, [("worker.md", 2)],
                       ["worker.md", "reviewer.md"],
                       "agentweft demo --resume demo-1",
                       why="regex failed", cause=stops.GATE)
    lines = stopped_build({"cause": stops.GATE, "why": "regex failed",
                           "at": "worker.md"}, needs,
                          dict(CHANGED, files=[]))
    assert ("- not done: the run stopped at worker.md, which runs again when"
            " carried on; left to run after it: reviewer.md; nothing in the"
            " tree changed") in not_done_of(lines)


def test_a_stop_at_the_last_step_and_a_declined_one_say_what_is_not_done():
    needs = park.lines("reviewer.md", "user", [("reviewer.md", 2)], [],
                       "agentweft demo --resume demo-1")
    lines = stopped_build({"cause": stops.PARKED, "why": "",
                           "at": "reviewer.md"}, needs)
    assert ("- not done: the run stopped at reviewer.md with no step left"
            " to run after it; what carries it on is under needs the operator") \
        in not_done_of(lines)
    needs = park.refused("worker.md", "TASK.md:3 - no network", [])
    lines = stopped_build({"cause": stops.DECLINED, "why": "TASK.md:3",
                           "at": "worker.md"}, needs)
    assert ("- not done: the work the task asked for; worker.md declined it,"
            " and the run ends on that") in not_done_of(lines)


def test_a_done_run_has_no_not_done_line_and_every_stop_scores_the_point():
    from agentweft.bench import ladder

    done = summary.build("demo-1", "demo", "t", [summary.a_pass(
        "worker.md", "worker", 1.0, handoff.parse(WORKER), [], False, "ok",
        "")], {"git": False}, [], "")
    assert not [l for l in not_done_of(done) if l.startswith("- not done:")]
    needs = park.lines("worker.md", None, [("worker.md", 2)], ["worker.md"],
                       "agentweft demo --resume demo-1", why="boom",
                       cause=stops.EXCEPTION)
    text = "\n".join(stopped_build({"cause": stops.EXCEPTION, "why": "boom",
                                    "at": "worker.md"}, needs))
    point = [p for p in ladder.score(text)["points"]
             if p["point"] == "not_done"][0]
    assert point["got"] == 1, point["line"]


TRIED = ("HANDOFF\nDID:\n- calc.py: add returns a + b\nTRIED:\n"
         "- a fix in the caller - dropped: two callers would need it\n"
         "END HANDOFF\n")


def why_of(lines):
    view = lines[:lines.index("## full record")]
    return view[view.index("## why"):view.index("## not done")]


def decision_of(lines):
    view = lines[:lines.index("## full record")]
    return view[view.index("## the one decision"):view.index("## why")]


def a_stop(cause, command="agentweft demo --resume demo-1"):
    needs = park.lines("worker.md", None, [("worker.md", 2)], ["worker.md"],
                       command, why="it stopped", cause=cause)
    return stopped_build({"cause": cause, "why": "it stopped",
                          "at": "worker.md"}, needs)


def test_a_stop_whose_cause_says_what_to_do_recommends_it():
    capped = decision_of(a_stop(stops.BUDGET, "agentweft demo --resume"
                                " demo-1 --max-calls <n>"))
    assert ("  recommendation: raise the cap and carry on: agentweft demo"
            " --resume demo-1 --max-calls <n>") in capped
    assert ("  recommendation: carry on as it is once the limit resets;"
            " nothing in the run needs changing: agentweft demo --resume"
            " demo-1") in decision_of(a_stop(stops.OUTAGE))
    assert ("  recommendation: carry on as it is; worker.md runs again:"
            " agentweft demo --resume demo-1") in decision_of(
                a_stop(stops.INTERRUPT))


def test_a_stop_whose_fix_depends_on_its_why_recommends_nothing_and_scores():
    from agentweft.bench import ladder

    lines = a_stop(stops.GATE)
    assert not [l for l in decision_of(lines) if "recommendation" in l]
    point = [p for p in ladder.score("\n".join(lines))["points"]
             if p["point"] == "decision"][0]
    assert point["got"] == 1, point["line"]


def test_what_was_tried_and_dropped_sits_in_the_why_and_still_carries():
    lines = summary.build("demo-1", "demo", "t", [summary.a_pass(
        "patcher.md", "patcher", 1.0, handoff.parse(TRIED), [], False, "ok",
        "")] * 2, {"git": False}, [], "",
        found="RULED OUT:\n- reader.py - it never sees the value\n")
    why = why_of(lines)
    assert why[why.index("tried and dropped, and why:") + 1:][:2] == [
        "- patcher: a fix in the caller - dropped: two callers would need it",
        "- investigator.md ruled out: reader.py - it never sees the value"]
    assert ("- tried and dropped: patcher: a fix in the caller - dropped: two"
            " callers would need it") in lines
    from agentweft.bench import ladder

    point = [p for p in ladder.score("\n".join(lines))["points"]
             if p["point"] == "why"][0]
    assert point["got"] == 1, point["line"]


def test_the_journal_line_points_at_the_handoff():
    now = datetime.datetime(2026, 1, 2, 3, 4)
    ok = stops.line(now, "demo", "ok", 4, "demo-1", saved="d-1.md",
                    spend="1 call", handoff="demo-1/handoff.md")
    assert ok.endswith("  demo-1/handoff.md")
    got = stops.read(ok)
    assert (got.run, got.saved, got.spend, got.handoff) == \
        ("demo-1", "d-1.md", "1 call", "demo-1/handoff.md")
    stop = stops.line(now, "demo", stops.status("parked", "w.md"), 4,
                      "demo-1", cause="parked", spend="1 call",
                      why="waiting for user", handoff="demo-1/handoff.md")
    got = stops.read(stop)
    assert (got.cause, got.why, got.handoff) == \
        ("parked", "waiting for user", "demo-1/handoff.md")
    assert stops.read(stops.line(now, "demo", "ok", 4, "demo-1",
                                 saved="d-1.md")).handoff is None


def test_the_taught_block_says_a_read_or_search_call_backs_a_verified_line():
    composed = resolver.fragment("handoff")
    rules = " ".join(composed.split())
    assert ("a VERIFIED line needs a command you ran in this step, or a"
            " Read, Grep or Glob call you made in it,") in rules
    taught = composed.split("VERIFIED:", 1)[1].split("NOT VERIFIED:", 1)[0]
    assert "Read <file>" in taught and 'Grep "<pattern>" <path>' in taught
    assert handoff.by_tool("Read TASK.md", "Read\t/w/place/TASK.md")
    assert handoff.by_tool('Grep "def mul" calc.py', "Grep\tdef mul\tcalc.py")


def held_to(saw, out):
    found = handoff.parse("\n".join([
        "HANDOFF", "VERIFIED:", "- the build is clean", "  cmd: make check",
        "  saw: " + saw, "END HANDOFF"]))
    return handoff.back(found, [("make check", out)])["verified"][0]


@pytest.mark.parametrize("saw", ['""', "''", '" "'])
def test_an_empty_quote_backs_only_a_command_that_printed_nothing(saw):
    item = held_to(saw, "main.c:4: warning: unused variable\n")
    assert (item["backed"], item["why"]) == (
        "ran", "nothing of its output quoted")
    for silent in ("", "\n", "(Bash completed with no output)"):
        assert held_to(saw, silent)["backed"] == "backed", silent


@pytest.mark.parametrize("none", [
    "(none)", "- (none)", "- [none]", "nothing.", "N/A.", '- "none"',
    "- None!", chr(0x2014), "- " + chr(0x2013)])
def test_a_section_that_says_none_in_brackets_or_a_dash_is_empty(none):
    found = handoff.parse("\n".join([
        "HANDOFF", "DID:", "- a", "DOUBTS:" + (
            " " + none if none[:2] != "- " else "\n" + none),
        "QUESTION: " + none.removeprefix("- "), "END HANDOFF"]))
    assert (found["did"], found["doubts"], found["questions"]) == (
        ["a"], [], [])


@pytest.mark.parametrize("said", [
    "none of the callers passes a list", "nothing checks the port",
    "(none of them is tested)", "a.py:3 returns None"])
def test_a_doubt_that_opens_with_none_is_a_doubt(said):
    found = handoff.parse("HANDOFF\nDOUBTS:\n- " + said + "\nEND HANDOFF")
    assert found["doubts"] == [said]


def test_a_number_past_any_line_in_an_answer_cites_no_line():
    many = "1" * 5000
    found = handoff.parse("\n".join([
        "HANDOFF", "DOUBTS:", "- calc.py:" + many + " and calc.py:4 differ",
        "- calc.py:7-" + many + " is long", "ANSWERS: worker.d" + many
        + " by calc.py:4", "END HANDOFF"]))
    assert handoff.cites(found) == [("calc.py", 4, 4)]
    assert handoff.answers(found) == (
        [], ["worker.d" + many + " by calc.py:4"])


@pytest.mark.parametrize("saw, out, backed", [
    ("0 failed", "10 failed, 3 passed", "unbacked"),
    ("3 passed", "13 passed", "unbacked"),
    ("exit code 1", "exit code 127", "unbacked"),
    ("3 passed", "13 passed, then 3 passed", "backed"),
    ("failed", "10 failed", "backed"),
    ("0.5s", "10 passed in 0.5s", "backed"),
    ("passed in 0", "passed in 0.5s", "backed"),
    ("5 passed in 1", "5 passed in 12s", "unbacked"),
    ("HEAD is now at 1a2b3", "HEAD is now at 1a2b34d", "backed"),
    ("HEAD is now at 1234", "HEAD is now at 12345ab", "backed"),
    ("wrote part1", "wrote part12", "backed")])
def test_an_excerpt_never_starts_or_ends_inside_a_number_of_the_output(
        saw, out, backed):
    assert held_to(saw, out)["backed"] == backed


@pytest.mark.parametrize("command, span", [
    ("head -n5 a.py", "1-5"), ("head --lines 5 a.py", "1-5"),
    ("head -n 5 a.py", "1-5"), ("head a.py", "1-10"),
    ("head -n -5 a.py", "all but the last 5"), ("tail -n +5 a.py", "5-"),
    ("tail -n+5 a.py", "5-"), ("tail --lines=+5 a.py", "5-"),
    ("tail -n3 a.py", "last 3"), ("tail -3 a.py", "last 3"),
    ("head -c 100 a.py", "some bytes"),
    ("tail --bytes=100 a.py", "some bytes")])
def test_what_head_and_tail_printed_is_said_as_they_counted_it(
        tmp_path, monkeypatch, command, span):
    folder = tmp_path / "projects" / "p"
    folder.mkdir(parents=True)
    (folder / "s-1.jsonl").write_text(json.dumps({"message": {"content": [
        {"type": "tool_use", "id": "t1", "name": "Bash",
         "input": {"command": command}}]}}) + "\n", encoding="utf-8")
    monkeypatch.setattr(handoff, "PROJECTS", tmp_path / "projects")
    assert handoff.reads("s-1", tmp_path) == [("a.py", span)]

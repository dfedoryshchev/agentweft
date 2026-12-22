"""the labelled lines of an answer, read one way: outside fences, not quoted,
whatever their case, bullet or bold."""
import itertools
import sys
import time

import pytest

sys.path.insert(0, ".")
from agentweft.runner import handoff, verbs


def test_a_needs_line_is_read_and_the_first_one_wins():
    v = verbs.parse("TEST: t.py\nNEEDS: which is right?\nNEEDS: a second\n")
    assert v.needs == "which is right?"
    assert bool(v)


def test_a_needs_inside_a_code_fence_is_text_not_a_verb():
    text = ("TEST: t.py\n\n```python\ndef test_x():\n"
            "    assert out == 'NEEDS: x'\n```\n")
    assert verbs.parse(text).needs is None
    assert not verbs.parse(text)


def test_a_quoted_needs_from_the_task_is_not_honoured():
    assert verbs.parse("> NEEDS: the pasted report said this\n").needs is None


def test_lower_case_bulleted_and_bold_keys_are_honoured():
    assert verbs.parse("needs: which is right?\n").needs == "which is right?"
    assert verbs.parse("- NEEDS: which?\n").needs == "which?"
    assert verbs.parse("**REFUSED:** TASK.md:12 says no\n").refused \
        == "TASK.md:12 says no"


def test_list_verbs_gather_their_own_line_and_the_bullets_under_them():
    v = verbs.parse("NEEDS: keep or change?\nCITES:\n- TASK.md:158 - strings\n"
                    "- tests/test_export.py:13\nOPTIONS:\n- A: keep\n- B: change\n"
                    "\nprose ends the list\n- not an option\n")
    assert v.cites == ["TASK.md:158 - strings", "tests/test_export.py:13"]
    assert v.options == ["A: keep", "B: change"]


def test_assumed_and_changed_under_and_intent_are_read():
    v = verbs.parse("INTENT: override\nINTENT QUOTE: \"change X to Y\"\n"
                    "INTENT SCOPE: the json export\nASSUMED: ints | why: x"
                    " | if wrong: y\nCHANGED UNDER: 2026-10-12 12:30\n")
    assert (v.intent, v.intent_quote) == ("override", "change X to Y")
    assert v.intent_scope == ["the json export"]
    assert v.assumed == ["ints | why: x | if wrong: y"]
    assert v.changed_under == ["2026-10-12 12:30"]


def test_the_handoff_block_is_read_on_the_same_visible_lines():
    fenced = "```\nHANDOFF\nDID:\n- in a fence\nEND HANDOFF\n```\n"
    assert handoff.parse(fenced)["state"] == "missing"
    quoted = "> HANDOFF\n> DID:\n> - quoted\n> END HANDOFF\n"
    assert handoff.parse(quoted)["state"] == "missing"


def test_key_of_normalises_the_name_and_strips_the_decoration():
    assert verbs.key_of("- **Must-not-miss:** spec:1") == \
        ("MUST NOT MISS", "spec:1", True, False)
    assert verbs.key_of("DID:") == ("DID", "", False, True)
    assert verbs.key_of("calc.py: add returns a + b") is None
    assert verbs.key_of("just prose") is None


@pytest.mark.parametrize("line, rest", [
    ("DID: added a test for __eq__", "added a test for __eq__"),
    ("DID: `a` became `b`", "`a` became `b`"),
    ("NEEDS: which: `a`, `b` or `c`", "which: `a`, `b` or `c`"),
    ("NEEDS: is a*b right?*", "is a*b right?*"),
    ("DID: **all of it**", "all of it"),
    ("RECOMMEND: `0`", "0"),
    ("READ: **`spec.md`**", "spec.md"),
    ("DID: **a * b**", "a * b"),
    ("**NEEDS: none**", "none"),
    ("- **DECIDED: keep**", "keep"),
    ("## **NEEDS: none**", "none"),
    ("***NEEDS: none***", "none"),
    ("**`NEEDS: none`**", "none"),
    ("`NEEDS: none`", "none"),
    ("__DID: added __init____", "added __init__"),
    ("**FIX: rename `a` to `b`**", "rename `a` to `b`"),
    ("**NEEDS: which: `a`, `b` or `c`**", "which: `a`, `b` or `c`"),
    ("**DID**: made it **bold**", "made it **bold**"),
    ("**DID:** made it **bold**", "made it **bold**"),
    ("`DID`: `a` became `b`", "`a` became `b`"),
])
def test_key_of_takes_off_only_decoration_that_wraps_the_whole_rest(line,
                                                                    rest):
    assert verbs.key_of(line)[1] == rest


@pytest.mark.parametrize("line, rest", [
    ("**`NEEDS`: none**", "none"),
    ("***NEEDS:** none*", "none"),
    ("***NEEDS:* none**", "none"),
    ("**NEEDS:** `none`", "none"),
    ("**NEEDS:**none**", "none"),
    ("**NEEDS:****none**", "none"),
    ("- - **NEEDS: none**", "none"),
    ("**NEEDS: none", "none"),
    ("**NEEDS:** is a*b right?*", "is a*b right?*"),
    ("**NEEDS:** matches src/**", "matches src/**"),
    ("**NEEDS:**", ""),
    ("NEEDS: **", ""),
    ("**INTENT SCOPE**: src/a**", "src/a**"),
    ("*INTENT SCOPE*: src/a*", "src/a*"),
    ("*CHANGED UNDER*: tests/test_*", "tests/test_*"),
    ("_CITES_: src/name_", "src/name_"),
    ("__NEEDS__: a__", "a__"),
    ("**NEEDS:** src/a**", "src/a**"),
    ("**NEEDS**: **a** and src/b**", "**a** and src/b**"),
])
def test_a_mark_that_opens_before_the_key_closes_once(line, rest):
    assert verbs.key_of(line)[1] == rest


MARKS = ["", "*", "**", "***", "_", "__", "`", "**`", "*`", "**_", "_**"]
PLAIN = ["none", "which one?"]
MARKED = ["`a` became `b`", "is a*b right?", "made it **bold**",
          "which: `a`, `b` or `c`", "matches src/**",
          "src/*.py and __init__.py", "a_b"]
ENDS_MARKED = ["src/a**", "tests/test_*", "src/name_", "a__", "why?*"]


def nestings():
    """-> (the line, the plain line) for each way the three marks can sit
    around the key, the value and the line: the key's closed before the colon,
    after it, and with a space before the line's close. a value with marks of
    its own takes none around it, and a line in code none inside; one that
    ends on a mark of its own comes after a key closed by itself."""
    for key, said in itertools.product(MARKS, ENDS_MARKED):
        for head in ("", "- ", "- - ", "## "):
            plain = "NEEDS: " + said
            yield head + key + "NEEDS" + key[::-1] + ": " + said, plain
            yield head + key + "NEEDS:" + key[::-1] + " " + said, plain
    for line, key, value in itertools.product(MARKS, repeat=3):
        for said in PLAIN if value else PLAIN + MARKED:
            if "`" in line and "`" in key + value + said:
                continue
            words = value + said + value[::-1]
            for head in ("", "- ", "- - ", "## "):
                front = head + line + key
                plain = "NEEDS: " + said
                yield (front + "NEEDS" + key[::-1] + ": " + words
                       + line[::-1]), plain
                if key:
                    yield (front + "NEEDS:" + key[::-1] + " " + words
                           + line[::-1]), plain
                    yield (front + "NEEDS:" + key[::-1] + " " + words + " "
                           + line[::-1]), plain


def test_every_nesting_of_the_marks_reads_as_the_plain_line():
    wrong = [(line, verbs.key_of(line)) for line, plain in nestings()
             if verbs.key_of(line)[:2] != verbs.key_of(plain)[:2]]
    assert not wrong, (len(wrong), wrong[:20])


def test_a_long_run_of_marks_is_read_in_the_time_of_its_length():
    before = time.perf_counter()
    for line in ("**NEEDS: " + "*a" * 20000, "*" * 20000 + "NEEDS: a",
                 "NEEDS: " + "* " * 20000, "**NEEDS: " + "a* " * 20000):
        verbs.key_of(line)
    assert time.perf_counter() - before < 10


@pytest.mark.parametrize("mark", ["**", "`", "__", "*"])
def test_a_line_marked_whole_reads_as_the_plain_one(mark):
    from agentweft.runner import acceptance, asking, lead, wouldpass, wrongtest

    def lines(*said):
        return "\n".join(mark + s + mark for s in said)

    def alike(read, *said):
        plain = read("\n".join(said))
        assert plain
        assert read(lines(*said)) == plain

    assert wouldpass.read(lines("WOULD PASS: none")) is None
    alike(wouldpass.read, "WOULD PASS: it adds one", "CATCH: a list of two")
    alike(wrongtest.claims, "WRONG TEST: tests/a.py::test_x", "why: it is 3",
          'spec: S.md:3 "it is 3"')
    alike(lead.read, "DECIDED: keep", "why: S.md:3")
    alike(lambda t: lead.each(t, (1, 2)), "DECIDED 1: keep", "why: S.md:3",
          "ESCALATE 2: the spec is silent")
    alike(lead.finding_answers, "FIX 1: S.md:3 for the old path",
          'STALE 2: S.md:4 "one" -> "two"')
    alike(lambda t: asking.lead_fixes(t, (1,)), "FIX 1: S.md:3 for the path")
    alike(lambda t: asking.lead_stales(t, (2,)),
          'STALE 2: S.md:4 "one" -> "two"')
    alike(acceptance.claims, 'ITEM: "it reads a list"')


def test_a_numbered_answer_with_a_bold_key_reads_as_the_plain_one():
    from agentweft.runner import acceptance, asking, lead

    assert lead.each("**DECIDED 1:** keep\nwhy: S.md:3", (1,))[0] == {
        1: ("keep", "S.md:3")}
    assert asking.lead_fixes("**FIX 1:** S.md:3 for it", (1,)) == {
        1: ("S.md:3 for it", [])}
    assert asking.lead_stales('**STALE 2:** S.md:4 "one" -> "two"', (2,)) == {
        2: ("S.md", 4, "one", "two")}
    assert acceptance.claims('**ITEM:** "it reads a list"') == [
        ("it reads a list", None)]


def test_a_needs_ending_in_a_code_span_offers_it_whole():
    from agentweft.runner import question

    v = verbs.parse("NEEDS: which: `a`, `b` or `c`")
    assert question.offered(v.needs) == ["a", "b", "c"]


def test_the_close_of_a_bold_key_is_no_part_of_its_words():
    assert verbs.key_of("**NEEDS:**which?")[1] == "which?"
    assert verbs.key_of("- `CITES:` `a.py:3`")[1] == "a.py:3"

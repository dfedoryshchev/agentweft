"""properties over the readers of a step's own text output: the HANDOFF
block, the QUESTION / NEEDS / OPTIONS lines, the FIX answer and the marks. a
step's text comes from a model, so no reader may raise on any text, and the
same text reads the same."""
import os
from types import SimpleNamespace

from hypothesis import HealthCheck, given, settings, strategies as st

from agentweft.runner import (asking, front, handoff, question, ruling,
                              summary, verbs)

EXAMPLES = int(os.environ.get("AGENTWEFT_FUZZ_EXAMPLES", "2000"))
FUZZ = settings(max_examples=EXAMPLES, deadline=None, database=None,
                suppress_health_check=list(HealthCheck))

# the words the readers key on, so random lines hit their branches
KEYWORDS = [
    "HANDOFF", "END HANDOFF", "**HANDOFF**", "## HANDOFF", "`END HANDOFF`",
    "DID:", "BECAUSE:", "VERIFIED:", "NOT VERIFIED:", "ASSUMED:", "DOUBTS:",
    "ADJACENT:", "MUST NOT MISS:", "TRIED:", "READ:", "QUESTION:",
    "RECOMMEND:", "SIZE:", "SETTLED BY:", "SPLIT:", "CONSULT:", "OPTIONS:",
    "NEEDS:", "CITES:", "REFUSED:", "CONFLICT:", "INTENT:", "INTENT QUOTE:",
    "- cmd:", "  saw:", "why:", "if wrong:", "from:", "led to:", "fixed:",
    "test:", "none", "None", "n/a", "-", "```", "~~~", "> ", "- ", "* ",
    "FIX 1:", "FIX 2:", "DECIDED 1:", "STALE 1: a.md:3 \"x\" y",
    "spec: breaks", "spec: contradicts", "- behaviour: fix: spec.md:4 for p",
    "spec.md:3", "src/a.py:10-12", "either", "or", "options are", "one of",
    "Options:", "the choices are", ",", ":", ";", "?", ".", "...", "(a)",
    "(b)", "(c)", "(1)", "(2)", "`0`", "\"x\"", "such as ValueError",
    "raising", "a", "the", "\r", "\t", "\x00", "\ud800", "\u2028", "\u2026",
    "\ufeff", "NEEDS: 1.", "NEEDS: 2.",
]

line = st.lists(st.one_of(st.sampled_from(KEYWORDS),
                          st.text(max_size=12)), max_size=6).map(" ".join)
lines = st.lists(line, max_size=25)
soup = st.one_of(st.text(), lines.map("\n".join), lines.map("\r\n".join))


def deep(n, opener, closer):
    return opener * n + "x" + closer * n


def big_texts():
    one_mb = "HANDOFF\nDID: x\n" + ("- a, b or c?\n" * 80000) + "END HANDOFF"
    return [
        one_mb,
        deep(1000, "(", ")"), deep(1000, "[", "]"), deep(1000, "\"", "\""),
        deep(1000, "`", "`"), deep(1000, "'", "'"),
        "Options are " + ", ".join(["x"] * 20000) + " or y?",
        "either " + " or ".join(["a"] * 20000),
        "(a) " + " ".join("(%s) x" % c for c in "bcdefgh") * 3000,
        "\n".join(["HANDOFF"] * 5000 + ["END HANDOFF"] * 5000),
        "\n".join(["```"] * 5001),
        "QUESTION: " + "?" * 100000,
        "\x00" * 100000,
    ]


def reads_alike(fn, text):
    first = fn(text)
    assert fn(text) == first
    return first


def run_of(lead=None):
    return SimpleNamespace(led={}, kept=None, lead=lead, workdir=".",
                           start=None)


def out_of(text):
    return SimpleNamespace(block=handoff.parse(text), meta={},
                           output=text)


TEXT_READERS = [
    ("verbs.visible", verbs.visible),
    ("verbs.parse", lambda t: [getattr(verbs.parse(t), k)
                               for k in verbs.Verbs.__slots__]),
    ("verbs.every_needs", lambda t: [v.needs for v in verbs.every_needs(t)]),
    ("handoff.parse", handoff.parse),
    ("handoff.bounds", lambda t: handoff.bounds(verbs.visible(t))),
    ("handoff.without", handoff.without),
    ("handoff.without_because", handoff.without_because),
    ("handoff.cites", lambda t: handoff.cites(handoff.parse(t))),
    ("question.offered_said", question.offered_said),
    ("question.lettered", question.lettered),
    ("question.listed", lambda t: question.listed(t, False)),
    ("question.listed either", lambda t: question.listed(t, True)),
    ("question.said_by", lambda t: question.said_by(t.split(" ")[0], t)),
    ("question.inline", question.inline),
    ("question.cites_of", question.cites_of),
    ("question.recommended_of", lambda t: question.recommended_of(
        t, [question.OVERRIDE, question.REQUEST, question.YOU_DECIDE])),
    ("question.recommended_in", lambda t: question.recommended_in(
        question.offered_said(t), t)),
    ("asking.block_question", lambda t: asking.block_question(
        run_of(), out_of(t))),
    ("asking.lead_questions", lambda t: asking.lead_questions(
        run_of("lead"), "lead", out_of(t))),
    ("asking.own_options", lambda t: asking.own_options(
        out_of(t), "NEEDS: " + ruling.flat(t))),
    ("asking.lead_fixes", lambda t: asking.lead_fixes(t, range(0, 10))),
    ("asking.answered_marks", lambda t: asking.answered_marks(
        [t.split("\n")])),
    ("asking.unread_asking", asking.unread_asking),
    ("asking.splits_beside", asking.splits_beside),
    ("asking.parts_of", asking.parts_of),
    ("asking.plan_lines", lambda t: asking.plan_lines(verbs.visible(t))),
    ("front.is_question", front.is_question),
    ("summary._needs_of", summary._needs_of),
    ("summary.past_marked", lambda t: summary.past_marked(
        t, {"spec.md": 3, "src/a.py": 11})),
    ("ruling.question_of", lambda t: ruling.question_of(verbs.parse(t), 2)
     if verbs.parse(t).needs is not None else None),
    ("ruling.question_ids", lambda t: ruling.question_ids(
        t, ["tests/test_a.py"])),
    ("ruling.marks", ruling.marks),
    ("ruling.broken", ruling.broken),
    ("ruling.fix_planned", lambda t: ruling.fix_planned(t, "spec.md:4")),
    ("ruling.mark_lines", ruling.mark_lines),
]


def every_reader(text):
    for name, fn in TEXT_READERS:
        try:
            reads_alike(fn, text)
        except AssertionError:
            raise AssertionError(name + " read the same text two ways")
        except Exception as e:
            raise AssertionError(name + " raised " + repr(e)) from e


@FUZZ
@given(soup)
def test_no_reader_raises_and_each_reads_alike(text):
    every_reader(text)


def test_no_reader_raises_on_huge_or_deep_text():
    for text in big_texts():
        every_reader(text)


# a well-formed block, built from the contract, reads back as it was built
item = st.text(alphabet=st.characters(
    whitelist_categories=("L", "N"), whitelist_characters=" .,()=_/"),
    min_size=1, max_size=30).map(lambda s: " ".join(s.split())).filter(
    lambda s: s and s.lower() not in handoff.NONE_WORDS
    and verbs.key_of(s) is None and not s.startswith(("(", "-"))
    and s.strip("*`_ ") and verbs.key_of("DID: " + s)[1] == s
    # "- HANDOFF" opens a block of its own, as a decorated heading may
    and not handoff.OPEN.match("- " + s) and not handoff.CLOSE.match("- " + s))
SAFE_SECTIONS = ["did", "doubts", "tried", "read", "must_not_miss"]


@st.composite
def blocks(draw):
    keys = draw(st.lists(st.sampled_from(SAFE_SECTIONS), min_size=1,
                         unique=True))
    want = {}
    out = ["HANDOFF"]
    for key in keys:
        head = [h for h, k in handoff.SECTIONS if k == key][0]
        items = draw(st.lists(item, min_size=1, max_size=4))
        want[key] = items
        out.append(head + ":")
        out.extend("- " + i for i in items)
    qs = draw(st.lists(st.tuples(item, st.lists(item, max_size=3)),
                       max_size=3))
    for q, options in qs:
        out.append("QUESTION: " + q)
        if options:
            out.append("OPTIONS:")
            out.extend("- " + o for o in options)
    out.append("END HANDOFF")
    return "\n".join(out), want, qs


@FUZZ
@given(blocks(), soup, soup)
def test_a_well_formed_block_reads_back_as_built(built, before, after):
    text, want, qs = built
    got = handoff.parse(text)
    assert got["state"] == handoff.PRESENT, got
    for key, items in want.items():
        assert got[key] == items, (key, got[key], items)
    assert [q["question"] for q in got["questions"]] == [q for q, _ in qs]
    assert [q.get("options", []) for q in got["questions"]] == \
        [o for _, o in qs]


@FUZZ
@given(blocks(), lines.map("\n".join))
def test_text_before_a_block_never_changes_what_it_says(built, before):
    text, _, _ = built
    # an unclosed fence before the block hides it, as the contract says
    if any(verbs.FENCE.match(l) for l in before.split("\n")):
        return
    alone = handoff.parse(text)
    got = handoff.parse(before + "\n" + text)
    assert got == alone, (before, got, alone)


@FUZZ
@given(blocks())
def test_a_block_in_a_fence_or_a_quote_is_not_the_step_s(built):
    text, _, _ = built
    fenced = "```\n" + text + "\n```"
    quoted = "\n".join("> " + l for l in text.split("\n"))
    assert handoff.parse(fenced)["state"] == handoff.MISSING
    assert handoff.parse(quoted)["state"] == handoff.MISSING
    assert handoff.without(fenced) == fenced


@FUZZ
@given(blocks())
def test_a_block_question_comes_back_as_its_needs_line(built):
    text, _, qs = built
    out = out_of(text)
    said = asking.block_question(run_of(), out)
    left = []
    for q, options in qs:
        flat = ruling.flat(q)
        if flat and not ruling.says_none(flat) and \
                flat not in [x for x, _ in left]:
            left.append((flat, options))
    if not left:
        assert said == ""
        return
    asks = verbs.every_needs(said)
    assert len(asks) == len(left), (said, left)
    for v, (q, options) in zip(asks, left):
        want = (str(left.index((q, options)) + 1) + ". " + q) \
            if len(left) > 1 else q
        assert v.needs == want, (v.needs, want)
        assert v.options == [ruling.flat(o) for o in options], said
    for q, options in left:
        assert asking.own_options(out, "NEEDS: " + q) == (
            (["OPTIONS:"] + ["- " + ruling.flat(o) for o in options])
            if options else [])


# a question's words: prose that names no list reads no answers
plain = st.lists(st.sampled_from(
    ["the", "parser", "printer", "should", "change", "first", "test",
     "fails", "which", "file", "is", "wrong", "here", "why", "does", "it"]),
    min_size=1, max_size=12).map(" ".join)


@FUZZ
@given(plain, st.sampled_from(["?", ".", ""]))
def test_prose_with_no_list_cue_reads_no_answers(words, end):
    assert question.offered(words + end) == []


@FUZZ
@given(st.lists(st.sampled_from(["red", "blue", "green", "big", "small",
                                 "zero", "none at all", "raise it"]),
                min_size=2, max_size=4, unique=True),
       st.sampled_from(["Options are ", "The options are: ", "One of: ",
                        "Pick one of "]),
       plain)
def test_a_listed_answer_set_reads_back(answers, cue, after):
    text = cue + ", ".join(answers[:-1]) + " or " + answers[-1] + ". " \
        + after + "?"
    assert question.offered(text) == answers, text


@FUZZ
@given(blocks())
def test_question_of_round_trips_through_verbs(built):
    text, _, qs = built
    for q, options in qs:
        said = "NEEDS: " + ruling.flat(q) + "\nOPTIONS:\n" + "\n".join(
            "- " + o for o in options)
        v = verbs.parse(said)
        again = verbs.parse(ruling.question_of(v))
        assert again.needs == v.needs and again.options == v.options


marks_of = st.lists(st.tuples(
    st.sampled_from(["spec.md", "docs/spec.md", "a.b/c.md"]),
    st.integers(1, 9999)), min_size=1, max_size=3)


@FUZZ
@given(marks_of, st.sampled_from(["breaks", "contradicts"]))
def test_a_mark_reads_back_every_line_it_cites(cited, kind):
    mark = "spec: " + kind + " " + ", ".join(f + ":" + str(n)
                                             for f, n in cited)
    assert ruling.mark_lines(mark) == set((kind, f, n) for f, n in cited)


@FUZZ
@given(st.integers(1, 50), marks_of, plain)
def test_a_fix_answer_reads_its_marks_back(n, cited, words):
    marks = ["spec: breaks " + f + ":" + str(k) for f, k in cited]
    text = "FIX " + str(n) + ": " + words + "\n" + "\n".join(marks)
    got = asking.lead_fixes(text, [n])
    assert got == {n: (words, marks)}, got

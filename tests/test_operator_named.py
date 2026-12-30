"""the human who answers a run that waits is named "the operator" in every
line the runner prints, records or teaches a step, and hands a question
back with `you decide`.

a park is headed `needs the operator` (its section and its outcome word),
and an older record headed `needs you` is still read. the section `assumed -
tell me if wrong` stays. a line that speaks to the step itself as "you" is
not a name for the operator.
"""
import ast
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.orchestrate import park
from agentweft.runner import ruling

ROOT = Path(__file__).resolve().parent.parent
OTHER_NAMES = re.compile(r"\b(the person|a person|person's|yours|for you|"
                         r"your ruling|your hand-back)\b", re.I)
# a taught line may give the step its own work as "yours"; it may not name
# the operator another way or teach the old hand-back word
TAUGHT_NAMES = re.compile(r"\b(the person|a person|person's|your ruling|"
                          r"your hand-back|starts yours|yours to overrule|"
                          r"yours to stage|yours to review)\b|`yours", re.I)
TAUGHT = (["agentweft/fragments", "agentweft/roles/library",
           "agentweft/skills", "flows", "docs"])
# the operator's own things, which a printed line names as the operator's: a
# line speaking to a step about its own answer or brief is not one of these
OPERATORS_THINGS = re.compile(
    r"\byour (connectors|agentweft folder|user config|environment|file|"
    r"installed|tree|project|shell|settings|organisation)\b|"
    r"\b(connectors|table) of your own\b", re.I)
# pages written to the operator, where no line says "your"
OPERATOR_PAGES = ("docs/providers.md", "docs/quickstart.md", ".env.example",
                  "agentweft/providers/tiers.yaml")
# the cli's own settings schema, quoted word for word
QUOTED = ("When off, your session will pause",)
# the old hand-back word, still read so answers already given replay
ALLOWED = {("agentweft/runner/ruling.py", "yours")}
# a model's words the no-recommendation rule reads; a reader of release
# notes; the author of the tool
NOT_THE_OPERATOR = ("The person names a date", "a person would read",
                    "one person's tool")


def docstrings(tree):
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef,
                             ast.AsyncFunctionDef, ast.ClassDef)) \
                and node.body and isinstance(node.body[0], ast.Expr) \
                and isinstance(node.body[0].value, ast.Constant) \
                and isinstance(node.body[0].value.value, str):
            out.add(id(node.body[0].value))
    return out


def printed():
    for path in sorted((ROOT / "agentweft").rglob("*.py")):
        name = path.relative_to(ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        skip = docstrings(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                    and id(node) not in skip \
                    and (name, node.value) not in ALLOWED:
                yield name + ":" + str(node.lineno), node.value


def taught():
    paths = [ROOT / "README.md"]
    for top in TAUGHT:
        paths += sorted(p for p in (ROOT / top).rglob("*")
                        if p.suffix in (".md", ".yaml") and p.is_file())
    for path in paths:
        for n, line in enumerate(
                path.read_text(encoding="utf-8").split("\n"), 1):
            yield path.relative_to(ROOT).as_posix() + ":" + str(n), line


def test_no_printed_or_taught_line_names_the_operator_another_way():
    found = [where + ": " + text[:120] for where, text in printed()
             if OTHER_NAMES.search(text)]
    found += [where + ": " + text[:120] for where, text in taught()
              if TAUGHT_NAMES.search(text) and not any(
                  words in text for words in NOT_THE_OPERATOR)]
    assert found == [], "\n".join(found)


def test_no_printed_line_names_the_operator_s_things_as_yours():
    found = [where + ": " + text[:120] for where, text in printed()
             if OPERATORS_THINGS.search(text)]
    assert found == [], "\n".join(found)


def test_no_page_written_to_the_operator_says_your():
    found = []
    for page in OPERATOR_PAGES:
        for n, line in enumerate(
                (ROOT / page).read_text(encoding="utf-8").split("\n"), 1):
            if re.search(r"\byours?\b", line, re.I) and not any(
                    words in line for words in QUOTED):
                found.append(page + ":" + str(n) + ": " + line[:120])
    assert found == [], "\n".join(found)


# pages written to their reader, who is the one choosing what the page
# teaches, so "your" there names that reader's own flow or run and never the
# operator a run hands its questions to; each carries why
READER_PAGES = {
    "README.md": "the front page speaks to a reader trying agentweft on a"
                 " project of their own",
    "docs/writing-a-flow.md": "written to a flow's author, about the flow"
                              " they write",
    "docs/journal.md": "written to a reader of a run's journal, about the"
                       " run they started",
    "docs/gates.md": "written to a flow's author choosing the flow's gates",
    "docs/orchestrate.md": "written to a reader driving the orchestrator on"
                           " their own project",
    "docs/guardrails.md": "written to a reader setting a run's guardrails",
}


def pages():
    return [ROOT / "README.md"] + sorted((ROOT / "docs").glob("*.md"))


def test_every_page_that_says_your_is_a_page_written_to_its_reader():
    saying = set()
    for path in pages():
        page = path.relative_to(ROOT).as_posix()
        if any(re.search(r"\byours?\b", line, re.I) and not any(
                words in line for words in QUOTED)
                for line in path.read_text(encoding="utf-8").split("\n")):
            saying.add(page)
    assert saying - set(READER_PAGES) == set(), (
        "these pages say your and are not listed as written to their"
        " reader: " + ", ".join(sorted(saying - set(READER_PAGES))))
    assert set(READER_PAGES) - saying == set(), (
        "these no longer say your; take them off READER_PAGES: "
        + ", ".join(sorted(set(READER_PAGES) - saying)))
    assert not set(READER_PAGES) & set(OPERATOR_PAGES)


YOUR = re.compile(r"\byours?\b", re.I)
# the product's strings that say "your" to a step, the lead or a model's own
# words, never to the operator: (file, a piece of the string) -> that reader
SAID_TO_ANOTHER = {
    ("agentweft/evals/recording.py", "your last answer failed a gate"):
        "the runner's note to the step a gate sent back",
    ("agentweft/guardrails/factsread.py", "that your brief did not hand"):
        "facts handed to the step that opened the file",
    ("agentweft/guardrails/police.py", r"your\s+"):
        "a pattern for injected text, not words anyone is told",
    ("agentweft/guardrails/secretline.py", "|here|your)"):
        "a pattern for a value to fill in, not words anyone is told",
    ("agentweft/guardrails/shellwrite.py", "in your handoff block"):
        "a refusal sent back to the step's tool call",
    ("agentweft/guardrails/shellwrite.py", "needs in your answer."):
        "a refusal sent back to the step's tool call",
    ("agentweft/runner/asking.py", "the recommendations of your"):
        "the lead's prompt on a hand-back",
    ("agentweft/runner/asking.py", "your why is added to the request"):
        "the lead's prompt on a hand-back",
    ("agentweft/runner/asking.py", "your pick is recorded"):
        "the asking step's prompt, the answers it may give",
    ("agentweft/runner/brief.py", "to steer your"):
        "the tester's brief",
    ("agentweft/runner/consult.py", "about your question"):
        "the consulting step's prompt",
    ("agentweft/runner/errors.py", "hit your limit"):
        "a provider's own words the runner matches",
    ("agentweft/runner/fanout.py", "your task, only this one"):
        "a fanned step's brief",
    ("agentweft/runner/gating.py", "your last answer failed a gate"):
        "the runner's note to the step a gate sent back",
    ("agentweft/runner/lead.py", "your last answer left questions"):
        "the lead's prompt on its one more go",
    ("agentweft/runner/goal.py", "part of your work"):
        "a step's goal line",
    ("agentweft/runner/lead.py", "SINCE YOUR PAGE"):
        "the lead's prompt",
    ("agentweft/runner/lead.py", "puts it back, your words"):
        "the lead's prompt",
    ("agentweft/runner/prompts.py", "carries on your own session"):
        "a step carried on in its own session",
    ("agentweft/runner/question.py", "|my|your)"):
        "a pattern of determiners, not words anyone is told",
    ("agentweft/runner/ruling.py", "each QUESTION your plan asked"):
        "the planner's prompt on a hand-back",
    ("agentweft/runner/run.py", "outside your part"):
        "a fanned step's brief",
    ("agentweft/runner/wouldpass.py", "your last go added no case"):
        "the tester's prompt",
}
# whole strings: the old hand-back word, still read so answers already given
# replay, and a determiner in a word list
SAID_WHOLE = {("agentweft/runner/ruling.py", "yours"),
              ("agentweft/runner/ruling.py", "your")}
# product files read by a step or the supervisor session, never shown to the
# operator as written, each with that reader
READ_BY_ANOTHER = {
    "agentweft/fragments/*": "taught to a step",
    "agentweft/roles/library/*": "a role's prompt, read by its step",
    "agentweft/skills/*": "a skill a step loads",
    "agentweft/integrations/claude-code/skills/*":
        "the supervisor session's skill, which speaks of the operator",
    "agentweft/conformance/fixtures/*": "a provider's recorded words",
    "agentweft/orchestrate/agents/*": "a seat's prompt, read by its agent",
    "agentweft/orchestrate/lead.md": "the lead's prompt",
    "flows/*.md": "a flow's step prompts and instructions",
}
TEXT = (".md", ".yaml", ".yml", ".json", ".txt", ".toml")


def strings_saying_your():
    for path in sorted((ROOT / "agentweft").rglob("*.py")):
        name = path.relative_to(ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        skip = docstrings(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                    and id(node) not in skip and YOUR.search(node.value):
                yield name, node.lineno, node.value


def said_to_another(name, value):
    return (name, value) in SAID_WHOLE or any(
        name == f and piece in value for f, piece in SAID_TO_ANOTHER)


def test_no_string_the_product_shows_the_operator_says_your():
    found = [name + ":" + str(n) + ": " + value[:120]
             for name, n, value in strings_saying_your()
             if not said_to_another(name, value)]
    assert found == [], "\n".join(found)


def test_every_string_allowed_to_say_your_is_still_there():
    held = list(strings_saying_your())
    gone = [f + ": " + piece for f, piece in SAID_TO_ANOTHER
            if not any(name == f and piece in value
                       for name, _, value in held)]
    gone += [f + ": " + v for f, v in SAID_WHOLE
             if not any(name == f and value == v for name, _, value in held)]
    assert gone == [], "\n".join(gone)


def test_no_product_file_the_operator_reads_says_your():
    import fnmatch

    found = []
    for path in sorted(list((ROOT / "agentweft").rglob("*"))
                       + list((ROOT / "flows").rglob("*"))):
        name = path.relative_to(ROOT).as_posix()
        if not path.is_file() or path.suffix not in TEXT or any(
                fnmatch.fnmatchcase(name, glob) for glob in READ_BY_ANOTHER):
            continue
        for n, line in enumerate(
                path.read_text(encoding="utf-8").split("\n"), 1):
            if YOUR.search(line):
                found.append(name + ":" + str(n) + ": " + line[:120])
    assert found == [], "\n".join(found)


GO = "agentweft led --resume x"
DONE = [("planner.md", 3)]


def every_park():
    for led in (False, True):
        for edits in (False, True):
            yield park.ruling("planner.md", "a ruling", DONE, ["worker.md"], GO,
                              "NEEDS: which code?", led=led, edits=edits)
        for replayed in (False, True):
            yield park.contradicted("planner.md", DONE, ["worker.md"], GO,
                                    "CONFLICT: TASK.md:3", replayed=replayed,
                                    led=led)
        for conflict in (False, True):
            yield park.lines("planner.md", "user", DONE, ["worker.md"], GO,
                             why="a ruling", question="NEEDS: which code?",
                             conflict=conflict, led=led)
    yield park.refused("worker.md", "TASK.md:3 says no", DONE)
    yield park.no_change("worker.md", "nothing to change", DONE)
    yield park.stopped("worker.md", "gate", DONE, ["reviewer.md"], GO,
                       "a gate failed")


def test_the_park_text_speaks_of_the_operator_never_to_you():
    for lines in every_park():
        text = "\n".join(lines)
        spoken = text.replace(ruling.YOU_DECIDE, "")
        assert not re.search(r"\byour?\b", spoken, re.I), text
        assert "yours" not in text


def test_a_park_of_a_led_flow_offers_you_decide():
    text = "\n".join(park.ruling("planner.md", "a ruling", [], [], "go",
                                 "NEEDS: which code?", led=True))
    assert 'go --answer "you decide"' in text.split("\n")[-1], text


@pytest.mark.parametrize("answer", [
    "you decide", "You decide", "YOU DECIDE", "you decide.", "you decide:",
    "you decide: escape it", "  you decide", "you decide\r\n",
    "you  decide, as you see fit", "you decide - " + chr(0x0444) + chr(0x0430),
    "you\tdecide", "yours: make the call yourself", "Yours: return 304"])
def test_an_answer_that_opens_with_you_decide_hands_the_call_back(answer):
    assert ruling.handed_back(answer)


@pytest.mark.parametrize("answer", [
    "", None, "   ", "you decided earlier that 200 is right",
    "```\nyou decide\n```", "ok, you decide", "you decides", "you decide_it",
    "yourself", "decide it yourself", "if you decide, say so",
    "you, decide"])
def test_an_answer_that_does_not_open_with_you_decide_hands_nothing_back(
        answer):
    assert not ruling.handed_back(answer)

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


GO = "python run.py led --resume x"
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

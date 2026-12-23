"""no place that puts a file's text in a step's prompt quotes one that may hold
a secret: a file of git's own, whose config may hold a remote's login, and a
credential file git tracks. a cite that names one stays a cite; its text is
withheld, and the line says so."""
import subprocess
import sys
import types

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import briefing, retroedits
from agentweft.orchestrate import facts
from agentweft.runner import brief, consult, handoff, ruling
from test_brief import block

MARK = "marker-of-a-login"
SECRETS = [".git/config", ".env", "cfg/.env.local", "keys/server.pem",
           ".ssh/id_rsa"]
WITHHELD = "(not quoted: it may hold a secret)"


def git(place, *args):
    subprocess.run(["git", "-C", str(place), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


@pytest.fixture
def place(tmp_path):
    """a repo that tracks each file of SECRETS but git's own."""
    where = tmp_path / "place"
    where.mkdir()
    git(where, "init", "-q")
    for rel in SECRETS[1:] + ["calc.py"]:
        (where / rel).parent.mkdir(parents=True, exist_ok=True)
        (where / rel).write_text(
            ("the code" if rel == "calc.py" else "url = " + MARK) + "\n",
            encoding="utf-8")
    git(where, "add", "-A", "-f")
    git(where, "commit", "-q", "-m", "start")
    (where / ".git" / "config").write_text("[remote]\nurl = " + MARK + "\n",
                                           encoding="utf-8")
    return where


def handed(place, *items):
    notes = brief.Brief(place, ["planner.md", "worker.md"])
    notes.add("planner.md", None, "planner", handoff.parse(
        block(list(items), verified=False)))
    return notes.text("worker.md")


@pytest.mark.parametrize("rel", SECRETS)
def test_a_read_line_and_a_cite_name_the_file_and_quote_none_of_it(place,
                                                                   rel):
    text = handed(place, rel + ":1-2 - what is there",
                  "calc.py:1 - the code it is")
    assert rel + ":1-2 - what is there" in text
    assert MARK not in text
    assert text.count(WITHHELD) == 1
    assert "    1: the code" in text


@pytest.mark.parametrize("said", [".GIT/config", "./.git/config",
                                  "cfg/../.git/config", ".git\\config"])
def test_another_spelling_of_the_name_is_the_same_file(place, said):
    assert MARK not in handed(place, said + ":1-2 - what is there")


def test_a_link_to_such_a_file_is_judged_by_where_it_leads(place):
    from conftest import link_file

    link_file(place / "notes.txt", place / ".git" / "config")
    git(place, "add", "notes.txt")
    git(place, "commit", "-q", "-m", "a link")
    assert MARK not in handed(place, "notes.txt:1-2 - what is there")


def test_a_fact_anchored_on_such_a_file_is_handed_without_its_lines(place):
    at = facts.anchored(place, ".env", 1, 1)
    fact = facts.Fact("F-0001", facts.LIVE, [
        ("scope", ".env"), ("kind", "why"), ("claim", "the login is set here"),
        ("why", "one place"), ("anchor", str(at))])
    text = brief.Brief(place).fact_chunk(fact)
    assert "the login is set here" in text
    assert MARK not in text and WITHHELD in text


@pytest.mark.parametrize("rel", SECRETS)
def test_a_consult_gets_the_cite_and_not_the_line(place, rel):
    run = types.SimpleNamespace(workdir=str(place), start=None, lead="l.md")
    n = "2" if rel == ".git/config" else "1"
    text = consult.brief(run, "ba", "what", "NEEDS: x?", "",
                         [rel + ":" + n, "calc.py:1"])
    assert MARK not in text
    assert "- " + rel + ":" + n + " " + WITHHELD in text
    assert '- calc.py:1 "the code"' in text


@pytest.mark.parametrize("linked", ["a link", "a link stood in for"])
@pytest.mark.parametrize("near", [True, False])
def test_a_doc_that_leads_to_such_a_file_is_named_and_not_quoted(
        place, monkeypatch, near, linked):
    (place / ".env").write_text("calc.py logs in with " + MARK + "\n",
                                encoding="utf-8")
    (place / "docs").mkdir()
    (place / "docs" / "README.md").write_text("calc.py is the code\n",
                                              encoding="utf-8")
    if linked == "a link":
        from conftest import link_file

        link_file(place / "NOTES.md", place / ".env")
    else:
        real = briefing.on_disk
        (place / "NOTES.md").write_bytes((place / ".env").read_bytes())
        monkeypatch.setattr(briefing, "on_disk", lambda where, rel: ".env"
                            if rel == "NOTES.md" else real(where, rel))
    lines = retroedits.named(place, ["calc.py"], near=near)
    assert MARK not in "\n".join(lines)
    assert "  NOTES.md:1: " + WITHHELD in lines
    assert "  docs/README.md:1: calc.py is the code" in lines


@pytest.mark.parametrize("rel", [".ssh/README.md", ".env.md"])
def test_a_doc_named_as_such_a_file_is_no_doc_of_the_place(place, rel):
    (place / rel).write_text("calc.py logs in with " + MARK + "\n",
                             encoding="utf-8")
    assert retroedits.named(place, ["calc.py"], near=True) == []


@pytest.mark.parametrize("rel", [".git/config", ".env"])
def test_a_fact_s_check_that_fails_on_such_a_file_quotes_no_line(place, rel):
    held, why = facts.run_check(place, "grep url " + rel + " exits 1")
    assert held is False
    assert MARK not in why and WITHHELD in why
    held, why = facts.run_check(place, "grep code calc.py exits 1")
    assert held is False and why.endswith("calc.py:1:the code")


def test_what_a_ruling_says_of_a_wrong_quote_holds_no_line_of_the_file(place):
    said = '.git/config:2 "not what is there"'
    why = ruling.misquote(said, str(place))
    assert "not what is there" in why and MARK not in why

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


# a name each: held for its name alone, or handed unless its text holds a
# token of a known shape
HELD = """
    .env .env.local .env.production .ENV.Prod .envrc .envrc.bak prod.env
    settings.env settings.env.old settings.env.old.2
    deploy/staging.env .env.bak .env.old .npmrc .pypirc .netrc _netrc .pgpass
    .git-credentials credentials.json cfg/credentials.json .credentials.json
    client.p12 client.pfx client.PFX certs/server.pem certs/server.key
    certs/server.key.bak client.p12.old id_rsa id_rsa.old id_rsa.bak id_rsa~
    id_rsa_work id_ed25519.txt id_ed25519_sk .ssh/config .aws/credentials
    .docker/config.json .git/config bare.git/config en.key certs/en.key
    locales/server.key locales/en.pem
    """.split()
HANDED = """
    .env.example .env.sample .env.template .env.prod.example .ENV.EXAMPLE
    prod.env.example example.env sample.env template.env id_generator.py
    id_generator id_map id_rsa.pub id_rsa_parser.py id_rsa.py locales/en.key
    app/i18n/pt-BR.key lang/zh_Hans.key env.py environment.md dotenv
    credentials.md credentials.py keys.py token.md secrets/app.py
    .gitmodules .github/workflows/ci.yml
    """.split()
LIKE_A_TOKEN = "gh" + "p_" + "a1B2" * 8


@pytest.mark.parametrize("rel", HELD)
def test_a_name_that_may_hold_a_credential_is_held(rel):
    assert brief.names_secret(rel)


@pytest.mark.parametrize("rel", HANDED)
def test_a_name_that_only_looks_like_one_is_handed(rel):
    assert not brief.names_secret(rel)


@pytest.mark.parametrize("git_there", [True, False], ids=["git", "no git"])
@pytest.mark.parametrize("rel", [
    ".env.example", "example.env", "id_generator.py", "id_map",
    "locales/en.key"])
def test_a_name_like_one_is_quoted_until_its_text_holds_a_token(
        tmp_path, rel, git_there):
    at = tmp_path / rel
    at.parent.mkdir(parents=True, exist_ok=True)
    if git_there:
        git(tmp_path, "init", "-q")
    for text, quoted in (("the first line", True),
                         ("the first line\n" + LIKE_A_TOKEN, False)):
        at.write_text(text + "\n", encoding="utf-8")
        if git_there:
            git(tmp_path, "add", "-A", "-f")
        said = handed(tmp_path, rel + ":1 - what is there")
        assert ("    1: the first line" in said) is quoted
        assert (WITHHELD in said) is not quoted


@pytest.mark.parametrize("word, held", [
    (".env", True), ("cfg/.env.local", True), ("id_rsa", True),
    (".env.example", False), ("id_map", False), ("process.env", False),
    ("credentials.json", False)])
def test_a_fact_s_words_are_held_to_the_names_no_code_is_spelt_like(word,
                                                                    held):
    from agentweft.guardrails import factsguard

    assert bool(factsguard.secret_in("read from " + word + " here")) is held


def test_what_a_ruling_says_of_a_wrong_quote_holds_no_line_of_the_file(place):
    said = '.git/config:2 "not what is there"'
    why = ruling.misquote(said, str(place))
    assert "not what is there" in why and MARK not in why


KEY_LINES = ["-----BEGIN PRIVATE KEY-----", "MIIE" + "x" * 8, "yyyy" + "z" * 8,
             "-----END PRIVATE KEY-----"]


@pytest.mark.parametrize("cite, shown, held", [
    ("settings.py:1-3", ["    1: DEBUG = True", "    3: PORT = 80"], 1),
    ("settings.py:2", [], 1),
    ("deploy.yml:1-6", ["    1: key: |", "    6: port: 80"], 4),
    ("deploy.yml:3-4", [], 2),
    ("open.yml:2-3", [], 2),
    ("reads.py:1-3", ["    2:     return text", "    3: PORT = 80"], 1),
    ("skips.py:1-3", ["    2:     pass", "    3: else:"], 1),
    ("held.py:1-5", ["    5: DONE"], 4)],
    ids=["one of three", "the one", "a key and what is round it",
         "the middle of a key", "a key that does not end",
         "code that looks for a key", "a word alone after it",
         "a word alone after a whole key"])
def test_a_line_that_holds_a_token_is_withheld_in_a_file_of_any_name(
        place, cite, shown, held):
    for rel, lines in (
            ("settings.py", ["DEBUG = True", 'KEY = "' + LIKE_A_TOKEN + '"',
                             "PORT = 80"]),
            ("deploy.yml", ["key: |"] + ["  " + k for k in KEY_LINES]
             + ["port: 80"]),
            ("open.yml", KEY_LINES[:3]),
            ("reads.py", ['if "' + KEY_LINES[0] + '" in text:',
                          "    return text", "PORT = 80"]),
            ("skips.py", ['if "' + KEY_LINES[0] + '" in text:', "    pass",
                          "else:"]),
            ("held.py", KEY_LINES + ["DONE"])):
        (place / rel).write_text("\n".join(lines) + "\n", encoding="utf-8")
    git(place, "add", "-A")
    said = handed(place, cite + " - what is there")
    assert [l for l in said.split("\n") if l in shown] == shown
    assert said.count(WITHHELD) == held
    assert LIKE_A_TOKEN not in said
    assert not any(k in said for k in KEY_LINES)


STORES = """
    .htpasswd conf/.htpasswd .dockercfg .my.cnf .s3cfg .boto .vault-token
    .vault_pass .vault_pass.txt .vault_password credentials
    .cargo/credentials.toml .gem/credentials credentials.toml credentials.yml
    credentials.yaml deploy.ppk app.jks app.keystore passwords.kdbx
    terraform.tfstate terraform.tfstate.backup
    """.split()
NO_STORES = """
    credentials.rst credentials/app.py credentials.ts htpasswd.py boto.py
    vault_pass.py my.cnf keystore.go tfstate.py s3cfg.md
    """.split()


@pytest.mark.parametrize("rel, held", [(r, True) for r in STORES]
                         + [(r, False) for r in NO_STORES])
def test_the_file_a_tool_keeps_a_login_in_is_held_by_its_name(rel, held):
    assert brief.names_secret(rel) is held

"""a secret written as a plain line in a file of an ordinary name
(`secretline`): the start snapshot keeps the file without it, a later leg
makes the file again from what the place still says, and no record of the run
holds it where a test or a step printed it."""
import base64
import json
import sys
import time

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import (gates, redact, retrofence, secretline,
                                  snapshot, testlog)
from agentweft.providers import base
from agentweft.runner import brief, engine, leftred, state, tickets
from test_commit_modes import COUNT_SAID, TESTER, a_place, read
from test_commits_never import code_written, leg, new_test
from test_red_first_gate import FIXED, RED_TEST, a_repo, git
from test_red_order import a_flow
from test_start_secrets import PYTEST, kept, put

NL = chr(10)
MARK = "hunter2horse"
LINE = "DB_PASSWORD=" + MARK

WRITTEN_OUT = [
    ("deploy.env.txt", LINE),
    ("settings.conf", LINE),
    ("settings", "export " + LINE),
    ("run.sh", "docker run -e DB_PASSWORD='" + MARK + "' web"),
    ("notes.md", "docker run -e " + LINE + " web"),
    ("Dockerfile", "ENV " + LINE),
    ("compose.yml", "      POSTGRES_PASSWORD: " + MARK + "  # local"),
    ("compose.yml", "    - " + LINE),
    ("pod.yaml", "  - name: DB_PASSWORD" + NL + "    value: " + MARK),
    ("values.yaml", "db-password: '" + MARK + "'"),
    ("compose.yml", '    - "' + LINE + '"'),
    ("ci.yml", "    run: " + LINE + " npm test"),
    ("run.sh", "docker run -e " + LINE + " web"),
    ("a.conf", "SMTP_PASS=" + MARK),
    ("a.json", '{"name":"DB_PASSWORD","value":"' + MARK + '"}'),
    ("compose.yml", "POSTGRES_PASSWORD: postgres"),
    ("a.json", '{"dbPassword": "' + MARK + '", "port": 1}'),
    ("a.json", '{"apiKey":"' + MARK + '"}'),
    ("a.json", '{"payload": "{\\"client_secret\\": \\"' + MARK + '\\"}"}'),
    ("a.ini", "smtp passwd = x" + NL + "Smtp_Passwd = " + MARK),
    ("a.toml", 'private_key = "' + MARK + '"'),
    ("a.properties", "spring.datasource.password=" + MARK),
    ("a.xml", "<db:password>" + MARK + "</db:password>"),
    ("a.xml", '<add key="DbPassword" value="' + MARK + '" />'),
    ("a.xml", '<user name="me" password="' + MARK + '"/>'),
    ("Db.cs", 'private const string DbPassword = "' + MARK + '";'),
    ("Db.cs", 'public string Password { get; set; } = "' + MARK + '";'),
    ("Db.cs", 'var pwd = @"' + MARK + '";'),
    ("db.ts", "const apiToken: string = '" + MARK + "';"),
    ("db.ts", "  clientSecret: `" + MARK + "`,"),
    ("db.ts", "process.env.DB_PASSWORD = '" + MARK + "'"),
    ("db.py", 'DB_PASSWORD_PROD: str = "' + MARK + '"'),
    ("db.py", 'os.environ["DB_PASSWORD"] = "' + MARK + '"'),
    ("db.py", 'connect(user="me", password="' + MARK + '")'),
    ("tests/test_db.py", 'PASSWORD = "' + MARK + '"'),
    ("deploy.conf", "\ufeff" + LINE + NL + "PORT=1"),
    ("values.yaml", "\ufeffpassword: " + MARK),
    ("compose.yml", "  POSTGRES_PASSWORD: ${PG_FIRST:-" + MARK + "}"),
    ("compose.yml", "  - POSTGRES_PASSWORD=${PG_FIRST:-" + MARK + "}"),
    ("run.sh", 'DB_PASSWORD="${PG_FIRST:-' + MARK + '}"'),
    ("a.yml", "environment: { DB_PASSWORD: " + MARK + ", A: b }"),
    ("db.ts", "  password: given.password || '" + MARK + "',"),
    ("db.ts", 'const jwtSecret = given.jwt ?? "' + MARK + '";'),
    ("db.ts", "auth: { user: 'me', pass: '" + MARK + "' }"),
    ("db.ts", "const smtpPass = '" + MARK + "';"),
    ("db.ts", "const password =" + NL + "  '" + MARK + "';"),
    ("db.py", 'get("DB_PASSWORD") or "' + MARK + '"'),
    ("db.py", 'os.getenv("DB_PASSWORD", "' + MARK + '")'),
    ("Db.cs", 'var x = section["Password"] ?? "' + MARK + '";'),
    ("Db.cs", 'const string DbPassword =' + NL + '    "' + MARK + '";'),
    ("Db.cs", 'const string Password = """' + MARK + '""";'),
    ("Db.cs", 'var redis = "localhost:6379,password=' + MARK + ',ssl=No";'),
    ("Db.vb", 'Dim password As String = "' + MARK + '"'),
    ("a.json", '{"Redis": "localhost:6379,password=' + MARK + ',ssl=No"}'),
    ("a.json", '{"LicenseKey": "' + MARK + '"}'),
    ("a.yml", "password:" + NL + "  " + MARK + NL + "next: 1"),
    ("a.yml", "password: |" + NL + "  " + MARK + NL + "next: 1"),
    ("a.yml", "password: >-" + NL + "  " + MARK),
    ("a.yml", "password: &pw " + MARK),
    ("a.xml", '<add value="' + MARK + '" key="ApiKey" />'),
    ("a.xml", '<setting name="ApiKey" as="x"><value>' + MARK + "</value>"),
    ("run.sh", "curl -H 'X-Api-Key: " + MARK + "' localhost"),
    (None, "  password: given.password || '" + MARK + "',"),
    (None, "E   " + LINE + NL),
    (None, "environ({'DB_PASSWORD': '" + MARK + "', 'A': 'b'})"),
    (None, "  DB_PASSWORD: " + MARK),
]
NOT_ONE = [
    ("a.env.txt", "DB_PASSWORD="),
    ("a.conf", "DB_PASSWORD=changeme"),
    ("a.conf", "DB_PASSWORD=change-me-1"),
    ("a.conf", "DB_PASSWORD=your_password_1"),
    ("a.conf", "DB_PASSWORD=xxxxxxxx"),
    ("a.conf", "DB_PASSWORD=<password-1>"),
    ("a.conf", "DB_PASSWORD=${DB_PASSWORD_1}"),
    ("a.bat", "set DB_PASSWORD=%DB_PASSWORD_1%"),
    ("run.sh", "TOKEN=$(cat token1)"),
    ("run.sh", "PASSWORD=$db_password"),
    ("a.tf", "password = var.db_password2"),
    ("db.ts", "type Credentials = 'omit-2' | 'include';"),
    ("a.yml", "password: ${{ secrets.DB_PASSWORD }}"),
    ("a.yml", "  id-token: write"),
    ("a.yml", "password_file: /run/secrets/db1"),
    ("a.yml", "private_key: /run/secrets/db1"),
    ("a.yml", "token_url: https://a.example/oauth2"),
    ("a.yml", "max_tokens: 100000"),
    ("a.yml", "token: 100000"),
    ("a.yml", "password: the one you were sent on day 1"),
    ("db.ts", "const password = process.env.DB_PASSWORD2;"),
    ("db.ts", "const token = await fetchToken2();"),
    ("db.ts", "type Login = { password: string2; token?: Token2 };"),
    ("db.ts", "const token = `${prefix2}.${id}`;"),
    ("db.ts", "if (password === 'hunter2horse2') return;"),
    ("db.ts", 'const label = { password: "Your password, 8 letters" };'),
    ("db.py", 'NAMES = (".git-credentials", ".pypirc2")'),
    ("db.py", 'text = "TOKEN=one\\nNEXT=b2"'),
    ("a.md", "an `oauth_token` or `api_key_helper` is read"),
    ("db.ts", "const x = given.password || other2;"),
    ("db.ts", "fetch(u, { credentials: given.credentials ?? 'same-origin' });"),
    ("db.ts", "crypto.scrypt('password', 'salt', 64);"),
    ("Db.cs", 'var s = $"Server={host2};Password={password2}";'),
    ("a.yml", "password:" + NL + "  min2: 8" + NL + "  max2: 9"),
    ("a.env", "DB_PASSWORD=" + NL + "OTHER_2=a1b2c3d4"),
    ("a.yml", "password: ${PG_FIRST:-changeme}"),
    ("db.py", "password = typed2"),
    ("db.py", 'token = f"{user2}-{day}"'),
    ("db.py", 'API_KEY_ENV = "SERVICE_KEY_2"'),
    ("db.py", 'password = os.environ["DB_PASSWORD"]'),
    ("db.py", 'TOKEN = re.compile("[a-z]{2}")'),
    ("Db.cs", 'var password = config["Db:Password1"];'),
    ("tests/test_db.py", 'password = "horse"'),
    ("tests/test_db.py", 'login(password="wrong-password")'),
    ("README.md", "the password: ask for it on day 1"),
    ("README.md", "a token: comma, 2 letters"),
    (None, "SyntaxError: unexpected token: line2"),
    (None, "DB_PASSWORD=<hidden>"),
]


@pytest.mark.parametrize("rel, text", WRITTEN_OUT)
def test_a_name_that_says_secret_set_to_a_literal_is_one(rel, text):
    plain = snapshot.is_test(rel or "")
    (a, b), = [(a, b) for _, a, b in secretline.found(text, rel, plain)]
    assert text[a:b] in (MARK, "postgres")


@pytest.mark.parametrize("value", [
    "hunter2.horse", "P(ssw0rd!", "$ecret1horse", "*9horse", "%Gh7horse",
    "{ab1c", "Password1", "123456", "/aB3/x9+Q==", "my-hunter2", "a;b,c&d1",
    "a7%s9kdQ", "a7%(9kdQ", "$ecretHorse", "<aB3kd9Q!", "x<aB3>kd9Q!",
    "LIVE_8F3K2_99XZ", "hunter2x horse9 Zq"])
def test_a_value_shaped_a_little_like_a_gap_or_a_name_is_still_one(value):
    for rel, text in (("a.conf", "DB_PASSWORD=" + value),
                      ("a.json", '{"password": "' + value + '"}')):
        assert list(secretline.values(text, rel).values()) == [value], rel


@pytest.mark.parametrize("rel, text", NOT_ONE)
def test_what_is_no_literal_or_no_secret_is_none(rel, text):
    plain = snapshot.is_test(rel or "")
    assert secretline.values(text, rel, plain) == {}


@pytest.mark.parametrize("rel", ["a.py", "a.yml", "a.xml", None])
def test_reading_a_long_text_for_one_takes_little(rel):
    for part in ("password=", "token", "password: '", 'name="token" ', "token ",
                 "<token>", "api_key=" + "a" * 90 + " ", "password{", "_",
                 "token" + " " * 40, "token: a|", "\\\\\"token"):
        text = part * (40000 // len(part))
        began = time.perf_counter()
        secretline.found(text, rel)
        assert time.perf_counter() - began < 2, repr(part)


@pytest.fixture
def place(tmp_path):
    return a_repo(tmp_path / "repo")


BEFORE = "PORT=1" + NL + "# " + MARK + " is the old one" + NL + LINE + NL


def all_text(said):
    """-> the saved snapshot as text, with each piece it holds decoded."""
    out = [said]
    for v in json.loads(said)["loose"].values():
        for blob in [v] if isinstance(v, str) else (v or {}).get("around", ()):
            out.append(base64.b64decode(blob).decode("utf-8"))
    return "".join(out)


@pytest.mark.parametrize("tracked", [True, False], ids=["changed", "untracked"])
def test_the_file_is_kept_without_the_secret(tmp_path, place, tracked):
    if tracked:
        put(place, "deploy.conf", "PORT=1" + NL)
        git(place, "add", ".")
        git(place, "commit", "-qm", "conf")
    put(place, "deploy.conf", BEFORE)
    _, said, loose = kept(snapshot.take(place), tmp_path / "run")
    assert MARK not in all_text(said)
    assert loose["deploy.conf"]["sha256"] == snapshot._sha(BEFORE.encode())
    assert "is the old one" in all_text(said)


@pytest.mark.parametrize("now, known", [
    (BEFORE, True),
    (BEFORE.replace("PORT=1", "PORT=2") + "MORE=1" + NL, True),
    (BEFORE.replace(MARK, "other5horse"), False),
    ("", False), (None, False)],
    ids=["same", "another line", "the secret", "emptied", "deleted"])
def test_a_later_leg_has_the_start_text_while_the_place_says_the_secret(
        tmp_path, place, now, known):
    put(place, "deploy.conf", BEFORE)
    snapshot.take(place).save(tmp_path / "run")
    if now is None:
        (place / "deploy.conf").unlink()
    else:
        put(place, "deploy.conf", now)
    shot = snapshot.load(tmp_path / "run")
    assert shot.before("deploy.conf") == (BEFORE.encode() if known else None)
    assert shot.unkept("deploy.conf") is not known
    assert (shot.product_changed() == []) is (now == BEFORE)
    # and the next pick-up is handed the same
    again, said, _ = kept(shot, tmp_path / "two")
    assert MARK not in all_text(said)
    assert again.before("deploy.conf") == shot.before("deploy.conf")


def test_a_secret_that_is_in_the_start_commit_is_read_from_there(tmp_path,
                                                                 place):
    put(place, "deploy.conf", BEFORE)
    git(place, "add", ".")
    git(place, "commit", "-qm", "conf")
    was = BEFORE + "API_TOKEN=q8Zr2Lx0" + NL
    put(place, "deploy.conf", was)
    snapshot.take(place).save(tmp_path / "run")
    put(place, "deploy.conf", "API_TOKEN=q8Zr2Lx0" + NL)
    shot = snapshot.load(tmp_path / "run")
    assert shot.before("deploy.conf") == was.encode()


def test_the_red_replay_of_a_resume_runs_on_the_start_and_not_on_now(
        tmp_path, place):
    held = "API_TOKEN = '" + MARK + "'" + NL
    broken = held + (place / "calc.py").read_text(encoding="utf-8")
    put(place, "calc.py", broken)
    snapshot.take(place).save(tmp_path / "run")
    put(place, "tests/test_calc.py", RED_TEST)
    put(place, "calc.py", held + FIXED)
    shot = snapshot.load(tmp_path / "run")
    r = gates.build({"gate": "red-first", "command": PYTEST}, where=place,
                    start=shot).run("done")
    assert r and r.tests[0]["before"] == "red", r.detail
    assert shot.stood_in() == [] and "laid out as it is now" not in r.detail


@pytest.mark.parametrize("kept_line", [True, False])
def test_a_put_back_writes_the_start_or_nothing(tmp_path, place, kept_line):
    """a data file of the tests, put back when the operator says so."""
    was = '{"password": "' + MARK + '", "n": 1}'
    put(place, "tests/data.json", was)
    snapshot.take(place).save(tmp_path / "run")
    now = was.replace('"n": 1', '"n": 2') if kept_line else "{}"
    put(place, "tests/data.json", now)
    shot = snapshot.load(tmp_path / "run")
    done = leftred.revert(shot, shot.test_changes())
    assert done == ((["tests/data.json"], []) if kept_line
                    else ([], ["tests/data.json"]))
    assert (place / "tests/data.json").read_text(encoding="utf-8") == (
        was if kept_line else now)


def test_text_that_is_not_utf_8_is_kept_by_its_hash_alone(tmp_path, place):
    data = (LINE + NL + "name=caf").encode("utf-8") + b"\xe9"
    (place / "deploy.conf").write_bytes(data)
    _, _, loose = kept(snapshot.take(place), tmp_path / "run")
    assert loose["deploy.conf"] == {"sha256": snapshot._sha(data)}


def test_a_line_with_one_is_not_quoted_to_a_model(place):
    put(place, "deploy.conf", BEFORE)
    git(place, "add", ".")
    git(place, "commit", "-qm", "conf")
    quoted = NL.join(brief.Brief(place).quote("deploy.conf", 1, 3))
    assert LINE not in quoted and "PORT=1" in quoted
    assert "3: " + brief.NOT_QUOTED in quoted
    said = tickets.quoted_line(str(place), "deploy.conf:3")
    assert MARK not in said and "it holds what looks like a secret" in said


def test_a_printed_one_is_hidden_and_two_read_as_two():
    said = testlog.hidden("DB_PASSWORD=" + MARK + " API_TOKEN='q8Zr2Lx0'")
    assert said == "DB_PASSWORD=<hidden> API_TOKEN='<hidden 2>'"
    assert testlog.hidden(said) == said


def test_a_value_a_loose_file_writes_out_is_hidden_with_no_name_by_it(place):
    odd = 'a1"b\\cdefgh'
    put(place, "deploy.conf", BEFORE + "SMTP_PASSWORD=postgresql" + NL)
    put(place, "a.properties", "db.password=" + odd + NL)
    put(place, "tests/data.json", '{"token": "made-up-token-77"}')
    snapshot.take(place)
    line = "got " + MARK + ", " + odd + ", postgresql, made-up-token-77"
    left = "got <hidden>, <hidden>, postgresql, made-up-token-77"
    assert redact.redact(line) == left
    assert json.loads(redact.redact(json.dumps(line))) == left
    assert testlog.hidden(line) == left.replace("n>, p", "n 2>, p")


# the test and the gate print the value, and no file of theirs spells it
READS = ("SAID = open('deploy.conf').read().split('=')[-1].strip()" + NL)
PRINTS = ("import report" + NL + READS + NL + NL + "def test_count():" + NL
          + "    assert hasattr(report, 'count'), 'cannot log in as ' + SAID"
          + NL)
PYTEST_LINE = ('["python", "-c", "print(open(\'deploy.conf\').read());'
               ' raise SystemExit(1)"]')
GATED = ("  - role: worker" + NL + "    prompt: worker.md" + NL
         + "    writes: product" + NL + "    gates:" + NL
         + "      - gate: command" + NL + "        command: " + PYTEST_LINE
         + NL)


def holders(folder):
    """-> the files under `folder` that hold MARK, plain or in base64."""
    codes = [base64.b64encode(b" " * n + MARK.encode())[4 * (n > 0):-4]
             for n in range(3)]
    return [p.relative_to(folder).as_posix() for p in sorted(
        folder.rglob("*")) if p.is_file() and any(
            c in p.read_bytes() for c in [MARK.encode()] + codes)]


class Says(object):
    """a provider that answers `text`."""

    def __init__(self, text):
        self.text = text

    def ask(self, prompt, timeout=None):
        return base.Reply(self.text)


ANSWERED = engine.call


def answer(text):
    """-> `text` as the runner takes it from a provider."""
    return ANSWERED("go", provider=Says(text))[0]


@pytest.mark.parametrize("since", ["same", "another line", "the secret"])
def test_no_record_of_a_run_or_of_its_resume_holds_it(tmp_path, monkeypatch,
                                                      since):
    place = a_place(tmp_path / "repo")
    put(place, "deploy.conf", BEFORE)
    a_flow(tmp_path, "build", TESTER + GATED)

    def tester(where):
        put(where, "tests/test_count.py", PRINTS)
        return answer(COUNT_SAID + "it could not log in with " + MARK + NL)

    def worker(where):
        code_written(where)
        return answer("- report.py: count, and " + MARK + " is refused" + NL)

    code, sent, first = leg(tmp_path, monkeypatch, place, {
        "tester.md": tester, "worker.md": worker})
    assert code != 0 and [s for s, _ in sent][:2] == ["tester.md", "worker.md"]
    assert holders(state.RUNS) == []
    assert "cannot log in as <hidden>" in "".join(
        read(p) for p in (first / "results").iterdir())
    if since == "another line":
        put(place, "deploy.conf", "HOST=a" + NL + BEFORE)
    elif since == "the secret":
        put(place, "deploy.conf", BEFORE.replace(MARK, "other5horse"))
    code, sent, second = leg(tmp_path, monkeypatch, place, {
        "worker.md": worker}, "--resume", first.name)
    assert second != first and [s for s, _ in sent][:1] == ["worker.md"]
    # the later leg cannot know a value the place holds no more, and knows
    # the one that took its place
    assert holders(first if since == "the secret" else state.RUNS) == []
    assert [p.name for p in second.rglob("*") if p.is_file()
            and b"other5horse" in p.read_bytes()] == []
    shot = snapshot.load(second)
    assert shot.unkept("deploy.conf") is (since == "the secret")


def test_a_run_with_such_a_file_ends_as_one_without(tmp_path, monkeypatch):
    place = a_place(tmp_path / "repo")
    put(place, "deploy.conf", BEFORE)
    a_flow(tmp_path, "build", TESTER + GATED[:GATED.index("    gates:")])
    code, _, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": new_test, "worker.md": code_written})
    assert code == 0, read(folder / "why.md")
    assert (place / "deploy.conf").read_text(encoding="utf-8") == BEFORE
    assert holders(state.RUNS) == []


def test_the_copy_a_retro_keeps_of_such_a_file_goes_when_it_ends(tmp_path,
                                                                 place):
    assert retrofence.may_hold_secret(place, "deploy.conf", BEFORE.encode())
    assert not retrofence.may_hold_secret(place, "deploy.conf", b"PORT=1")

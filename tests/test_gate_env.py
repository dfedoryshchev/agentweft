"""a gate runs the project's commands and the tests a model wrote, so none of
them is started with the provider credentials the run holds."""
import pathlib
import subprocess
import sys
import types

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import gates, signoff, starttests
from agentweft.guardrails.gates import base, redfirst_gate, redtest_gate

DECOYS = {"ANTHROPIC_API_KEY": "decoy-key", "ANTHROPIC_AUTH_TOKEN":
           "decoy-token", "CLAUDE_CODE_OAUTH_TOKEN": "decoy-oauth",
           "CLAUDE_CODE_OAUTH_REFRESH_TOKEN": "decoy-refresh",
           "API_KEY": "decoy-api", "anthropic_base_url": "decoy-url",
           "AWS_ACCESS_KEY_ID": "decoy-aws-id",
           "AWS_SECRET_ACCESS_KEY": "decoy-aws-secret",
           "AWS_SESSION_TOKEN": "decoy-aws-session",
           "AWS_BEARER_TOKEN_BEDROCK": "decoy-bedrock",
           "AZURE_CLIENT_SECRET": "decoy-azure",
           "AZURE_CLIENT_CERTIFICATE_PASSWORD": "decoy-azure-cert",
           "CLAUDE_CODE_GATEWAY_TOKEN": "decoy-gateway",
           "CLAUDE_CODE_GATEWAY_TOKEN_FILE_DESCRIPTOR": "9",
           "OPENAI_API_KEY": "decoy-openai", "codex_api_key": "decoy-codex",
           "CODEX_ACCESS_TOKEN": "decoy-codex-token",
           "AGENTWEFT_KEY_FILE": "decoy-key-file",
           "ROUTE_SECRET": "decoy-listed"}
# the operator lists names for every model step; a gate is handed none of them
LISTED = " route_secret ,,"
# exits 3 when any decoy name reached it, 4 when an ordinary one did not
CHECK = ("import os, sys; names = {k.upper() for k in os.environ}; "
         "sys.exit(3 if names & set(" + repr(sorted(n.upper() for n in DECOYS))
         + ") else 0 if os.environ.get('PLAIN_VALUE') == 'kept' else 4)")


@pytest.fixture(autouse=True)
def decoys(monkeypatch):
    for name, value in DECOYS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("AGENTWEFT_PROVIDER_ENV", LISTED)
    monkeypatch.setenv("PLAIN_VALUE", "kept")


def spy(monkeypatch, module):
    """-> the exit codes of the children `module` starts, each run for real
    with the environment it was handed."""
    seen = []

    def run(argv, **kw):
        r = subprocess.run(argv, **kw)
        seen.append((kw.get("env"), r.returncode))
        return r

    monkeypatch.setattr(module, "subprocess", types.SimpleNamespace(
        run=run, TimeoutExpired=subprocess.TimeoutExpired))
    return seen


def held(env):
    names = {k.upper() for k in (env or {})}
    return env is not None and not names & {n.upper() for n in DECOYS} \
        and env.get("PLAIN_VALUE") == "kept"


def test_the_python_a_gate_starts_holds_no_credential():
    with base.fresh_python() as env:
        assert held(env)
    with base.fresh_python(dict(DECOYS, PLAIN_VALUE="kept")) as env:
        assert held(env)


@pytest.mark.parametrize("name", sorted(DECOYS))
def test_each_credential_class_is_taken_from_a_gate(name):
    with base.fresh_python({name: "decoy-one", "PLAIN_VALUE": "kept"}) as env:
        assert name.upper() not in {k.upper() for k in env}, name


@pytest.mark.parametrize("listed", [None, "", " , ,", "PATH_LIKE_NOT_SET"])
def test_an_empty_or_odd_operator_list_strips_no_ordinary_name(monkeypatch,
                                                               listed):
    if listed is None:
        monkeypatch.delenv("AGENTWEFT_PROVIDER_ENV")
    else:
        monkeypatch.setenv("AGENTWEFT_PROVIDER_ENV", listed)
    with base.fresh_python({"PLAIN_VALUE": "kept", "AWS_PROFILE": "where",
                            "AWS_REGION": "eu-west-2"}) as env:
        assert env["PLAIN_VALUE"] == "kept" and env["AWS_PROFILE"] == "where"
        assert env["AWS_REGION"] == "eu-west-2"


WHERE = {"AWS_PROFILE": "where", "AWS_REGION": "eu-west-2",
         "AWS_DEFAULT_REGION": "eu-west-1", "HTTPS_PROXY": "http://p:8080",
         "HTTP_PROXY": "http://p:8080", "NO_PROXY": "localhost",
         "PATH": "/usr/bin", "FORCE_PROMPT_CACHING_5M": "1",
         "AZURE_FEDERATED_TOKEN_FILE": "/var/run/token",
         "AWS_SHARED_CREDENTIALS_FILE": "creds/aws-credentials",
         "JAVA_HOME": "/opt/java"}
SECRET_SHAPED = ("MY_ROUTE_KEY", "PROXY_TOKEN", "GATEWAY_APIKEY",
                 "DB_PASSWORD", "SERVICE_SECRET", "SVC_CREDENTIALS",
                 "SVC_CREDENTIAL", "LDAP_PASSWD", "proxy_access_token")


def test_an_operator_listed_name_that_only_says_where_reaches_the_gate(
        monkeypatch):
    monkeypatch.setenv("AGENTWEFT_PROVIDER_ENV", ",".join(WHERE))
    with base.fresh_python(dict(WHERE, PLAIN_VALUE="kept")) as env:
        for name, value in WHERE.items():
            assert env.get(name) == value, name


@pytest.mark.parametrize("name", SECRET_SHAPED)
def test_an_operator_listed_name_shaped_as_a_secret_is_taken(monkeypatch,
                                                             name):
    monkeypatch.setenv("AGENTWEFT_PROVIDER_ENV", "AWS_REGION," + name)
    with base.fresh_python({name: "decoy", "AWS_REGION": "eu-west-2",
                            "PLAIN_VALUE": "kept"}) as env:
        assert name.upper() not in {k.upper() for k in env}, name
        assert env["AWS_REGION"] == "eu-west-2"


def test_a_secret_shaped_name_the_operator_did_not_list_passes():
    with base.fresh_python({"DB_PASSWORD": "project", "PLAIN_VALUE": "kept"}) \
            as env:
        assert env["DB_PASSWORD"] == "project"


def test_a_command_gate_s_child_sees_no_credential(tmp_path):
    r = gates.build({"gate": "command",
                     "command": [sys.executable, "-c", CHECK]},
                    where=tmp_path).run("anything")
    assert r.ok, r.detail


def test_a_red_test_gate_s_child_sees_no_credential(tmp_path, monkeypatch):
    seen = spy(monkeypatch, redtest_gate)
    redtest_gate.RedTestGate().judged([sys.executable, "-c", CHECK],
                                      tmp_path, False, "", {"EXTRA": "1"})
    assert seen and all(code == 0 and held(env) for env, code in seen)


def test_a_red_first_gate_s_child_sees_no_credential(tmp_path, monkeypatch):
    seen = spy(monkeypatch, redfirst_gate)
    redfirst_gate.RedFirstGate().ran([sys.executable, "-c", CHECK], "t",
                                     tmp_path, None, 60)
    assert seen and all(code == 0 and held(env) for env, code in seen)


def test_the_start_tests_run_sees_no_credential(tmp_path, monkeypatch):
    seen = spy(monkeypatch, starttests)
    starttests.run_tests([sys.executable, "-c", CHECK], [], tmp_path, 60)
    assert seen and all(code == 0 and held(env) for env, code in seen)


def test_the_hidden_suite_and_an_mcp_server_see_no_credential(tmp_path,
                                                             monkeypatch):
    from agentweft.bench import scorer
    from agentweft.mcp import client

    handed = []
    monkeypatch.setattr(scorer, "bounded",
                        lambda argv, where, env, limit: handed.append(env))
    scorer.pytest(tmp_path, ["t.py"], env={"TASK_REPO": "r"})
    seen = spy(monkeypatch, client)
    client.Client([sys.executable, "-c", CHECK])._session([])
    assert held(handed[0]) and handed[0]["TASK_REPO"] == "r"
    assert seen and all(code == 0 and held(env) for env, code in seen)


def test_the_sign_off_s_git_sees_no_credential(tmp_path, monkeypatch):
    seen = spy(monkeypatch, signoff)
    signoff._git(tmp_path, "--version")
    signoff.merged(tmp_path, [], "HEAD")
    assert seen and all(held(env) for env, _ in seen)


def test_a_gates_python_finds_pytests_bytecode_in_the_suite():
    """conftest.py stands in for the folder `fresh_python` makes, by the name
    it is made with: under another name every gate would start slowly again
    and no other test would say so."""
    with base.fresh_python() as env:
        kept = pathlib.Path(env["PYTHONPYCACHEPREFIX"])
        assert env["PYTHONDONTWRITEBYTECODE"] == "1"
        assert [p for p in kept.rglob("runner.*.pyc")
                if p.parent.name == "_pytest"]

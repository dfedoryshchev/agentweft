"""a bench pair's convention check reads the place a run wrote, so it is
started without the provider credentials, as the hidden suite is."""
import sys

sys.path.insert(0, ".")
from agentweft.bench import pairs, scorer

DECOYS = {"ANTHROPIC_API_KEY": "decoy-key", "CLAUDE_CODE_OAUTH_TOKEN":
          "decoy-oauth", "OPENAI_API_KEY": "decoy-openai",
          "CODEX_API_KEY": "decoy-codex", "AGENTWEFT_KEY_FILE": "decoy-file"}


def test_the_convention_check_sees_no_credential(tmp_path, monkeypatch):
    for name, value in DECOYS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PLAIN_VALUE", "kept")
    handed = []
    monkeypatch.setattr(scorer, "bounded",
                        lambda argv, where, env, limit: handed.append(env)
                        or 0)
    assert pairs.check({"folder": str(tmp_path)}, tmp_path,
                       ["python", "-c", "pass"]) == 0
    env = handed[0]
    assert sorted(set(DECOYS) & {k.upper() for k in env}) == []
    assert env["PLAIN_VALUE"] == "kept"
    assert env["TASK_REPO"] == str(tmp_path.resolve())
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"

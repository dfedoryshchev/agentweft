import sys

sys.path.insert(0, ".")
from agentweft.runner import settings


def test_the_step_beats_the_flow():
    assert settings.get("workers", step={"workers": 9}, flow={"workers": 2}) == 9


def test_the_flow_beats_the_default():
    assert settings.get("timeout", flow={"timeout": 999}) == 999


def test_the_default_is_the_floor():
    assert settings.get("timeout") == settings.DEFAULTS["timeout"]


def test_an_explicit_zero_is_not_treated_as_absent():
    # `or` would have swallowed this and quietly used the default
    assert settings.get("max_calls", flow={"max_calls": 0}) == 0


def test_an_unknown_key_is_none_rather_than_a_guess():
    assert settings.get("nonsense") is None


def test_a_tests_integration_of_false_in_the_shell_reads_as_false(
        monkeypatch, tmp_path):
    from agentweft.runner import levels

    monkeypatch.setenv("AGENTWEFT_TESTS_INTEGRATION", "false")
    assert levels.levels({}, str(tmp_path))[1][:2] == ("integration", False)
    for word, read in (("false", False), ("no", False), ("0", False),
                       ("true", True), ("on", True), ("auto", "auto")):
        monkeypatch.setenv("AGENTWEFT_TESTS_INTEGRATION", word)
        assert settings.get("tests_integration") == read, word
        assert type(settings.get("tests_integration")) is type(read), word

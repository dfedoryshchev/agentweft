"""the settings reference is generated, so it cannot say other than the
code: a stale page fails here."""
import sys

sys.path.insert(0, ".")
from agentweft.runner import cli, settings, settings_page


def test_the_settings_page_is_what_the_generator_writes():
    assert settings_page.DOC.read_text(encoding="utf-8") == \
        settings_page.page(), ("docs/settings.md is stale: python -m"
                               " agentweft.runner.settings_page --write")


def test_every_setting_has_its_plain_words():
    assert set(settings.ABOUT) == set(settings.DEFAULTS)
    for key, (what, when) in settings.ABOUT.items():
        assert what and when, key
        assert settings.env_name(key) in settings_page.page()


def test_agentweft_settings_prints_the_page(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["agentweft", "settings"])
    assert cli.entrypoint() == 0
    assert capsys.readouterr().out == settings_page.page() + "\n"


def test_the_page_is_plain_ascii():
    assert settings_page.page().isascii()

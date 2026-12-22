"""odd text thrown at every reader of a setting: the environment's values,
the operator's settings.env and a place's `.env` check. a value is read as
the type its default has, as docs/settings.md says, or left as it is for
the place that uses it to refuse; a yes/no setting holding no such word
refuses the run, naming it; settings.env gives NAME=value pairs or refuses
with the line that is not one. none of them ends in a traceback.

the counts (timeout, retries, workers, max_calls, max_tokens) are only
thrown at `parsed` here: the run's reading of a count the shell sets wrong
is still open (15 Dec bug hunt, runner-cli 0017-0018).
"""
import os
import sys

from hypothesis import HealthCheck, given, seed, settings
from hypothesis import strategies as st

sys.path.insert(0, ".")
from agentweft.runner import engine, levels, prompts
from agentweft.runner import settings as setting

SEED = 20261221
RUNS = settings(max_examples=600, deadline=30000, derandomize=False,
                suppress_health_check=[HealthCheck.function_scoped_fixture,
                                       HealthCheck.too_slow])
SLOW = settings(RUNS, max_examples=100)

ODD = ["", " ", "-1", "-0", "1.5", "99999999999999999999", "\u0661\u0662",
       "\uff15", "1e3", "0x10", "+5", "5 ", " 5", "inf", "nan", "true",
       "false", "yes", "no", "on", "off", "TRUE", "Off", '"5"', "'yes'",
       "1_0", "\u00b2", "0", "00", "5\t", "auto", "AUTO", " auto ", "none",
       "wip", "dontAsk", "a\nb", "5 # five", "flase", "\ufeff5", "x" * 300]
odd = st.one_of(st.sampled_from(ODD), st.text(max_size=12),
                st.text(alphabet="0123456789+-_. eE\u0661\uff15\u00b2",
                        max_size=6))
# what a shell can hold: no NUL
held = odd.filter(lambda text: "\x00" not in text)
YES_NO = sorted(k for k, v in setting.DEFAULTS.items()
                if isinstance(v, bool)) + sorted(setting.AUTO)


def own_environment(monkeypatch):
    """a fresh environment for each example, holding no AGENTWEFT_ name
    another example set."""
    monkeypatch.setattr(os, "environ", {
        k: v for k, v in os.environ.items()
        if not k.upper().startswith(setting.PREFIX)})


def word_of(key, text):
    """-> what `text` says for yes/no setting `key`: True, False, the auto
    word, or None for no such word."""
    word = text.strip().lower()
    if word in setting.TRUE:
        return True
    if word in setting.FALSE:
        return False
    if word == setting.AUTO.get(key):
        return word
    return None


@seed(SEED)
@RUNS
@given(key=st.sampled_from(sorted(setting.DEFAULTS)), text=odd)
def test_a_value_reads_as_its_default_s_type_or_is_left_as_it_is(key, text):
    said = setting.parsed(key, text)
    like = setting.DEFAULTS[key]
    if key in YES_NO:
        read = word_of(key, text)
        assert said == (text.strip() if read is None else read), (key, text)
        assert read is None or type(said) is type(read), (key, text)
    elif isinstance(like, int):
        assert type(said) is int or said == text.strip(), (key, text)
    elif isinstance(like, tuple):
        assert all(p and p == p.strip() for p in said), (key, text)
    else:
        assert said == text.strip()


@seed(SEED)
@RUNS
@given(key=st.sampled_from(YES_NO), text=odd, flow_sets=st.booleans())
def test_a_yes_no_setting_is_named_when_it_holds_no_such_word(
        monkeypatch, key, text, flow_sets):
    own_environment(monkeypatch)
    os.environ[setting.env_name(key)] = text
    said = setting.unread({key: True} if flow_sets else {})
    if flow_sets or not text.strip() or word_of(key, text) is not None:
        assert said == []
        return
    [line] = said
    assert line.startswith(setting.env_name(key) + " should be ")
    assert line.endswith(", not " + repr(text.strip()))


@seed(SEED)
@RUNS
@given(text=odd)
def test_tests_integration_is_on_or_off_as_its_word_says(monkeypatch,
                                                         tmp_path, text):
    own_environment(monkeypatch)
    os.environ["AGENTWEFT_TESTS_INTEGRATION"] = text
    [_, (_, on, _), _] = levels.levels({}, str(tmp_path))
    read = word_of("tests_integration", text)
    if read is False:
        assert on is False, text
    if read is True:
        assert on is True, text


CAPS = ["AGENTWEFT_MAX_CALLS", "AGENTWEFT_MAX_TURNS", "AGENTWEFT_MAX_TOKENS"]


@seed(SEED)
@RUNS
@given(name=st.one_of(st.sampled_from(CAPS + [
    "AGENTWEFT_TIMEOUT", "AGENTWEFT_PERMISSION_MODE", "AGENTWEFT_CO_AUTHOR",
    "AGENTWEFT_COMMITS", "AGENTWEFT_PYTHON", "PATH", "MODEL", "MODEL_HIGH",
    "agentweft_max_calls", "PYTHONIOENCODING"]), st.text(max_size=10)),
    value=odd, before=st.one_of(st.none(), odd))
def test_a_place_never_sets_a_cap_looser_than_the_run_would_use(
        monkeypatch, name, value, before):
    own_environment(monkeypatch)
    os.environ.pop(name, None)
    if before is not None:
        os.environ[name] = before
    allowed = setting.allowed(name, value)
    if name.upper() in CAPS and allowed and before is None:
        key = name.upper()[len(setting.PREFIX):].lower()
        said = setting.parsed(key, value)
        cap = setting.DEFAULTS[key]
        assert type(said) is int and (cap == 0 or 0 < said <= cap), value
    if name.upper() == "AGENTWEFT_PYTHON":
        assert not allowed


LINES = [b"AGENTWEFT_MAX_CALLS=5", b"AGENTWEFT_TIMEOUT = 9 ", b"# a note",
         b"#caf\xc3\xa9", b"", b"   ", b"export AGENTWEFT_MAX_CALLS=5",
         b"JUSTANAME", b"=5", b"A B=1", b"K=\"v\"", b"K=v=w", b"\xef\xbb\xbf",
         b"caf\xe9=1", b"# caf\xe9", b"x" * 400 + b"=1", b"\xc3",
         "\u2028".encode("utf-8"), b"\x0c", b"AGENTWEFT_COMMITS=wip"]


@st.composite
def settings_file(draw):
    lines = draw(st.lists(st.one_of(st.sampled_from(LINES),
                                    st.binary(max_size=8)), max_size=6))
    end = draw(st.sampled_from([b"\n", b"\r\n", b"\r"]))
    bom = draw(st.sampled_from([b"", b"\xef\xbb\xbf"]))
    return bom + end.join(lines) + draw(st.sampled_from([b"", end]))


@seed(SEED)
@RUNS
@given(data=settings_file())
def test_settings_env_gives_name_value_pairs_or_the_line_that_is_not_one(
        data):
    home = setting.operator_home()
    home.mkdir(parents=True, exist_ok=True)
    path = home / setting.SETTINGS_FILE
    path.write_bytes(data)
    try:
        pairs, where = setting.operator_env()
    except ValueError as e:
        assert str(e).startswith(str(path) + " line "), str(e)
        assert str(e).endswith((" is not NAME=value", " is not UTF-8 text"))
        return
    assert where == path
    assert all(setting.NAME.match(k) for k, _ in pairs), pairs
    assert all(v == v.strip() for _, v in pairs), pairs
    text = data.decode("utf-8-sig")
    assert len(pairs) <= len(text.splitlines())


def a_flow(tmp_path):
    flow = tmp_path / "flows" / "one"
    if not flow.exists():
        flow.mkdir(parents=True)
        (flow / "worker.md").write_text("you are the worker.\n",
                                        encoding="utf-8")
        (flow / "flow.yaml").write_text(
            "name: one\nsteps:\n  - role: worker\n    prompt: worker.md\n",
            encoding="utf-8")


@seed(SEED)
@SLOW
@given(key=st.sampled_from(YES_NO), text=held)
def test_a_run_starts_on_a_yes_no_word_and_refuses_any_other(
        tmp_path, monkeypatch, capsys, key, text):
    a_flow(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    own_environment(monkeypatch)
    asked = []
    monkeypatch.setattr(engine, "call", lambda prompt, timeout=None, cap=3,
                        step="?", provider=None: (asked.append(step)
                                                  or ("done\n", False)))
    os.environ[setting.env_name(key)] = text
    monkeypatch.setattr(sys, "argv", ["run.py", "one", "--force"])
    code = engine.main()
    out = capsys.readouterr().out
    if text.strip() and word_of(key, text) is None:
        assert code == 1 and asked == [], (key, text)
        assert setting.env_name(key) + " should be " in out
    else:
        assert asked == ["worker.md"], (key, text, out[-300:])

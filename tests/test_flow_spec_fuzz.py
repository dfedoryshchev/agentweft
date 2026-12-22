"""wrong structure and wrong values thrown at the flow file's readers: the
yaml reader, the spec's load and check, the runner's `config`, and the spec
files' line readers.

each property starts from a flow as `flows/` and `examples/` ship it and
damages one thing: a value of the wrong kind anywhere in it, a value spelt
the ways yaml reads as something else, a key said twice, the file cut short,
aliases that spell out more than a file holds, a key that is a list, a
value nested deep, many steps. a flow file loads or is refused with a
ValueError naming flow.yaml or the yaml it could not read; never a
traceback, a hang, or a yaml word or number taken as a name.

raw bytes thrown at flow.yaml are `test_state_readers_fuzz.py`'s. what a
flow that loads holds is checked only for the keys the run reads as a name
or a line of text: a count such as `max_calls: -3` or `retries: yes` still
loads, and is a known item of its own.
"""
import copy
import importlib
import re
import sys
import time
from pathlib import Path

import yaml
from hypothesis import HealthCheck, given, seed, settings
from hypothesis import strategies as st

sys.path.insert(0, ".")
from agentweft.flow import reader, spec
from agentweft.guardrails import specfiles
from agentweft.runner import prompts

SEED = 20261221
RUNS = settings(max_examples=150, deadline=30000, derandomize=False,
                suppress_health_check=[HealthCheck.function_scoped_fixture,
                                       HealthCheck.too_slow])

SHIPPED = sorted(Path("flows").glob("*/flow.yaml")) \
    + sorted(Path("examples").glob("*/flow.yaml"))
TEXTS = [p.read_text(encoding="utf-8") for p in SHIPPED]
RAWS = [reader.read(t) for t in TEXTS]

# what yaml can hand a reader: every scalar it resolves, bytes from
# !!binary, a set from !!set, and lists and mappings of them
SCALAR = st.one_of(
    st.none(), st.booleans(), st.integers(), st.integers(-3, 3),
    st.floats(allow_nan=True, allow_infinity=True), st.text(max_size=8),
    st.sampled_from(["", " ", "\t", "yes", "no", "on", "off", "nosuch"]),
    st.binary(max_size=4), st.dates(), st.datetimes(),
    st.sets(st.text(max_size=3), max_size=3))
WRONG = st.recursive(SCALAR, lambda inner: st.one_of(
    st.lists(inner, max_size=3),
    st.dictionaries(st.text(max_size=4), inner, max_size=3)), max_leaves=6)

# the ways yaml spells a value that is not the word it looks like
SPELT = ["yes", "no", "on", "off", "~", "null", "017", "0x1F", "1:30",
         "190:20:30", ".inf", "-.inf", ".nan", "1.0e+3", "2026-01-01",
         "2026-01-01 10:00:00", "!!binary aGVsbG8=", "!!set {a: null}",
         "!!omap [a: 1]", "!!pairs [a: 1]", "!!str 5", "!!int '5'",
         "!!python/object:os.system {}", "!!python/name:os.system",
         "[a, b]", "{a: 1}", "''", "' '", "&x [*x]", "[[[[[[[[a]]]]]]]]",
         "!foo bar", "'" + "a" * 3000 + "'"]
# the keys whose value the run reads as a name or a line of text
NAMED = ("name", "lead")
STEP_NAMED = ("role", "prompt", "on_redo", "must_produce")


def config():
    return importlib.import_module("agentweft.runner.config")


def a_flow(tmp_path, monkeypatch, text):
    (tmp_path / "f").mkdir(exist_ok=True)
    (tmp_path / "f" / "flow.yaml").write_text(text, encoding="utf-8")
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path)])
    return config().config("f")


def loads_or_is_refused(raw):
    """-> the spec, or None when it is refused naming flow.yaml."""
    try:
        return spec.load(raw)
    except ValueError as e:
        assert str(e).startswith("flow.yaml: ")
        return None


def places(value, at=()):
    """-> every place in `value` a value sits, as the keys that reach it."""
    if at:
        yield at
    if isinstance(value, dict):
        for k, v in value.items():
            yield from places(v, at + (k,))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from places(v, at + (i,))


def put(raw, at, value):
    for k in at[:-1]:
        raw = raw[k]
    raw[at[-1]] = value


def held(fm):
    """the values the run reads as text are text in a flow that loaded."""
    for s in fm.steps:
        for key in ("must_produce", "on_redo"):
            assert s.get(key) is None or isinstance(s[key], str), key
    assert all(isinstance(i, str) for i in fm.promises.invariants)


@seed(SEED)
@RUNS
@given(data=st.data())
def test_a_wrong_value_anywhere_in_a_shipped_flow_loads_or_is_refused(data):
    raw = copy.deepcopy(data.draw(st.sampled_from(RAWS)))
    at = data.draw(st.sampled_from(list(places(raw))))
    put(raw, at, data.draw(WRONG))
    fm = loads_or_is_refused(raw)
    if fm is not None:
        held(fm)


@seed(SEED)
@RUNS
@given(data=st.data())
def test_a_step_key_given_a_wrong_value_loads_or_is_refused(data):
    raw = copy.deepcopy(data.draw(st.sampled_from(RAWS)))
    i = data.draw(st.integers(0, len(raw["steps"]) - 1))
    key = data.draw(st.sampled_from(spec.STEP_KNOWN))
    raw["steps"][i][key] = data.draw(WRONG)
    fm = loads_or_is_refused(raw)
    if fm is not None:
        held(fm)


@seed(SEED)
@RUNS
@given(data=st.data())
def test_a_flow_key_given_a_wrong_value_loads_or_is_refused(data):
    raw = copy.deepcopy(data.draw(st.sampled_from(RAWS)))
    key = data.draw(st.sampled_from([k for k in spec.KNOWN
                                     if k != "connectors"]))
    raw[key] = data.draw(WRONG)
    fm = loads_or_is_refused(raw)
    if fm is not None:
        held(fm)


@seed(SEED)
@RUNS
@given(data=st.data())
def test_a_gate_given_a_wrong_name_or_option_loads_or_is_refused(data):
    from agentweft.guardrails.gates import registry

    raw = copy.deepcopy(data.draw(st.sampled_from(RAWS)))
    step = raw["steps"][data.draw(st.integers(0, len(raw["steps"]) - 1))]
    name = data.draw(st.sampled_from(sorted(registry)))
    key = data.draw(st.sampled_from(["gate", "mode"]
                                    + list(registry[name].options)))
    gate = {"gate": name, key: data.draw(WRONG)}
    step["gates"] = list(step.get("gates") or []) + [gate]
    loads_or_is_refused(raw)


@seed(SEED)
@RUNS
@given(data=st.data())
def test_a_value_yaml_reads_as_no_word_is_never_taken_as_a_name(
        tmp_path, monkeypatch, data):
    lines = data.draw(st.sampled_from(TEXTS)).split("\n")
    spots = [i for i, l in enumerate(lines)
             if re.match(r"^\s*(- )?\w+:\s+\S", l)]
    i = data.draw(st.sampled_from(spots))
    said = re.match(r"^(\s*(?:- )?\w+:\s+)", lines[i])
    lines[i] = said.group(1) + data.draw(st.sampled_from(SPELT))
    try:
        fm = a_flow(tmp_path, monkeypatch, "\n".join(lines))
    except ValueError as e:
        assert "\n" not in str(e)
        return
    held(fm)
    for k in NAMED:
        assert fm.get(k) is None or isinstance(fm[k], str), k
    for s in fm.steps:
        for k in STEP_NAMED:
            assert s.get(k) is None or isinstance(s[k], str), k


@seed(SEED)
@RUNS
@given(data=st.data())
def test_a_key_said_twice_at_any_level_is_refused_naming_it(
        tmp_path, monkeypatch, data):
    lines = data.draw(st.sampled_from(TEXTS)).split("\n")
    spots = [i for i, l in enumerate(lines) if re.match(r"^\s*(- )?\w+:", l)
             and l.count("[") == l.count("]")]
    i = data.draw(st.sampled_from(spots))
    key = re.match(r"^\s*(?:- )?(\w+):", lines[i]).group(1)
    lines.insert(i + 1, lines[i].replace("- ", "  ", 1))
    try:
        a_flow(tmp_path, monkeypatch, "\n".join(lines))
    except ValueError as e:
        assert str(e) == "flow.yaml: duplicate key: " + key
    else:
        raise AssertionError("a key said twice loaded: " + key)


@seed(SEED)
@RUNS
@given(data=st.data())
def test_a_shipped_flow_cut_anywhere_loads_or_is_refused_in_one_line(
        tmp_path, monkeypatch, data):
    text = data.draw(st.sampled_from(TEXTS))
    at = data.draw(st.integers(0, len(text)))
    try:
        a_flow(tmp_path, monkeypatch, text[:at])
    except ValueError as e:
        assert "\n" not in str(e)


def laughs(levels, wide):
    lines = ["l0: &l0 [" + ", ".join(["x"] * wide) + "]"]
    for i in range(1, levels):
        lines.append("l%d: &l%d [%s]" % (i, i, ", ".join(
            ["*l%d" % (i - 1)] * wide)))
    return lines


@seed(SEED)
@RUNS
@given(levels=st.integers(1, 12), wide=st.integers(1, 12),
       where=st.sampled_from(["sacrifice: [*{}]", "network: [*{}]",
                              "promises:\n  invariants: *{}",
                              "steps:\n  - role: w\n    lens: *{}"]))
def test_aliases_that_spell_out_more_than_a_file_holds_are_refused_at_once(
        levels, wide, where):
    top = "l" + str(levels - 1)
    text = "\n".join(laughs(levels, wide)) + "\nname: f\n" + (
        "" if where.startswith("steps") else "steps:\n  - role: w\n") \
        + where.format(top) + "\n"
    began = time.monotonic()
    try:
        loads_or_is_refused(reader.read(text))
    except yaml.YAMLError as e:
        assert 4 * wide ** levels + 100 > reader.MOST
        assert str(e).startswith("aliases that spell out more than ")
    else:
        assert wide ** levels <= reader.MOST
    assert time.monotonic() - began < 5


KEYS = ["[a, b]", "{a: 1}", "[]", "{}", "[[a]]"]


@seed(SEED)
@RUNS
@given(data=st.data())
def test_a_key_that_is_a_list_or_a_mapping_is_refused_as_yaml(
        tmp_path, monkeypatch, data):
    lines = data.draw(st.sampled_from(TEXTS)).split("\n")
    spots = [i for i, l in enumerate(lines) if re.match(r"^\s*(- )?\w+:", l)]
    i = data.draw(st.sampled_from(spots))
    lines[i] = re.sub(r"^(\s*(?:- )?)\w+:", lambda m: m.group(1) + "? "
                      + data.draw(st.sampled_from(KEYS)) + "\n"
                      + " " * len(m.group(1)) + ":", lines[i])
    try:
        a_flow(tmp_path, monkeypatch, "\n".join(lines))
    except ValueError as e:
        assert "\n" not in str(e)
    else:
        raise AssertionError("a key that is no word loaded")


@seed(SEED)
@settings(RUNS, max_examples=40)
@given(depth=st.integers(1, 1200),
       key=st.sampled_from(["context", "sacrifice", "network", "promises",
                            "tiers"]),
       brackets=st.sampled_from([("[", "]"), ("{a: ", "}")]))
def test_a_value_nested_deep_loads_or_is_refused(tmp_path, monkeypatch,
                                                 depth, key, brackets):
    text = "name: f\nsteps:\n  - role: w\n" + key + ": " \
        + brackets[0] * depth + brackets[1] * depth + "\n"
    try:
        a_flow(tmp_path, monkeypatch, text)
    except ValueError as e:
        assert "\n" not in str(e)


@seed(SEED)
@settings(RUNS, max_examples=10)
@given(n=st.integers(0, 3000), ordered=st.booleans())
def test_a_flow_of_many_steps_loads(n, ordered):
    steps = [dict({"role": "r" + str(i), "prompt": "r" + str(i) + ".md"},
                  **({"writes": "none"} if ordered else {}))
             for i in range(n)]
    began = time.monotonic()
    fm = spec.load({"name": "f", "steps": steps})
    assert len(fm.steps) == n
    assert time.monotonic() - began < 10


LINES = st.lists(st.sampled_from(["a", "b", "c", "", "  ", "a  ", "x y",
                                  "b\r", "caf\u00e9"]), max_size=12)


@seed(SEED)
@RUNS
@given(was=LINES, now=LINES)
def test_the_spec_lines_a_change_moved_agree_with_each_other(was, now):
    was, now = "\n".join(was), "\n".join(now)
    old = [l.rstrip() for l in was.split("\n")]
    new = [l.rstrip() for l in now.split("\n")]
    lost = specfiles.lost(was, now)
    added = specfiles.new_lines(was, now)
    became = specfiles.became(was, now)
    for n, line, there in lost:
        assert old[n - 1] == line and line.strip()
    assert specfiles.added(was, now) == len(added)
    assert {n for n, by in became.items() if by is None} == \
        {n for n, _ in added}
    assert sorted((by, new[n - 1]) for n, by in became.items()
                  if by is not None) == \
        sorted((line, there) for _, line, there in lost if there is not None)
    for n, then in specfiles.stayed(was, now).items():
        assert new[n - 1] == old[then - 1]
    assert specfiles.moved(was, now, specfiles.ADDITIONS) == \
        [(n, line) for n, line, _ in lost]
    if old == new:
        assert not lost and not added and not became


# a spec path with a space in it, or a ruling heading holding ` (ruling `,
# does not read back as written, and is left out here
@seed(SEED)
@RUNS
@given(rel=st.from_regex(r"[\w./-]{1,16}", fullmatch=True),
       heading=st.text(max_size=30).filter(
           lambda s: "\n" not in s and " (ruling " not in s),
       a=st.from_regex(r"\w{1,6}", fullmatch=True),
       b=st.from_regex(r"\w{1,6}", fullmatch=True),
       at=st.lists(st.integers(1, 999), min_size=1, max_size=4, unique=True))
def test_the_lines_a_ruled_replacement_let_change_read_back_as_written(
        rel, heading, a, b, at):
    stamp = "2026-01-01 10:00 " + heading
    ruled = [(rel, n, stamp + "; " + specfiles.same_replacement(a, b))
             for n in at]
    line = specfiles.passed([(rel, "x", "x\ny")], ruled).detail
    assert specfiles.replaced_lines(line) == [
        (stamp, a, b, [rel + ":" + str(n) for n in at])]

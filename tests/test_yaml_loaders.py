"""every yaml file an operator writes is read by one reader: two of one key
are refused, never the second kept unnoticed, and a file nested past what the
parser can follow is refused like any other bad yaml, naming the file, never
a traceback."""
import sys

import pytest
import yaml

sys.path.insert(0, ".")


@pytest.mark.parametrize("text", ["[" * 5000, "a:" + " {a:" * 5000],
                         ids=["list", "mapping"])
def test_a_file_nested_too_deep_is_refused_as_yaml_not_a_recursion_error(
        text):
    from agentweft.flow import reader

    with pytest.raises(yaml.YAMLError) as e:
        reader.read(text)
    assert str(e.value) == "nested too deep to read"


def laughs(levels):
    """-> a file of a few lines whose aliases name nine values at each
    level: nine to the `levels` values once they are spelt out."""
    lines = ["l0: &l0 [x, x, x, x, x, x, x, x, x]"]
    for i in range(1, levels):
        lines.append("l%d: &l%d [%s]" % (i, i, ", ".join(
            ["*l%d" % (i - 1)] * 9)))
    return "\n".join(lines) + "\nname: f\nsteps:\n  - role: worker\n" \
        + "sacrifice: [*l%d]\n" % (levels - 1)


def test_a_file_whose_aliases_spell_out_too_many_values_is_refused_as_yaml():
    from agentweft.flow import reader

    with pytest.raises(yaml.YAMLError) as e:
        reader.read(laughs(9))
    assert str(e.value) == ("aliases that spell out more than 100000 values:"
                            " too many to read")


def test_a_file_whose_aliases_spell_out_a_few_values_reads_as_before():
    from agentweft.flow import reader

    assert reader.read(laughs(3))["l1"][8] == ["x"] * 9


@pytest.mark.parametrize("text, said", [
    ("? [a, b]\n: 1\nname: f\n",
     "line 1: a key should be a word or a number, not a list"),
    ("name: f\nsteps:\n  - role: worker\n"
     "    preflight: {? {mode: park} : 1}\n",
     "line 4: a key should be a word or a number, not a mapping")],
    ids=["list", "mapping"])
def test_a_key_that_is_a_list_or_a_mapping_is_refused_as_yaml_not_a_type_error(
        text, said):
    from agentweft.flow import reader

    with pytest.raises(yaml.YAMLError) as e:
        reader.read(text)
    assert str(e.value) == said


CONNECTOR = ("version: 1\nconnectors:\n  mine:\n    adapter: claude-cli\n"
             "    endpoint: {kind: anthropic}\n    auth: {kind: login}\n")


@pytest.mark.parametrize("text, said", [
    (CONNECTOR + "    models: {strong: {model: m-one}}\n"
     "    models: {strong: {model: m-two}}\n", "duplicate key: models"),
    (CONNECTOR + "connectors: {}\n", "duplicate key: connectors"),
    ("version: 1\nselect: " + "[" * 5000, "nested too deep to read"),
], ids=["models-twice", "connectors-twice", "nested-too-deep"])
def test_a_connectors_file_that_says_one_key_twice_is_refused_naming_it(
        tmp_path, monkeypatch, text, said):
    from agentweft.providers import connectors

    path = tmp_path / "connectors.yml"
    path.write_text(text, encoding="utf-8")
    monkeypatch.setenv(connectors.ENV, str(path))
    with pytest.raises(ValueError) as e:
        connectors.operator()
    assert str(e.value) == str(path) + ": could not be read: " + said


@pytest.mark.parametrize("written, said", [
    (b"connectors:\n  claude: {strong: a}\nconnectors: {}\n",
     "duplicate key: connectors"),
    (b"connectors: " + b"[" * 5000, "nested too deep to read"),
    (b"connectors:\n  caf\xe9: {}\n", "not utf-8"),
], ids=["connectors-twice", "nested-too-deep", "cp1252"])
def test_a_tier_table_that_cannot_be_read_as_written_is_refused_naming_it(
        tmp_path, written, said):
    from agentweft import tiers

    path = tmp_path / "tiers.yaml"
    path.write_bytes(written)
    with pytest.raises(ValueError) as e:
        tiers.load(path)
    assert str(e.value).startswith(str(path) + " ")
    assert said in str(e.value)


@pytest.mark.parametrize("text", ["", "- planner.md\n", "just words\n",
                                  "7\n"],
                         ids=["empty", "list", "string", "number"])
def test_a_flow_file_that_is_not_a_mapping_is_refused_naming_it(text):
    from agentweft.flow import reader, spec

    with pytest.raises(ValueError) as e:
        spec.load(reader.read(text))
    assert str(e.value) == "flow.yaml: should be a mapping"


@pytest.mark.parametrize("text", [
    "name: x\nsteps: [a.md]\nsteps: [b.md]\n", "name: [x\n",
    "name: " + "[" * 5000], ids=["steps-twice", "not-yaml", "nested-too-deep"])
def test_a_flow_file_that_is_not_yaml_as_written_is_a_value_error(
        tmp_path, monkeypatch, text):
    import importlib

    from agentweft.runner import prompts

    config = importlib.import_module("agentweft.runner.config")

    (tmp_path / "f").mkdir()
    (tmp_path / "f" / "flow.yaml").write_text(text, encoding="utf-8")
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path)])
    with pytest.raises(ValueError) as e:
        config.config("f")
    assert "\n" not in str(e.value)


@pytest.mark.parametrize("text, said", [
    ("version: 1\n? [a]\n: 1\n", "line 2: a key should be a word or a number,"
     " not a list"),
    ("version: 1\n? {a: 1}\n: 1\n", "line 2: a key should be a word or a"
     " number, not a mapping"),
    ("version: 1\nselect: {default: 2026-02-30}\n", ""),
    ("version: " + "1" * 5000 + "\n", "Exceeds the limit (4300 digits)"),
], ids=["list-key", "mapping-key", "no-such-day", "too-many-digits"])
def test_an_operator_file_yaml_cannot_build_is_refused_naming_it(
        tmp_path, monkeypatch, text, said):
    from agentweft import tiers
    from agentweft.providers import connectors

    path = tmp_path / "connectors.yml"
    path.write_text(text, encoding="utf-8")
    monkeypatch.setenv(connectors.ENV, str(path))
    with pytest.raises(ValueError) as e:
        connectors.operator()
    assert str(e.value).startswith(str(path) + ": could not be read: ")
    assert said in str(e.value)
    table = tmp_path / "tiers.yaml"
    table.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError) as e:
        tiers.load(table)
    assert str(e.value).startswith(str(table) + " is not yaml as written: ")
    assert said in str(e.value)


def test_init_refuses_a_connectors_file_the_run_would_refuse(tmp_path):
    from agentweft.runner import init

    path = tmp_path / "connectors.yml"
    path.write_text(CONNECTOR + "    models: {strong: {model: m-one}}\n"
                    "    models: {strong: {model: m-two}}\n",
                    encoding="utf-8")
    with pytest.raises(ValueError) as e:
        init.own_file(path)
    assert str(e.value).startswith(str(path) + ": duplicate key: models;")


@pytest.mark.parametrize("text", [
    "name: f\nsteps:\n  - role:\n", "name: f\nsteps:\n  - role: 7\n",
    "name: f\nsteps:\n  - role: [a]\n",
    "name: f\nsteps:\n  - role: worker\n    prompt: 7\n",
    "name: f\nsteps:\n  - role: worker\n    prompt:\n",
    "name: f\nsteps: 7\n"],
    ids=["role-empty", "role-number", "role-list", "prompt-number",
         "prompt-empty", "steps-number"])
def test_a_flow_step_naming_its_role_or_prompt_with_no_name_is_refused(text):
    from agentweft.flow import reader, spec

    with pytest.raises(ValueError) as e:
        spec.load(reader.read(text))
    assert str(e.value).startswith("flow.yaml: ")


@pytest.mark.parametrize("text, said", [
    ("name: f\nlead: worker\nsteps:\n  - role:\n",
     "step 0: role should be a name"),
    ("name: f\nsacrifice: [worker]\nsteps:\n  - role: worker\n"
     "  - role: 7\n", "step 1: role should be a name"),
    ("name: f\nred_proof: own-step\nsteps:\n  - role: [a]\n"
     "    writes: product\n", "step 0: role should be a name"),
    ("name: f\nlead: worker\nsteps:\n  - role: other\n    prompt: 7\n",
     "step 0: prompt should be a file name"),
    ("name: f\nsteps:\n  - role: worker\n    gates:\n      - gate: [a]\n",
     "step 0: no such gate ['a']"),
    ("name: f\nsteps:\n  - role: worker\n    writes: tests\n    gates: 7\n",
     "step 0: gates should be a list")],
    ids=["role-empty-lead", "role-number-sacrifice", "role-list-red-proof",
         "prompt-number-lead", "gate-name-list", "gates-number-tests"])
def test_a_step_with_no_name_or_no_gate_name_is_refused_where_a_key_reads_it(
        text, said):
    from agentweft.flow import reader, spec

    with pytest.raises(ValueError) as e:
        spec.load(reader.read(text))
    assert str(e.value).startswith("flow.yaml: ")
    assert said in str(e.value)


def test_a_connector_merged_from_another_loads(tmp_path, monkeypatch):
    from agentweft.providers import connectors

    path = tmp_path / "connectors.yml"
    path.write_text(CONNECTOR.replace("  mine:", "  mine: &gw")
                    + "    models: {strong: {model: m-one}}\n"
                    "  other:\n    <<: *gw\n"
                    "    models: {strong: {model: m-two}}\n",
                    encoding="utf-8")
    monkeypatch.setenv(connectors.ENV, str(path))
    got = connectors.operator()["connectors"]
    assert got["other"] == dict(got["mine"],
                                models={"strong": {"model": "m-two"}})
    assert got["mine"]["models"] == {"strong": {"model": "m-one"}}


def test_a_price_merged_from_another_model_loads(tmp_path):
    from agentweft.guardrails import prices

    path = tmp_path / "prices.yaml"
    path.write_text(
        "source: https://prices.example\nchecked: 2026-10-12\n"
        "web_search_per_1000: 10\nmodels:\n  m-big: &big\n    input: 5\n"
        "    cache_write_5m: 6.25\n    cache_write_1h: 10\n"
        "    cache_read: 0.50\n    output: 25\n"
        "  m-own:\n    <<: *big\n    output: 30\n", encoding="utf-8")
    table = prices.load(path)
    assert table.rates("m-own").input == table.rates("m-big").input
    assert table.rates("m-own").output == table.rates("m-big").output * 30 / 25


def test_a_tier_table_merged_from_another_entry_loads(tmp_path):
    from agentweft import tiers

    path = tmp_path / "tiers.yaml"
    path.write_text("a: &a {strong: one, light: two}\n"
                    "b: {<<: *a, light: three}\n", encoding="utf-8")
    assert tiers.load(path)["b"] == {"strong": "one", "light": "three"}


@pytest.mark.parametrize("text, said", [
    ("a: &a {x: 1}\nb: {<<: *a, y: 1, y: 2}\n", "duplicate key: y"),
    ("b: {<<: {x: 1, x: 2}}\n", "duplicate key: x"),
    ("b: {<<: [{x: 1}, {y: 1, y: 2}]}\n", "duplicate key: y")],
    ids=["an-own-key", "in-the-merged", "in-one-of-a-list"])
def test_a_key_said_twice_beside_or_in_a_merge_is_still_refused(text, said):
    from agentweft.flow import reader

    with pytest.raises(reader.Refused) as e:
        reader.read(text)
    assert str(e.value) == said


def test_a_merge_of_no_mapping_is_refused_with_the_line_it_is_on():
    from agentweft.flow import reader

    with pytest.raises(yaml.YAMLError) as e:
        reader.read("a: 1\nb: {<<: 5}\n")
    assert reader.said(e.value).startswith("not yaml: line 2: expected a"
                                           " mapping")


@pytest.mark.parametrize("text", [
    "a: &a {x: 1, y: 2}\nb: {<<: *a}\n",
    "a: &a {x: 1, y: 2}\nb:\n  y: 3\n  <<: *a\n  z: 4\n",
    "a: &a {x: 1}\nb: &b {x: 2, y: 2}\nc: {<<: [*a, *b]}\n",
    "a: &a {x: 1}\nb: &b {<<: *a, x: 2}\nc: {<<: *b, y: 3}\nd: *b\n",
    "a: &a {deep: {x: [1, 2]}}\nb: {<<: *a}\nc: {<<: *a, deep: 1}\n",
    "b: {<<: {x: 1}, y: 2}\nc: {<<: []}\nd: {<<: {}}\n",
    '"<<": 1\nb: 2\n',
    "a: &a [1, 2]\nb: *a\nc: &c text\nd: *c\n",
    "a: |\n  two\n  lines\nb: >\n  one\n  line\nc: 'it''s'\nd: \"\\u00e9\"\n",
    "7: a\n2.5: b\ntrue: c\nnull: d\n2026-01-02: e\n",
    "a: 2026-01-02\nb: 2026-01-02T03:04:05Z\nc: ~\nd:\ne: 0x1f\nf: 1_000\n",
    "a: !!set {x, y}\nb: !!binary aGk=\n",
    "- a\n- {b: 1}\n- [c]\n", "just words\n", "", "--- {a: 1}\n...\n",
], ids=["merge", "own-key-first", "merge-of-two", "merge-of-a-merge",
        "nested-values", "merge-inline-or-empty", "quoted-merge-sign",
        "aliases", "strings", "keys-of-each-kind", "values-of-each-kind",
        "tags", "list", "text", "empty", "one-document"])
def test_what_safe_load_reads_with_no_key_twice_reads_the_same(text):
    from agentweft.flow import reader

    want, got = yaml.safe_load(text), reader.read(text)
    assert got == want
    if isinstance(want, dict):
        assert list(got) == list(want)


@pytest.mark.parametrize("name", ["guardrails/prices.yaml",
                                  "providers/tiers.yaml"])
def test_each_shipped_table_reads_as_safe_load_reads_it(name):
    from pathlib import Path

    import agentweft
    from agentweft.flow import reader

    text = (Path(agentweft.__file__).parent / name).read_text(
        encoding="utf-8")
    assert reader.read(text) == yaml.safe_load(text)


def test_merges_of_merges_never_grow_past_the_keys_they_name():
    from agentweft.flow import reader

    lines = ["l0: &l0 {x: 1, y: 2}"]
    for i in range(1, 30):
        lines.append("l%d: &l%d {<<: [%s]}" % (i, i, ", ".join(
            ["*l%d" % (i - 1)] * 9)))
    assert reader.read("\n".join(lines) + "\n")["l29"] == {"x": 1, "y": 2}


def test_a_long_file_with_one_alias_to_one_value_reads():
    from agentweft.flow import reader

    text = "a: &x [1]\nb: *x\nc: [" + ", ".join(["1"] * 100001) + "]\n"
    assert len(reader.read(text)["c"]) == 100001


def test_init_names_the_connectors_file_that_holds_a_date_that_is_no_day(
        tmp_path):
    from agentweft.runner import init

    path = tmp_path / "connectors.yml"
    path.write_text("version: 1\nselect: {default: 2026-02-30}\n",
                    encoding="utf-8")
    with pytest.raises(ValueError) as e:
        init.own_file(path)
    assert str(e.value).startswith(str(path) + ": could not be read: ")
    assert "nothing was written" in str(e.value)


@pytest.mark.parametrize("text", [
    "name: f\nwhen: 2026-02-30\n", "name: [x\n", "name: x\nname: y\n"],
    ids=["no-such-day", "not-yaml", "name-twice"])
def test_a_flow_file_that_yaml_cannot_read_is_refused_naming_it(
        tmp_path, monkeypatch, text):
    import importlib

    from agentweft.runner import prompts

    config = importlib.import_module("agentweft.runner.config")

    (tmp_path / "f").mkdir()
    (tmp_path / "f" / "flow.yaml").write_text(text, encoding="utf-8")
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path)])
    with pytest.raises(ValueError) as e:
        config.config("f")
    assert str(e.value).startswith("flow.yaml: ")


@pytest.mark.parametrize("said", [
    "{<<: *a, <<: *b}", "{<<: *b, <<: *a}", "{<<: *a, <<: *a}",
    "{<<: *a, z: 9, <<: *b, y: 8}", "{y: 8, <<: *a, <<: *b}",
    "{<<: [*a, *b], <<: *c}", "{<<: *c, <<: [*a, *b]}",
    '{<<: *a, "<<": 1}'],
    ids=["two", "the-other-way", "one-twice", "own-keys-between",
         "an-own-key-first", "a-list-then-one", "one-then-a-list",
         "a-quoted-sign-beside-it"])
def test_two_merges_in_one_mapping_read_as_safe_load_reads_them(said):
    from agentweft.flow import reader

    text = ("a: &a {x: 1, y: 1}\nb: &b {y: 2, z: 2}\nc: &c {z: 3, x: 3}\n"
            "d: " + said + "\n")
    want, got = yaml.safe_load(text), reader.read(text)
    assert got == want and list(got["d"]) == list(want["d"])


def test_a_key_said_twice_in_the_second_of_two_merges_is_refused():
    from agentweft.flow import reader

    with pytest.raises(reader.Refused) as e:
        reader.read("a: &a {x: 1}\nb: {<<: *a, <<: {y: 1, y: 2}}\n")
    assert str(e.value) == "duplicate key: y"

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
    ("version: 1\nselect: {default: 2026-02-30}\n",
     "day is out of range for month"),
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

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

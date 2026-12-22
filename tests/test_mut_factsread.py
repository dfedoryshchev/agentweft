"""how the facts read hook takes its arguments and the file a call opened,
held exactly: each case here kills a mutant the hook's own tests let
through."""
import pytest

from agentweft.guardrails import factsread


@pytest.mark.parametrize("argv, read", [
    (["p", "i", "l"], ("p", "i", "l", [])),
    (["p", "--handed", "F-0001,,F-0002", "i", "l"],
     ("p", "i", "l", ["F-0001", "F-0002"])),
    (["--handed", "F-0001", "--handed", "F-0002", "p"],
     ("p", "", "", ["F-0001", "F-0002"])),
    (["p", "i", "--handed"], ("p", "i", "--handed", [])),
    (["p"], ("p", "", "", []))],
    ids=["three", "ids handed between them", "handed twice",
         "handed with nothing after it", "one"])
def test_the_hooks_arguments(argv, read):
    assert factsread.arguments(argv) == read


def test_a_notebook_a_call_opened_is_its_target(tmp_path):
    (tmp_path / "a.ipynb").write_text("{}", encoding="utf-8")
    data = {"tool_name": "NotebookEdit", "cwd": str(tmp_path),
            "tool_input": {"notebook_path": "a.ipynb"}}
    assert factsread.target(data, str(tmp_path)) == "a.ipynb"
    data["tool_input"] = {"notebook_path": 5}
    assert factsread.target(data, str(tmp_path)) == ""

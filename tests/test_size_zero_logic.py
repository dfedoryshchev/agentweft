"""a named file with no logic lines is `not small` only because no risk map
says its blast is low: with no map the blast is unknown, never low, and a
change is small only with a low blast. given a map that ranks it cool, the
same change is small."""
import sys

sys.path.insert(0, ".")
from agentweft.mcp import preflight

NO_MAP = ("no risk map to rank the files against, so the blast radius is"
          " unknown")


def test_no_logic_lines_and_no_risk_map_is_not_small_for_the_blast_alone():
    got = preflight.size([("calc.py", [], 0)])
    assert (got["size"], got["blast"], got["logic"], got["logic_lines"]) == \
        (preflight.NOT_SMALL, "unknown", "low-logic", 0)
    assert got["why"] == [NO_MAP]
    assert preflight.size_line(got) == ("not small, unknown blast, low-logic: "
                                        + NO_MAP)


def test_the_same_file_with_a_map_that_ranks_it_cool_is_small():
    got = preflight.size([("calc.py", [], 0)], "calc.py 0.1\n")
    assert (got["size"], got["blast"], got["logic_lines"]) == \
        (preflight.SMALL, "low", 0)

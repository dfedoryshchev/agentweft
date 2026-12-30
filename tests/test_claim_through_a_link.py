"""a claim may name its test through a link to a folder of the place, or by
the short name windows gives a long folder. the proof keeps the file by the
path it is really at, so the claim is read as that one.
"""
import os
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import suitegates
from agentweft.runner import stops, wrongtest

from conftest import link_folder
from test_claim_is_checked import (  # noqa: F401
    SOUND, VERIFY, bench, claim, first_line, unseen, web)
from test_commit_modes import read
from test_suite_flows import A, CODED, WORKER, head_of
from test_suite_gates import put, said

LONG = "src/averylongfoldername"
FILE = LONG + "/a.test.ts"


def linked(place):
    put(place, ".git/info/exclude", "alias")
    link_folder(place / "alias", place / LONG)
    return "alias/a.test.ts"


def short(place):
    if os.name != "nt":
        pytest.skip("short names are windows' own")
    import ctypes

    got = ctypes.create_unicode_buffer(600)
    ctypes.windll.kernel32.GetShortPathNameW(str(place / LONG), got, 600)
    name = os.path.basename(got.value)
    if "~" not in name:
        pytest.skip("this drive keeps no short names")
    return "src/" + name + "/a.test.ts"


@pytest.mark.parametrize("name", [linked, short])
def test_another_name_of_a_folder_is_the_one_file(bench, name):
    put(bench.place, FILE, "count")
    spelt = name(bench.place)
    for one in (spelt, spelt.replace("/", "\\"), "./" + spelt,
                str(bench.place / spelt)):
        assert wrongtest.from_place(one + "::x", bench.place) == FILE + "::x"
        # as the gates read the TEST: line
        assert suitegates.named("TEST: " + spelt, bench.place) == ([FILE], [])
    both = claim(SOUND, spelt) + claim(SOUND, FILE)
    assert len(wrongtest.claims(both, bench.place)) == 1
    # a file that is not there yet, or no more
    assert wrongtest.from_place(spelt.replace("a.test", "b.test"),
                                bench.place) == LONG + "/b.test.ts"


@pytest.mark.parametrize("name", [linked, short])
def test_a_test_called_wrong_by_another_name_leaves_the_proof(web, name):
    (web.place / LONG).mkdir()
    spelt = name(web.place)
    code, asked = web.run("fix-with-test", dict({
        "worker.md": [said(FILE)], "patcher.md": [claim(SOUND, spelt),
                                                  WORKER]}, **VERIFY), {
        "worker.md": [[(FILE, "count")], [(FILE, "other")]],
        "patcher.md": [[CODED]]})
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert asked[:4] == ["worker.md", "patcher.md"] * 2
    assert first_line(web) == unseen(SOUND).replace(A, FILE)
    assert ": 0 written first and red; 1 more, not shown red" in head_of(web)


def test_a_link_that_leads_out_of_the_place_is_no_test_of_the_run(bench):
    out = bench.place.parent / "elsewhere"
    put(out, "a.test.ts", "count")
    link_folder(bench.place / "away", out)
    assert wrongtest.from_place("away/a.test.ts", bench.place) \
        == "away/a.test.ts"
    assert not wrongtest.born(bench.start, "away/a.test.ts")

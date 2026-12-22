"""what the coverage gate says when it cannot count, where it looks with no
workdir, and the edges of its two clocks and its floor, held exactly: each
case here kills a mutant the gate's own tests let through."""
import errno
import os
import xml.etree.ElementTree as ET

import pytest

from agentweft.guardrails import gates
from agentweft.guardrails.redorder import Order
from agentweft.orchestrate import workflow


def report(lines):
    """a cobertura report: `lines` is [(filename, [(number, hits)])], one
    class each, so a filename may come twice."""
    classes = ""
    for name, rows in lines:
        cells = "".join('<line number="' + n + '" hits="' + h + '"/>'
                        for n, h in rows)
        classes += ('<class name="c" filename="' + name + '"><lines>' + cells
                    + "</lines></class>")
    return ('<coverage><packages><package name="p"><classes>' + classes
            + "</classes></package></packages></coverage>")


@pytest.fixture
def work(tmp_path, monkeypatch):
    home = tmp_path / "orchestrate"
    home.mkdir()
    monkeypatch.setattr(workflow, "ROOT", [str(home)])
    (home / "project.yml").write_text(
        "project:\n  name: here\ncoverage:\n  overall: 80\n  critical: 99\n",
        encoding="utf-8")
    place = tmp_path / "work"
    place.mkdir()
    return place


def gate(work, **opts):
    return gates.build(dict({"gate": "coverage"}, **opts), where=work)


def write(work, text, name="coverage.xml"):
    (work / name).write_text(text, encoding="utf-8")


def test_options_it_does_not_know_are_named_each(work):
    r = gate(work, kind="x", rate=1).run("")
    assert r.broke
    assert r.detail == ("unknown option kind, rate. the number comes from"
                        " project.yml")


def test_no_project_yml_names_where_it_looked(tmp_path, monkeypatch):
    monkeypatch.setattr(workflow, "ROOT", [str(tmp_path / "orchestrate")])
    r = gate(tmp_path).run("")
    assert r.broke
    assert r.detail == ("no project.yml at " + str(tmp_path / "orchestrate"
                                                   / "project.yml")
                        + ", so there is no floor")


def test_a_gate_with_no_workdir_reads_the_report_where_it_runs(
        work, monkeypatch):
    write(work, report([("a.py", [("1", "1"), ("2", "1")])]))
    monkeypatch.chdir(work)
    r = gates.build({"gate": "coverage"}).run("")
    assert r
    assert r.detail == "100% of 2 lines, overall floor is 80"


def test_a_missing_report_names_its_path(work):
    r = gate(work).run("")
    where = str(work / "coverage.xml")
    assert not r
    assert r.detail == "no coverage report at " + where
    assert r.issue == ("could not read the coverage report: there is none at "
                       + where)


def test_a_folder_where_the_report_goes_says_why_it_cannot_read(work):
    (work / "coverage.xml").mkdir()
    r = gate(work).run("")
    why = os.strerror(errno.EACCES if os.name == "nt" else errno.EISDIR)
    assert not r
    assert r.detail == "cannot read coverage.xml: " + why
    assert r.issue == "could not read the coverage report coverage.xml: " + why


def test_a_report_that_is_not_xml_says_what_the_parser_said(work):
    write(work, "<coverage")
    try:
        ET.parse(str(work / "coverage.xml"))
    except ET.ParseError as e:
        why = str(e)
    r = gate(work).run("")
    assert not r
    assert r.detail == "cannot read coverage.xml: " + why
    assert r.issue == "could not read the coverage report coverage.xml: " + why


@pytest.mark.parametrize("began, old", [
    (1000.0, False), (1000.5, True), (None, False)],
    ids=["at the edge of the slack", "past it", "a gate no run made"])
def test_a_report_is_old_past_the_slack_before_the_run_began(work, began,
                                                             old):
    write(work, report([("a.py", [("1", "1")])]))
    os.utime(str(work / "coverage.xml"), (998, 998))
    g = gate(work)
    if began is not None:
        g.order = Order(None)
        g.order.began = began
    r = g.run("")
    assert r.ok and bool(r.would) is old


@pytest.mark.parametrize("number, hits", [
    ("", "1"), ("1", "x"), ("1", "X1"), ("1", "")],
    ids=["no number", "hits not a number", "hits after a letter", "no hits"])
def test_a_line_it_cannot_count_is_named_with_both_values(work, number, hits):
    write(work, report([("a.py", [(number, hits)])]))
    r = gate(work).run("")
    assert not r
    assert r.detail == ("a line in coverage.xml has number " + repr(number)
                        + " and hits " + repr(hits))
    assert r.issue == ("could not count the coverage report coverage.xml: a"
                       " line with no number or no hit count")


def test_no_lines_at_all_names_no_paths(work):
    write(work, report([]))
    r = gate(work).run("")
    assert not r
    assert r.detail == "no lines in coverage.xml"


def test_no_lines_under_the_paths_names_each(work):
    write(work, report([("a.py", [("1", "1")])]))
    r = gate(work, floor="critical", paths=["pay/*", "auth/*"]).run("")
    assert not r
    assert r.detail == "no lines in coverage.xml under pay/*, auth/*"


def test_a_line_is_covered_when_any_copy_of_its_file_hit_it(work):
    write(work, report([("a.py", [("1", "1")]), ("a.py", [("1", "0")])]))
    r = gate(work).run("")
    assert r
    assert r.detail == "100% of 1 lines, overall floor is 80"


def test_just_under_the_floor_fails(work):
    rows = [(str(n), "1" if n <= 50 else "0") for n in range(1, 52)]
    write(work, report([("a.py", rows)]))
    r = gate(work, floor="critical", paths=["a.py"]).run("")
    assert not r
    assert r.detail == "98% of 51 lines, critical floor is 99"

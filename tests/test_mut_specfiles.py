"""how the spec-files gate counts the lines a spec file gained, which line of
it each new one stands in for and where the lines it kept moved, held
exactly: each case here kills a mutant the gate's own tests let through."""
import pytest

from agentweft.guardrails import specfiles


@pytest.mark.parametrize("was, now, n", [
    ("a\nb", "a\nb", 0),
    ("a\nb", "a\nb\nc", 1),
    ("a\nb\nc", "x\na\nb\ny\nc", 2),
    ("a\nb\nc", "a\nB\nc", 0),
    ("a\nb\nc", "a\nB\nC2\nc", 1),
    ("a", "a\n\n\nb", 1),
    ("a b\nc", "a b\nc\nd", 1)],
    ids=["nothing", "a line at the end", "lines in two places",
         "a line rewritten", "a line rewritten as two",
         "blank lines left out", "a line with a space in it"])
def test_the_lines_a_spec_file_gained(was, now, n):
    assert specfiles.added(was, now) == n


@pytest.mark.parametrize("sign", ["\r", "\v", "\f", "\x1c", "\x85", "\u2028",
                                  "\u2029"])
def test_a_line_break_of_any_kind_inside_a_rewritten_line_adds_one(sign):
    def closed(was, now):
        return specfiles.closed("SPEC.md", was, now, {("SPEC.md", 2)})
    was = "# a\n- b\n- c\n"
    now = was.replace("- b", "- new" + sign + "- more")
    assert closed(was, now) == ["SPEC.md:2 (added)"]
    assert specfiles.added(was, now) == 1
    assert closed(was, was.replace("- b", "- new" + sign)) == []
    held = was.replace("- b", "- b" + sign + "- as it was")
    assert closed(held, held.replace("- b", "- new")) == []


def test_each_new_line_stands_in_for_the_line_it_rewrote_or_none():
    assert specfiles.became("a\nb\nc", "a\nB\nc\n\nd") == {2: "b", 5: None}


def test_a_kept_line_is_found_where_new_lines_moved_it():
    assert specfiles.stayed("a\nb", "x\na  \nb") == {2: 1, 3: 2}


@pytest.mark.parametrize("was, now, said", [
    ("  a\nb", "a\nb", {1: "  a"}),
    ("a\nb", "  a\nb", {1: "a"})],
    ids=["indentation taken off", "indentation put on"])
def test_a_line_whose_indentation_changed_is_a_line_rewritten(was, now, said):
    assert specfiles.became(was, now) == said


def test_an_indented_line_kept_is_found_where_it_moved():
    assert specfiles.stayed("  a", "x\n  a") == {2: 1}


@pytest.mark.parametrize("rel, heading", [
    ("docs/spec notes.md", "rename it"),
    ("docs/api.md", "keep it (ruling stands)"),
    ("docs/api.md", "as docs/b.md:4 (ruling stands)"),
    ("docs/spec notes.md", "as said (ruling one), then more")],
    ids=["a path with a space", "a heading holding the marker",
         "a heading holding a line and the marker", "both"])
def test_each_line_a_ruled_replacement_let_change_is_read_back(rel,
                                                               heading):
    stamp = "2026-01-01 10:00 " + heading
    other = "2026-01-01 09:00 other, (ruling x)"
    ruled = [("docs/a b.md", 1, other),
             (rel, 3, stamp + "; " + specfiles.same_replacement("qty", "n")),
             (rel, 5, stamp + "; " + specfiles.same_replacement("qty", "n"))]
    line = specfiles.passed([(rel, "x", "x\ny")], ruled).detail
    assert specfiles.replaced_lines(line) == [
        (stamp, "qty", "n", [rel + ":3", rel + ":5"])]

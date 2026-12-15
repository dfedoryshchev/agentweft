import posixpath

import pytest

from agentweft.guardrails import shellwrite

NL = chr(10)


@pytest.fixture
def place(tmp_path):
    for rel in ("a.py", "pkg/repo.py", "pkg/items.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("def f():" + NL + "    return 1" + NL,
                                    encoding="utf-8")
    return tmp_path.as_posix()


def read_paths(found):
    return set(p for _, paths in found[0] for p in paths)


@pytest.mark.parametrize("command, rel", [
    ("a'wk' 'NR<5' a.py", "a.py"),
    ("$'awk' 'NR<5' a.py", "a.py"),
    ("sudo -u root awk 'NR<5' a.py", "a.py"),
    ("pushd pkg; popd; less a.py", "a.py"),
    ("(cd pkg) && less a.py", "a.py"),
    ("cd pkg | true; awk 'NR<5' a.py", "a.py"),
    ("cat <<EOF" + NL + "$(less a.py" + NL + ")" + NL + "EOF", "a.py"),
    ("diff /dev/null <(awk 'NR<5' a.py" + NL + ")", "a.py"),
    ("bash -c -- 'awk '\"'\"'NR<5'\"'\"' a.py'", "a.py"),
    ("x=$(cat > /dev/null <<'EOF'" + NL + "hello" + NL + "EOF" + NL
     + "awk 'NR<5' a.py" + NL + ")", "a.py"),
])
def test_a_reader_on_a_file_of_the_place_is_always_seen(command, rel,
                                                         place):
    found = shellwrite.shell_reads(command, place)
    want = posixpath.normpath(place + "/" + rel)
    assert found[1] or want in read_paths(found), found


@pytest.mark.parametrize("command", [
    "nice echo cat a.py",
    "x=$(x=$(cat > /tmp/aw-fuzz-x.txt <<'EOF'" + NL + "hi" + NL + "EOF" + NL
    + ")" + NL + ")",
])
def test_a_line_with_no_reader_reads_nothing(command, place):
    assert shellwrite.shell_reads(command, place) == ([], False)


@pytest.mark.parametrize("command", [
    pytest.param("echo " + "$(" * 1000 + "cat a.py" + ")" * 1000,
                 id="1000-nested-substitutions"),
    pytest.param("echo " + "\"$(" * 1000 + "cat a.py" + ")\"" * 1000,
                 id="1000-nested-quoted-substitutions"),
])
def test_the_check_raises_nothing_but_value_error(command, place):
    raised = None
    try:
        shellwrite.shell_reads(command, place)
    except ValueError:
        pass
    except Exception as e:
        # kept out of the except block, so a failure does not print a
        # thousand frames
        raised = type(e).__name__
    assert raised is None


@pytest.mark.parametrize("command, rels", [
    ("cat -Path:a.py", ["a.py"]),
    ("Push-Location pkg; Pop-Location; cat a.py", ["a.py"]),
    ("cat a.py, pkg/items.py", ["a.py", "pkg/items.py"]),
    ("$((cat 'a.py'))", ["a.py"]),
])
def test_a_ps_reader_on_a_file_of_the_place_is_always_seen(command, rels,
                                                            place):
    found = shellwrite.shell_reads(command, place, ps=True)
    want = set(posixpath.normpath(place + "/" + r) for r in rels)
    assert found[1] or want <= read_paths(found), found

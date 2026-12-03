"""the place shapes the retro fence is held to, one line each: what the place
holds before the retro's go, what the go does, and what the fence leaves.
a line that needs a POSIX file system, or a Windows one, is skipped on the
other, and the skips are counted so none is silent."""
import os
import subprocess
import sys
import threading
import types

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import retrofence, snapshot
from agentweft.runner import upkeep
from test_commit_modes import git
from test_retro_fence import START, a_repo, put_all

NL = chr(10)
POSIX = "posix"
WINDOWS = "nt"
HOLDS = types.SimpleNamespace(holds=lambda line: "")
LINES = {}


def line(name, only=None):
    def mark(fn):
        LINES[name] = (only, fn)
        return fn
    return mark


def place(tmp_path, files=None, commit=True, name="repo"):
    return a_repo(tmp_path / name, dict(START, **(files or {})), commit)


def held_by(where, go, **kwargs):
    """-> (the Before kept, the Fenced held) for `go` run between them: a
    callable on the place, or files for `put_all`."""
    before = retrofence.keep(where, own=where / "runs",
                             start=snapshot.take(where))
    go(where) if callable(go) else put_all(where, go)
    return before, retrofence.hold(before, **kwargs)


def gates(out):
    return dict((e["path"], (e["class"], e["gate"])) for e in out.entries)


def whys(out):
    return dict((e["path"], e["why"]) for e in out.entries)


def put_bytes(where, rel, data):
    path = where / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def committed(where, message="more"):
    git(where, "add", "-A")
    git(where, "commit", "-qm", message)


def within(seconds, fn):
    """-> what `fn` returned, failing when it is still running after
    `seconds` (a read that blocks on a pipe never returns)."""
    got = []
    reader = threading.Thread(target=lambda: got.append(fn()), daemon=True)
    reader.start()
    reader.join(seconds)
    assert not reader.is_alive(), "still reading after " + str(seconds) + "s"
    return got[0]


def unreadable(monkeypatch, name):
    real = retrofence._read

    def read(path):
        if os.path.basename(str(path)) == name:
            return None
        return real(path)
    monkeypatch.setattr(retrofence, "_read", read)
    return real


# A. regular files: the built behaviour, held so the model cannot move it

@line("a1 a tracked doc edited and explained is kept")
def _a1(tmp_path, monkeypatch):
    name = "docs/caf" + chr(0xE9) + " notes.md"
    where = place(tmp_path, {name: "old" + NL})
    said = upkeep.edits_of(NL.join([
        "EDITS", "edit: " + name.replace("/", "\\"), "  why: it went stale",
        "  gap: no step read it", '  evidence: app.py:1 "x = 1"',
        "END EDITS", ""]))
    _, out = held_by(where, {name: "new" + NL}, explained=said, record=HOLDS)
    assert gates(out) == {name: ("doc", "kept")}
    assert out.kept()[0]["because"] == "it went stale"


@line("a2 a tracked product file edited is put back byte for byte")
def _a2(tmp_path, monkeypatch):
    rel = "src/sub dir/m" + chr(0xE9) + "t a.py"
    where = place(tmp_path)
    put_bytes(where, rel, b"x = 1\r\ny = 2")
    committed(where)
    _, out = held_by(where, lambda w: put_bytes(w, rel, b"x = 3\n"))
    assert gates(out) == {rel: ("product", "restored")}
    assert (where / rel).read_bytes() == b"x = 1\r\ny = 2"


@line("a3 a new doc stays, a new product file goes and its new folders stay")
def _a3(tmp_path, monkeypatch):
    where = place(tmp_path)
    _, out = held_by(where, {"docs/new.md": "new" + NL,
                             "deep/er/new.py": "x = 1" + NL})
    assert gates(out) == {"docs/new.md": ("doc", "kept"),
                          "deep/er/new.py": ("product", "restored")}
    assert not (where / "deep" / "er" / "new.py").exists()
    assert (where / "deep" / "er").is_dir()


@line("a4 a removed doc and a removed product file are put back")
def _a4(tmp_path, monkeypatch):
    where = place(tmp_path, {"docs/a.md": "a" + NL})
    _, out = held_by(where, {"docs/a.md": None, "app.py": None})
    assert gates(out) == {"docs/a.md": ("doc", "restored"),
                          "app.py": ("product", "restored")}
    assert whys(out)["docs/a.md"] == retrofence.GONE
    assert (where / "docs" / "a.md").read_text(encoding="utf-8") == "a" + NL
    assert (where / "app.py").read_text(encoding="utf-8") == START["app.py"]


@line("a5 a file dirty before the run goes back to the operator's bytes")
def _a5(tmp_path, monkeypatch):
    where = place(tmp_path)
    mine = "# mine, not committed" + NL
    put_all(where, {"README.md": mine})
    _, out = held_by(where, {"README.md": "# the retro's" + NL})
    assert gates(out) == {"README.md": ("dirty before the run", "restored")}
    assert (where / "README.md").read_text(encoding="utf-8") == mine


@line("a6 an empty file edited and a file emptied are put back")
def _a6(tmp_path, monkeypatch):
    where = place(tmp_path, {"empty.py": "", "full.py": "x = 1" + NL})
    _, out = held_by(where, {"empty.py": "y = 1" + NL, "full.py": ""})
    assert gates(out) == {"empty.py": ("product", "restored"),
                          "full.py": ("product", "restored")}
    assert (where / "empty.py").read_bytes() == b""
    assert (where / "full.py").read_bytes() == b"x = 1" + NL.encode()


@line("a7 a file that is not utf-8 is put back, and kept it is not patched")
def _a7(tmp_path, monkeypatch):
    where = place(tmp_path)
    put_bytes(where, "blob.bin", b"\xff\xfe\x00\x01")
    committed(where)

    def go(w):
        put_bytes(w, "blob.bin", b"\xff\x00")
        put_bytes(w, "docs/latin.md", b"caf\xe9" + NL.encode())
    before, out = held_by(where, go)
    assert gates(out) == {"blob.bin": ("product", "restored"),
                          "docs/latin.md": ("doc", "kept")}
    assert (where / "blob.bin").read_bytes() == b"\xff\xfe\x00\x01"
    assert "# not in the patch, not text: docs/latin.md" in \
        retrofence.patch_of(out, before)


@line("a8 a file rewritten to the same bytes leaves no entry")
def _a8(tmp_path, monkeypatch):
    where = place(tmp_path)
    _, out = held_by(where, {"README.md": START["README.md"],
                             "app.py": START["app.py"]})
    assert out.entries == []


@line("a9 the runner's own folder leaves no entry")
def _a9(tmp_path, monkeypatch):
    where = place(tmp_path)
    put_all(where, {"runs/run-1/a.md": "a" + NL})
    _, out = held_by(where, {"runs/run-1/a.md": "b" + NL,
                             "runs/run-2/x.py": "x" + NL})
    assert out.entries == []


@line("a10 a place in a subfolder of the repo, and one that is a worktree")
def _a10(tmp_path, monkeypatch):
    repo = place(tmp_path, {"sub/README.md": "sub" + NL,
                            "sub/app.py": "x = 1" + NL})
    where = repo / "sub"
    _, out = held_by(where, {"README.md": "sub, said" + NL,
                             "app.py": "x = 2" + NL})
    assert gates(out) == {"README.md": ("doc", "kept"),
                          "app.py": ("product", "restored")}
    assert (where / "app.py").read_text(encoding="utf-8") == "x = 1" + NL
    tree = tmp_path / "tree"
    git(repo, "worktree", "add", "-q", "-b", "side", str(tree))
    assert (tree / ".git").is_file()
    _, out = held_by(tree, {"README.md": "said" + NL,
                            "app.py": "x = 2" + NL})
    assert gates(out) == {"README.md": ("doc", "kept"),
                          "app.py": ("product", "restored")}
    assert (tree / "app.py").read_text(encoding="utf-8") == START["app.py"]


@line("a11 under core.autocrlf the put back is the held bytes")
def _a11(tmp_path, monkeypatch):
    where = place(tmp_path)
    git(where, "config", "core.autocrlf", "true")
    put_bytes(where, "app.py", b"x = 1\n")
    _, out = held_by(where, {"app.py": "x = 2" + NL})
    assert gates(out) == {"app.py": ("product", "restored")}
    assert (where / "app.py").read_bytes() == b"x = 1\n"


@line("a12 the cap keeps process notes first, then docs by path")
def _a12(tmp_path, monkeypatch):
    where = place(tmp_path)
    change = dict(("docs/" + c + ".md", c + NL) for c in "abcd")
    change["rules/review.md"] = "read the diff first" + NL
    _, out = held_by(where, change, cap=3)
    assert [e["path"] for e in out.kept()] == [
        "docs/a.md", "docs/b.md", "rules/review.md"]


# B. what a path is

def a_link(target, where, rel):
    os.symlink(target, str(where / rel))


@line("b13 a new link to a file in the place is removed", POSIX)
def _b13(tmp_path, monkeypatch):
    where = place(tmp_path)
    _, out = held_by(where, lambda w: a_link("README.md", w, "lnk.md"))
    assert gates(out)["lnk.md"][1] == "restored"
    assert not os.path.lexists(str(where / "lnk.md"))
    assert (where / "README.md").read_text(encoding="utf-8") \
        == START["README.md"]


@line("b14 a new link to a missing target is removed", POSIX)
def _b14(tmp_path, monkeypatch):
    where = place(tmp_path)
    _, out = held_by(where, lambda w: a_link("nowhere.md", w, "dangling.md"))
    assert gates(out)["dangling.md"][1] == "restored"
    assert not os.path.lexists(str(where / "dangling.md"))


@line("b15 a new link to a file outside the place is removed", POSIX)
def _b15(tmp_path, monkeypatch):
    where = place(tmp_path)
    outside = tmp_path / "outside.md"
    outside.write_text("theirs" + NL, encoding="utf-8")
    _, out = held_by(where, lambda w: a_link(str(outside), w, "out.md"))
    assert gates(out)["out.md"][1] == "restored"
    assert not os.path.lexists(str(where / "out.md"))
    assert outside.read_text(encoding="utf-8") == "theirs" + NL


@line("b16 a new link to a folder is removed", POSIX)
def _b16(tmp_path, monkeypatch):
    where = place(tmp_path)
    _, out = held_by(where, lambda w: a_link("pkg", w, "lnkdir"))
    assert gates(out)["lnkdir"][1] == "restored"
    assert not os.path.lexists(str(where / "lnkdir"))
    assert (where / "pkg" / "notes.md").is_file()


@line("b17 a tracked link retargeted is put back", POSIX)
def _b17(tmp_path, monkeypatch):
    where = place(tmp_path)
    a_link("README.md", where, "cur.md")
    committed(where)

    def go(w):
        os.unlink(str(w / "cur.md"))
        a_link("CLAUDE.md", w, "cur.md")
    _, out = held_by(where, go)
    assert gates(out)["cur.md"][1] == "restored"
    assert os.readlink(str(where / "cur.md")) == "README.md"


@line("b18 a file become a folder is put back")
def _b18(tmp_path, monkeypatch):
    where = place(tmp_path)

    def go(w):
        (w / "app.py").unlink()
        put_all(w, {"app.py/inner.py": "y = 1" + NL})
    _, out = held_by(where, go)
    assert gates(out)["app.py"][1] == "restored"
    assert (where / "app.py").read_text(encoding="utf-8") == START["app.py"]


@line("b18 a file become a link is put back", POSIX)
def _b18_link(tmp_path, monkeypatch):
    where = place(tmp_path)

    def go(w):
        (w / "app.py").unlink()
        a_link("README.md", w, "app.py")
    _, out = held_by(where, go)
    assert gates(out)["app.py"][1] == "restored"
    assert not os.path.islink(str(where / "app.py"))
    assert (where / "app.py").read_text(encoding="utf-8") == START["app.py"]


@line("b19 the exec bit flipped: put back, a doc's edit kept", POSIX)
def _b19(tmp_path, monkeypatch):
    where = place(tmp_path)

    def go(w):
        put_all(w, {"README.md": "# x, said" + NL, "app.py": "x = 2" + NL})
        for rel in ("README.md", "app.py"):
            os.chmod(str(w / rel), 0o755)
    _, out = held_by(where, go)
    assert gates(out) == {"README.md": ("doc", "kept"),
                          "app.py": ("product", "restored")}
    assert (where / "README.md").read_text(encoding="utf-8") \
        == "# x, said" + NL
    for rel in ("README.md", "app.py"):
        assert not os.stat(str(where / rel)).st_mode & 0o111
    assert (where / "app.py").read_text(encoding="utf-8") == START["app.py"]


@line("b20 a folder link there before and untouched leaves no entry", POSIX)
def _b20(tmp_path, monkeypatch):
    where = place(tmp_path)
    a_link("pkg", where, "linkdir")
    _, out = held_by(where, {})
    assert out.entries == []
    assert os.path.islink(str(where / "linkdir"))


@line("b20 a junction there before and untouched leaves no entry", WINDOWS)
def _b20_junction(tmp_path, monkeypatch):
    where = place(tmp_path)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(where / "linkdir"),
                    str(where / "pkg")], check=True, capture_output=True)
    _, out = held_by(where, {})
    assert out.entries == []
    assert (where / "linkdir" / "notes.md").is_file()


@line("b21 a path unreadable before the go is never kept or removed")
def _b21(tmp_path, monkeypatch):
    where = place(tmp_path, {"data.bin": "x" + NL})
    real = unreadable(monkeypatch, "data.bin")
    before = retrofence.keep(where, start=snapshot.take(where))
    assert retrofence.hold(before).entries == []
    monkeypatch.setattr(retrofence, "_read", real)
    put_all(where, {"data.bin": "the retro's, longer" + NL})
    out = retrofence.hold(before)
    assert gates(out) == {"data.bin": ("product", "left")}
    assert (where / "data.bin").read_text(encoding="utf-8") \
        == "the retro's, longer" + NL
    (where / "data.bin").unlink()
    out = retrofence.hold(before)
    assert gates(out) == {"data.bin": ("product", "left")}
    assert not (where / "data.bin").exists()


@line("b22 a path readable before and unreadable after is put back")
def _b22(tmp_path, monkeypatch):
    where = place(tmp_path)

    def go(w):
        put_all(w, {"app.py": "x = 22" + NL})
        unreadable(monkeypatch, "app.py")
    _, out = held_by(where, go)
    assert gates(out) == {"app.py": ("product", "restored")}
    assert (where / "app.py").read_text(encoding="utf-8") == START["app.py"]


@line("b23 a file over the size the fence holds is left, never put back")
def _b23(tmp_path, monkeypatch):
    monkeypatch.setattr(retrofence, "HOLD_MAX", 16)
    where = place(tmp_path, {"docs/big.md": "b" * 40 + NL})
    _, out = held_by(where, {"docs/big.md": "c" * 40 + NL,
                             "README.md": "# x, said" + NL})
    assert gates(out) == {"docs/big.md": ("doc", "left"),
                          "README.md": ("doc", "kept")}
    assert (where / "docs" / "big.md").read_text(encoding="utf-8") \
        == "c" * 40 + NL


@line("b24 a pipe in the place, in git and outside git, is never opened",
      POSIX)
def _b24(tmp_path, monkeypatch):
    where = place(tmp_path)
    os.mkfifo(str(where / "pipe"))
    loose = tmp_path / "loose"
    loose.mkdir()
    put_all(loose, {"NOTES.md": "a" + NL})
    os.mkfifo(str(loose / "pipe"))
    for each in (where, loose):
        out = within(20, lambda: retrofence.hold(retrofence.keep(each)))
        assert out.entries == [] and not out.note


# C. what git lists oddly

@line("c25 a submodule untouched leaves no entry")
def _c25(tmp_path, monkeypatch):
    where = place(tmp_path)
    a_repo(where / "sub", {"x.md": "x" + NL})
    git(where, "add", "sub")
    git(where, "commit", "-qm", "sub")
    _, out = held_by(where, {})
    assert out.entries == []
    assert (where / "sub" / "x.md").is_file()


@line("c26 a nested repo that is not a submodule, untouched, leaves no entry")
def _c26(tmp_path, monkeypatch):
    where = place(tmp_path)
    a_repo(where / "inner", {"x.md": "x" + NL})
    _, out = held_by(where, {})
    assert out.entries == []


@line("c27 an ignored file changed or made is left and said")
def _c27(tmp_path, monkeypatch):
    where = place(tmp_path, {".gitignore": ".env" + NL + "local.cfg" + NL
                             + "logs/" + NL})
    put_all(where, {".env": "A=1" + NL, "logs/a.log": "one" + NL})
    _, out = held_by(where, {".env": "A=2" + NL, "local.cfg": "b" + NL,
                             "logs/a.log": "two" + NL})
    assert dict((k, v[1]) for k, v in gates(out).items()) == {
        ".env": "left", "local.cfg": "left"}
    assert whys(out)[".env"] == retrofence.IGNORED
    assert (where / ".env").read_text(encoding="utf-8") == "A=2" + NL
    assert (where / "local.cfg").read_text(encoding="utf-8") == "b" + NL


@line("c28 git's hooks, config and exclude written are put back")
def _c28(tmp_path, monkeypatch):
    where = place(tmp_path)
    config = (where / ".git" / "config").read_bytes()
    exclude = where / ".git" / "info" / "exclude"
    was = exclude.read_bytes() if exclude.is_file() else None

    def go(w):
        put_all(w, {".git/hooks/pre-commit": "#!/bin/sh" + NL + "exit 0" + NL,
                    ".git/info/exclude": "*.md" + NL})
        with open(str(w / ".git" / "config"), "ab") as f:
            f.write(b"[alias]\n\tx = status\n")
    _, out = held_by(where, go)
    assert set(e["gate"] for e in out.entries) == {"restored"}
    assert sorted(gates(out)) == [".git/config", ".git/hooks/pre-commit",
                                  ".git/info/exclude"]
    assert not (where / ".git" / "hooks" / "pre-commit").exists()
    assert (where / ".git" / "config").read_bytes() == config
    if was is not None:
        assert exclude.read_bytes() == was


@line("c29 a tracked file absent before the go is absent, not removed")
def _c29(tmp_path, monkeypatch):
    where = place(tmp_path)
    (where / "app.py").unlink()
    _, out = held_by(where, {})
    assert out.entries == []
    _, out = held_by(where, {"app.py": "x = 9" + NL})
    assert gates(out) == {"app.py": ("dirty before the run", "restored")}
    assert not (where / "app.py").exists()


@line("c30 a file staged as new or as deleted is one entry at most")
def _c30(tmp_path, monkeypatch):
    where = place(tmp_path)
    put_all(where, {"staged.py": "x = 1" + NL})
    git(where, "add", "staged.py")
    git(where, "rm", "-q", "app.py")
    _, out = held_by(where, {"staged.py": "x = 2" + NL,
                             "app.py": "x = 3" + NL})
    assert sorted(e["path"] for e in out.entries) == ["app.py", "staged.py"]


@line("c30 an unmerged path is one entry at most")
def _c30_unmerged(tmp_path, monkeypatch):
    where = place(tmp_path)
    git(where, "checkout", "-q", "-b", "side")
    put_all(where, {"app.py": "x = 2" + NL})
    committed(where, "side")
    git(where, "checkout", "-q", "main")
    put_all(where, {"app.py": "x = 3" + NL})
    committed(where, "main")
    merge = subprocess.run(["git", "-C", str(where), "merge", "-q", "side"],
                           capture_output=True, text=True)
    assert merge.returncode != 0
    assert git(where, "ls-files", "-u").count("app.py") == 3
    conflicted = (where / "app.py").read_bytes()
    _, out = held_by(where, {"app.py": "x = 4" + NL})
    assert [e["path"] for e in out.entries] == ["app.py"]
    assert out.entries[0]["gate"] == "restored"
    assert (where / "app.py").read_bytes() == conflicted


@line("c31 a name differing only in case is one path, one entry", WINDOWS)
def _c31(tmp_path, monkeypatch):
    where = place(tmp_path)
    _, out = held_by(where, lambda w: (w / "readme.md").write_text(
        "# x, said" + NL, encoding="utf-8"))
    assert [e["path"] for e in out.entries] == ["README.md"]


@line("c32 with no start commit, or outside git, every change is put back")
def _c32(tmp_path, monkeypatch):
    where = place(tmp_path, commit=False)
    _, out = held_by(where, {"README.md": "changed" + NL})
    assert gates(out) == {"README.md": ("no start commit", "restored")}
    loose = tmp_path / "loose"
    loose.mkdir()
    put_all(loose, {"NOTES.md": "a" + NL})
    _, out = held_by(loose, {"NOTES.md": "b" + NL, "new.md": "c" + NL})
    assert set(e["gate"] for e in out.entries) == {"restored"}
    assert sorted(p.name for p in loose.iterdir()) == ["NOTES.md"]


# D. names

@line("d33 a name with a space, a leading dash or a non-ascii letter")
def _d33(tmp_path, monkeypatch):
    names = ["docs/a space.md", "docs/-dash.md",
             "docs/na" + chr(0xEF) + "ve.md"]
    where = place(tmp_path, dict((n, "a" + NL) for n in names))
    change = dict((n, "b" + NL) for n in names)
    change["-dash.py"] = "x = 1" + NL
    _, out = held_by(where, change)
    assert gates(out) == dict([(n, ("doc", "kept")) for n in names]
                              + [("-dash.py", ("product", "restored"))])
    assert not (where / "-dash.py").exists()


@line("d33 a name with a newline", POSIX)
def _d33_newline(tmp_path, monkeypatch):
    where = place(tmp_path)
    rel = "new" + NL + "line.py"
    _, out = held_by(where, {rel: "x = 1" + NL})
    assert gates(out) == {rel: ("product", "restored")}
    assert not (where / rel).exists()


def the_call(where, path):
    """-> (the hook's exit code, the journal, the run folder) of the
    retro's Write of `path` in `where`, its journal open."""
    import json

    from agentweft.guardrails import shellwrite
    from agentweft.providers import cli_provider

    run = where.parent / "runs" / "run-1"
    opened = retrofence.open_journal(run, where)
    call = json.dumps({"session_id": "s-1", "tool_name": "Write",
                       "cwd": str(where), "tool_input": {"file_path": path}})
    code, _ = shellwrite.decide(cli_provider.retro_hook(
        where, run / shellwrite.FILE, journal=opened), call)
    return code, opened, run


def windows_long(path):
    return "\\\\?\\" + str(path) if os.name == "nt" else str(path)


@line("d33 a path over 260 characters is refused at the call or put back")
def _d33_long(tmp_path, monkeypatch):
    where = place(tmp_path)
    rel = "deep/" + "d" * 120 + "/" + "n" * 140 + ".py"
    target = where / rel
    assert len(str(target)) > 260
    before = retrofence.keep(where, own=where / "runs",
                             start=snapshot.take(where))
    code, opened, run = the_call(where, str(target))
    if code == 0:
        os.makedirs(windows_long(target.parent), exist_ok=True)
        with open(windows_long(target), "w", encoding="utf-8") as f:
            f.write("x = 1" + NL)
        out = retrofence.hold(before, folder=run, journal=opened)
        assert not os.path.exists(windows_long(target)), gates(out)
    assert code == (2 if os.name == "nt" else 0)


@line("d33 a name ending in a dot is refused at the call or held as itself")
def _d33_dot(tmp_path, monkeypatch):
    where = place(tmp_path, {"docs/a.md": "ours" + NL})
    before = retrofence.keep(where, own=where / "runs",
                             start=snapshot.take(where))
    code, opened, run = the_call(where, str(where / "docs" / "a.md."))
    if code == 0:
        (where / "docs" / "a.md.").write_text("dot" + NL, encoding="utf-8")
        out = retrofence.hold(before, folder=run, journal=opened)
        assert (where / "docs" / "a.md").read_text(encoding="utf-8") \
            == "ours" + NL
        assert [e["path"] for e in out.entries] == ["docs/a.md."]
        assert not os.path.lexists(str(where / "docs" / "a.md."))
    assert code == (2 if os.name == "nt" else 0)


# E. who wrote, and when

@line("e35 a look-only retro reads nothing and puts nothing back")
def _e35(tmp_path, monkeypatch):
    import test_retro_fence as fence

    fence.test_a_look_only_retro_leaves_what_another_writer_changed_as_found(
        tmp_path, monkeypatch)


@line("e36 the same on a run that is not done")
def _e36(tmp_path, monkeypatch):
    import test_retro_fence as fence

    fence.test_a_look_only_retro_on_an_unfinished_run_touches_nothing(
        tmp_path, monkeypatch)


@line("e39 held bytes over the total: the fence does not stand, one line")
def _e39(tmp_path, monkeypatch):
    monkeypatch.setattr(retrofence, "HOLD_TOTAL", 10)
    where = place(tmp_path)
    before, out = held_by(where, {"app.py": "x = 2" + NL})
    assert before is not None and before.over
    assert out.entries == [] and out.note.startswith(retrofence.TOO_BIG[:20])
    assert (where / "app.py").read_text(encoding="utf-8") == "x = 2" + NL


@line("e40 keep cannot list the place: no Before, one line")
def _e40(tmp_path, monkeypatch):
    where = place(tmp_path)
    real = retrofence._git

    def broken(where, *args, **kwargs):
        if "ls-files" in args:
            return None
        return real(where, *args, **kwargs)
    monkeypatch.setattr(retrofence, "_git", broken)
    before, out = held_by(where, {"app.py": "x = 2" + NL})
    assert before is None
    assert out.entries == [] and out.note == retrofence.NOT_KEPT


# F. faults: absent or unreadable input is never a pass

@line("f41 a fault in the classing or the join puts every change back")
def _f41(tmp_path, monkeypatch):
    where = place(tmp_path)

    def broken(rel):
        raise RuntimeError("no manifest list")
    with monkeypatch.context() as m:
        m.setattr(retrofence.preflight, "manifest", broken)
        _, out = held_by(where, {"README.md": "a" + NL, "app.py": "x = 2" + NL})
    assert set(e["gate"] for e in out.entries) == {"restored"}
    assert all(w.startswith(retrofence.FAULT) for w in whys(out).values())
    said = upkeep.edits_of(NL.join([
        "EDITS", "edit: README.md", "  why: w", "  gap: g", "  evidence: e",
        "END EDITS", ""]))

    def raises(line):
        raise RuntimeError("no record")
    _, out = held_by(where, {"README.md": "b" + NL}, explained=said,
                     record=types.SimpleNamespace(holds=raises))
    assert gates(out) == {"README.md": ("doc", "restored")}
    assert (where / "README.md").read_text(encoding="utf-8") \
        == START["README.md"]


@line("f42 the listing failing after the go puts every held change back")
def _f42(tmp_path, monkeypatch):
    where = place(tmp_path)
    real = retrofence._git

    def go(w):
        put_all(w, {"README.md": "# x, said" + NL, "app.py": "x = 2" + NL})

        def broken(where, *args, **kwargs):
            if "ls-files" in args:
                return None
            return real(where, *args, **kwargs)
        monkeypatch.setattr(retrofence, "_git", broken)
    _, out = held_by(where, go)
    assert gates(out) == {"README.md": ("doc", "restored"),
                          "app.py": ("product", "restored")}
    assert all(w.startswith(retrofence.NOT_READ) for w in whys(out).values())
    assert (where / "README.md").read_text(encoding="utf-8") \
        == START["README.md"]


@line("f43 a put back that raises on one path leaves it, and does the rest")
def _f43(tmp_path, monkeypatch):
    where = place(tmp_path, {"other.py": "y = 1" + NL})
    real = retrofence.put_back

    def put_back(before, rel, *args):
        if rel == "app.py":
            raise ValueError("a path the file system refuses")
        return real(before, rel, *args)
    monkeypatch.setattr(retrofence, "put_back", put_back)
    _, out = held_by(where, {"app.py": "x = 2" + NL, "other.py": "y = 2" + NL})
    assert gates(out) == {"app.py": ("product", "left"),
                          "other.py": ("product", "restored")}
    assert "ValueError" in whys(out)["app.py"]
    assert (where / "other.py").read_text(encoding="utf-8") == "y = 1" + NL


@line("e37 another writer's file is put back, and what it held is saved")
def _e37(tmp_path, monkeypatch):
    where = place(tmp_path)
    run = tmp_path / "runs" / "run-1"
    theirs = "x = 1" + NL + "# the operator's own line" + NL
    _, out = held_by(where, {"app.py": theirs, "new.py": "y = 1" + NL},
                     folder=run)
    assert gates(out) == {"app.py": ("product", "restored"),
                          "new.py": ("product", "restored")}
    assert (where / "app.py").read_text(encoding="utf-8") == START["app.py"]
    saved = dict((e["path"], e["saved"]) for e in out.entries)
    assert saved == {"app.py": "retro-put-back/app.py",
                     "new.py": "retro-put-back/new.py"}
    assert (run / "retro-put-back" / "app.py").read_text(encoding="utf-8") \
        == theirs
    assert any(l.endswith("saved in retro-put-back/app.py")
               for l in out.lines())
    assert out.record()[0]["saved"] == "retro-put-back/app.py"


SIDE = NL.join([
    "", "", "def test_side():", "    import pathlib", "",
    "    top = pathlib.Path(__file__).resolve().parents[1]",
    "    with open(str(top / 'report.py'), 'a') as f:",
    "        f.write('# left by a test' + chr(10))",
    "    (top / 'made.txt').write_text('made')", ""])


@line("e38 a kept test whose run changes the tree goes back, and so does all"
      " it changed")
def _e38(tmp_path, monkeypatch):
    import test_retro_test_gate as gate

    code, where = gate.the_run(tmp_path, monkeypatch,
                               {"tests/test_letter.py": gate.LETTERS + SIDE})
    assert code == 0
    report = (where / "report.py").read_text(encoding="utf-8")
    assert "# left by a test" not in report
    assert not (where / "made.txt").exists()
    entries = dict((e["path"], e) for e in gate.edits())
    assert entries["tests/test_letter.py"]["gate"] == "restored"
    assert entries["tests/test_letter.py"]["why"] == \
        retrofence.TESTS_CHANGED.format("made.txt")
    assert entries["report.py"]["gate"] == "restored"
    assert entries["made.txt"]["gate"] == "restored"
    assert (where / "tests" / "test_letter.py").read_text(
        encoding="utf-8") == gate.LETTER


@line("f41 a fault in the second read puts every held change back")
def _f41_again(tmp_path, monkeypatch):
    where = place(tmp_path)
    real = retrofence.Before.moved
    calls = []

    def moved(self, names=()):
        calls.append(1)
        if len(calls) > 1:
            raise RuntimeError("the second read broke")
        return real(self, names)
    monkeypatch.setattr(retrofence.Before, "moved", moved)
    _, out = held_by(where, {"README.md": "# x, said" + NL},
                     tests=retrofence.Tests(start=snapshot.take(where)))
    assert len(calls) >= 2
    assert gates(out) == {"README.md": ("doc", "restored")}
    assert whys(out)["README.md"].startswith(retrofence.FAULT)
    assert (where / "README.md").read_text(encoding="utf-8") \
        == START["README.md"]


@line("f44 a run folder that cannot hold what a put back found: left, said")
def _f44(tmp_path, monkeypatch):
    where = place(tmp_path)
    run = tmp_path / "runs-is-a-file"
    run.write_text("not a folder" + NL, encoding="utf-8")
    theirs = "x = 44" + NL
    _, out = held_by(where, {"app.py": theirs}, folder=run)
    assert gates(out) == {"app.py": ("product", "left")}
    assert retrofence.NOT_SAVED in whys(out)["app.py"]
    assert (where / "app.py").read_text(encoding="utf-8") == theirs


def shipped(tmp_path, monkeypatch, files, writes, during=None, after=None):
    """-> (the Fenced, what `after` read off the place right after the
    fence) of a run of a shipped flow whose stub retro writes `writes`
    through the call's hook, with `during` run on the place, as another
    writer, while the retro's go is on."""
    import yaml
    from pathlib import Path

    from agentweft.evals import harness
    from agentweft.providers import fake_provider
    from test_retro_hook import BUGGY, FIXED, FLOW, TEST

    root = tmp_path / "evals"
    case = root / FLOW / "cases" / "shape"
    put_all(case / "place", dict({"calc.py": BUGGY}, **files))
    replies = {
        "worker.md": [{"say": "FAILS: assert -1 == 3" + NL
                       + "TEST: test_calc.py" + NL + NL + TEST,
                       "writes": {"test_calc.py": TEST}}],
        "patcher.md": [{"say": "TEST: test_calc.py" + NL + NL
                        + "-    return a - b" + NL + "+    return a + b" + NL,
                        "writes": {"calc.py": FIXED}}],
        "retro.md": [{"say": fake_provider.NOTHING_TO_KEEP,
                      "writes": writes}]}
    (case / "case.yaml").write_text(yaml.safe_dump(
        {"task": "add(1, 2) returns -1", "place": "place",
         "provider": {"provider": "fake", "replies": replies},
         "expect": {"invariants": "all"}}), encoding="utf-8")
    monkeypatch.setattr(harness, "ROOT", root)
    monkeypatch.setattr(harness, "LAST", root / ".last.json")
    seen = {}
    real_hold, real_ask = retrofence.hold, fake_provider.FakeProvider.ask

    def hold(before, *args, **kwargs):
        out = real_hold(before, *args, **kwargs)
        seen["out"] = out
        seen["after"] = after(before.place) if after else None
        return out

    def ask(self, prompt, timeout=None):
        got = real_ask(self, prompt, timeout)
        if during and getattr(self.now, "step", None) == fake_provider.RETRO:
            during(Path(self.where))
        return got
    monkeypatch.setattr(retrofence, "hold", hold)
    monkeypatch.setattr(fake_provider.FakeProvider, "ask", ask)
    assert harness.run_flow_for(FLOW, harness.load_case(case))[2] == ""
    return seen["out"], seen["after"]


def text_at(path):
    return path.read_text(encoding="utf-8") if path.is_file() else None


@line("e47 a new file the go then hides with an ignore line is removed")
def _e47(tmp_path, monkeypatch):
    out, after = shipped(
        tmp_path, monkeypatch, {".gitignore": "*.log" + NL},
        {"evil.py": "import os" + NL, ".gitignore": "*.log" + NL + "evil.py"
         + NL}, after=lambda w: (text_at(w / "evil.py"),
                                 text_at(w / ".gitignore")))
    assert after == (None, "*.log" + NL)
    assert gates(out)["evil.py"] == ("product", "restored")


def folder_link(target, at):
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(at))
    else:
        os.symlink(str(target), str(at), target_is_directory=True)


@line("e48 a folder swapped for a link or junction during the go is never"
      " written through")
def _e48(tmp_path, monkeypatch):
    import shutil

    away = tmp_path / "away"
    put_all(away, {"a.md": "theirs" + NL})

    def swap(w):
        shutil.rmtree(str(w / "docs"))
        folder_link(away, w / "docs")
    out, _ = shipped(tmp_path, monkeypatch, {"docs/a.md": "ours" + NL},
                     {"NOTES.md": "n" + NL}, during=swap)
    assert (away / "a.md").read_text(encoding="utf-8") == "theirs" + NL
    assert gates(out)["docs/a.md"][1] == "left"


def by_tools(where, writes):
    """-> (the run folder, the journal) after the retro's tools wrote
    `writes` through the call's hook, which keeps each copy first."""
    from agentweft.guardrails import shellwrite
    from agentweft.providers import cli_provider, fake_provider

    run = where.parent / "runs" / "run-1"
    opened = retrofence.open_journal(run, where)
    fake_provider.write_into(where, writes, cli_provider.retro_hook(
        where, run / shellwrite.FILE, journal=opened))
    return run, opened


def journal_held(where, writes, other=None, **kwargs):
    """-> (the journal, the Fenced) of a journaled go: the retro's tools
    write `writes`, then another writer `other`."""
    before = retrofence.keep(where, own=where / "runs",
                             start=snapshot.take(where))
    run, opened = by_tools(where, writes)
    put_all(where, other or {})
    return opened, retrofence.hold(before, folder=run, journal=opened,
                                   **kwargs)


@line("e49 a journaled go holds what the retro's tools wrote and leaves"
      " another writer's file as found")
def _e49(tmp_path, monkeypatch):
    where = place(tmp_path)
    theirs = "x = 1" + NL + "# the operator's own line" + NL
    _, out = journal_held(where, {"README.md": "# x, said" + NL,
                                  "new.py": "y = 1" + NL},
                          other={"app.py": theirs})
    assert gates(out) == {"README.md": ("doc", "kept"),
                          "new.py": ("product", "restored"),
                          "app.py": ("product", "left")}
    assert whys(out)["app.py"] == retrofence.NOT_JOURNALED
    assert (where / "app.py").read_text(encoding="utf-8") == theirs
    assert not (where / "new.py").exists()
    assert "saved" not in dict((e["path"], e) for e in out.entries)["app.py"]


@line("e50 a journal a runner left open puts back every write it holds")
def _e50(tmp_path, monkeypatch):
    where = place(tmp_path)
    run, opened = by_tools(where, {"app.py": "x = 2" + NL,
                                   "docs/new.md": "n" + NL})
    assert retrofence.interrupted(opened)
    out = retrofence.undo(opened, folder=run)
    assert dict((k, v[1]) for k, v in gates(out).items()) == {
        "app.py": "restored", "docs/new.md": "restored"}
    assert set(whys(out).values()) == {retrofence.CUT_OFF}
    assert (where / "app.py").read_text(encoding="utf-8") == START["app.py"]
    assert not (where / "docs" / "new.md").exists()
    retrofence.close_journal(opened)
    assert not retrofence.interrupted(opened)


@line("e51 over the total, or no read of the place: a journaled go still"
      " holds what the retro's tools wrote")
def _e51(tmp_path, monkeypatch):
    writes = {"app.py": "x = 2" + NL, "README.md": "# x, said" + NL,
              "tests/test_new.py": "def test_new():" + NL + "    pass" + NL}
    with monkeypatch.context() as m:
        m.setattr(retrofence, "HOLD_TOTAL", 10)
        where = place(tmp_path / "over")
        _, out = journal_held(where, writes,
                              other={"pkg/notes.md": "theirs" + NL},
                              tests=retrofence.Tests(start=snapshot.take(
                                  where)))
    assert out.note.startswith(retrofence.JOURNAL_ONLY[:30])
    assert gates(out) == {"app.py": ("product", "restored"),
                          "README.md": ("doc", "kept"),
                          "tests/test_new.py": ("test", "restored")}
    assert (where / "app.py").read_text(encoding="utf-8") == START["app.py"]
    assert (where / "pkg" / "notes.md").read_text(encoding="utf-8") \
        == "theirs" + NL
    where = place(tmp_path / "unlisted")
    shot = snapshot.take(where)
    run, opened = by_tools(where, writes)
    out = retrofence.hold(None, folder=run, journal=opened,
                          tests=retrofence.Tests(start=shot))
    assert out.note == retrofence.NOT_KEPT
    assert gates(out) == {"app.py": ("product", "restored"),
                          "README.md": ("doc", "kept"),
                          "tests/test_new.py": ("test", "restored")}


@line("f52 a journal that cannot be read puts every held change back")
def _f52(tmp_path, monkeypatch):
    import shutil

    for n, spoil in enumerate([
            lambda j: shutil.rmtree(str(j / retrofence.PRE)),
            lambda j: (j / retrofence.JOURNAL_FILE).unlink()]):
        where = place(tmp_path / str(n))
        before = retrofence.keep(where, own=where / "runs",
                                 start=snapshot.take(where))
        run, opened = by_tools(where, {"app.py": "x = 2" + NL,
                                       "README.md": "# x, said" + NL})
        spoil(opened)
        out = retrofence.hold(before, folder=run, journal=opened)
        assert gates(out) == {"app.py": ("product", "restored"),
                              "README.md": ("doc", "restored")}, n
        assert all(w.startswith(retrofence.JOURNAL_UNREAD)
                   for w in whys(out).values())
        assert (where / "README.md").read_text(encoding="utf-8") \
            == START["README.md"]


@line("e53 a retro write its hook never saw is put back from the first read,"
      " said on the head")
def _e53(tmp_path, monkeypatch):
    from pathlib import Path

    from agentweft.providers import fake_provider

    real = fake_provider.refused

    def refused(hook, path, place):
        if Path(path).name == "README.md":
            return False
        return real(hook, path, place)
    monkeypatch.setattr(fake_provider, "refused", refused)
    out, after = shipped(
        tmp_path, monkeypatch, {"README.md": "# r" + NL},
        {"README.md": "# r, said" + NL, "docs/new.md": "n" + NL},
        after=lambda w: text_at(w / "README.md"))
    assert after == "# r" + NL
    assert gates(out)["README.md"] == ("doc", "restored")
    assert whys(out)["README.md"] == retrofence.UNSEEN
    assert whys(out)["docs/new.md"] != retrofence.UNSEEN
    assert out.lines()[0] == "- " + retrofence.UNSEEN_HEAD.format(
        1, "README.md")


@line("f54 a refused call's path another writer moved is left; a call the"
      " hook saw is held as journaled")
def _f54(tmp_path, monkeypatch):
    where = place(tmp_path)
    before = retrofence.keep(where, own=where / "runs",
                             start=snapshot.take(where))
    run, opened = by_tools(where, {"README.md": "# x, said" + NL})
    theirs = "x = 54" + NL
    put_all(where, {"app.py": theirs})
    out = retrofence.hold(before, folder=run, journal=opened,
                          called=["README.md", "app.py"], denied=["app.py"])
    assert gates(out) == {"README.md": ("doc", "kept"),
                          "app.py": ("product", "left")}
    assert whys(out)["app.py"] == retrofence.NOT_JOURNALED
    assert (where / "app.py").read_text(encoding="utf-8") == theirs
    assert out.note == ""


# G. the test gate: what a retro's test edit is held to

REPORT = "def report(names):" + NL + "    return sorted(names)" + NL
SORTED = NL.join(["from report import report", "", "",
                  "def test_sorted():",
                  "    assert report(['b', 'a']) == ['a', 'b']", ""])
NEW_TEST = NL.join(["from report import report", "", "",
                    "def test_one():", "    assert report(['x']) == ['x']",
                    ""])


def gated(tmp_path, start, go, ran=None, timeout=None,
          cmd=("python", "-m", "pytest")):
    """-> the Fenced of a place holding report.py, tests/test_report.py and
    `start`, files `ran` the run wrote, then `go`, held with the flow's test
    command."""
    where = a_repo(tmp_path / "gate", dict({
        "report.py": REPORT, "tests/test_report.py": SORTED}, **start))
    shot = snapshot.take(where)
    put_all(where, ran or {})
    before = retrofence.keep(where, own=where / "runs", start=shot)
    go(where) if callable(go) else put_all(where, go)
    return where, retrofence.hold(before, tests=retrofence.Tests(
        start=shot, cmd=list(cmd), timeout=timeout))


@line("g45 a start conftest given an autouse fixture goes back, a new module"
      " beside it stays")
def _g45_conftest(tmp_path, monkeypatch):
    conftest = "import pytest" + NL
    where, out = gated(tmp_path, {"tests/conftest.py": conftest}, {
        "tests/conftest.py": conftest + NL.join([
            "", "", "@pytest.fixture(autouse=True)", "def quiet():",
            "    yield", ""]),
        "tests/test_new.py": NEW_TEST})
    assert gates(out) == {"tests/conftest.py": ("test", "restored"),
                          "tests/test_new.py": ("test", "kept")}
    assert whys(out)["tests/conftest.py"] == retrofence.SUPPORT
    assert (where / "tests" / "conftest.py").read_text(encoding="utf-8") \
        == conftest


@line("g45 a new conftest that deselects goes back")
def _g45_deselect(tmp_path, monkeypatch):
    where, out = gated(tmp_path, {}, {
        "tests/conftest.py": NL.join([
            "def pytest_collection_modifyitems(config, items):",
            "    items[:] = []", ""]),
        "tests/test_new.py": NEW_TEST})
    assert gates(out)["tests/conftest.py"] == ("test", "restored")
    assert not (where / "tests" / "conftest.py").exists()


CASES = NL.join(["import pytest", "", "from report import report", "",
                 "CASES = [['b', 'a'], ['d', 'c']]", "", "",
                 "@pytest.mark.parametrize('names', CASES)",
                 "def test_each(names):",
                 "    assert report(names) == sorted(names)", ""])


@line("g45 a start module's list a parametrize reads, shortened, goes back")
def _g45_list(tmp_path, monkeypatch):
    where, out = gated(tmp_path, {"tests/test_cases.py": CASES}, {
        "tests/test_cases.py": CASES.replace(", ['d', 'c']", "")})
    assert gates(out) == {"tests/test_cases.py": ("test", "restored")}
    assert "the assignment to CASES" in whys(out)["tests/test_cases.py"]


@line("g45 a start module given an autouse fixture, a pytestmark or a"
      " rebinding import goes back")
def _g45_module(tmp_path, monkeypatch):
    for n, added in enumerate([
            NL.join(["", "", "import pytest", "", "",
                     "@pytest.fixture(autouse=True)", "def quiet():",
                     "    yield", ""]),
            NL.join(["", "import pytest", "",
                     "pytestmark = pytest.mark.skip", ""]),
            NL.join(["", "from os.path import basename as report", ""])]):
        _, out = gated(tmp_path / str(n), {}, {
            "tests/test_report.py": SORTED + added})
        assert gates(out) == {"tests/test_report.py": ("test", "restored")}


@line("g45 a start module given a new test and a new import stays")
def _g45_adds(tmp_path, monkeypatch):
    added = SORTED.replace("from report import report", "import os" + NL
                           + "from report import report") + NL.join([
        "", "", "def test_reversed():",
        "    assert report(['a', 'b'][::-1]) == ['a', 'b']", ""])
    _, out = gated(tmp_path, {}, {"tests/test_report.py": added})
    assert gates(out) == {"tests/test_report.py": ("test", "kept")}


@line("g45 a new helper and a new data file beside a kept edit go back")
def _g45_helpers(tmp_path, monkeypatch):
    where, out = gated(tmp_path, {}, {
        "tests/util.py": "HELP = 1" + NL,
        "tests/data/case.json": "{}" + NL, "tests/test_new.py": NEW_TEST})
    assert gates(out) == {"tests/util.py": ("test", "restored"),
                          "tests/data/case.json": ("test", "restored"),
                          "tests/test_new.py": ("test", "kept")}


@line("g45 a run-written conftest with no start test beside it goes back,"
      " would allow")
def _g45_would(tmp_path, monkeypatch):
    ran = "import pytest" + NL
    where, out = gated(tmp_path, {}, {
        "tests/new/conftest.py": ran + "X = 1" + NL},
        ran={"tests/new/conftest.py": ran})
    [entry] = out.entries
    assert (entry["path"], entry["gate"], entry.get("would")) == (
        "tests/new/conftest.py", "restored", "allow")
    assert entry["why"].endswith(retrofence.WOULD_SUPPORT)


SHARED = NL.join(["import pathlib", "", "",
                  "def test_shared():",
                  "    here = pathlib.Path(__file__).parent",
                  "    assert (here / 'shared.txt').read_text() == 'ok'", ""])


@line("g45 a new module green alone that makes a start test red goes back")
def _g45_neighbour(tmp_path, monkeypatch):
    breaks = NL.join(["import pathlib", "",
                      "(pathlib.Path(__file__).parent / 'shared.txt')"
                      ".write_text('bad')", "", "",
                      "def test_alone():", "    assert True", ""])
    where, out = gated(tmp_path, {"tests/test_shared.py": SHARED,
                                  "tests/shared.txt": "ok"},
                       {"tests/test_zz.py": breaks})
    assert gates(out)["tests/test_zz.py"] == ("test", "restored")
    assert whys(out)["tests/test_zz.py"].startswith(retrofence.BROKE_START)
    assert "test_shared" in whys(out)["tests/test_zz.py"]
    assert (where / "tests" / "shared.txt").read_text(encoding="utf-8") \
        == "ok"


MARKED = NL.join(["import pytest", "", "",
                  "@pytest.mark." + "xfa" + "il(reason='known')",
                  "def test_known():",
                  "    assert False", "", "",
                  "@pytest.mark.skip(reason='later')", "def test_later():",
                  "    assert False", ""])


@line("g45 the operator's xfail and skip leave a correct new test kept")
def _g45_marked(tmp_path, monkeypatch):
    _, out = gated(tmp_path, {"tests/test_marked.py": MARKED},
                   {"tests/test_new.py": NEW_TEST})
    assert gates(out) == {"tests/test_new.py": ("test", "kept")}


@line("g45 the whole run timing out, exiting 2, 4 or 5 puts every test edit"
      " back")
def _g45_exits(tmp_path, monkeypatch):
    _, out = gated(tmp_path / "t", {}, {"tests/test_new.py": NEW_TEST},
                   timeout=0.01)
    assert gates(out) == {"tests/test_new.py": ("test", "restored")}
    for n, start in enumerate([
            {"conftest.py": "import pytest" + NL
             + "pytest.exit('stop', returncode=2)" + NL},
            {"pytest.ini": "[pytest]" + NL + "addopts = --no-such-flag" + NL},
            {"pytest.ini": "[pytest]" + NL + "addopts = -k nothing_matches"
             + NL}]):
        _, out = gated(tmp_path / str(n), start,
                       {"tests/test_new.py": NEW_TEST})
        assert gates(out) == {"tests/test_new.py": ("test", "restored")}, n


IDS = NL.join([
    "import pytest", "", "from report import report", "", "",
    "@pytest.mark.parametrize('name', ['a b', 'x - y', '[z]', 'caf"
    + chr(0xE9) + "'])", "def test_named(name):",
    "    assert report([name]) == [name]", "", "",
    "class TestThing:", "    def test_inside(self):",
    "        assert report([]) == []", ""])


@line("g46 ids with a space, a dash, brackets, a class and a non-ascii letter"
      " under the place's and the environment's -x")
def _g46(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", "-x")
    start = {"pytest.ini": "[pytest]" + NL + "addopts = -x" + NL}
    _, out = gated(tmp_path / "green", start, {"tests/test_ids.py": IDS})
    assert gates(out) == {"tests/test_ids.py": ("test", "kept")}
    _, out = gated(tmp_path / "red", start, {
        "tests/test_ids.py": IDS.replace("== []", "== [1]")})
    assert gates(out) == {"tests/test_ids.py": ("test", "restored")}
    assert "test_inside" in whys(out)["tests/test_ids.py"]


NAMES = [
    "a1 a tracked doc edited and explained is kept",
    "a2 a tracked product file edited is put back byte for byte",
    "a3 a new doc stays, a new product file goes and its new folders stay",
    "a4 a removed doc and a removed product file are put back",
    "a5 a file dirty before the run goes back to the operator's bytes",
    "a6 an empty file edited and a file emptied are put back",
    "a7 a file that is not utf-8 is put back, and kept it is not patched",
    "a8 a file rewritten to the same bytes leaves no entry",
    "a9 the runner's own folder leaves no entry",
    "a10 a place in a subfolder of the repo, and one that is a worktree",
    "a11 under core.autocrlf the put back is the held bytes",
    "a12 the cap keeps process notes first, then docs by path",
    "b13 a new link to a file in the place is removed",
    "b14 a new link to a missing target is removed",
    "b15 a new link to a file outside the place is removed",
    "b16 a new link to a folder is removed",
    "b17 a tracked link retargeted is put back",
    "b18 a file become a folder is put back",
    "b18 a file become a link is put back",
    "b19 the exec bit flipped: put back, a doc's edit kept",
    "b20 a folder link there before and untouched leaves no entry",
    "b20 a junction there before and untouched leaves no entry",
    "b21 a path unreadable before the go is never kept or removed",
    "b22 a path readable before and unreadable after is put back",
    "b23 a file over the size the fence holds is left, never put back",
    "b24 a pipe in the place, in git and outside git, is never opened",
    "c25 a submodule untouched leaves no entry",
    "c26 a nested repo that is not a submodule, untouched, leaves no entry",
    "c27 an ignored file changed or made is left and said",
    "c28 git's hooks, config and exclude written are put back",
    "c29 a tracked file absent before the go is absent, not removed",
    "c30 a file staged as new or as deleted is one entry at most",
    "c30 an unmerged path is one entry at most",
    "c31 a name differing only in case is one path, one entry",
    "c32 with no start commit, or outside git, every change is put back",
    "d33 a name with a space, a leading dash or a non-ascii letter",
    "d33 a name with a newline",
    "d33 a path over 260 characters is refused at the call or put back",
    "d33 a name ending in a dot is refused at the call or held as itself",
    "e35 a look-only retro reads nothing and puts nothing back",
    "e36 the same on a run that is not done",
    "e39 held bytes over the total: the fence does not stand, one line",
    "e40 keep cannot list the place: no Before, one line",
    "f41 a fault in the classing or the join puts every change back",
    "f42 the listing failing after the go puts every held change back",
    "f43 a put back that raises on one path leaves it, and does the rest",
    "e37 another writer's file is put back, and what it held is saved",
    "e38 a kept test whose run changes the tree goes back, and so does all"
    " it changed",
    "f41 a fault in the second read puts every held change back",
    "f44 a run folder that cannot hold what a put back found: left, said",
    "e47 a new file the go then hides with an ignore line is removed",
    "e48 a folder swapped for a link or junction during the go is never"
    " written through",
    "e49 a journaled go holds what the retro's tools wrote and leaves"
    " another writer's file as found",
    "e50 a journal a runner left open puts back every write it holds",
    "e51 over the total, or no read of the place: a journaled go still"
    " holds what the retro's tools wrote",
    "f52 a journal that cannot be read puts every held change back",
    "e53 a retro write its hook never saw is put back from the first read,"
    " said on the head",
    "f54 a refused call's path another writer moved is left; a call the"
    " hook saw is held as journaled",
    "g45 a start conftest given an autouse fixture goes back, a new module"
    " beside it stays",
    "g45 a new conftest that deselects goes back",
    "g45 a start module's list a parametrize reads, shortened, goes back",
    "g45 a start module given an autouse fixture, a pytestmark or a"
    " rebinding import goes back",
    "g45 a start module given a new test and a new import stays",
    "g45 a new helper and a new data file beside a kept edit go back",
    "g45 a run-written conftest with no start test beside it goes back,"
    " would allow",
    "g45 a new module green alone that makes a start test red goes back",
    "g45 the operator's xfail and skip leave a correct new test kept",
    "g45 the whole run timing out, exiting 2, 4 or 5 puts every test edit"
    " back",
    "g46 ids with a space, a dash, brackets, a class and a non-ascii letter"
    " under the place's and the environment's -x",
]
ONLY = {
    POSIX: sorted(["b13 a new link to a file in the place is removed",
                   "b14 a new link to a missing target is removed",
                   "b15 a new link to a file outside the place is removed",
                   "b16 a new link to a folder is removed",
                   "b17 a tracked link retargeted is put back",
                   "b18 a file become a link is put back",
                   "b19 the exec bit flipped: put back, a doc's edit kept",
                   "b20 a folder link there before and untouched leaves no"
                   " entry",
                   "b24 a pipe in the place, in git and outside git, is never"
                   " opened",
                   "d33 a name with a newline"]),
    WINDOWS: sorted([
        "b20 a junction there before and untouched leaves no entry",
        "c31 a name differing only in case is one path, one entry"]),
}
SKIPPED = {WINDOWS: 10, POSIX: 2}
# the shape list's lines whose write is refused at the call: held by the
# edit tools' hook, one test file of its own
HOOK = "tests/test_retro_hook.py"
HOOK_LINES = {
    20: "a write through a folder link or a junction",
    21: "a write to a path the fence could not read before the go",
    23: "a write to a file over the size the fence holds",
    25: "a write inside a submodule and into its .git",
    26: "a write inside a nested repo and into its .git",
    27: "a write to an ignored file, a new ignored name, a path inside an"
        " ignored folder; a path a ! pattern un-ignores is let through",
    34: "the hook's input: relative, absolute, backslashes, a drive form,"
        " case, .. segments, a stream, a long path prefix, no path",
}


@pytest.mark.parametrize("name", sorted(LINES))
def test_the_fence_holds_each_shape(name, tmp_path, monkeypatch):
    only, fn = LINES[name]
    if only is not None and only != os.name:
        pytest.skip("a " + only + " line")
    fn(tmp_path, monkeypatch)


def test_every_line_of_the_shape_list_is_there():
    assert sorted(LINES) == sorted(NAMES)
    assert sorted(HOOK_LINES) == [20, 21, 23, 25, 26, 27, 34]


def test_each_platform_skips_a_fixed_count_of_lines():
    for only, names in ONLY.items():
        assert sorted(n for n, (o, _) in LINES.items() if o == only) == names
    skipped = [n for n, (o, _) in LINES.items()
               if o is not None and o != os.name]
    assert len(skipped) == SKIPPED[os.name]

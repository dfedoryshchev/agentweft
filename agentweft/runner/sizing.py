"""`agentweft size`: how big and how risky a change is, said by the program
so a session that picks a flow never sizes the work by its own judgement.

it reads the place's change since a commit (the work tree and its new
files) and the paths it is given: a named path with no change yet counts as
a file the change reaches, with no lines, so a task can be sized before any
run has touched it. `preflight.size` judges it, against a risk map when one
is given (`--ranking`, or the `context:` server of `--flow`, read from the
flow `run_start` would run for that name, else where the flow CLI finds it:
`doctor.started_root_of`)."""
import json
import sys
from pathlib import Path

from agentweft.mcp import preflight

USAGE = ("agentweft size [<path> ...] [--workdir <dir>] [--since <commit>]"
         " [--ranking <file> | --flow <flow>] [--json | --brief]")


def changed(place, since="HEAD", paths=()):
    """-> [(path from the top of the repo, [lines added], lines taken out)]
    for the change in `place` since `since` over `paths` (all of it when
    none are named), each named path with no change as one with no lines,
    never an untracked file a test run writes on its own
    (`snapshot.is_litter`); None outside a git work tree that has `since`.
    raises ValueError for a named path outside `place`: its change is never
    read, so it would size as unchanged whatever it holds."""
    found = read(place, since, paths)
    return None if found is None else found[0]


def read(place, since, paths):
    """-> (the files as `changed` gives them, whether nothing has changed in
    any of them yet); None as it does."""
    from agentweft.guardrails.snapshot import is_litter
    from agentweft.mcp.server import beyond

    from .gating import changed_lines
    from .summary import _diff, _git, _porcelain

    top = _git(place, "rev-parse", "--show-toplevel")
    if top is None or _git(place, "rev-parse", "--verify", "--quiet",
                           str(since) + "^{commit}") is None:
        return None
    top = Path(top.strip()).resolve()
    named = []
    for p in paths:
        if beyond(p, str(place)):
            raise ValueError(p + " is outside " + str(place) + ": size reads"
                             " the change of the place alone, so name a"
                             " folder that holds it with --workdir")
        named.append((Path(place) / p).resolve().relative_to(top).as_posix())
    files = changed_lines(place, str(since))
    for code, rel in _porcelain(place):
        if code == "??" and not is_litter(rel) and (top / rel).is_file():
            text = (top / rel).read_text(encoding="utf-8", errors="replace")
            files[rel] = [list(enumerate(text.splitlines(), 1)), 0]

    def wanted(path):
        return not named or any(path == n or path.startswith(n.rstrip("/")
                                                             + "/")
                                for n in named)

    out = [(p, [t for _, t in a], d) for p, (a, d) in sorted(files.items())
           if wanted(p)]
    seen = set(p for p, _, _ in out)
    out.extend((n, [], 0) for n in named
               if n not in seen and not any(p.startswith(n.rstrip("/") + "/")
                                            for p in seen))
    # git names a file whose change has no line to count, a binary one say
    touched = seen or any(p and wanted(p) for p in (_diff(
        place, "--name-only", "-z", "--no-renames", str(since), "--", ".")
        or "").split("\0"))
    return out, not touched


def ranking_of(argv, place):
    """-> (the risk map's text or None, why there is none or "")."""
    from .doorcli import value

    if value("--ranking", argv) is not None:
        try:
            # -sig: with the mark a Notepad file starts with, its first file
            # would not match and a hot one would size small
            return Path(value("--ranking", argv)).read_text(
                encoding="utf-8-sig"), ""
        except UnicodeDecodeError:
            raise ValueError("--ranking " + str(value("--ranking", argv))
                             + " is not UTF-8. save it as UTF-8 and run"
                             " again")
        except OSError as e:
            raise ValueError("--ranking " + str(value("--ranking", argv))
                             + ": " + type(e).__name__)
    flow = value("--flow", argv)
    if flow is None:
        return None, "no risk map given (--ranking or --flow)"
    from agentweft.mcp import context

    from . import doctor, prompts
    from .config import config

    roots = doctor.roots(argv)
    root = doctor.started_root_of(flow, argv)
    if root is None:
        raise ValueError("no flow called " + flow + " in "
                         + (", ".join(str(r) for r in roots)
                            or str(doctor.shipped()) + " or ./flows")
                         + ": name the folder with --flows <dir>")
    was = prompts.FLOW_ROOT[0]
    prompts.FLOW_ROOT[0] = str(root)
    try:
        block = config(flow).get("context")
    finally:
        prompts.FLOW_ROOT[0] = was
    if not block:
        return None, flow + " has no context server to rank the files"
    text, why = context.risk_map(block, where=str(place))
    return (text or None), why


VALUED = ("--workdir", "--since", "--ranking", "--flow", "--flows")


def paths_of(argv):
    out, skip = [], False
    for word in argv[2:]:
        if skip:
            skip = False
            continue
        if word in VALUED:
            skip = True
            continue
        if word.startswith("-"):
            continue
        out.append(word)
    return out


def sized(argv):
    """-> (the size `agentweft size` prints for `argv`, as data, whether
    nothing it sizes has changed yet)."""
    from .doorcli import value

    place = Path(value("--workdir", argv) or ".").resolve()
    since = value("--since", argv) or "HEAD"
    paths = paths_of(argv)
    found = read(place, since, paths)
    files = None if found is None else found[0]
    ranking, why = ranking_of(argv, place)
    out = preflight.size(files, ranking)
    if files is None:
        out["why"] = [str(place) + " is not a git work tree with " + since
                      + " to read the change from"]
    out["line"] = preflight.size_line(out)
    out["place"], out["since"], out["paths"] = str(place), since, [
        {"path": p, "kind": preflight.file_kind(p), "added": len(a),
         "removed": d} for p, a, d in (files or [])]
    out["ranking"] = "given" if ranking else why
    return out, found is not None and found[1]


UNCHANGED = {
    "unknown": "not called small: nothing has changed yet%s, and unknown"
               " blast, as there is no risk map to read",
    "low": "small so far: nothing has changed yet%s, and low blast on the"
           " risk map",
    "many": "not small: nothing has changed yet%s, and low blast on the risk"
            " map",
    "high": "not small: nothing has changed yet%s, and high blast on the risk"
            " map"}


def brief(out, untouched=False):
    """-> the size in one short line: small or not, the blast, the logic
    lines and the files; why it could not be read when it could not. for a
    task whose files nothing has changed yet (`untouched`) it says that, as
    its count of lines says nothing of the work to come. it calls small only
    what `size` does."""
    if not out["read"]:
        return "not sized: " + "; ".join(out["why"])
    lines, files = out["logic_lines"], out["files"]
    if untouched:
        held = "many" if out["blast"] == "low" \
            and out["size"] != preflight.SMALL else out["blast"]
        return UNCHANGED[held] % (
            " in " + str(files) + " file" + ("" if files == 1 else "s")
            if files else "") + (
                ", but " + "; ".join(out["why"]) if held == "many" else "")
    return (out["size"] + ", " + out["blast"] + " blast, " + str(lines)
            + " logic line" + ("" if lines == 1 else "s") + ", " + str(files)
            + " file" + ("" if files == 1 else "s"))


def cmd_size(argv=None):
    argv = sys.argv if argv is None else argv
    from .doorcli import value

    for flag in VALUED:
        if flag in argv and not value(flag, argv):
            print(flag + " needs a value. usage: " + USAGE)
            return 1
    try:
        out, untouched = sized(argv)
    except (ValueError, FileNotFoundError) as e:
        print(str(e))
        return 1
    if "--json" in argv:
        print(json.dumps(out, ensure_ascii=False))
    elif "--brief" in argv:
        print(brief(out, untouched))
    else:
        print(out["line"])
        for p in out["paths"]:
            print("  " + p["path"] + "  " + p["kind"] + "  +"
                  + str(p["added"]) + " -" + str(p["removed"]))
    return 0 if out["read"] else 1

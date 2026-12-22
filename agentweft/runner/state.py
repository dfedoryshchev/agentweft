"""what a flow remembers between runs: the last one, per project and task.

it is kept under the runs root, one file per flow, repo and task, so two
projects run from one install never hand each other their last run, and two
runs at once in different places never write the same file.
"""
import hashlib
import json
import os
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


# where every flow's state was kept before it was per project. read, never
# written: an entry there for another place is somebody else's run
STATE = HERE / "state.json"
STATE_DIR = HERE / "state"
RUNS = HERE.parent / "runs"


def root_of(place):
    """-> the top of the repo `place` is in, or `place` when it is in none."""
    here = Path(place).resolve()
    for p in [here] + list(here.parents):
        if (p / ".git").exists():
            return p
    return here


def key(place, task=None):
    said = str(root_of(place)) + "\0" + (task or "")
    return hashlib.sha256(said.encode("utf-8")).hexdigest()[:16]


def _path(flow, place, task):
    return RUNS / ("last-run-" + flow + "-" + key(place, task) + ".json")


def _kept(p):
    """-> the table in file p, {} when it does not read back as one. a file
    that cannot be opened still raises."""
    try:
        kept = json.loads(p.read_bytes().decode("utf-8"))
    except (ValueError, RecursionError):
        return {}
    return kept if isinstance(kept, dict) else {}


def _named(said):
    """whether `said`, read from a kept file, can name a path at all."""
    return isinstance(said, str) and said != "" and "\0" not in said


def _before(flow, place):
    old = {}
    p = STATE_DIR / (flow + ".json")
    if p.exists():
        old = _kept(p)
    elif STATE.exists():
        old = _kept(STATE).get(flow) or {}
    if not isinstance(old, dict):
        return {}
    said = old.get("workdir")
    if not _named(said) or Path(said).resolve() != Path(place).resolve():
        return {}
    return old


def load_state(flow, place, task=None):
    """-> what the last run of `flow` on this repo and task left, {} when
    there was none."""
    p = _path(flow, place, task)
    if p.exists():
        return _kept(p)
    return _before(flow, place)


def last_output(flow, place, task=None):
    """-> the absolute path of the output the last run of `flow` on this repo
    and task saved, None when there is none or it is gone.

    only the file kept for this repo and task counts: the older one per flow
    names no task, so its run may have been asked something else."""
    p = _path(flow, place, task)
    if not p.exists():
        return None
    kept = _kept(p)
    said, name = kept.get("workdir"), kept.get("last_run")
    if not _named(said) or not _named(name) or root_of(said) != root_of(
            place):
        return None
    out = (RUNS / name).resolve()
    # the name is read back from a file in runs/, and only a saved output
    # there is the last run's
    if RUNS.resolve() not in out.parents:
        return None
    return out if out.is_file() else None


def save_state(flow, entry, place, task=None):
    p = _path(flow, place, task)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), suffix=".tmp")
    from .manifest import replaced

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(entry, f, indent=2)
        replaced(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

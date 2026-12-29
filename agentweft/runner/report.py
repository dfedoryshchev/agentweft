"""`handoff.json`: the facts of a run's handoff under a schema, for a program.

    {"v": 1, "run", "leg", "flow", "status", "reason", "outcome",
     "files": {"read": [{"path", "lines"}], "changed": [path]},
     "gates": [{"step", "gate", "ok", "command", "detail", "skipped"}],
     "not_run": [{"step", "gate", "why"}],
     "assumed": [{"step", "line"}],
     "decisions": [{"question", "answer", "by"}],
     "left": [{"step", "line"}],
     "passes": [{"step", "role", "leg", "outcome", "did", "verified",
                 "not_verified", "doubts"}]}

each field is read from the records the handoff.md beside it is written
from: the steps.jsonl lines of every leg (each pass's HANDOFF block, its
gates with their commands, what its sessions read), the manifest (what git
calls changed in the place at the end) and the run's answers as its events
keep them. `agentweft report <run> --json` prints it, and writes it
beside the newest leg's handoff.md. a field added stays inside version 1;
a field taken away or changed in meaning is version 2.
"""
import json
from pathlib import Path

from . import events, manifest, taskstate

V = 1
FILE = "handoff.json"


def of_run(run, runs=None):
    """-> the handoff.json object of the run named `run`, None for none."""
    from agentweft.flow.spec import step_id
    from agentweft.orchestrate import project

    from . import summary
    from .begin import on_suites
    from .config import config_of

    folders = events.legs_of(run, runs)
    if not folders:
        return None
    newest = folders[-1]
    record = manifest.load(newest)
    status, reason = taskstate.of_record_asked(record)
    try:
        fm = on_suites(config_of(record.data), project.kept(newest))
        roles = dict((step_id(s), s["role"]) for s in fm.steps)
    except Exception as e:
        return {"v": V, "run": record.origin, "leg": record.run,
                "flow": record.data.get("flow"), "status": status,
                "reason": reason, "outcome": record.data.get("outcome"),
                "unread": "the flow does not load, so its passes are not"
                " read: " + str(e)}
    passes = summary.passes_of(newest, roles, fm)
    read, gates, not_run, assumed, left, kept = [], [], [], [], [], []
    for p in passes:
        block = p.get("block") or {}
        for path, lines in (p.get("facts") or {}).get("read") or []:
            item = {"path": path, "lines": lines}
            if item not in read:
                read.append(item)
        for g in p.get("gates") or []:
            gates.append({"step": p["step"], "gate": g.get("gate"),
                          "ok": g.get("ok"), "command": g.get("command"),
                          "detail": g.get("detail"),
                          "skipped": g.get("skipped")})
            if g.get("skipped"):
                not_run.append({"step": p["step"], "gate": g.get("gate"),
                                "why": g.get("detail")})
        assumed.extend({"step": p["step"], "line": a}
                       for a in block.get("assumed") or [])
        left.extend({"step": p["step"], "line": a}
                    for a in block.get("not_verified") or [])
        kept.append({"step": p["step"], "role": p.get("role"),
                     "leg": p.get("leg") or 1, "outcome": p.get("outcome"),
                     "did": block.get("did") or [],
                     "verified": block.get("verified") or [],
                     "not_verified": block.get("not_verified") or [],
                     "doubts": block.get("doubts") or []})
    answers = [e for f in folders for e in events.read(f)
               if e.get("type") == events.QUESTION_ANSWERED]
    tree = record.data.get("tree") or {}
    return {"v": V, "run": record.origin, "leg": record.run,
            "flow": record.data.get("flow"), "status": status,
            "reason": reason, "outcome": record.data.get("outcome"),
            "files": {"read": read,
                      "changed": sorted((tree.get("dirty") or {}).keys())},
            "gates": gates, "not_run": not_run, "assumed": assumed,
            "decisions": [{"question": e["data"].get("question"),
                           "answer": e["data"].get("answer"),
                           "by": e["data"].get("by")} for e in answers],
            "left": left, "passes": kept}


def write(run, runs=None):
    """-> (the path written, the object), (None, None) for no such run. a
    file that cannot be written is said on stderr: the object is whole, and
    the folder may be one this user can only read."""
    found = of_run(run, runs)
    if found is None:
        return None, None
    newest = events.legs_of(run, runs)[-1]
    path = Path(newest) / FILE
    try:
        path.write_bytes((json.dumps(found, indent=2, ensure_ascii=False)
                          + "\n").encode("utf-8"))
    except OSError as e:
        manifest.unwritten(path, e)
    return path, found

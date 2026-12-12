"""the conformance checks for a client adapter (`agentweft.clients`): its
declaration, every shape of question core asks, its guard's tool classes
and refuse signal, its notices and how it renders a result, each held to the
shapes in `agentweft.clients.schema`. the questions and results are core's
own, built here; the hook payloads only the client knows come from its
fixtures (`fixtures/clients/<client>/`, or a folder of its own). nothing is
run but the adapter's own code, with the run records in a temp folder.
"""
import contextlib
import io
import json
import tempfile
from pathlib import Path

from agentweft import clients
from agentweft.clients import base
from agentweft.clients import schema as shapes
from agentweft.runner import question, ruling, state, stops

from . import schema
from .checks import FAIL, OK, check

FIXTURES = Path(__file__).parent / "fixtures" / "clients"
REASON = "conformance-kit-refusal-0000000001"
UNKNOWN = "conformance-kit-unknown-tool"
HELD = "{held}"
INVARIANTS = {
    0: "the adapter declares client, names, display and exactly the"
       " capability keys, each an allowed value",
    1: "every question shape fits the Ask shape, every option is reachable"
       " through answer_of, and every answer is one the run takes",
    2: "it never answers for the operator: no default or preselected"
       " option, and a dismissed or empty answer answers nothing",
    3: "the first line the operator is shown of a question is its title",
    4: "every tool the fixtures name lands in their class, an unknown or"
       " unreadable call is other, the refuse signal carries the reason,"
       " and a held place passes its own tools and refuses a write",
    5: "a notice exits 0 on anything, is ASCII, holds the task and leaves"
       " the stamp",
    6: "a result renders as one line for the operator, the head once in"
       " what the model reads, fenced past its longest run of backticks",
    7: "no output carries a `by`, a flow or a place, and a capability"
       " declared none is never claimed",
    8: "every capability declared other than none is exercised by a"
       " passing check",
    9: "every fixture, every shape the adapter returns and the report fit"
       " their schemas",
}
TRUSTED = ("by", "flows", "places")
DEFAULTS = ("default", "selected", "preselected", "recommended")
PASSING = ("read", "session", "own", "own_skill")


def client_of(name):
    """-> the adapter class `name` stands for: `module:Class`, core's, or one
    an installed package declares under `agentweft.clients`."""
    if ":" in name:
        return clients.loaded(name)
    return clients.found(name)


def shapes_asked():
    """-> [(name, question)] for every shape `question.of_stop` makes."""
    def of(stopped, leads=True, q=None):
        return question.of_stop(stopped, "k-2", role="b", leads=leads,
                                question=q)

    return [
        ("conflict, a lead", of({"cause": stops.CONFLICT, "step": "b.md",
                                 "why": "CONFLICT: the spec says red\n"
                                 "RECOMMEND: override: red is old"})),
        ("conflict, no lead", of({"cause": stops.CONFLICT, "step": "b.md",
                                  "why": "CONFLICT: the spec says red"},
                                 leads=False)),
        ("none again", of({"cause": stops.NONE_AGAIN, "step": "b.md",
                           "why": "NEEDS: the test passed again"})),
        ("held edits", of({"cause": stops.PARKED, "step": "b.md",
                           "runner": {"held": True, "id": ruling.TEST_EDITS,
                                      "tests": ["t.py::test_a"]}},
                          q="NEEDS: t.py::test_a was changed")),
        ("close pick", of({"cause": stops.PARKED, "step": "b.md"},
                          q="NEEDS: b.md" + ruling.NO_RED
                          + "should an empty list total 0?")),
        ("stands", of({"cause": stops.PARKED, "step": "b.md",
                       "runner": {"id": ruling.SPEC_LINES,
                                  "lines": ["spec.md:3"]}},
                      q="NEEDS: may spec.md:3 change?")),
        ("plain needs", of({"cause": stops.PARKED, "step": "b.md"},
                           q="NEEDS: which colour should the button be?\n"
                           "CITES: spec.md:3 \"the button is visible\"\n"
                           "RECOMMEND: blue, it matches the header")),
        ("words only", of({"cause": stops.PARKED, "step": "b.md"},
                          leads=False, q="NEEDS: which colour?")),
        ("pause", of({"cause": stops.PARKED, "step": "b.md",
                      "why": "the run was paused"})),
        ("budget", of({"cause": stops.BUDGET, "step": "b.md",
                       "why": "spent 40 of max_calls 40"})),
        ("takeover", of({"step": "b.md", "why": "the connector is down",
                         "question": {"kind": question.TAKEOVER,
                                      "recommended": question.WAIT}})),
    ]


def keys_in(value):
    """-> every key of every object in `value`."""
    if isinstance(value, dict):
        out = set(value)
        for v in value.values():
            out |= keys_in(v)
        return out
    if isinstance(value, list):
        out = set()
        for v in value:
            out |= keys_in(v)
        return out
    return set()


def declaration(cls):
    out = []
    caps = cls.capabilities() if callable(
        getattr(cls, "capabilities", None)) else None
    ok = isinstance(caps, dict) and set(caps) == set(base.CAPABILITIES) \
        and all(caps[k] in base.CAPABILITIES[k] for k in caps)
    out.append(check("capabilities", 0, ok, "declares " + json.dumps(caps)))
    names = getattr(cls, "names", None)
    ok = isinstance(getattr(cls, "client", None), str) and cls.client \
        and isinstance(names, tuple) and all(
            isinstance(n, str) and n for n in names) \
        and isinstance(getattr(cls, "display", None), str) and cls.display
    out.append(check("declared", 0, bool(ok), "client, names and display"))
    return out


def words_for(option):
    if option["words"] == "none":
        return ""
    return "250" if option["id"] == question.RAISE else "the operator's words"


def asked(adapter, caps):
    """-> [check] over every question shape, both with and without a form
    the request could show."""
    out = []
    for name, q in shapes_asked():
        asking = question.asking(q, "k-1")
        for can_form in (True, False):
            where = name + (", form allowed" if can_form else "")
            try:
                got = adapter.ask(asking, can_form)
            except Exception as e:
                out.append(check("ask", 1, False, type(e).__name__, where))
                continue
            bad = shapes.check("ask", got) if isinstance(got, dict) \
                else ["not an object"]
            out.append(check("ask:shape", 9, not bad, "; ".join(bad), where))
            if bad:
                continue
            route = got["route"]
            allowed = (route == "data" or (route == "form" and can_form)
                       or (route == "picker" and caps["ask"] == "picker"))
            out.append(check("ask:route", 7 if route == "picker" else 1,
                             allowed, "route " + route, where))
            if route == "picker":
                out.extend(picked(adapter, q, asking, got, where))
    return out


def picked(adapter, q, asking, got, where):
    out = []
    picker = got.get("picker") or {}
    marks = keys_in(picker) & set(DEFAULTS)
    out.append(check("never-answers:marks", 2, not marks,
                     "picker keys " + ", ".join(sorted(marks)), where))
    for nothing in ({"picked": ""}, {"picked": None}, {}):
        try:
            said = adapter.answer_of(asking, nothing)
        except ValueError:
            said = None
        out.append(check("never-answers:empty", 2, said is None,
                         "an empty answer gave " + json.dumps(said), where))
    show = got.get("show") or ""
    if show and not asking.get("data_marked"):
        out.append(check("question-first", 3,
                         show.split("\n")[0] == asking["title"],
                         "first line: " + show.split("\n")[0][:80], where))
    reached, failed = set(), []
    for option in asking["options"]:
        try:
            said = adapter.answer_of(asking, {"picked": option["label"],
                                              "words": words_for(option)})
        except Exception as e:
            failed.append(option["id"] + ": " + type(e).__name__)
            continue
        if not said or said[0] != option["id"]:
            failed.append(option["id"] + " came back " + json.dumps(said))
            continue
        reached.add(said[0])
        if q["kind"] != question.TAKEOVER:
            try:
                question.resume_args(q, *said)
            except ValueError as e:
                failed.append(option["id"] + ": " + str(e))
    missing = set(question.ids_of(q)) - reached
    out.append(check("ask:round-trip", 1, not failed and not missing,
                     "; ".join(failed + ["unreached " + m
                                         for m in sorted(missing)]), where))
    return out


def fixtures(cls, folder=None):
    """-> [(path, fixture)] for the adapter's client: its folder under
    FIXTURES, or `folder`."""
    root = Path(folder) if folder else FIXTURES / cls.client
    if not root.is_dir():
        return []
    return [(p, json.loads(p.read_text(encoding="utf-8")))
            for p in sorted(root.glob("*.json"))]


def placed(value, held):
    """-> `value` with HELD read as the held folder's path."""
    return json.loads(json.dumps(value).replace(
        HELD, json.dumps(str(held))[1:-1]))


@contextlib.contextmanager
def held_at(place):
    """the folder `place` held by a working run, as the guard reads it."""
    from agentweft.runner import door

    was = door.holds, door.holder_run
    door.holds = lambda: {Path(place).resolve(): ("k-1", "working")}
    door.holder_run = lambda p: None
    try:
        yield
    finally:
        door.holds, door.holder_run = was


def guarded(adapter, caps, found, root):
    out, ran = [], 0
    from agentweft.clients import guard as rule

    for raw in (None, "not a payload", 7, []):
        call = adapter.call_of(raw)
        bad = shapes.check("call", call) if isinstance(call, dict) \
            else ["not an object"]
        out.append(check("guard:unreadable", 4,
                         not bad and call.get("class") == "other",
                         "; ".join(bad) or "class " + str(call.get("class")),
                         repr(raw)[:20]))
    said = adapter.verdict(REASON)
    passed = adapter.verdict("")
    ok = isinstance(said, dict) and said.get("exit") not in (0, None) and \
        REASON in str(said.get("stdout")) + str(said.get("stderr")) and \
        isinstance(passed, dict) and passed.get("exit") == 0
    out.append(check("guard:verdict", 4, ok, "the refuse signal"))
    if caps["guard"] != "enforced":
        return out, ran
    held = root / "held"
    held.mkdir(exist_ok=True)
    for path, fixture in found:
        if fixture.get("kind") != "guard":
            continue
        call = adapter.call_of(placed(fixture["payload"], held))
        bad = shapes.check("call", call)
        want = fixture["class"]
        ok = not bad and call["class"] == want
        if ok:
            with held_at(held):
                why = rule.judged(call, adapter.reads)
            ok = (why == "") == (want in PASSING)
        out.append(check("guard:class", 4, ok, "; ".join(bad) or "class "
                         + call["class"] + ", the fixture says " + want,
                         path.name))
        ran += ok
    return out, ran


def noticed(adapter, caps, found, root):
    out, ran = [], 0
    if caps["notice"] != "hooks":
        for verb in ("starting", "hello"):
            out.append(check("notice:none", 7, adapter.hook(verb) is None,
                             verb + " hook on a client with none"))
        return out, ran
    from agentweft.clients import notices

    for path, fixture in found:
        if fixture.get("kind") != "notice":
            continue
        hook = adapter.hook(fixture["verb"])
        if hook is None:
            out.append(check("notice", 5, False, "no " + fixture["verb"]
                             + " hook", path.name))
            continue
        payload = placed(fixture["payload"], root)
        stdout = io.BytesIO()
        code = hook(stdin=io.BytesIO(json.dumps(payload).encode("utf-8")),
                    stdout=stdout)
        said = stdout.getvalue()
        try:
            said.decode("ascii")
            plain = True
        except UnicodeDecodeError:
            plain = False
        ok = code == 0 and plain
        task = fixture.get("task")
        if task is not None:
            ok = ok and task.split("\n")[0] in json.loads(
                said.decode("ascii") or "{}").get("systemMessage", "") \
                and notices.stamped(task) is not None
        out.append(check("notice", 5, ok, fixture["verb"] + " exit "
                         + str(code), path.name))
        ran += ok
        code = hook(stdin=io.BytesIO(b"not json"), stdout=io.BytesIO())
        out.append(check("notice:unreadable", 5, code == 0,
                         fixture["verb"] + " exit " + str(code), path.name))
    return out, ran


HEAD = "# k k-1: done\nworker.md -> patcher.md\n```\nprint(1)\n```\nend"


def results():
    view = {"run": "k-1", "status": "completed", "head": HEAD,
            "said": "run k-1 completed: done",
            "handoff": {"md": "runs/k-1/handoff.md", "json": None},
            "questions": []}
    out = []
    for kind, status in (("working", "working"), ("ended", "completed")):
        seen = dict(view, status=status)
        if kind == "working":
            seen.update(head=None, said=None, progress="run k-1 working")
        out.append({"v": 1, "kind": kind, "run": "k-1", "status": status,
                    "said": seen["said"], "head": seen["head"],
                    "handoff": seen["handoff"],
                    "progress": seen.get("progress"), "asking": None,
                    "line": "run k-1 " + status, "view": seen,
                    "data_marked": False})
    return out


def rendered(adapter):
    out = []
    for result in results():
        got = adapter.render(result)
        bad = shapes.check("rendered", got) if isinstance(got, dict) \
            else ["not an object"]
        out.append(check("render:shape", 9, not bad, "; ".join(bad),
                         result["kind"]))
        if bad:
            continue
        out.append(check("render:line", 6, "\n" not in got["text"],
                         got["text"][:80], result["kind"]))
        model = json.dumps(got.get("structured"))
        line = json.dumps("worker.md -> patcher.md")[1:-1]
        out.append(check("render:head-once", 6, model.count(line) <= 1,
                         "the head's line %d times" % model.count(line),
                         result["kind"]))
        show = (got.get("structured") or {}).get("show") or got.get("show") \
            or ""
        if "print(1)" in show:
            out.append(check("render:fence", 6, "````\n" in show,
                             "the head's fence", result["kind"]))
        trusted = keys_in(got) & set(TRUSTED)
        out.append(check("no-trust", 7, not trusted,
                         ", ".join(sorted(trusted)), result["kind"]))
    return out


def run(name, folder=None):
    """-> the report for the client adapter `name`."""
    cls = client_of(name)
    out = declaration(cls)
    if any(c["result"] == FAIL for c in out):
        return report(name, out)
    adapter = cls()
    caps = cls.capabilities()
    found = fixtures(cls, folder)
    for path, fixture in found:
        bad = schema.check(fixture, schema.CLIENT_FIXTURE)
        out.append(check("fixture", 9, not bad, "; ".join(bad), path.name))
    with tempfile.TemporaryDirectory(prefix="agentweft-clients-") as tmp:
        root = Path(tmp)
        was = state.RUNS
        state.RUNS = root / "runs"
        try:
            out.extend(asked(adapter, caps))
            guard, guard_ran = guarded(adapter, caps, found, root)
            out.extend(guard)
            notice, notice_ran = noticed(adapter, caps, found, root)
            out.extend(notice)
            out.extend(rendered(adapter))
        finally:
            state.RUNS = was
    pickers = [c for c in out if c["id"] == "ask:round-trip"]
    exercised = {"ask": caps["ask"] != "picker" or bool(pickers),
                 "guard": caps["guard"] == "none" or guard_ran > 0,
                 "notice": caps["notice"] == "none" or notice_ran > 0,
                 "session": caps["session"] == "none" or notice_ran > 0}
    for key, ok in sorted(exercised.items()):
        out.append(check("declared:" + key, 8, ok, key + " " + caps[key]))
    return report(name, out)


def report(name, out):
    passed = all(c["result"] == OK for c in out)
    said = {"v": 1, "client": name, "passed": passed, "checks": out}
    bad = schema.check(said, schema.CLIENT_REPORT)
    if bad:
        said["checks"].append(check("schema:report", 9, False,
                                    "; ".join(bad)))
        said["passed"] = False
    return said

"""the verbs on the command line: `status`, `events`, `questions`, `answer`,
`cancel`, `resume` and `report`, each a wrapper over `runner/door.py` or
`runner/report.py` that adds nothing. what is for a program is JSON on
stdout; the rest is for a person."""
import json
import sys
import time

from . import cited, door, events, report, taskstate

TAIL = 10


def value(flag, argv=None):
    argv = sys.argv if argv is None else argv
    if flag not in argv:
        return None
    i = argv.index(flag)
    return argv[i + 1] if len(argv) > i + 1 else ""


def printed(obj):
    # a pipe is handed what is in the buffer only when told to
    print(json.dumps(obj, ensure_ascii=False, indent=None), flush=True)


def the_run(usage):
    if len(sys.argv) <= 2 or sys.argv[2].startswith("-"):
        print("usage: agentweft " + usage)
        return None
    from . import begin, state

    if begin.no_name(sys.argv[2]):
        print(sys.argv[2] + " is not a run id: a run id names one folder in "
              + str(state.RUNS))
        return None
    return sys.argv[2]


def cmd_status():
    run = the_run("status <run> [--json]")
    if run is None:
        return 1
    found = door.status(run)
    if found is None:
        print("no run called " + run)
        return 1
    if "--json" in sys.argv:
        printed(found)
        return 0
    print(found["run"] + "  " + found["status"]
          + ("  " + found["reason"] if found["reason"] else "")
          + ("  (" + found["outcome"] + ")" if found.get("outcome") else ""))
    if found.get("stopping"):
        print("asked to stop by " + str(found["stopping"]["by"])
              + "; not every process of it is shown stopped yet")
    if found.get("place"):
        print("the place: " + found["place"])
    if found.get("unread"):
        print(found["unread"])
    if found.get("spent"):
        print("spent: " + found["spent"])
    for q in found["questions"]:
        print("waiting on " + q["id"] + " (" + q["kind"] + ", from "
              + str(q["from"]) + "): " + cited.headline(
                  q, q["text"].strip().split("\n")[0]))
        print("  answers: " + ", ".join(o["id"] for o in q["options"]))
    if found.get("handoff_late"):
        print(found["handoff_late"])
    if found["handoff"]["md"]:
        print("handoff: " + found["handoff"]["md"])
    return 0


def cmd_events():
    run = the_run("events <run> [--since <n>] [--follow]")
    if run is None:
        return 1
    since = value("--since") or "0"
    if not since.isdecimal():
        print("--since takes the number of the last event seen")
        return 1
    since = int(since)
    if not events.legs_of(run) and door.status(run) is None:
        print("no run called " + run)
        return 1
    while True:
        for e in door.of_events(run, since):
            printed(e)
            since = e["seq"]
        if getattr(sys.stdout, "gone", False):
            return 0
        found = door.status(run)
        still = found["status"] == taskstate.WORKING and \
            found.get("alive") is not False
        if "--follow" not in sys.argv or not still:
            return 0
        time.sleep(0.5)


def cmd_questions():
    run = the_run("questions <run> [--json]")
    if run is None:
        return 1
    found = door.questions(run)
    if found is None:
        print("no run called " + run)
        return 1
    if "--json" in sys.argv:
        printed(found)
        return 0
    if not found:
        print(run + " waits on no question")
    for q in found:
        print(q["id"] + "  " + q["kind"] + "  " + q["text"])
    return 0


def cmd_answer():
    run = the_run("answer <run> [--question <id>] [--option <id>]"
                  " [--text \"...\" | --file <path>] [--relayed <client>]")
    if run is None:
        return 1
    by = "operator:cli"
    if value("--relayed") is not None:
        from agentweft.mcp.server import named

        client = named(value("--relayed"))
        if not client:
            print("--relayed names the program that passes the operator's"
                  " answer on")
            return 1
        by = "relayed:" + client
    text = value("--text") or ""
    if value("--file") is not None:
        if value("--text") is not None:
            print("--text or --file, not both")
            return 1
        try:
            with open(value("--file"), encoding="utf-8") as f:
                text = f.read()
        except OSError as e:
            print("--file " + str(value("--file")) + ": " + str(e))
            return 1
        except UnicodeDecodeError:
            print("--file " + str(value("--file")) + " is not UTF-8. save it"
                  " as UTF-8 and run again")
            return 1
    option = value("--option") or None
    if option is None and not text.strip():
        print("--option names one of the question's options; --text alone"
              " answers a question that takes words")
        return 1
    try:
        got = door.answer(run, option, text, question_id=value("--question"),
                          by=by)
    except ValueError as e:
        print(str(e))
        return 1
    return carried(got)


def carried(got):
    """-> the exit of the leg in `got`, once said: which leg carries the run
    on and, when it ended short, the last lines it printed, which hold why."""
    print(got["leg"] + " carries " + got["run"] + " on")
    if got["exit"]:
        said = door.printed(got["leg"]).split("\n")[-TAIL:]
        if any(said):
            print("\n".join(said))
    return got["exit"]


def cmd_cancel():
    run = the_run("cancel <run>")
    if run is None:
        return 1
    try:
        found = door.cancel(run)
    except ValueError as e:
        print(str(e))
        return 1
    print(found["run"] + "  " + found["status"]
          + ("  (" + found["proof"] + ")" if found.get("proof") else ""))
    if found.get("place"):
        print("the place: " + found["place"])
    if found.get("unread"):
        print(found["unread"])
    if found.get("spent"):
        print("spent: " + found["spent"])
    if found.get("handoff_late"):
        print(found["handoff_late"])
    return 0


def cmd_resume():
    run = the_run("resume <run> [flags]")
    if run is None:
        return 1
    try:
        got = door.resume(run, args=sys.argv[3:])
    except ValueError as e:
        print(str(e))
        return 1
    return carried(got)


def cmd_report():
    run = the_run("report <run> --json")
    if run is None:
        return 1
    if "--json" not in sys.argv:
        print("report prints handoff.json: agentweft report <run> --json")
        return 1
    path, found = report.write(run)
    if found is None:
        print("no run called " + run)
        return 1
    printed(found)
    return 0


def cmd_mcp():
    """`mcp`: the MCP server on stdio; `mcp guard`: the plugin's hook;
    `mcp ready`: exits 0 once the guard could judge a call here; `mcp
    hello` and `mcp starting`: the plugin's two notices."""
    rest = sys.argv[2:]
    if len(rest) == 1 and rest[0] in HOOKS:
        return hooked_by(hooks_of_old(), rest[0])
    if rest:
        print("usage: agentweft mcp           the MCP server, on stdio")
        print("       agentweft mcp guard     the plugin's guard hook")
        print("       agentweft mcp ready     exits 0 when the guard can run")
        print("       agentweft mcp hello     the plugin's notice as a session"
              " starts")
        print("       agentweft mcp starting  the plugin's notice before"
              " run_start")
        return 1
    try:
        from agentweft.mcp import server

        return server.serve()
    except Exception as e:
        # the client keeps a server's stderr and shows no line of it, so the
        # one that says why has to stand alone
        said = " ".join(str(e).split())
        short = isinstance(e, MemoryError) or "paging file" in said
        sys.stderr.write("agentweft's MCP server stopped: "
                         + type(e).__name__ + (": " + said if said else "")
                         + (": the machine is short of memory. close a program"
                            " and open the session again" if short else "")
                         + "\n")
        return 1


HOOKS = ("guard", "ready", "hello", "starting")


def hooks_of_old():
    """-> the name of core's one adapter whose guard is enforced: the hooks
    `agentweft mcp <verb>` ran before the client spelling."""
    from agentweft import clients

    [cls] = [c for c in clients.core()
             if c.capabilities()["guard"] == "enforced"]
    return cls.client


def hooked_by(name, verb):
    """-> the exit code of client adapter `name`'s hook `verb`."""
    from agentweft import clients

    run = clients.found(name)().hook(verb)
    if run is None:
        raise ValueError(name + " has no " + verb + " hook")
    return run()


def cmd_client():
    """`client <name> guard|ready|hello|starting`: a client adapter's hook,
    as its own plugin files name it."""
    rest = sys.argv[2:]
    if len(rest) == 2 and rest[1] in HOOKS:
        try:
            return hooked_by(rest[0], rest[1])
        except ValueError as e:
            print(str(e))
            return 1
    print("usage: agentweft client <name> guard     the adapter's guard hook")
    print("       agentweft client <name> ready     exits 0 when the guard"
          " can run")
    print("       agentweft client <name> hello     the notice as a session"
          " opens")
    print("       agentweft client <name> starting  the notice before"
          " run_start")
    return 1


COMMANDS = {"status": cmd_status, "events": cmd_events,
            "questions": cmd_questions, "answer": cmd_answer,
            "cancel": cmd_cancel, "resume": cmd_resume, "report": cmd_report,
            "mcp": cmd_mcp, "client": cmd_client}

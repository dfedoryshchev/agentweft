"""talk to somebody else's mcp server.

the server in here lets an agent read my runs. this is the other direction: a
flow reads something a tool knows and i do not. the audit tool i have been
building serves a risk map over stdio, and a worker that is about to touch a
file should probably know whether that file is the one everything depends on.

no dependency. it is the same line delimited json the server speaks, pointed
the other way, and now literally the same module.
"""
import os
import subprocess

from . import transport


def started(command):
    """-> `command` with a bare first word replaced by the file the full
    folders on PATH hold for it (`launcher.on_path`), since the server
    starts in the place, where an empty, `.` or relative PATH entry finds a
    file a step wrote, and Windows searches the folder agentweft runs in
    before PATH. raises FileNotFoundError when they hold none, and
    launcher.Unlaunchable for a PowerShell script, never started, or an
    argument a shim would not pass on as it is."""
    from agentweft.providers import launcher

    first = command[0]
    if "/" in first or (os.name == "nt" and "\\" in first):
        return command
    found = launcher.on_path(first)
    if found is None:
        raise FileNotFoundError(2, "No such file or directory", first)
    kind = os.path.splitext(found)[1].lower()
    if kind in launcher.NEVER:
        raise launcher.Unlaunchable(
            first + " is a PowerShell script (" + found + "), which is never"
            " started here: name the server's own executable in context:"
            " command")
    how = launcher.CMD if kind in launcher.SHIMS and os.name == "nt" \
        else launcher.DIRECT
    return launcher.argv_of(launcher.Plan(found, how), list(command[1:]))


class Client(object):
    def __init__(self, command, timeout=60, cwd=None):
        self.command = command
        self.timeout = timeout
        self.cwd = cwd
        self._id = 0

    def _next_id(self):
        self._id = self._id + 1
        return self._id

    def _session(self, messages, skipped=None):
        """one process, several messages, replies in order. servers are cheap
        to start and holding one open across a whole run is a thing to get
        wrong later, not now. -> (replies, err). a line of the output that
        is not json is added to `skipped` when one is given."""
        from agentweft.guardrails.gates.base import stripped
        from agentweft.providers.launcher import Unlaunchable

        payload = "".join(transport.dumps(m) for m in messages)
        try:
            # on windows a strict decode fails in a thread of `run`'s own and
            # the output is lost with no error here, so a bad byte is let
            # through as a surrogate and found by encoding the text again
            r = subprocess.run(started(self.command), input=payload,
                               capture_output=True, text=True,
                               encoding="utf-8", errors="surrogateescape",
                               timeout=self.timeout, cwd=self.cwd,
                               env=stripped())
            r.stdout.encode("utf-8")
        except FileNotFoundError:
            return [], self.command[0] + " is not on PATH"
        except Unlaunchable as e:
            return [], str(e)
        except subprocess.TimeoutExpired:
            return [], "timed out"
        except UnicodeEncodeError:
            return [], "the server's output is not UTF-8 text"
        return transport.parse_lines(r.stdout, skipped), ""

    def handshake(self):
        return [{"jsonrpc": "2.0", "id": self._next_id(), "method": "initialize",
                 "params": {"protocolVersion": "2024-11-05",
                            "clientInfo": {"name": "agentweft", "version": "0.1"}}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"}]

    def _ask(self, method, params):
        """-> (the result the server sent back for `method`, err). the answer
        is the reply whose id is the request's own: a server may notify or log
        after it, and a line it never finished, or one with another id or with
        none, answers nothing. a line that names a `method` is the server's
        own request, whose ids it numbers itself. with no answer, the last
        error on any other line is why (a refused `initialize`, a request the
        server could not parse and so answers with no id)."""
        msgs = self.handshake()
        asked = {"jsonrpc": "2.0", "id": self._next_id(), "method": method,
                 "params": params}
        skipped = []
        replies, err = self._session(msgs + [asked], skipped)
        if err:
            return None, err
        why = "no reply to " + method
        if skipped:
            why += " (%d line%s of the server's output could not be read" \
                " as JSON)" % (len(skipped), "" if len(skipped) == 1 else "s")
        for r in replies:
            if not isinstance(r, dict) or "method" in r:
                continue
            ours = type(r.get("id")) is int and r["id"] == asked["id"]
            if "error" in r:
                why = refusal(r["error"], method)
                if ours:
                    return None, why
            elif ours:
                result = r.get("result")
                if not isinstance(result, dict):
                    return None, unread(method)
                return result, ""
        return None, why

    def call_tool(self, name, arguments=None):
        result, err = self._ask("tools/call",
                                {"name": name, "arguments": arguments or {}})
        if err:
            return None, err
        text = texts(result.get("content"))
        if text is None:
            return None, unread("tools/call")
        # a tool that failed answers with a result, not a protocol error, and
        # its text is the reason. read as an answer it becomes the ranking.
        if result.get("isError"):
            return None, text or name + " failed"
        return text, ""

    def list_tools(self):
        """-> ({name: inputSchema}, err)."""
        result, err = self._ask("tools/list", {})
        if err:
            return None, err
        tools = result.get("tools") or []
        if not isinstance(tools, list) or not all(
                isinstance(t, dict) and isinstance(t.get("name"), str)
                and isinstance(t.get("inputSchema") or {}, dict)
                for t in tools):
            return None, unread("tools/list")
        return dict((t["name"], t.get("inputSchema") or {}) for t in tools), ""

    def read_resource(self, uri):
        result, err = self._ask("resources/read", {"uri": uri})
        if err:
            return None, err
        text = texts(result.get("contents"))
        if text is None:
            return None, unread("resources/read")
        return text, ""


def refusal(e, method):
    """-> why the server refused, in the words of its reply's `error`."""
    said = str(e.get("message", e or "") if isinstance(e, dict) else e)
    return said or "the server refused " + method + " and gave no reason"


def unread(method):
    return "the reply to " + method + " is not what the protocol says"


def texts(items):
    """-> the text of a reply's content or contents list joined, or None when
    the list or one of its items is not the shape the protocol gives it."""
    items = items or []
    if not isinstance(items, list) or not all(
            isinstance(c, dict) and isinstance(c.get("text", ""), str)
            for c in items):
        return None
    return "".join(c.get("text", "") for c in items)

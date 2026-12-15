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
    folders on PATH hold for it, since the server starts in the place, where
    an empty, `.` or relative PATH entry finds a file a step wrote. raises
    FileNotFoundError when they hold none. windows searches agentweft's own
    folder, not the server's, and is left to that search."""
    from agentweft.providers import launcher

    first = command[0]
    if os.name == "nt" or "/" in first:
        return command
    found = launcher.on_path(first)
    if found is None:
        raise FileNotFoundError(2, "No such file or directory", first)
    return [found] + list(command[1:])


class Client(object):
    def __init__(self, command, timeout=60, cwd=None):
        self.command = command
        self.timeout = timeout
        self.cwd = cwd
        self._id = 0

    def _next_id(self):
        self._id = self._id + 1
        return self._id

    def _session(self, messages):
        """one process, several messages, replies in order. servers are cheap
        to start and holding one open across a whole run is a thing to get
        wrong later, not now."""
        from agentweft.guardrails.gates.base import stripped

        payload = "".join(transport.dumps(m) for m in messages)
        try:
            r = subprocess.run(started(self.command), input=payload,
                               capture_output=True, text=True,
                               timeout=self.timeout, cwd=self.cwd,
                               env=stripped())
        except FileNotFoundError:
            return [{"error": {"message": self.command[0] + " is not on PATH"}}]
        except subprocess.TimeoutExpired:
            return [{"error": {"message": "timed out"}}]
        return transport.parse_lines(r.stdout or "")

    def handshake(self):
        return [{"jsonrpc": "2.0", "id": self._next_id(), "method": "initialize",
                 "params": {"protocolVersion": "2024-11-05",
                            "clientInfo": {"name": "agentweft", "version": "0.1"}}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"}]

    def _last(self, replies):
        if not replies:
            return None, "no reply"
        last = replies[-1]
        if "error" in last:
            return None, str(last["error"].get("message", last["error"]))
        return last, ""

    def call_tool(self, name, arguments=None):
        msgs = self.handshake() + [
            {"jsonrpc": "2.0", "id": self._next_id(), "method": "tools/call",
             "params": {"name": name, "arguments": arguments or {}}}]
        last, err = self._last(self._session(msgs))
        if err:
            return None, err
        result = last.get("result", {})
        text = "".join(c.get("text", "") for c in result.get("content") or [])
        # a tool that failed answers with a result, not a protocol error, and
        # its text is the reason. read as an answer it becomes the ranking.
        if result.get("isError"):
            return None, text or name + " failed"
        return text, ""

    def list_tools(self):
        """-> ({name: inputSchema}, err)."""
        msgs = self.handshake() + [
            {"jsonrpc": "2.0", "id": self._next_id(), "method": "tools/list",
             "params": {}}]
        last, err = self._last(self._session(msgs))
        if err:
            return None, err
        tools = last.get("result", {}).get("tools") or []
        return dict((t.get("name"), t.get("inputSchema") or {}) for t in tools), ""

    def read_resource(self, uri):
        msgs = self.handshake() + [
            {"jsonrpc": "2.0", "id": self._next_id(), "method": "resources/read",
             "params": {"uri": uri}}]
        last, err = self._last(self._session(msgs))
        if err:
            return None, err
        contents = last.get("result", {}).get("contents") or []
        return "".join(c.get("text", "") for c in contents), ""

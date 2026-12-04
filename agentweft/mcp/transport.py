"""line delimited json over two streams. knows nothing about flows.

both ends are read and written as UTF-8 bytes where the stream has them: a
text stream decodes in the platform's code page, which cannot hold every
character a client sends."""
import json
import sys


def dumps(payload):
    return json.dumps(payload) + "\n"


def parse_lines(text):
    out = []
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def read(stream):
    line = stream.readline()
    if not line:
        return None
    if isinstance(line, bytes):
        line = line.decode("utf-8")
    return json.loads(line)


def write(stream, payload):
    data = dumps(payload)
    out = getattr(stream, "buffer", None)
    if out is not None:
        out.write(data.encode("utf-8"))
        out.flush()
        return
    stream.write(data)
    stream.flush()


def loop(handle, stdin=None, stdout=None):
    """`handle(msg)` -> {"result": ...} or {"error": {...}}; a message with
    no id is a notification and gets no reply."""
    stdin = stdin or getattr(sys.stdin, "buffer", sys.stdin)
    stdout = stdout or sys.stdout
    while True:
        try:
            msg = read(stdin)
        except (ValueError, UnicodeDecodeError):
            write(stdout, {"jsonrpc": "2.0", "id": None,
                           "error": {"code": -32700, "message": "parse error"}})
            continue
        if msg is None:
            return 0
        if not isinstance(msg, dict):
            write(stdout, {"jsonrpc": "2.0", "id": None,
                           "error": {"code": -32600,
                                     "message": "invalid request"}})
            continue
        try:
            out = handle(msg)
        except Exception as e:
            import traceback

            traceback.print_exc(file=sys.stderr)
            out = {"error": {"code": -32603, "message": str(e)}}
        if msg.get("id") is None:
            continue
        reply = {"jsonrpc": "2.0", "id": msg.get("id")}
        reply.update(out if isinstance(out, dict) and (
            "result" in out or "error" in out) else {"result": out})
        write(stdout, reply)

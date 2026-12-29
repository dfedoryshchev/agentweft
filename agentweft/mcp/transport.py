"""line delimited json over two streams. knows nothing about flows.

both ends are read and written as UTF-8 bytes where the stream has them: a
text stream decodes in the platform's code page, which cannot hold every
character a client sends."""
import json
import sys


def dumps(payload):
    return json.dumps(payload) + "\n"


def parse_lines(text, unread=None):
    """-> each line of `text` that is json, read. a line that is not is
    added to `unread` when one is given."""
    out = []
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except (ValueError, RecursionError):
            if unread is not None:
                unread.append(line)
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


# what `handle` returns for a request that was cancelled: it gets no reply
SILENT = object()
# how long a closed input waits for the requests still being answered
DRAIN = 5


def loop(handle, stdin=None, stdout=None, apart=None):
    """`handle(msg)` -> {"result": ...} or {"error": {...}}; a message with
    no id is a notification and gets no reply. a request `apart(msg)` picks
    is answered on a thread of its own, so a call that waits holds no other
    request up; replies are written whole, one at a time."""
    import threading

    stdin = stdin or getattr(sys.stdin, "buffer", sys.stdin)
    stdout = stdout or sys.stdout
    writing = threading.Lock()

    def put(payload):
        with writing:
            write(stdout, payload)

    def answer(msg):
        try:
            out = handle(msg)
        except Exception as e:
            import traceback

            traceback.print_exc(file=sys.stderr)
            out = {"error": {"code": -32603, "message": str(e)}}
        if msg.get("id") is None or out is SILENT:
            return
        reply = {"jsonrpc": "2.0", "id": msg.get("id")}
        reply.update(out if isinstance(out, dict) and (
            "result" in out or "error" in out) else {"result": out})
        put(reply)

    running = []
    while True:
        try:
            msg = read(stdin)
        except (ValueError, UnicodeDecodeError, RecursionError):
            put({"jsonrpc": "2.0", "id": None,
                 "error": {"code": -32700, "message": "parse error"}})
            continue
        if msg is None:
            import time

            end = time.monotonic() + DRAIN
            for t in running:
                t.join(max(0.0, end - time.monotonic()))
            return 0
        if not isinstance(msg, dict):
            put({"jsonrpc": "2.0", "id": None,
                 "error": {"code": -32600, "message": "invalid request"}})
            continue
        # a request a client sent with no id waits as long as one with an id,
        # and gets no reply either way
        if apart is not None and apart(msg):
            t = threading.Thread(target=answer, args=(msg,), daemon=True)
            t.start()
            running = [r for r in running if r.is_alive()] + [t]
            continue
        answer(msg)

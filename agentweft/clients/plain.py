"""the plain client adapter, `mcp`: any MCP client no other adapter answers
to. it asks with the form where the request can show one, else hands the
question objects over as data; it has no notice, no guard and no session
pointer, and renders a result as the transport's two halves: the one line
for the operator as the text, the full view as the structured half."""
from .base import Client


class Plain(Client):
    client = "mcp"
    display = "the MCP client"
    # the form's last line has named this screen to every client since
    # before the adapters; kept so a plain client's form reads as it did
    later = "from /tasks, or "

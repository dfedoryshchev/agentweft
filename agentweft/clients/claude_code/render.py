"""a result as Claude Code shows it. the session prints `show` as it is and
Claude Code renders it as markdown, so the run's words come in a fence they
cannot close (`ask.fenced`): the head shows as text, and a policed run's
words carry the data line above the fence, never a tag the markdown view
would escape."""
from agentweft.guardrails import police

from .ask import fenced


def data_line(run):
    """-> the line said above a policed run's fenced words."""
    return police.UNTRUSTED + " from run " + str(run)


def handoff_of(result):
    said = result.get("handoff")
    if isinstance(said, dict):
        said = said.get("md")
    return said if isinstance(said, str) and said else None


def ended(result):
    """-> `show` for an end: `said`, then the head fenced, then the
    handoff's path; for a policed run the data line, then `said` and the
    head in one fence, then the path."""
    said, head = result.get("said") or "", result.get("head") or ""
    if result.get("data_marked"):
        body = "\n".join(p for p in (said, head) if p)
        out = [data_line(result.get("run"))] + ([fenced(body)] if body
                                                 else [])
    else:
        out = ([said] if said else []) + ([fenced(head)] if head else [])
    path = handoff_of(result)
    if path:
        out.append("handoff: " + path)
    return "\n".join(out)


def render(result):
    """-> the Rendered for a Result: an end's head and `said` leave the
    structured half for `show`, so the model reads the head once."""
    seen = dict(result["view"])
    show = ""
    if result.get("kind") == "ended":
        show = ended(result)
        seen.pop("head", None)
        seen.pop("said", None)
        seen["show"] = show
    return {"text": result["line"], "structured": seen, "show": show}

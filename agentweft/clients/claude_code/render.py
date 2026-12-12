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


def waiting(result):
    """-> `show` for a question asked without the picker: `said`, the
    question as the run wrote it with its answers, fenced; the data line
    above it for a policed run."""
    said = result.get("said") or ""
    out = [data_line(result.get("run"))] if result.get("data_marked") else []
    return "\n".join(out + ([fenced(said)] if said else []))


def render(result):
    """-> the Rendered for a Result. Claude Code hands its model, and shows
    in the tool's box, the structured half as JSON in place of the text, so
    that half holds only what the session acts on: none for a working run
    (its one line says it all), the question's id beside the picker for a
    question asked with one, the question objects and `show` for one that
    is not, and `show` for an end, the head in it once."""
    seen = result["view"]
    kind = result.get("kind")
    out = {"run": seen.get("run"), "status": seen.get("status")}
    show = ""
    if kind == "working":
        if not seen.get("stopping"):
            return {"text": result["line"], "structured": None, "show": ""}
        out.update(progress=seen.get("progress"), stopping=seen["stopping"])
    elif kind == "asks":
        asks = seen.get("questions") or [{}]
        if (result.get("ask") or {}).get("route") == "picker":
            out["question"] = asks[0].get("id")
        else:
            show = waiting(result)
            out.update(questions=seen.get("questions"), show=show)
    else:
        show = ended(result)
        out["show"] = show
    return {"text": result["line"], "structured": out, "show": show}

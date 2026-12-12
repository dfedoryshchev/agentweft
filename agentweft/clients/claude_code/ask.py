"""a run's question as Claude Code's picker (its AskUserQuestion tool), and
the picker's answer mapped back. the server cannot call the picker: it is a
session tool only the model calls, so the question travels as data (`ask`)
and the session asks it as given.

the picker's limits, read off the installed tool's schema: 2 to 4 options a
question, labels unique, and a free-text "Other" the client always adds. a
question with one answer gets "leave it waiting" beside it; one with more
than four goes back to the form, or to data.
"""
HEADER = "agentweft"
MOST = 4
LEAVE = ("leave it waiting", "the run keeps waiting on this question")
# what the picker gives back for a question left unanswered
UNPICKED = ("", "[No preference]")
THEN = {"override": "type the ruling: what changes, and why",
        "request": "type how the request is narrowed",
        "answer": "type the reply",
        "raise": "type the new cap, a whole number"}


def fenced(text):
    """-> `text` in a fence one backtick longer than its longest run of
    them, three at least, so it shows as text."""
    run = longest = 0
    for c in text:
        run = run + 1 if c == "`" else 0
        longest = max(longest, run)
    fence = "`" * max(3, longest + 1)
    return fence + "\n" + text + "\n" + fence


def show(asking):
    """-> what the session prints before the picker: the question alone,
    then the rest as the run wrote it and the server's notes, fenced, then
    how to answer later. for a run marked as data, the data line comes
    first and the question with the rest in one fence."""
    detail = "\n".join(p for p in [asking.get("body") or ""]
                       + list(asking.get("notes") or []) if p).strip("\n")
    if asking.get("data_marked"):
        from .render import data_line

        out = [data_line(asking.get("run")), fenced(
            asking["title"] + ("\n" + detail if detail else ""))]
    else:
        out = [asking["title"]] + ([fenced(detail)] if detail else [])
    if asking.get("later"):
        out.append("to answer later: " + asking["later"])
    return "\n".join(out)


def picker(asking):
    """-> the picker for `asking`, None where it cannot hold it."""
    options = list(asking.get("options") or [])
    if not options or len(options) > MOST:
        return None
    first = asking.get("recommended")
    options.sort(key=lambda o: o["id"] != first)
    out, then = [], {}
    for o in options:
        said = o["effect"]
        if o["id"] == first:
            said = said + "; the run recommends it"
        out.append({"label": o["label"], "description": said})
        if o["words"] == "must":
            then[o["label"]] = THEN.get(o["id"], "type the words for: "
                                        + o["label"])
    if len(out) < 2:
        out.append({"label": LEAVE[0], "description": LEAVE[1]})
    labels = [o["label"] for o in out]
    if len(set(labels)) != len(labels) or not all(labels):
        return None
    shaped = {"question": asking["title"], "header": HEADER,
              "options": out, "other": True}
    if then:
        shaped["then_words"] = then
    return shaped


def ask(asking, can_form):
    """-> the Ask for `asking`: the picker where it holds the question, else
    the form where the request can show one, else data. no Asking, or one
    that cannot be read, is never a picker."""
    fallback = {"route": "form"} if can_form else {"route": "data"}
    try:
        shaped = picker(asking) if isinstance(asking, dict) else None
        if shaped is None:
            return fallback
        return {"route": "picker", "picker": shaped, "show": show(asking)}
    except (KeyError, TypeError, AttributeError):
        return fallback


def answer_of(asking, said):
    """-> (option id or None, text) for what the picker gave back, `said`
    {"picked": the answer string, "words": the follow-up line's words};
    None for no answer (nothing picked, or "leave it waiting"). a label of
    `asking` is that option; anything else is the operator's own typed
    words, the one option's words where it is the only one and takes them.
    raises ValueError with no Asking to map onto."""
    if not isinstance(asking, dict) or not asking.get("options"):
        raise ValueError("no open question to map the answer onto")
    said = said if isinstance(said, dict) else {}
    picked = str(said.get("picked") or "").strip()
    words = str(said.get("words") or "").strip()
    if picked in UNPICKED or picked == LEAVE[0]:
        return None
    options = asking["options"]
    for o in options:
        if picked == o["label"]:
            return o["id"], words
    text = picked + ("\n" + words if words else "")
    if len(options) == 1 and options[0]["words"] == "must":
        return options[0]["id"], text
    return None, text

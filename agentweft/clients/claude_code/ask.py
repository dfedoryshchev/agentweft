"""a run's question as Claude Code's picker (its AskUserQuestion tool), and
the picker's answer mapped back. the server cannot call the picker: it is a
session tool only the model calls, so the question travels as data (`ask`)
and the session asks it as given.

the picker offers real answers only: the recommended one first and marked,
then the other answers the run named, then the question's other answers in
plain words; the operator's own words are the picker's free text, and
leaving the question is the picker's Esc. its limits, read off the installed
tool's schema: 2 to 4 options a question, labels unique, and a free-text
"Other" the client always adds. a question with fewer than two answers is
asked in words instead; one with more than four goes back to the form, or to
data.
"""
import re

from agentweft.runner import question

HEADER = "agentweft"
MOST = 4
RECOMMENDED = " (recommended)"
NAMED = "the step runs again with this answer"
RUN_SAID = " (the run's words: %s)"
RECOMMENDS = "the run recommends: "
NEXT = "your next message is the answer"
# protocol words a label would otherwise show the operator
PLAIN = {question.LABELS[question.CLOSE][0]: "end with no change",
         question.NO_RED_STANDS[0]: "make a change anyway"}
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


def answers(asking):
    """-> [(label, description, option id, words)] the session offers for
    `asking`, the recommended one first: each answer the run named, given as
    the words of the question's words answer, then each other answer in
    plain words. never the words answer itself, nor a way to leave the
    question: the picker has its free text and its Esc for those."""
    first = asking.get("recommended")
    out = []
    for n in asking.get("named") or []:
        out.append((n["text"] + (RECOMMENDED if n["recommended"] else ""),
                    NAMED + (RUN_SAID % n["words"] if n.get("words") else ""),
                    question.ANSWER, n["text"], n["recommended"]))
    for o in asking["options"]:
        if o["id"] == question.ANSWER:
            continue
        mine = o["id"] == first
        out.append((PLAIN.get(o["label"], o["label"])
                    + (RECOMMENDED if mine else ""), o["effect"], o["id"], "",
                    mine))
    out.sort(key=lambda a: not a[4])
    while len(out) > MOST and any(a[2] == question.ANSWER and not a[4]
                                  for a in out):
        out.remove([a for a in out if a[2] == question.ANSWER
                    and not a[4]][-1])
    return [a[:4] for a in out]


def typed(asking, answer):
    """-> what a question asked in words shows for `answer` (`answers`'
    entry): what to type for an answer that needs words, else its label
    with no mark, as nothing stands beside it."""
    label, _, oid, _ = answer
    if oid != question.ANSWER and any(o["id"] == oid and o["words"] == "must"
                                      for o in asking["options"]):
        return THEN.get(oid, "type the words for: " + label)
    return re.sub(re.escape(RECOMMENDED) + "$", "", label)


def worded(asking, answers):
    """-> the question asked in words: its title, the answers it takes, and
    `say`, the lines the session prints as they are: the question, those
    answers, the run's RECOMMEND as the run's, and that the operator's next
    message is the answer."""
    say = [asking["title"]]
    if answers:
        say.append(" / ".join(answers))
    if asking.get("recommends"):
        say.append(RECOMMENDS + asking["recommends"])
    said = "\n".join(say)
    if asking.get("data_marked"):
        from agentweft.guardrails import police

        said = police.UNTRUSTED + " from run " + str(asking.get("run")) \
            + "\n" + fenced(said)
    return {"question": asking["title"], "answers": answers,
            "say": said + "\n" + NEXT}


def picker(asking):
    """-> ("picker", the picker) for `asking`, ("words", the question in
    words) for one with fewer than two answers to offer, None where neither
    holds it."""
    if not asking.get("options"):
        return None
    got = answers(asking)
    labels = [a[0] for a in got]
    if len(got) > MOST or len(set(labels)) != len(labels) or \
            not all(labels):
        return None
    if len(got) < 2:
        return "words", worded(asking, [typed(asking, a) for a in got])
    then = dict((PLAIN.get(o["label"], o["label"])
                 + (RECOMMENDED if o["id"] == asking.get("recommended")
                    else ""), THEN.get(o["id"], "type the words for: "
                                       + o["label"]))
                for o in asking["options"]
                if o["words"] == "must" and o["id"] != question.ANSWER)
    shaped = {"question": asking["title"], "header": HEADER,
              "options": [{"label": a[0], "description": a[1]}
                          for a in got], "other": True}
    if then:
        shaped["then_words"] = then
    return "picker", shaped


def ask(asking, can_form):
    """-> the Ask for `asking`: the picker where it holds the question, the
    question in words where it has fewer than two answers to offer, else the
    form where the request can show one, else data. no Asking, or one that
    cannot be read, is never a picker. the picker is all the session shows
    of the question: nothing is printed beside it."""
    fallback = {"route": "form"} if can_form else {"route": "data"}
    try:
        got = picker(asking) if isinstance(asking, dict) else None
        if got is None:
            return fallback
        return {"route": "picker", got[0]: got[1]}
    except (KeyError, TypeError, AttributeError):
        return fallback


def answer_of(asking, said):
    """-> (option id or None, text) for what the picker gave back, `said`
    {"picked": the answer string, "words": the follow-up line's words};
    None for no answer (nothing picked). a label `answers` offers is that
    answer, the label of an option as core words it too; anything else is
    the operator's own typed words, the one option's words where it is the
    only one and takes them. raises ValueError with no Asking to map
    onto."""
    if not isinstance(asking, dict) or not asking.get("options"):
        raise ValueError("no open question to map the answer onto")
    said = said if isinstance(said, dict) else {}
    picked = str(said.get("picked") or "").strip()
    words = str(said.get("words") or "").strip()
    if picked in UNPICKED:
        return None
    for label, _, oid, named in answers(asking):
        if picked == label:
            return oid, named or words
    options = asking["options"]
    bare = re.sub(re.escape(RECOMMENDED) + "$", "", picked)
    for o in options:
        if bare == o["label"]:
            return o["id"], words
    text = picked + ("\n" + words if words else "")
    if len(options) == 1 and options[0]["words"] == "must":
        return options[0]["id"], text
    return None, text

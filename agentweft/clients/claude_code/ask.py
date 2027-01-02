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

from agentweft.clients.notices import safe
from agentweft.runner import lead, question, ruling

HEADER = "agentweft"
MOST = 4
RECOMMENDED = " (recommended)"
NAMED = "the step runs again with this answer"
RUN_SAID = " (the run's words: %s)"
RECOMMENDS = "the run recommends: "
NEXT = "the run is waiting for it: type it here and press Enter"
# how many questions one AskUserQuestion call takes; a header is at most 12
# characters
QUESTIONS = 4
HEADED = "part %d of %d"
PARTS = "this question has %d parts; answer each by its number:"
# protocol words a label would otherwise show the operator
PLAIN = {question.LABELS[question.CLOSE][0]: "end with no change",
         question.NO_RED_STANDS[0]: "make a change anyway"}
# what the picker gives back for a question left unanswered
UNPICKED = ("", "[No preference]")
THEN = {"override": "type the ruling: what changes, and why",
        "request": "type how the request is narrowed",
        "answer": "type the reply",
        "raise": "type the new cap, a whole number"}
# a sentence with a "no" in it opens nothing, and the operator's own rule may
# hold one, so the words that open the file stand first, in their own sentence.
# a `request:` that names the spec file is said back, so that example names none
FOLLOWS = {
    question.OVERRIDE: 'for example: "' + ruling.OPENS_FILE
    + ' <the new rule>"\n'
    'the first sentence opens every line of {file}',
    question.REQUEST: 'for example: "the spec is right: <what is left to'
    ' do>"'}
WITHOUT = "; without it only {lines} may change"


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


def follow_up(asking, option):
    """-> the lines printed once `option`, an answer that needs words, was
    picked: what to type, for a spec conflict an example with how the rest
    of the spec file is opened, that it stays shut without that only where
    the Asking knows it (`stays`), and last that the run waits for it."""
    from agentweft.guardrails import snapshot
    from agentweft.runner import cited

    out = [THEN.get(option["id"], "type the words for: " + option["label"])]
    spec = [ref for ref, _ in cited.spec_lines(asking)
            if snapshot.is_spec(ref.rpartition(":")[0].replace("\\", "/"))]
    files = set(ref.rpartition(":")[0] for ref in spec)
    if spec and option["id"] in FOLLOWS:
        said = FOLLOWS[option["id"]]
        if option["id"] == question.OVERRIDE and files <= set(
                asking.get("stays") or []):
            said += WITHOUT
        out.append(said.format(file=spec[0].rpartition(":")[0],
                               lines=", ".join(spec)))
    return "\n".join(out + [NEXT])


def recommends(words):
    """-> the run's RECOMMEND words when they name an answer, "" when they
    hold none (`none, ask the operator`, `tbd`, a question back): those are
    never said as the run's recommendation."""
    from agentweft.runner.asking import no_recommendation

    words = (words or "").strip()
    return "" if not words or no_recommendation(words) else words


def worded(asking, answers):
    """-> the question asked in words: its title, the answers it takes, and
    `say`, the lines the session prints as they are: the question, those
    answers, the run's RECOMMEND as the run's where it names an answer, and
    last that the run waits for it to be typed. an option's own label
    (`the lead decides`) is never printed in it: typed, it still maps."""
    lead = [o["label"] for o in asking["options"]
            if o["id"] == question.YOU_DECIDE]
    shown = [a for a in answers if a not in lead]
    say = [asking["title"]] + list(asking.get("cited") or [])
    if shown:
        say.append(" / ".join(shown))
    if recommends(asking.get("recommends")):
        say.append(RECOMMENDS + recommends(asking["recommends"]))
    return said_as(asking, asking["title"], answers, say)


def numbered(asking):
    """-> the question of several parts asked in words: every part on a
    line of its own, numbered as the run numbered them, with the answers it
    names and the run's recommendation for it, and the operator answers
    each by its number in one message."""
    parts = asking["parts"]
    say = [PARTS % len(parts)]
    for n, part in enumerate(parts, 1):
        named = [p["text"] for p in part["named"]]
        say.append("%d. %s" % (n, part["title"]) + (
            " (" + " / ".join(named) + ")" if named else "") + (
            "; " + RECOMMENDS + recommends(part["recommends"])
            if recommends(part["recommends"]) else ""))
        say.extend("   " + l for l in part.get("cited") or [])
    if recommends(asking.get("recommends")) and not any(
            recommends(p["recommends"]) for p in parts):
        say.append(RECOMMENDS + recommends(asking["recommends"]))
    return said_as(asking, asking["title"], [], say)


def said_as(asking, title, answers, say):
    said = "\n".join(say)
    if asking.get("data_marked"):
        from agentweft.guardrails import police

        said = police.UNTRUSTED + " from run " + str(asking.get("run")) \
            + "\n" + fenced(said)
    return {"question": title, "answers": answers, "say": said + "\n" + NEXT}


def parted(asking):
    """-> ("pickers", one picker per part) for a question of several parts
    that each have answers to pick, as many as one AskUserQuestion call
    holds; else ("words", the parts as a numbered list). "the lead decides",
    where the question offers it, is an answer on every part."""
    parts = asking["parts"]
    lead = [(o["label"], o["effect"]) for o in asking["options"]
            if o["id"] == question.YOU_DECIDE]
    out = []
    for n, part in enumerate(parts, 1):
        got = [(p["text"] + (RECOMMENDED if p["recommended"] else ""),
                NAMED + (RUN_SAID % p["words"] if p.get("words") else ""),
                p["recommended"]) for p in part["named"]]
        while len(got) + len(lead) > MOST and any(not g[2] for g in got):
            got.remove([g for g in got if not g[2]][-1])
        got = [g[:2] for g in got] + lead
        labels = [g[0] for g in got]
        if len(got) < 2 or len(got) > MOST or len(set(labels)) != len(labels):
            return "words", numbered(asking)
        out.append({"question": under(said_too(
                        "%d. %s" % (n, part["title"]),
                        [g[0] for g in got], part["recommends"]), part),
                    "header": HEADED % (n, len(parts)),
                    "options": [{"label": l, "description": d}
                                for l, d in got], "other": True})
    if len(out) > QUESTIONS:
        return "words", numbered(asking)
    return "pickers", out


def said_too(title, labels, words):
    """-> `title`, with the run's RECOMMEND after it as the run's when it
    marks none of `labels` and still names an answer: the picker is all the
    session shows."""
    words = recommends(words)
    if not words or any(l.endswith(RECOMMENDED) for l in labels):
        return title
    return title + " (" + RECOMMENDS + words + ")"


def under(title, asked):
    """-> `title` with the words of each line `asked` cites under it."""
    return "\n".join([title] + list(asked.get("cited") or []))


def picker(asking):
    """-> ("picker", the picker) for `asking`, ("words", the question in
    words) for one with fewer than two answers to offer, None where neither
    holds it."""
    if not asking.get("options"):
        return None
    if asking.get("parts"):
        return parted(asking)
    got = answers(asking)
    labels = [a[0] for a in got]
    if len(got) > MOST or len(set(labels)) != len(labels) or \
            not all(labels):
        return None
    if len(got) < 2:
        return "words", worded(asking, [typed(asking, a) for a in got])
    then = dict((PLAIN.get(o["label"], o["label"])
                 + (RECOMMENDED if o["id"] == asking.get("recommended")
                    else ""), follow_up(asking, o)) for o in asking["options"]
                if o["words"] == "must" and o["id"] != question.ANSWER)
    shaped = {"question": under(said_too(asking["title"], labels,
                                         asking.get("recommends")), asking),
              "header": HEADER,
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
    of the question: nothing is printed beside it. every word of it is
    `notices.safe`, and `answer_of` reads the answer against the same."""
    fallback = {"route": "form"} if can_form else {"route": "data"}
    try:
        got = picker(safe(asking)) if isinstance(asking, dict) else None
        if got is None:
            return fallback
        return {"route": "picker", got[0]: got[1]}
    except (KeyError, TypeError, AttributeError):
        return fallback


def parts_answer(asking, said):
    """-> (option id, text) for what each picker of `parted` gave back,
    `said` [{"picked", "words"}] in the parts' order: the answers numbered
    as the question numbered its parts, one line each, as the run's one
    words answer; "the lead decides" on every part hands the question to
    the lead. None when no part was answered. raises ValueError for a part
    left unanswered beside others, a count that is not the parts', or "the
    lead decides" beside an answer."""
    parts = asking.get("parts") or []
    if not parts:
        raise ValueError("this question has no parts: give picked")
    if not isinstance(said, list) or len(said) != len(parts):
        raise ValueError("answer every part: the question has %d" %
                         len(parts))
    lead = [o["label"] for o in asking["options"]
            if o["id"] == question.YOU_DECIDE]
    got = []
    for part, s in zip(parts, said):
        s = s if isinstance(s, dict) else {}
        picked = str(s.get("picked") or "").strip()
        words = str(s.get("words") or "").strip()
        if picked in UNPICKED:
            got.append(None)
        elif picked in lead:
            got.append(question.YOU_DECIDE)
        else:
            got.append(next((p["text"] for p in part["named"] if picked in (
                p["text"], p["text"] + RECOMMENDED)), " ".join(
                    (picked + " " + words).split())))
    if all(g is None for g in got):
        return None
    left = [str(n) for n, g in enumerate(got, 1) if g is None]
    if left:
        raise ValueError("part " + ", ".join(left) + " has no answer: answer"
                         " every part, or none to leave the run waiting")
    if question.YOU_DECIDE in got:
        if all(g == question.YOU_DECIDE for g in got):
            return question.YOU_DECIDE, ""
        raise ValueError(lead[0] + " answers the whole question: pick it on"
                         " every part or on none")
    return question.ANSWER, "\n".join("%d. %s" % (n, g)
                                      for n, g in enumerate(got, 1))


def answer_of(asking, said):
    """-> (option id or None, text) for what the picker gave back, `said`
    {"picked": the answer string, "words": the follow-up line's words};
    None for no answer (nothing picked). a label `answers` offers is that
    answer, the label of an option as core words it too; anything else is
    the operator's own typed words, the one option's words where it is the
    only one and takes them. an answer to a question of several parts that
    is not the whole question's own (`the lead decides`) gives every part
    its own numbered line, as `parts_answer` asks of the pickers. raises
    ValueError with no Asking to map onto, or for a part left out."""
    if not isinstance(asking, dict) or not asking.get("options"):
        raise ValueError("no open question to map the answer onto")
    asking = safe(asking)
    said = said if isinstance(said, dict) else {}
    if said.get("parts") is not None:
        return parts_answer(asking, said["parts"])
    picked = str(said.get("picked") or "").strip()
    words = str(said.get("words") or "").strip()
    if picked in UNPICKED:
        return None
    got = one_answer(asking, picked, words)
    parts = asking.get("parts") or []
    if parts and got[0] in (None, question.ANSWER):
        left = lead.unanswered(got[1], len(parts))
        if left:
            raise ValueError(
                "part " + ", ".join(str(n) for n in left) + " has no answer:"
                " answer every part by its number, each on a line of its own"
                " (`1. ...`)")
    return got


def one_answer(asking, picked, words):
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

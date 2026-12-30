"""what becomes of each thing a step found: one record, one word, one end.

a finding is its item on a step line (`asking.placed_findings`) and every
ruling on it (`asking.rule_found`), and nothing else is kept of it. each of
the two carries `at`, how the code it cites stood at that moment. a word on a
finding, its finder's `no` or the lead's ruling, holds only while that code
stands so (`loose`), and only for the finding it was given on, or another of
the same lines and the same spec line (`same`).

one predicate (`standing`) serves the asking and the end, so the two cannot
drift apart, and `fate` says what a finding ends as. NOT SETTLED is what every
finding ends as unless it is plainly one of the others: FIXED needs a test
seen failing on the very code that was sent back (`sent_on`), OWN, which ends
a run done in part, a place not one byte of which changed since (`stands`).
nothing here calls a model, parks, stops a run or reads the ticket store.
"""
from agentweft.guardrails.redact import redact

from . import besides

FIXED, FOUND = "fixed", "found"
OWN, BESIDE, UNSETTLED = "own path left", "beside", "not settled"
# the strongest first: the one a line that joins two findings is said under
STRENGTH = (OWN, UNSETTLED, BESIDE, FOUND, FIXED)

# how the lead ruled on a finding, then what came of an ask that ruled nothing
SENT, NOWHERE, BESIDE_IT, LEFT_TO = "sent", "nowhere", "beside", "operator"
UNPAID, NOT_READ = "unpaid", "not read"
RULED = (SENT, NOWHERE, BESIDE_IT, LEFT_TO)
MOST_ASKS = 2
# no ruling: the tests seen failing on the code a ruling sent back
SEEN_RED = "red"

NO_WORD, OPEN, NO_CODE_YET = "A", "B", "C"
CHANGED_SINCE, RUNS_FILE, NO_HASHES = "D", "D, the run's own file", "E"
SAID, RULED_BEFORE = "said", "ruled before"


def at_of(said):
    """-> the `at` of an item or a ruling, None for one that holds none in
    the form written: an older record, or a run whose start is not known."""
    if not isinstance(said, dict) or not isinstance(said.get("code"), str) \
            or not all(isinstance(said.get(k), dict)
                       for k in ("files", "lines")):
        return None
    return said


def records(goes, lead=None):
    """-> the record of each finding of `goes`, [(step, handoff block, its
    placed findings, the rulings its line holds)] in the order they ran: the
    ADJACENT items and the old breaches a plan marks. an item of the `lead`'s
    own is its word as it writes it: ruled beside, unless it marks it
    `yes`."""
    from . import asking, summary

    out = []
    for n, (by, block, found, _) in enumerate(goes):
        said = (block.get("adjacent") or []) if isinstance(block, dict) else []
        for e in found or ():
            if not isinstance(e, dict) or not isinstance(e.get("id"), str):
                continue
            one = {"id": e["id"], "by": by, "n": n, "at": at_of(e.get("at")),
                   "spec": [s for s in e.get("spec") or ()
                            if isinstance(s, str)],
                   "cites": cites_of(e.get("cites")), "words": [], "asks": [],
                   "fixed": False}
            if isinstance(e.get("said"), str):
                one.update(said=e["said"], mark="no")
            else:
                k = e["id"].rpartition(".")[2]
                if not k.isdigit() or not 0 < int(k) <= len(said) \
                        or not isinstance(said[int(k) - 1], str):
                    continue
                item = said[int(k) - 1]
                read = summary.beside(item)
                one.update(said=asking.split_found(item)[0],
                           fixed=read["fixed"] is True, mark=read.get("path"))
            if by == lead and one["mark"] != "yes":
                one["words"].append({"how": BESIDE_IT, "place": (n, -1),
                                     "at": one["at"], "cites": one["cites"],
                                     "by": by, "why": "", "born": True})
            out.append(one)
    by_id = dict((r["id"], r) for r in out)
    for n, go in enumerate(goes):
        for k, r in enumerate(go[3] or ()):
            if not isinstance(r, dict) or r.get("id") not in by_id:
                continue
            rec = by_id[r["id"]]
            if r.get("how") == SEEN_RED:
                if rec["words"]:
                    rec["words"][-1]["red"] = r.get("tests") or []
                continue
            word = {"how": r.get("how"), "place": (n, k), "by": lead,
                    "at": at_of(r.get("at")), "why": str(r.get("why") or ""),
                    "cites": cites_of(r.get("cites")) or rec["cites"],
                    "to": str(r.get("to") or ""),
                    "tests": r.get("tests") or [],
                    "shared": [s for s in r.get("shared") or ()
                               if isinstance(s, str)]}
            rec["asks"].append(word)
            if word["how"] in RULED:
                rec["words"].append(word)
    return out


def cites_of(said):
    return [c for c in said or () if isinstance(c, dict)
            and isinstance(c.get("as"), str)]


def key(rec):
    """-> what tells the code lines of a finding: each where it was when the
    run started, or, one the run wrote, its file and what it read; none when
    it cites none or one could not be read."""
    lines, out = (rec["at"] or {}).get("lines") or {}, set()
    for c in rec["cites"]:
        if c.get("start"):
            out.add(c["start"])
        elif lines.get(c["as"]):
            out.add(c["as"].rpartition(":")[0] + " " + lines[c["as"]])
        elif c["as"] in lines:
            return frozenset()
    return frozenset(out)


def same(one, other):
    """whether two records are one finding: the same code lines, and the same
    spec lines, or words that read alike where one of the two names none or
    they share only some; with no code line at all, the same words. two items
    of one page are one only when their words read alike too."""
    a, b = key(one), key(other)
    specs, others = set(one["spec"]), set(other["spec"])
    if a != b:
        return False
    if not a:
        # the record an earlier leg left has a secret hidden
        said, words = (redact(besides.flat(r["said"])) for r in (one, other))
        return said == words and specs == others
    if specs and specs == others \
            and not besides.one_page([one["id"]], [other["id"]]):
        return True
    return bool(not specs or not others or specs & others) \
        and besides.alike(one["said"], other["said"])


def unread(at):
    """-> the first cited file or line `at` could not read, "" for none."""
    return next((k for part in ("files", "lines")
                 for k, seen in sorted(at[part].items()) if not seen), "")


def loose(at, now, finder=False):
    """-> (why a word given on the code as `at` has it does not hold on the
    code as `now` has it, the file or line it turns on), ("", "") while it
    holds. no word holds on a cite that could not be read. a `finder`'s own
    `no` is no word either in a file this run changed, before it was written
    or after, and one that cites no product line holds, since no code speaks
    of it; a ruling on such a finding holds while no product file changed.
    NO_CODE_YET, said last, is a word whose files all read as they did, given
    before there was code: it is asked about once, and stands if nobody can
    be."""
    if at is None or now is None:
        return NO_HASHES, ""
    if finder and not at["files"]:
        return "", ""
    if unread(at):
        return NO_WORD, unread(at)
    for rel, seen in sorted(at["files"].items()):
        if now["files"].get(rel) != seen:
            return CHANGED_SINCE, rel
        if finder and seen != now["found"].get(rel):
            return RUNS_FILE, rel
    if not at["files"] and at["code"] != now["code"]:
        return CHANGED_SINCE, ""
    return (NO_CODE_YET if not at["code"] and now["code"] else ""), ""


def stands(at, now):
    """-> ("", "") when every product file of the place, of any kind, is byte
    for byte as when `at` was read and each cite could be read, else (why
    nobody can be sure of that, what it turns on)."""
    if at is None or now is None:
        return NO_HASHES, ""
    if not at.get("place") or at["place"] != now.get("place"):
        return CHANGED_SINCE, ""
    if unread(at) or not at["files"]:
        return NO_WORD, unread(at)
    return "", ""


def newest(rec, every, read):
    """-> the last ruling that is on `rec`: its own, or one given on another
    record of the same finding. a finding goes back to a writer once, so a
    ruling that sent it out is taken whatever its mark; any other is not
    taken by an item marked `yes` from one that was not, nor when it no
    longer holds. None when nobody ruled."""
    best = None
    for other in every:
        if not other["words"] or other is not rec and not same(rec, other):
            continue
        word = other["words"][-1]
        if other is not rec and word["how"] not in (SENT, NOWHERE) and (
                rec["mark"] == "yes" and other["mark"] != "yes"
                or word["how"] == BESIDE_IT and loose(
                    word["at"], read(word["cites"], word["at"]))[0]):
            continue
        if best is None or word["place"] > best["place"]:
            best = word
    return best


def standing(rec, every, read):
    """-> (the ruling on `rec` or None, why its word does not hold or "", the
    file or line that turns on). `read` gives the code as it is now for some
    cites (`asking.reader`)."""
    word = newest(rec, every, read)
    if word is not None:
        # the lead's own item is held as any finder's `no` is
        return (word,) + (("", "") if word["how"] != BESIDE_IT else loose(
            word["at"], read(word["cites"], word["at"]), word.get("born")))
    if rec["mark"] == "yes":
        return None, OPEN, ""
    if rec["mark"] != "no":
        return None, NO_WORD, "mark"
    return (None,) + loose(rec["at"], read(rec["cites"], rec["at"]), True)


def ruled_before(rec, every):
    """-> the lead's last word on this finding, given before it was marked
    `yes`, None for none."""
    return next((o["words"][-1] for o in reversed(every) if o["words"]
                 and not o["words"][-1].get("born") and same(rec, o)), None)


def owed(every, read, lead):
    """-> [(the record, why its word does not hold, what that turns on)] of
    each finding the `lead` is asked about now, each finding once, the item
    marked `yes` for it when there is one: every one with no word that holds,
    asked fewer than MOST_ASKS times, whatever its marks were. a step's word
    that it fixed one takes nothing off. the lead is not asked about an item
    of its own before there is code, since it planned that, nor a second time
    about a line nobody can read."""
    out = []
    for rec in every:
        word, why, what = standing(rec, every, read)
        asks = sum(a["how"] != UNPAID for o in every
                   if o is rec or same(rec, o) for a in o["asks"])
        if not why or asks >= MOST_ASKS or word and why == NO_WORD and asks \
                or why in (OPEN, NO_WORD) and rec["by"] == lead \
                and read([], None)["code"] == "":
            continue
        out.append((rec, why, what))
    first = []
    for one in sorted(out, key=lambda o: o[0]["mark"] != "yes"):
        if not any(same(one[0], had[0]) for had in first):
            first.append(one)
    return [one for one in out if any(one is had for had in first)]


def asked_for(rec, why, what):
    """-> why the lead is asked about `rec`, in the words its ask ends on."""
    if why == OPEN:
        return "its finder marks it on the request's path"
    if why == NO_WORD:
        return "its finder did not say whether it is on the request's path" \
            if what == "mark" else what + ", which it cites, cannot be read"
    if why == NO_HASHES:
        return "how the code stood when it was written is not on record"
    word = rec["words"][-1] if rec["words"] else None
    given = "its finder marked it beside the request" if word is None else \
        "you marked it beside the request" if word.get("born") else \
        "you ruled it beside the request"
    if why == NO_CODE_YET:
        return given + " before the code was written: rule on it again, on" \
            " the code as it is now"
    if why == RUNS_FILE:
        return given + ", and this run changed " + what + ", which it cites"
    return given + ", and " + (what or "the code") + " changed after that:" \
        " rule on it again, on the code as it is now"


def fate(rec, every, read, added=lambda had: {}, builds=True):
    """-> {"state", "why", "what", "word"} of the finding `rec` of `every` on
    the tree the run leaves, the first that matches. `added(had)` gives the
    tests not among `had` that are green at the end, {what each is known by,
    its code included: its id}. `builds` says whether the run writes the
    product: where it does not, a finding is what the run is for."""
    if not builds:
        return ending(FOUND)
    word, why, what = standing(rec, every, read)
    how = word["how"] if word else ""
    if how in (SENT, NOWHERE):
        return sent_on(rec, every, read, added, word)
    if why == OPEN:
        before = ruled_before(rec, every)
        if before or rec["fixed"]:
            return ending(UNSETTLED, RULED_BEFORE if before else SAID, "",
                          before)
        why, what = stands(rec["at"], read(rec["cites"], rec["at"]))
        return ending(UNSETTLED if why else OWN, OPEN if why in (
            "", CHANGED_SINCE) else why, what)
    if how in ("", BESIDE_IT) and why in ("", NO_CODE_YET):
        return ending(BESIDE, why, "", word)
    return ending(UNSETTLED, why or how, what, word)


def sent_on(rec, every, read, added, word):
    """-> how a finding the lead called for a fix of ends (`fate`): left while
    nothing changed since; fixed when it was the one finding of its round, a
    line it or the lead's mark cites changed, a test added since was seen
    failing on an assertion on the code as it was sent back and is green, and
    no step named it again after the change; else not settled, with what is
    known of it."""
    at, now = word["at"], read(word["cites"], word["at"])
    why, what = stands(at, now)
    if why != CHANGED_SINCE:
        return ending(UNSETTLED if why else OWN, why or word["how"], what,
                      word)
    new = added(word["tests"]) if word["how"] == SENT else {}
    shown = ", ".join(sorted(new[k] for k in word.get("red") or ()
                             if k in new))
    moved = any(seen and now["lines"].get(k) != seen
                for k, seen in at["lines"].items())
    if any(again(o, rec, word) for o in every):
        why = STILL
    elif shown and any(w["how"] == SENT and w["place"][0] == word["place"][0]
                       and not same(rec, o) for o in every
                       for w in o["words"]):
        why = "no check tells which finding of its round that shows put right"
    elif shown and moved:
        return ending(FIXED, "round", shown, word)
    else:
        why = "no line it cites changed" if shown else ""
    if shown:
        return ending(UNSETTLED, CHANGED_SINCE, " and " + shown
                      + " went from red to green, but " + why, word)
    return ending(UNSETTLED, CHANGED_SINCE, ", and " + (why or (
        ", ".join(sorted(new.values())) + " was added and is green, not"
        " proven" if new else "no new test is green")), word)


def again(other, rec, word):
    """whether `other` says the finding `rec` is still there after the code it
    was sent back on changed: the same finding, or one in a file it cites in
    words that read alike. an item that says it is fixed does not."""
    return other["n"] > word["place"][0] and not other["fixed"] and not (
        other["at"] and other["at"].get("place") == word["at"]["place"]) and (
            same(rec, other) or besides.alike(rec["said"], other["said"])
            and bool(set(c["as"].rpartition(":")[0] for c in rec["cites"])
                     & set(c["as"].rpartition(":")[0]
                           for c in other["cites"])))


def ending(state, why="", what="", word=None):
    return {"state": state, "why": why, "what": what, "word": word}


NOT_RULED = "nobody ruled on it"
STILL = "a later step still names it"
NO_STEP = ("the lead calls for a fix, and no step of this run is held to a red"
           " test, so none was sent out for it")
LEFT = "the lead leaves it to the operator: "
ASK_SAID = {UNPAID: "the run could not pay for the lead",
            NOT_READ: "the lead's answer could not be taken"}
EARLY = "before the code was written"
FAR = "in a file this run did not change"


def said(rec, end, changed_by=lambda n: "", stopped=False):
    """-> why the finding ends so, in words, "" where its line says it all.
    `changed_by` gives the step that changed the code after the nth go."""
    state, why, what, word = (end[k] for k in ("state", "why", "what",
                                               "word"))
    asked = rec["asks"][-1]["how"] if rec["asks"] else ""
    left = "; " + ASK_SAID[asked] if asked in ASK_SAID else ""
    back = NO_STEP if word and word["how"] == NOWHERE else \
        "sent back to " + (word.get("to") or "be put right") if word else ""
    given = "ruled beside by " + str(word["by"]) if word and word.get("by") \
        and not word.get("born") else "marked beside by " + rec["by"]
    if state == FIXED:
        return back + ", and shown by " + what + ", red before and green now"
    if state == OWN:
        return "its finder marks it so, " + NOT_RULED + left if why == OPEN \
            else back if why == NOWHERE else back + (
                ", and the run stopped before that was shown" if stopped
                else ", and no product file changed since")
    if state == BESIDE:
        early = " " + EARLY if why == NO_CODE_YET else ""
        if given.startswith("ruled"):
            return given + early
        return given + ("; it cites no line of the product" if not (
            rec["at"] or {"files": 1})["files"] else early + ", " + FAR)
    if state != UNSETTLED:
        return ""
    by = changed_by(word["place"][0] if word else rec["n"])
    if why == CHANGED_SINCE and word and word["how"] in (SENT, NOWHERE):
        return back + "; " + (by or "a step") + " changed the code since" \
            + what
    if why == RULED_BEFORE:
        return "ruled on by " + str(word["by"]) + ", and " + rec["by"] \
            + " marks it on the path after that" + left
    if why == SAID:
        return "a step says it fixed it, no check of the runner shows that," \
            " and " + NOT_RULED + left
    if why == OPEN:
        return "its finder marks it on the path, " + (by or "a step") \
            + " changed the code since, no test shows it, and " + NOT_RULED \
            + left
    if why == LEFT_TO:
        return LEFT + word["why"]
    if why == NO_WORD:
        return ("its finder did not say whether it is on the request's path"
                if what == "mark" else what + ", which it cites, cannot be"
                " read" if what else "it cites no line of the product") + (
                    "" if word else ", and " + NOT_RULED + left)
    if why == NO_HASHES:
        return "its record does not hold how the code stood when " + (
            "it was ruled on" if word else "it was written")
    return given + " " + (
        "in " + what + ", which this run changed" if why == RUNS_FILE else
        "before " + (by + " changed " if by else "") + (what or "the code")
        + ("" if by else " changed")) + ", not ruled on since" + left

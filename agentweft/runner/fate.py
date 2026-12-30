"""what becomes of each thing a step found: one record, one word, one end.

a finding is its item on a step line (`asking.placed_findings`) and every
ruling on it (`asking.rule_found`), and nothing else is kept of it. each of
the two carries `at`, how the code it cites stood at that moment: the product
the run had changed by then, the files and the lines cited. a word on a
finding, its finder's `no` or the lead's ruling, holds only while that code
stands so (`loose`), and only for the finding it was given on, or another of
the same lines and the same spec line (`same`).

one predicate (`standing`) serves the asking and the end, so the two cannot
drift apart, and `fate` says what a finding ends as. FIXED needs a test the
runner saw red before and green now, tied to the finding; OWN, which ends a run
done in part, only what a program is sure of; what lies between is NOT SETTLED
and is said. missing input is never a word. nothing here calls a model, parks,
stops a run or reads the ticket store.
"""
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

NO_WORD, OPEN, NO_CODE_YET = "A", "B", "C"
CHANGED_SINCE, RUNS_FILE, NO_HASHES = "D", "D, the run's own file", "E"

# what a step's own `fixed: yes` comes to
SHOWN, SAID, RED = "shown", "said", "red"


def at_of(said):
    """-> the `at` of an item or a ruling, None for one that holds none in
    the form written (an older record)."""
    if not isinstance(said, dict) or not isinstance(said.get("code"), str) \
            or not all(isinstance(said.get(k), dict)
                       for k in ("files", "lines")):
        return None
    return said


def records(goes, lead=None):
    """-> the record of each finding of `goes`, [(step, handoff block, its
    placed findings, the rulings its line holds)] in the order they ran: the
    ADJACENT items and the old breaches a plan marks. an item of the `lead`'s
    own is its word as it writes it: ruled beside, unless it marks it `yes`.
    `had` is the tests there were before the pass that says it fixed it, None
    when that is not known."""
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
                   "fixed": False, "test": "",
                   "had": e["tests"] if isinstance(e.get("tests"), list)
                   else None}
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
                           fixed=read["fixed"] is True, test=read["test"],
                           mark=read.get("path"))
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
    """whether two records are one finding: the same code lines and the same
    spec line; with no spec line on one of them, words that read alike too;
    with no code line at all, the same words."""
    a, b = key(one), key(other)
    if a != b:
        return False
    if not a:
        return besides.flat(one["said"]) == besides.flat(other["said"]) \
            and set(one["spec"]) == set(other["spec"])
    return set(one["spec"]) == set(other["spec"]) \
        if one["spec"] and other["spec"] \
        else besides.alike(one["said"], other["said"])


def loose(at, now, finder=False):
    """-> (why a word given on the code as `at` has it does not hold on the
    code as `now` has it, the file or line it turns on), ("", "") while it
    holds. a `finder`'s own `no` is no word where a line it cites could not be
    read, nor in a file this run changed, before it was written or after; one
    that cites no product line holds, since no code speaks of it. a ruling on
    a finding with no line to follow holds while no product file changed.
    NO_CODE_YET, said last, is a word whose files all read as they did, given
    before there was code: it is asked about once, and stands if nobody can
    be."""
    if at is None or now is None:
        return NO_HASHES, ""
    unread = [k for part in ("files", "lines")
              for k, seen in sorted(at[part].items()) if not seen]
    if finder and unread:
        return NO_WORD, unread[0]
    if finder and not at["files"]:
        return "", ""
    for rel, seen in sorted(at["files"].items()):
        if seen and now["files"].get(rel) != seen:
            return CHANGED_SINCE, rel
    if finder:
        for rel in sorted(at["files"]):
            if now["files"].get(rel) != now["found"].get(rel):
                return RUNS_FILE, rel
    elif (unread or not at["files"]) and at["code"] != now["code"]:
        return CHANGED_SINCE, ""
    return (NO_CODE_YET if not at["code"] and now["code"] else ""), ""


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
        bare = word.get("born") and rec["mark"] == "no" \
            and not (word["at"] or {"files": 1})["files"]
        return (word,) + (("", "") if word["how"] != BESIDE_IT or bare else
                          loose(word["at"], read(word["cites"], word["at"])))
    if rec["mark"] == "yes":
        return None, OPEN, ""
    if rec["mark"] != "no":
        return None, NO_WORD, "mark"
    return (None,) + loose(rec["at"], read(rec["cites"], rec["at"]), True)


def ruled_down(rec, every, read):
    """-> the lead's word that this finding, marked `yes` now, is beside the
    request, given before on the code as it still is, None for none."""
    return next((o["words"][-1] for o in every if o is not rec and o["words"]
                 and same(rec, o) and o["words"][-1]["how"] == BESIDE_IT
                 and not o["words"][-1].get("born")
                 and not loose(o["words"][-1]["at"], read(
                     o["words"][-1]["cites"], o["words"][-1]["at"]))[0]), None)


def asks_of(rec, every):
    """-> how often the lead was asked about this finding; an ask of an item
    not marked `yes` is none about one that is."""
    return sum(1 for o in every if o is rec or same(rec, o) and (
        rec["mark"] != "yes" or o["mark"] == "yes")
               for a in o["asks"] if a["how"] != UNPAID)


def moved(cites, at, read):
    """whether a line of `cites` no longer reads as `at` has it."""
    if at is None:
        return False
    now = read(cites, at)
    return now is not None and any(
        seen and now["lines"].get(k) != seen
        for k, seen in at["lines"].items())


def owed(every, read, lead):
    """-> [(the record, why its word does not hold, what that turns on)] of
    each finding the `lead` is asked about now, each finding once, the item
    marked `yes` for it when there is one: every one with no word that holds,
    asked fewer than MOST_ASKS times. a step's word that it fixed one takes
    nothing off. the lead is not asked about its own `yes` before there is
    code: it planned that."""
    out = []
    for rec in every:
        _, why, what = standing(rec, every, read)
        if not why or asks_of(rec, every) >= MOST_ASKS:
            continue
        if why == OPEN and rec["by"] == lead and not read([], None)["code"]:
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


def fate(rec, every, read, tests=lambda had: {}, claim=lambda rec: "",
         builds=True):
    """-> {"state", "why", "what", "word"} of the finding `rec` of `every` on
    the tree the run leaves, the first that matches. `tests(had)` gives the
    tests that are not among `had`: `shown`, seen red before and green now,
    and `red`, red now. `claim(rec)` is what the item's own `fixed: yes` comes
    to (SHOWN, SAID, RED, "" for none). `builds` says whether the run writes
    the product: where it does not, a finding is what the run is for."""
    if not builds:
        return ending(FOUND)
    word, why, what = standing(rec, every, read)
    how, stated, now = word["how"] if word else "", claim(rec), read([])["code"]
    if stated == SHOWN:
        return ending(FIXED, "claimed", rec["test"], word)
    if how in (SENT, NOWHERE):
        return sent_on(rec, every, read, tests, word, now)
    if why == OPEN:
        down = ruled_down(rec, every, read)
        if stated == RED:
            return ending(OWN, RED, rec["test"])
        if down:
            return ending(UNSETTLED, "ruled down", "", down)
        if stated or rec["at"] is None:
            return ending(UNSETTLED, stated or NO_HASHES)
        return ending(OWN, OPEN) if rec["at"]["code"] == now \
            else ending(UNSETTLED, OPEN)
    if how in ("", BESIDE_IT) and why in ("", NO_CODE_YET):
        return ending(BESIDE, why, "", word)
    return ending(UNSETTLED, why or how, what, word)


def sent_on(rec, every, read, tests, word, now):
    """-> how a finding the lead called for a fix of ends (`fate`): fixed when
    a line it or the lead's mark cites changed since, a test added since was
    red before and is green, and no step named it again after the change; left
    when nothing of the product changed since, a test added since is red, or
    it is marked `yes` on the code as it ends; else not settled."""
    late = rec["n"] > word["place"][0]
    if late and rec["mark"] == "yes" and rec["at"] \
            and rec["at"]["code"] == now:
        return ending(OWN, "again", "", word)
    if word["at"] is None:
        return ending(UNSETTLED, NO_HASHES, "", word)
    if word["at"]["code"] == now:
        return ending(OWN, word["how"], "", word)
    got = tests(word["tests"]) if word["how"] == SENT else {}
    if got.get("red"):
        return ending(OWN, RED, ", ".join(got["red"]), word)
    shown = ", ".join(got.get("shown") or ())
    if late or any(o["n"] > word["place"][0] and same(rec, o) for o in every):
        return ending(UNSETTLED, "again", "", word)
    if shown and moved(word["cites"], word["at"], read):
        return ending(FIXED, "round", shown, word)
    return ending(UNSETTLED, "tests" if shown else "code", shown, word)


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


def before(step, rel):
    """-> the moment a word was given, as what came after it says."""
    if step:
        return "before " + step + " changed " + (rel or "the code")
    return "before " + (rel or "the code") + " changed"


def said(rec, end, changed_by=lambda n, rel: "", stopped=False):
    """-> why the finding ends so, in words, "" where its line says it all.
    `changed_by` gives the step that changed the code after the nth go."""
    state, why, word = end["state"], end["why"], end["word"]
    asked = rec["asks"][-1]["how"] if rec["asks"] else ""
    unread = "; " + ASK_SAID[asked] if asked in ASK_SAID else ""
    back = NO_STEP if word and word["how"] == NOWHERE else \
        "sent back to " + (word.get("to") or "be put right") if word else ""
    if state == FIXED:
        return back + ", and shown by " + end["what"] + ", red before and" \
            " green now" if why == "round" else ""
    if state == OWN:
        if why == RED:
            return (back or "its finder marks it so") + ", and " \
                + end["what"] + " is red at the end"
        if why == "again":
            return back + ", and " + STILL + " on the code as it is"
        if why == NOWHERE:
            return NO_STEP
        if why == SENT:
            return back + (", and the run stopped before that was shown"
                           if stopped else ", and no product file changed"
                           " since")
        return "its finder marks it so, " + NOT_RULED + unread
    if state == BESIDE:
        early = " " + EARLY if why == NO_CODE_YET else ""
        if word and word.get("by") and not word.get("born"):
            return "ruled beside by " + word["by"] + early
        if not (rec["at"] or {"files": 1})["files"]:
            return "marked beside by " + rec["by"] + "; it cites no line of" \
                " the product"
        return "marked beside by " + rec["by"] + early + ", " + FAR
    if state != UNSETTLED:
        return ""
    if why in ("again", "tests", "code"):
        at = changed_by(word["place"][0], "")
        out = back + "; " + (at or "a step") + " changed the code since"
        if why == "again":
            return out + ", and " + STILL
        return out + (" and " + end["what"] + " went from red to green, but no"
                      " line it cites changed" if why == "tests" else
                      ", and no new test was seen red before and green now")
    if why == "ruled down":
        return "ruled beside by " + str(word["by"]) + " on the code as it is," \
            " and " + rec["by"] + " marks it on the path after that" + unread
    if why == SAID:
        return "a step says it fixed it, no check of the runner shows that," \
            " and " + NOT_RULED + unread
    if why == OPEN:
        at = changed_by(rec["n"], "")
        return "its finder marks it on the path, " + (at or "a step") \
            + " changed the code since, no test shows it, and " + NOT_RULED \
            + unread
    if why == LEFT_TO:
        return LEFT + word["why"]
    if why == NO_WORD:
        return ("its finder did not say whether it is on the request's path"
                if end["what"] == "mark" else end["what"] + ", which it cites,"
                " cannot be read") + ", and " + NOT_RULED + unread
    if why == NO_HASHES:
        return "its record does not hold how the code stood when " + (
            "it was ruled on" if word else "it was written")
    given = "ruled beside by " + str(word["by"]) if word and word.get("by") \
        and not word.get("born") else "marked beside by " + rec["by"]
    at = word["place"][0] if word else rec["n"]
    if why == RUNS_FILE:
        when = "in " + end["what"] + ", which this run changed"
    else:
        when = before(changed_by(at, end["what"]), end["what"])
    return given + " " + when + ", not ruled on since" + unread

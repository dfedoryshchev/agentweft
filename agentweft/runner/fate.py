"""what becomes of each thing a step found: one record, one word, one end.

a finding is its item on a step line (`asking.placed_findings`) and every
ruling on it (`asking.rule_found`), and nothing else is kept of it. each of
the two carries `at`, how the code it cites stood at that moment: the product
the run had changed by then, the files and the lines cited. a word on a
finding, its finder's `no` or the lead's ruling, holds only while that code
stands so (`loose`), and only for the finding it was given on, or another of
the same lines and the same spec line (`same`).

`standing` says whether a word on it holds, and `fate` what a finding ends as.
missing input is never a word: what cannot be read ends NOT SETTLED and is
said. nothing here calls a model, parks, stops a run or reads the ticket
store.
"""
from . import besides

FIXED, FOUND, CHANGED = "fixed", "found", "changed, not proven"
OWN, BESIDE, UNSETTLED = "own path left", "beside", "not settled"
# the strongest first: the one a line that joins two findings is said under
STRENGTH = (OWN, UNSETTLED, CHANGED, BESIDE, FOUND, FIXED)

# how the lead ruled on a finding, then what came of an ask that ruled nothing
SENT, NOWHERE, BESIDE_IT, LEFT_TO = "sent", "nowhere", "beside", "operator"
UNPAID, NOT_READ = "unpaid", "not read"
RULED = (SENT, NOWHERE, BESIDE_IT, LEFT_TO)

NO_WORD, OPEN, NO_CODE_YET = "A", "B", "C"
CHANGED_SINCE, RUNS_FILE, NO_HASHES = "D", "D, the run's own file", "E"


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
    own is its word as it writes it: ruled beside, unless it marks it `yes`."""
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
                   "cites": cites_of(e.get("cites")), "words": [], "asks": []}
            if isinstance(e.get("said"), str):
                one.update(said=e["said"], fixed=False, test="", mark="no")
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
    holds. a `finder`'s own `no` is held to more: it is no word with no code
    line, or one not read, and none in a file this run changed, before it was
    written or after. a ruling on such a finding holds while no product file
    changed at all."""
    if at is None or now is None:
        return NO_HASHES, ""
    unread = [k for part in ("files", "lines")
              for k, seen in sorted(at[part].items()) if not seen]
    if finder and (unread or not at["files"]):
        return NO_WORD, unread[0] if unread else ""
    if not at["code"] and now["code"]:
        return NO_CODE_YET, ""
    for rel, seen in sorted(at["files"].items()):
        if seen and now["files"].get(rel) != seen:
            return CHANGED_SINCE, rel
    if finder:
        for rel in sorted(at["files"]):
            if now["files"].get(rel) != now["found"].get(rel):
                return RUNS_FILE, rel
    elif (unread or not at["files"]) and at["code"] != now["code"]:
        return CHANGED_SINCE, ""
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
        return (word,) + (loose(word["at"], read(word["cites"], word["at"]))
                          if word["how"] == BESIDE_IT else ("", ""))
    if rec["mark"] == "yes":
        return None, OPEN, ""
    if rec["mark"] != "no":
        return None, NO_WORD, "mark"
    return (None,) + loose(rec["at"], read(rec["cites"], rec["at"]), True)


def moved(cites, at, read):
    """whether a line of `cites` no longer reads as `at` has it."""
    if at is None:
        return False
    now = read(cites, at)
    return now is not None and any(
        seen and now["lines"].get(k) != seen
        for k, seen in at["lines"].items())


def claimed(rec, every):
    """-> the tests a step names for a fix of this finding: on its own item,
    or on another of the same words or the same finding."""
    return [o["test"] for o in every if o["fixed"] and o["test"] and (
        o is rec or besides.flat(o["said"]) == besides.flat(rec["said"])
        or same(rec, o))]


def fate(rec, every, read, proved, since, builds=True):
    """-> {"state", "why", "what", "word"} of the finding `rec` of `every` on
    the tree the run leaves, the first that matches. `proved(tests, mark)`
    gives the one of the named tests the runner's own record shows a fix by,
    `since(word)` the tests added after a ruling that are green at the end,
    and `builds` says whether the run writes the product: where it does not,
    a finding is what the run is for."""
    shown = proved(claimed(rec, every), rec["mark"])
    if shown:
        return ending(FIXED, "", shown)
    if not builds:
        return ending(FOUND)
    word, why, what = standing(rec, every, read)
    how = word["how"] if word else ""
    if how == SENT:
        later = rec["n"] > word["place"][0]
        if not moved(*(rec["cites"], rec["at"]) if later
                     else (word["cites"], word["at"]), read):
            return ending(OWN, "again" if later else "stands", "", word)
        tests = since(word)
        return ending(CHANGED, "tests", ", ".join(tests), word) if tests \
            else ending(OWN, "no test", "", word)
    if how == NOWHERE:
        return ending(OWN, "no step", "", word)
    if why == OPEN:
        return ending(CHANGED, "nobody") if moved(
            rec["cites"], rec["at"], read) else ending(OWN, OPEN)
    if how in ("", BESIDE_IT) and not why:
        return ending(BESIDE, "", "", word)
    return ending(UNSETTLED, why or how, what, word)


def ending(state, why="", what="", word=None):
    return {"state": state, "why": why, "what": what, "word": word}


NOT_RULED = "nobody ruled on it"
STILL = "it was sent back to be put right, and a later step still names it"
NO_STEP = ("the lead calls for a fix, and no step of this run is held to a red"
           " test, so none was sent out for it")
LEFT = "the lead leaves it to the operator: "
ASK_SAID = {UNPAID: "the run could not pay for the lead",
            NOT_READ: "the lead's answer could not be taken"}


def before(step, rel):
    """-> the moment a word was given, as what came after it says."""
    if step:
        return "before " + step + " changed " + (rel or "the code")
    return "before " + (rel or "the code") + " changed"


def said(rec, end, changed_by=lambda n, rel: "", stopped=False, code=None):
    """-> why the finding ends so, in words, "" where its line says it all.
    `changed_by` gives the step that changed the code after the nth go,
    `code` the product as the run leaves it (`at`'s own `code`)."""
    state, why, word = end["state"], end["why"], end["word"]
    asked = rec["asks"][-1]["how"] if rec["asks"] else ""
    unread = "; " + ASK_SAID[asked] if asked in ASK_SAID else ""
    if state == OWN:
        if why in ("stands", "no test"):
            out = "sent back to " + (word["to"] or "be put right")
            if stopped:
                return out + ", and the run stopped before that was shown"
            if why == "no test":
                return out + ", and no test added since is green at the end"
            return out + ", and no line it cites changed since" + (
                " (that round changed no product file)"
                if word["at"] and code == word["at"]["code"] else "")
        if why == "again":
            return STILL
        if why == "no step":
            return NO_STEP
        return "its finder marks it so, " + NOT_RULED + unread
    if state == CHANGED:
        return "tests added since, green at the end: " + end["what"] \
            if why == "tests" else NOT_RULED
    if state == BESIDE:
        return ("by " + word["by"] + (
            ", as it wrote it down" if word.get("born") else ", asked about it"
            ) if word and word.get("by") else "by its finder's mark, in a file"
                " this run did not change")
    if state != UNSETTLED:
        return ""
    if why == LEFT_TO:
        return LEFT + word["why"]
    if why == NO_WORD:
        return ("its finder did not say whether it is on the request's path"
                if end["what"] == "mark" else end["what"] + ", which it cites,"
                " cannot be read" if end["what"] else "it cites no code line"
                ) + ", and " + NOT_RULED + unread
    if why == NO_HASHES:
        return "its record does not hold how the code stood when " + (
            "it was ruled on" if word else "it was written")
    given = "ruled beside by " + str(word["by"]) if word and word.get("by") \
        and not word.get("born") else "marked beside by " + rec["by"]
    at = word["place"][0] if word else rec["n"]
    if why == NO_CODE_YET:
        when = before(changed_by(at, ""), "")
    elif why == RUNS_FILE:
        when = "in " + end["what"] + ", which this run changed"
    else:
        when = before(changed_by(at, end["what"]), end["what"])
    return given + " " + when + ", not ruled on since" + unread

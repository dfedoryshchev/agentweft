"""which of what the steps found lies on the path the request builds or changes.

a finder types it on each ADJACENT item, `on the request's path: yes` or `no`,
and the runner reads the code beside that word. the flow's lead rules on an
item marked `yes`, on one that says neither, on one that cites a line this run
wrote or changed, and on one marked `no` that the code speaks against: a line
it cites sits in a function or block whose name a line this run wrote uses, or
in the one function a line this run wrote sits in. names are read in the text,
by indentation and by how a line declares one, so it holds for any language
and errs towards asking. an item marked `no` that the code does not speak
against goes to nobody.

an item is read again at the end of every later step until somebody ruled on
it: one found before the code was written may lie on the path once it is.
"""
import re

from . import besides, ruling

OWN, ASK, FAR = "own", "ask", "far"
BIGGEST = 4000

NAME = r"(?:[^\W\d]|\$)[\w$]*"
# past this a line is a generated one, and no head of a block
LONG = 1000
# a line that opens with one of these is a block with no name of its own
CONTROL = frozenset((
    "if elif else for foreach while do switch case default when match try"
    " catch except finally with return using lock unless until loop await new"
    " throw raise yield assert not and or in goto select guard defer").split())
WORDED = frozenset("def function func fn fun async export".split())
NO_NAME = frozenset("self this cls super constructor init".split()) | CONTROL
DECLARES = re.compile(
    r"\b(?:def|function|func|fn|fun|sub|proc|procedure|method|class|struct"
    r"|interface|trait|impl|enum|union|record|module|namespace|object"
    r"|protocol|extension|type)\b\s*\*?\s+((?:" + NAME + r"[.:]+)*" + NAME
    + ")", re.I)
CALLS = re.compile("(" + NAME + r")[!?]?\s*(?:<[^<>()]*>\s*)?\(")
AFTER = re.compile(r"[^().;,=]*(?:=>)?\s*\{?\s*$")
GIVES = re.compile(
    r"^(?:(?:export|default|pub|public|private|protected|internal|static"
    r"|final|readonly|const|let|var|val)\s+)*[\"']?(" + NAME + r")[\"']?"
    r"(?:\s*:\s*[^=]*?)?\s*(?::=|=(?![=>])|:)\s*(.*)$")
A_FUNCTION = re.compile(r"(?:async\s+)?(?:function\b|lambda\b|\([^()]*\)[^=]*=>"
                        r"|" + NAME + r"\s*=>|\($)")
REMARK = ("#", "//", "/*", "*", "--", "<!--")


def depth(line):
    said = line.expandtabs(4)
    return len(said) - len(said.lstrip())


def remark(said):
    return said.startswith(REMARK) and not said.startswith("*,")


def named(line, tail=False):
    """-> the names the line `line` declares, as the head of a block: none for
    an `if`, a call with a block for its last argument, or a tag. `tail` is a
    head whose parameters end on a later line."""
    said = line.strip().lstrip("}").strip()
    first = re.match(r"\w+", said)
    if not said or len(said) > LONG or said[0] == "<" \
            or first and first.group(0) in CONTROL:
        return []
    out = [m.group(1).replace(":", ".").split(".")[-1]
           for m in DECLARES.finditer(said)]
    m = next((m for m in CALLS.finditer(said)
              if m.group(1).lower() not in WORDED), None)
    if m:
        shut, open_ = m.end(), 1
        while shut < len(said) and open_:
            open_ += {"(": 1, ")": -1}.get(said[shut], 0)
            shut += 1
        if AFTER.match(said[shut:]) if not open_ else tail:
            out.append(m.group(1))
    g = GIVES.match(said)
    if g and (depth(line) == 0 or A_FUNCTION.match(g.group(2))):
        out.append(g.group(1))
    return [n for n in dict.fromkeys(out) if len(n) > 1
            and n.lower() not in NO_NAME and not n.startswith("__")]


def opens(lines, n):
    """whether line `n` of `lines` is the head of a block: the next line that
    says anything is deeper, or is the brace that opens it."""
    for after in lines[n:]:
        if after.strip():
            return depth(after) > depth(lines[n - 1]) \
                or after.strip() == "{" and depth(after) == depth(lines[n - 1])
    return False


def holders(lines, n):
    """-> [(line, [names])] of each function or block line `n` of `lines` sits
    in, the innermost first; the line itself first when it heads one, or when
    it gives a name a value at the file's top."""
    here = lines[n - 1]
    at, tail, out = depth(here), False, []
    if opens(lines, n) or at == 0 and GIVES.match(here.strip()):
        out.append((n, named(here)))
    for i in range(n - 2, -1, -1):
        if at == 0 and not tail:
            break
        line, said = lines[i], lines[i].strip()
        if not said or remark(said):
            continue
        d = depth(line)
        if d < at or tail and d == at:
            if said[0] in ")]}" or said == "{":
                at, tail = d, True
                continue
            out.append((i + 1, named(line, tail)))
            at, tail = d, False
    return out


def inner(lines, n):
    """-> the innermost of `holders` that has a name, None when none has."""
    return next((h for h in holders(lines, n) if h[1]), None)


def wrote(run):
    """-> {file: (its lines now, the numbers of the ones this run wrote or
    changed)} of each product file the run changed, read against the start; a
    file whose start text is not kept, as outside git, is all the run's."""
    start = getattr(run, "start", None)
    if not hasattr(start, "product_changed"):
        return {}
    out = {}
    for rel in start.product_changed():
        if not besides.product(rel, start):
            continue
        now = ruling.as_found(run.workdir, rel, None)
        if now is None:
            continue
        lines = now.split("\n")
        was = ruling.as_found(run.workdir, rel, start)
        out[rel] = (lines, fresh(None if was is None else was.split("\n"),
                                 lines))
    return out


def fresh(was, now):
    import difflib

    if was is None:
        return set(range(1, len(now) + 1))
    if len(was) + len(now) > BIGGEST:
        had = set(line.rstrip("\r") for line in was)
        return set(n for n, line in enumerate(now, 1)
                   if line.rstrip("\r") not in had)
    return set(n for tag, _, _, c, d in difflib.SequenceMatcher(
        None, [line.rstrip("\r") for line in was],
        [line.rstrip("\r") for line in now], autojunk=False).get_opcodes()
        if tag in ("insert", "replace") for n in range(c + 1, d + 1))


def spoken(run, rel, n, made):
    """-> how the code speaks for line `n` of `rel` being on the request's
    path though the run did not write it, "" when it does not. `made` is what
    `wrote` gives."""
    text = made[rel][0] if rel in made else (
        ruling.as_found(run.workdir, rel, None) or "").split("\n")
    if not 0 < n <= len(text):
        return ""
    held = holders(text, n)
    names = [(name, at) for at, found in held for name in found]
    for name, at in names:
        word = re.compile(r"(?<![\w$])" + re.escape(name) + r"(?![\w$])")
        for f, (lines, new) in made.items():
            for k in sorted(new):
                line = lines[k - 1]
                if word.search(line) and not remark(line.strip()) \
                        and not (name in named(line) and opens(lines, k)):
                    return ("`" + name + "` (" + rel + ":" + str(at)
                            + "), which holds " + rel + ":" + str(n)
                            + ", is named at " + f + ":" + str(k)
                            + ", a line this run wrote")
    first = next((h for h in held if h[1]), None)
    if first and rel in made:
        for k in sorted(made[rel][1]):
            if k > first[0] and text[k - 1].strip() \
                    and inner(text, k) == first:
                return ("this run changed `" + first[1][0] + "`, which holds "
                        + rel + ":" + str(n) + ", at " + rel + ":" + str(k))
    return ""


def now_at(run, cite):
    """-> (the file, the line now or None, whether the run wrote or changed
    it) of one placed cite (`asking.placed_findings`), None for a line that
    can no longer be read, () for one in no product file."""
    from . import asking

    rel, _, n = cite["as"].rpartition(":")
    n = int(n)
    if cite.get("start"):
        was = ruling.as_found(run.workdir, rel, getattr(run, "start", None))
        now = ruling.as_found(run.workdir, rel, None)
        if was is None:
            return None
        if now is None:
            return rel, None, True
        was, now = was.split("\n"), now.split("\n")
        s = int(cite["start"].rpartition(":")[2])
        at = asking.changed_to(was, now, s)
        if at is None:
            kept = asking.seen_of(was[s - 1]) if s <= len(was) else ""
            if not asking.moved_whole(was, now, kept):
                return rel, None, True
            at = next(i for i, line in enumerate(now, 1)
                      if asking.seen_of(line) == kept)
        return rel, at, was[s - 1].rstrip("\r") != now[at - 1].rstrip("\r")
    why = cite.get("why")
    if why == asking.NOT_CODE:
        return ()
    if why in (asking.ADDED_HERE, asking.NOT_SURE):
        return rel, n, True
    lines, _ = ruling.lines_of(run.workdir, rel, n, n, None)
    if lines is None:
        return None
    return rel, n, why == asking.NOT_AT_START


def reading(run, mark, cites, made, mine=False):
    """-> (OWN, ASK or FAR, the words that say why). `mark` is the item's own
    (`handoff.on_path`, None for none), `cites` its placed ones, `made` what
    `wrote` gives. `mine` is an item of the lead's own: it said itself that
    the thing is beside the request, so only the code built since speaks
    against it, and one it marked `yes` is planned until the run is built
    without a change to the lines it cites."""
    at = [now_at(run, c) for c in cites]
    ends = [c.get("to") for c in cites]
    lines = []
    for a, c, end in zip(at, cites, ends):
        if a and a[1] is not None and isinstance(end, int):
            first = int(c["as"].rpartition(":")[2])
            last = a[1] + min(max(end - first, 0), BIGGEST)
            new = made[a[0]][1] if a[0] in made else ()
            hit = next((k for k in range(a[1], last + 1) if k in new), None)
            a = (a[0], hit or a[1], bool(a[2] or hit))
        lines.append(a)
    own = next((a for a in lines if a and a[2]), None)
    if mine and mark == "yes":
        return (OWN, "the lead marks it so and no line it cites was changed") \
            if made and not own else (FAR, "")
    if mark == "yes":
        return OWN, "its finder marks it so"
    if own:
        return OWN, "it cites " + own[0] + (
            ":" + str(own[1]) if own[1] else "") + ", which this run wrote or" \
            " changed"
    if mark != "no" and not mine:
        return ASK, "its finder did not say whether it is on the request's path"
    read = [a for a in lines if a]
    if not read and any(a is None for a in lines) and not mine:
        return ASK, "no line it cites can be read"
    for a in read:
        why = spoken(run, a[0], a[1], made)
        if why:
            return ASK, why
    return FAR, ""


def items(goes):
    """-> [{"by", "said", "fixed", "test", "mark", "id", "spec", "cites"}] of
    every placed item of `goes`, [(step, handoff block, its placed findings)]
    in the order they ran: the ADJACENT ones, and the old breaches a plan
    marks (`asking.planned_breaches`)."""
    from . import asking, summary

    out = []
    for by, block, found in goes:
        said = (block.get("adjacent") or []) if isinstance(block, dict) else []
        for e in found or ():
            if not isinstance(e, dict) or not isinstance(e.get("id"), str):
                continue
            one = {"by": by, "id": e["id"], "spec": list(e.get("spec") or ()),
                   "cites": [c for c in e.get("cites") or ()
                             if isinstance(c, dict)]}
            if isinstance(e.get("said"), str):
                out.append(dict(one, said=e["said"], fixed=False, test="",
                                mark="no"))
                continue
            k = int(e["id"].rpartition(".")[2])
            if k > len(said) or not isinstance(said[k - 1], str):
                continue
            words, fixed, test = asking.split_found(said[k - 1])
            out.append(dict(one, said=words, fixed=fixed, test=test,
                            mark=summary.beside(said[k - 1]).get("path")))
    return out


def starts(item):
    return frozenset(c["start"] for c in item["cites"] if c.get("start"))


def fixed_since(item, every):
    """whether another item of the run says the same defect is fixed and names
    its test: the same words, or the same lines and spec line."""
    return any(o["fixed"] and o["test"] and (
        besides.flat(o["said"]) == besides.flat(item["said"])
        or starts(item) and starts(o) == starts(item) and item["spec"]
        and set(o["spec"]) == set(item["spec"])) for o in every)


def pairs_of(run, item):
    """-> the (spec line, code line) pairs the lead is shown an item by, its
    code lines as they are now; ("", line) or (line, "") when it cites only
    one of the two, ("words", what it says) when it cites neither."""
    code = []
    for c in item["cites"]:
        a = now_at(run, c)
        if a != ():
            code.append(a[0] + ":" + str(a[1]) if a and a[1] else c["as"])
    code = list(dict.fromkeys(code))
    if item["spec"] and code:
        return [(s, c) for s in item["spec"] for c in code]
    return [(s, "") for s in item["spec"]] or [("", c) for c in code] \
        or [("words", besides.flat(item["said"]))]


def keys_of(run, item, pairs):
    """-> what the run remembers an item put to the lead by, past its lines:
    its id, and its words on each line it cites with no spec line."""
    from . import asking

    out = {("id", item["id"], "")}
    if pairs and pairs[0][0] == "":
        out |= set(("said",) + asking.found_key(run, p)[2:]
                   + (besides.flat(item["said"]),) for p in pairs)
    return out


def known(run, item, pairs, held):
    """whether the lead was already asked about these lines. an item with no
    spec line is another defect on a line asked about unless its words are
    alike."""
    from . import asking

    if any(asking.found_key(run, p) not in held
           and asking.found_key(run, p, now=False) not in held
           for p in pairs):
        return False
    if pairs[0][0] != "":
        return True
    return any(k[0] == "said" and k[1:3] == asking.found_key(run, p)[2:]
               and besides.alike(k[3], item["said"])
               for k in held if len(k) == 4 for p in pairs)


def to_ask(run, step, goes):
    """-> [(what was found, its pairs, its id, why the lead is asked, what the
    run remembers it by)] of every item of `goes` nobody has ruled on that the
    lead has to (`reading`), read on the tree as it is at the end of `step`.
    [] at the lead's own step, in a flow with no lead, and in one that
    neither writes the product nor changed it."""
    from . import asking

    head = getattr(run, "lead", None)
    if head is None or head == step:
        return []
    every = items(goes)
    held = asking.held_pairs(run)
    left = [i for i in every if ("id", i["id"], "") not in held
            and not (i["fixed"] and (i["test"] or not i["spec"]))
            and not fixed_since(i, every)]
    if not left:
        return []
    made = wrote(run)
    if not made and not asking.writes_product(run):
        return []
    out = []
    for i in left:
        mine = i["by"] == head
        how, why = reading(run, i["mark"], i["cites"], made, mine)
        if how == FAR:
            continue
        pairs = pairs_of(run, i)
        if known(run, i, pairs, held):
            continue
        keys = keys_of(run, i, pairs)
        held |= keys | set(asking.found_key(run, p) for p in pairs)
        said = i["said"] if i["by"] == step else \
            i["said"] + " (found by " + i["by"] + " before " + step + " ran)"
        out.append((said, pairs, i["id"], why, keys))
    return out


def at_end(run, found, made, mine=False):
    """-> `reading` of a defect the head lists (`summary.found_beside`), on
    the tree the run leaves."""
    cites = [{"as": a, "start": s} for a, s in found.get("placed") or ()] + [
        {"as": a, "start": None, "why": w}
        for a, w in found.get("unplaced") or ()]
    return reading(run, found.get("path"), cites, made, mine)

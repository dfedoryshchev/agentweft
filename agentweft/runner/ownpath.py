"""which of what the steps found the flow's lead is asked about, and which block
of a file a line sits in.

a finding is put to the lead at the end of a step while no word on it holds
(`fate.owed`): its finder did not say, or marks it `yes`, or marked it `no`
where that cannot be taken, before the code was written or in a file this run
changed; or the lead ruled on it and the code it cites changed since. every
such item goes in one ask, one finding is asked about twice at most, and an
item whose word holds goes to nobody. nothing here reads a name in the code to
settle that, or stops a run.

the blocks are read for a ticket (`tickets.changed_at`): by indentation, and by
how a line declares a name, so it holds for any language.
"""
import re

from . import besides, fate, ruling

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


def fresh(was, now):
    """-> the numbers of the lines of `now` that are not as `was` has them,
    every one when `was` is None."""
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


def to_ask(run, step, goes):
    """-> [(what was found, its pairs, its id, why the lead is asked)] of
    every finding of `goes`, the run's steps so far (`fate.records`), that no
    word holds on (`fate.owed`), read on the tree as it is at the end of
    `step`. [] at the lead's own step, in a flow with no lead, and in one that
    neither writes the product nor changed it."""
    from . import asking

    head = getattr(run, "lead", None)
    if head is None or head == step:
        return []
    every = fate.records(goes, head)
    if not every:
        return []
    read = asking.reader(run)
    if not asking.writes_product(run) and not read([])["code"]:
        return []
    out = []
    for rec, why, what in fate.owed(every, read, head):
        said = rec["said"] if rec["by"] == step else \
            rec["said"] + " (found by " + rec["by"] + " before " + step \
            + " ran)"
        out.append((said, pairs_of(run, rec), rec["id"],
                    fate.asked_for(rec, why, what)))
    return out

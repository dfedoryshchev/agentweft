"""a role's name as the operator reads it. a flow, a step and the record
name a role by its id (`ba`); what the operator reads names it by its name
(`business analyst`). ids stay in data."""
import re

NAMES = {"ba": "business analyst", "architect": "architect",
         "planner": "planner", "investigator": "investigator",
         "judge": "judge", "merge": "merge", "retro": "retro",
         "reviewer": "reviewer", "verify": "verify", "worker": "worker",
         "patcher": "patcher", "tester": "tester"}
SAID = re.compile(r"(?<![\w./-])(" + "|".join(
    sorted((i for i, n in NAMES.items() if i != n), key=len, reverse=True))
    + r")(?![\w./-])")


def name_of(role):
    """-> the name of the role `role` (an id, or a step's file name), its
    id where it has no other."""
    role = str(role or "")
    return NAMES.get(role[:-3] if role.endswith(".md") else role, role)


BY = re.compile(r"^(\s*(?:raised|settled) by )([^;:]*)")
TAIL = re.compile(r"\(([^()]*)\)$")


def named(line):
    """-> `line` with each role id that is no word of its own said by its
    name where the line names roles (after "raised by" / "settled by", up
    to the first ";" or ":", and a closing "(<role>, <role>)"), the rest of
    it as written; a step's file name (`ba.md`) and a path keep the id."""
    line = line or ""

    def said(text):
        return SAID.sub(lambda m: NAMES[m.group(1)], text)

    m = BY.match(line)
    if m:
        line = m.group(1) + said(m.group(2)) + line[m.end():]
    m = TAIL.search(line)
    if m and all(w.strip() in NAMES or w.strip().endswith(" times")
                 for w in m.group(1).split(",")):
        line = line[:m.start(1)] + said(m.group(1)) + line[m.end(1):]
    return line

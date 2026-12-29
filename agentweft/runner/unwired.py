"""new code a run added that nothing in the product calls.

a new function or class that only a test calls, or nothing does, is either a
feature written and never wired in or a new entry point a library hands its
users; the suite passes on both. the handoff names each one with the step
that wrote it, so the person reading it tells which.

python only: a `def` or `class` line the run added to a `.py` file that is
not a test. a reference is the name as a whole word in the product's python,
its own def line left out, so a common name can hide one: what is named is a
floor, never the whole of it.

beside them, each line the run added to the product that asks whether a test
is what runs it: the suite cannot tell such code from code that is right.
"""
import ast
import re

DEF = re.compile(r"^\s*(?:async\s+)?(def|class)\s+([A-Za-z_]\w*)")
# code that answers a test one way and a user another is green in every suite
ASKS = re.compile(r"PYTEST_CURRENT_TEST|[\"'](?:pytest|unittest)[\"'] in"
                  r" sys\.(?:modules|argv)")
# decorators that hand what they stand on back to its own name and to nobody
# else
PLAIN = ("property", "cached_property", "staticmethod", "classmethod",
         "abstractmethod", "override", "overload", "final", "cache",
         "lru_cache", "wraps", "contextmanager", "asynccontextmanager",
         "dataclass", "total_ordering")
ASKED = ("- asks whether a test runs it, so what the tests see may not be what"
         " a user gets: ")
LINE = "- not called from the product: "


def handed(source):
    """-> the line of each def or class in `source` under a decorator that
    may call it itself or hand it on (a route, a command, a registry)."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return set()
    out = set()
    for node in ast.walk(tree):
        for d in getattr(node, "decorator_list", ()):
            d = d.func if isinstance(d, ast.Call) else d
            if getattr(d, "attr", getattr(d, "id", "")) not in PLAIN:
                out.add(node.lineno)
    return out


def found(added, product, tests):
    """-> [{"path", "line", "kind", "name", "tests"}] for each def or class
    the run added that no product file refers to but by its own def line, one
    its own decorator may call (`handed`) left out.
    `added` is {path: [(line number, the line)]}, the lines the run added to
    product python files; `product` and `tests` are {path: text} for every
    python file as it is now. `tests` says whether a test refers to it. a
    line that asks whether a test runs it is one of its own, of kind "asks",
    its `name` the line."""
    out = []
    for path in sorted(added):
        registered = handed(product.get(path, ""))
        for number, text in added[path]:
            if ASKS.search(text):
                out.append({"path": path, "line": number, "kind": "asks",
                            "name": text.strip(), "tests": False})
            m = DEF.match(text)
            if not m or number in registered:
                continue
            name = m.group(2)
            if name.startswith("__") and name.endswith("__"):
                continue
            word = re.compile(r"\b" + re.escape(name) + r"\b")
            if len(word.findall(product.get(path, ""))) > 1 or any(
                    word.search(t) for p, t in product.items() if p != path):
                continue
            out.append({"path": path, "line": number, "kind": m.group(1),
                        "name": name,
                        "tests": any(word.search(t) for t in tests.values())})
    return out


def lines(found, by):
    """-> a handoff line per def `found`, ending with the steps that wrote
    its file when `by` ({path: [steps]}) knows them."""
    out = []
    for f in found:
        who = by.get(f["path"]) or []
        at = f["path"] + ":" + str(f["line"]) + " "
        said = ASKED + at + f["name"] if f["kind"] == "asks" else (
            LINE + at + f["kind"] + " " + f["name"] + ", "
            + ("only tests call it" if f["tests"] else "nothing calls it"))
        out.append(said + (" (" + ", ".join(who) + ")" if who else ""))
    return out

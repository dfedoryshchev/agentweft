"""the tests a run started with, held as the run found them.

a step that cannot make the product pass a test can make the test pass the
product: loosen its assertion, drop it, or delete its file. so after every
step each test file the start snapshot hashed is read against how the run
found it:

- a python test file is compared per test function, by its syntax tree: a
  test the run started with that is gone or whose code is not what it was is
  a change, and so is a change to the code its tests share (a constant, a
  fixture, a helper), including a name the file had that is bound again
  further down to something else, and code added that changes how those
  tests run (a `pytestmark`, an autouse fixture, a module patched as the
  file loads, a new name a start test reads or takes as a fixture).
  formatting and comments are not; new names are not, on an import line of
  their own or added to one the file had, and neither is a new test in a
  test class the file had, so a test added beside the others can import
  what it needs.
- a test file in another language (`*.test.ts`, `*Tests.cs`, `*_test.go`), or
  a snapshot kept beside one (`__snapshots__/*.snap`), is compared by line: a
  line removed or rewritten is a change.
- a file deleted is a change to every test it held.

a test added to a file the run found is the run's own, and red-first proves
it. which files changed is read from content hashes and what they held from
the start commit (or the snapshot, for a file already loose), so a step that
commits its edit is read the same as one that leaves it in the work tree. a
place with no start commit has only the hashes: a test file it cannot read
back is held as changed, since nothing can show the change was an addition.
"""
import ast
import difflib
import re
import textwrap
from collections import Counter, namedtuple
from pathlib import PurePosixPath

from agentweft.guardrails import specfiles
from agentweft.guardrails.gates.base import Result
from agentweft.guardrails.snapshot import FUNCTIONS, NOT_KEPT, WHOLE_FILE, \
    _read, built_on, collected, test_ids

NAME = "test-edits"
CHANGED = "changed"
REMOVED = "removed"
DELETED = "deleted with its file"
SHARED = "the code its tests share changed"
UNPARSED = "no longer parses"
UNREAD = "changed, with no start commit to compare it against"
NO_TEXT = "not compared, " + NOT_KEPT
PASSED = "as an earlier leg of the run compared and passed it"
CLAIMED_ON = "claimed on"
NAMED_IN = "named in the override to the test-edits question"
LET_BY_LEAD = "let stand by the flow's lead under the operator's you decide"
FOUND_RED = "red as found and reading a ruled line"
RED_ONLY = "red as found"
GREEN = "green as found"
WHOLE = "changed whole (a file or the code its tests share)"
SNAPS = re.compile(r"(^|/)__snapshots__/[^/]+\.snap$")


class Edit(object):
    """one test file the run started with that is not as it was. `items` is
    [(test id, or the file when the change is the file's, how it changed)];
    `added` how many tests or lines it gained; `unread` that what it held at
    the start cannot be read back; `shared_by` the tests of a python file
    that run against a change to the code they share (`sharing`); `was` and
    `now` the file's text as the run found it and as it is (None when gone
    or not read); `carried` that an earlier leg read and passed it as it
    is, and `let` what a ruling let change there (`Snapshot.passed_on`), None
    when that is not kept."""

    __slots__ = ("path", "items", "added", "unread", "shared_by", "was",
                 "now", "extended", "rel", "carried", "let")

    def __init__(self, path, items=(), added=0, unread=False, shared_by=(),
                 extended=(), carried=False, let=None):
        self.carried = carried
        self.let = let
        self.path = path
        self.items = list(items)
        self.added = added
        self.unread = unread
        self.shared_by = list(shared_by)
        self.was = None
        self.now = None
        self.extended = list(extended)
        self.rel = path


def _text(data):
    # python reads past a byte order mark, and an editor may add or drop it
    return data.decode("utf-8-sig", "replace")


def _is_test_func(node):
    return isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and \
        node.name.startswith("test")


def _docstring(node):
    return isinstance(node, ast.Expr) and \
        isinstance(node.value, ast.Constant) and \
        isinstance(node.value.value, str)


def _pieces(tree):
    """-> [(key, node, the collected test class it is in or None)] for the
    code at the top of `tree` that is neither a test, an import nor a
    docstring, the members of a collected test class one by one, those of
    one inside it too, and there a second class of a name as one piece: it
    takes the place of the first."""
    out = []

    def walk(body, owner):
        names = set()
        for node in body:
            if _is_test_func(node) or _docstring(node) or (
                    owner is None and isinstance(node, (ast.Import,
                                                        ast.ImportFrom))):
                continue
            if isinstance(node, ast.ClassDef) and collected(node):
                inner = (owner + "." if owner else "") + node.name
                if owner and node.name in names:
                    out.append((inner + "." + ast.dump(node), node, inner))
                names.add(node.name)
                walk(node.body, inner)
                continue
            out.append(((owner + "." if owner else "") + ast.dump(node),
                        node, owner))

    walk(tree.body, None)
    return out


def shared(source):
    """-> a Counter of the code in `source` that is neither a test, an
    import nor a docstring, each piece as a dump of its syntax tree."""
    return Counter(key for key, _, _ in _pieces(ast.parse(source)))


def _autouse(decorator):
    return isinstance(decorator, ast.Call) and any(
        k.arg in ("autouse", None) and not (
            isinstance(k.value, ast.Constant) and not k.value.value)
        for k in decorator.keywords)


def _plain(target):
    if isinstance(target, (ast.Tuple, ast.List)):
        return all(_plain(t) for t in target.elts)
    return isinstance(target, ast.Name) and not (
        target.id.startswith("pytest") or _taken(target.id))


def _acts(node):
    """whether a statement added beside the tests changes how the tests
    around it run: anything but a definition, an assignment to plain names,
    a guarded import or a main block; a name pytest reads (`pytestmark`,
    `pytest_plugins`) and a fixture with autouse do."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return node.name.startswith("pytest") or \
            any(_autouse(d) for d in node.decorator_list)
    if isinstance(node, ast.Assign):
        return not all(_plain(t) for t in node.targets)
    if isinstance(node, ast.AnnAssign):
        return not _plain(node.target)
    if isinstance(node, ast.If) and _on_its_own(node.test):
        return any(map(_does, node.orelse))
    if isinstance(node, ast.If) and _on_the_python(node.test):
        return any(map(_does, node.body + node.orelse))
    if isinstance(node, ast.Try):
        return any(map(_does, node.body + node.orelse + node.finalbody
                       + [n for h in node.handlers for n in h.body])) or any(
            _calls(h.type) for h in node.handlers if h.type)
    return True


def _does(node):
    """whether a statement inside a block added beside the tests does more
    than import something or give a name a value it works nothing out for: a
    `*` and a name pytest reads may reach the tests, and so may a call."""
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return any(a.name == "*" or _taken(a.asname or a.name)
                   for a in node.names)
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        return _acts(node) or _calls(node)
    return not isinstance(node, ast.Pass)


def _calls(node):
    return any(isinstance(n, (ast.Call, ast.NamedExpr))
               for n in ast.walk(node))


def _on_its_own(test):
    """whether a condition holds only where the file is run as a program,
    which pytest never does: `__name__ == "__main__"`."""
    return isinstance(test, ast.Compare) and isinstance(
        test.left, ast.Name) and test.left.id == "__name__" \
        and [type(o) for o in test.ops] == [ast.Eq] \
        and getattr(test.comparators[0], "value", None) == "__main__"


def _on_the_python(test):
    """whether a condition asks which python or system this is, or whether
    a type checker reads the file, and nothing else."""
    if isinstance(test, ast.Compare) and all(isinstance(
            n, (ast.Constant, ast.Tuple)) for n in test.comparators):
        test = test.left
    return ast.unparse(test) in ("TYPE_CHECKING", "typing.TYPE_CHECKING",
                                 "sys.version_info", "sys.platform",
                                 "os.name")


# what pytest or unittest calls in a test module, or in a class of one, by its
# name alone, lower case and without the `_`
HOOKS = frozenset(["asyncsetup", "asyncteardown"] + [
    when + what for when in ("setup", "teardown")
    for what in ("", "module", "class", "function", "method")])
SWAPS = ("setattr", "delattr", "exec", "eval", "reload", "importlib.reload",
         "pytest.skip", "pytest.importorskip", "self.skipTest", "cls.skipTest")
PATCHES = re.compile(r"^patch\b|\bmonkeypatch\b|\bmock(er)?\.patch\b"
                     r"|\bpatch\w*(\(.*\))?\.start$", re.S)
# a method that changes what it is called on, where every module can read it
SHARED_STATE = re.compile(
    r"(\benviron|\bmodules|__dict__|\bsys\.path|\b(vars|globals)\(.*\))"
    r"\.(update|setdefault|pop|popitem|clear|insert|append|extend|remove)$",
    re.S)


def by_pytest(bound):
    """whether pytest reads a name bound in a test module, or in a class of
    one, by the name alone: a mark, a plugin list, a hook, `__test__`."""
    return bound.startswith("pytest_") or bound in (
        "pytestmark", "__test__") or _hook(bound) in HOOKS


def _hook(name):
    return name.replace("_", "").lower()


def _taken(bound):
    """whether a value or an import given the name `bound` is one pytest
    reads: a bare `setup` is as often a project's own name for a value."""
    return by_pytest(bound) and _hook(bound) not in ("setup", "teardown") \
        or bound in ("setUp", "tearDown")


def _family(tree):
    """-> {the name of each class at the top of `tree`: the classes it is
    built on there, itself first}."""
    classes = dict((n.name, n) for n in tree.body
                   if isinstance(n, ast.ClassDef))
    return dict((name, built_on(node, classes))
                for name, node in classes.items())


def _on_self(tree, owner):
    """-> (the names the class `owner` of `tree` and those it is built on
    there read off `self` and never set there, every attribute they read)."""
    read, bound, every = set(), set(), set()
    for top in _family(tree).get((owner or "").split(".")[0], ()):
        for n in ast.walk(top):
            if isinstance(n, ast.Attribute):
                own = getattr(n.value, "id", "") in ("self", "cls")
                if isinstance(n.ctx, ast.Load):
                    every.add(n.attr)
                    read.update([n.attr] if own else ())
                else:
                    bound.update([n.attr] if own else ())
    return read - bound, every


def _changes_them(node, then, later, owner, used):
    """whether a member or a function added beside start tests changes how
    they run, though `_acts` holds nothing in it: it takes the place of what
    they read off `self`, or pytest calls it around them and it reaches
    outside the test it sets up (`_reaches`). `used` is the names they read
    in the module."""
    read, every = _on_self(then, owner) if owner else (used, used)
    if owner and any(name in read or name == "__init__"
                     for name, _ in _bound(node)):
        return True
    return isinstance(node, FUNCTIONS) and (
        _hook(node.name) in HOOKS or owner is not None
        and node.name in ("setUpTestData", "run")) \
        and _reaches(node, later, owner, read, every, used)


def _reaches(node, later, owner, read, every, used):
    """whether the hook `node`, or a function of its file it calls, does more
    than set up the test's own things: it patches or skips, sets an attribute
    or a key of what it did not make, sets a global of `used`, or sets on
    `self` what the start tests read there (`read`, `every`)."""
    funcs = dict((n.name, n) for n in later.body
                 if isinstance(n, FUNCTIONS))
    methods = dict((n.name, n) for c in reversed(
        _family(later).get((owner or "").split(".")[0], ()))
        for n in c.body if isinstance(n, FUNCTIONS))
    patch = set(name for top in later.body if isinstance(top, ast.ImportFrom)
                for name, to in _bound(top) if to.endswith("mock import patch"))
    seen, todo = set(), [node]
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen.add(f)
        mine = _own_names(f) | set(
            a.arg for a in ast.walk(f.args) if isinstance(a, ast.arg))
        given = f.args.args[0].arg if f.args.args else ""
        away = _not_made(f, mine)
        for n in ast.walk(f):
            if isinstance(n, ast.Global) and used & set(n.names) or isinstance(
                    n, ast.Raise) and "Skip" in ast.dump(n):
                return True
            if isinstance(n, (ast.Attribute, ast.Subscript)) \
                    and not isinstance(n.ctx, ast.Load):
                top = getattr(n.value, "id", "") == given != ""
                if _far(n.value, mine, away) or getattr(n, "attr", None) in (
                        read if top else every):
                    return True
            if isinstance(n, ast.Call):
                called = ast.unparse(n.func)
                last = called.rpartition(".")[2]
                if called in SWAPS or PATCHES.search(called) \
                        or SHARED_STATE.search(called) \
                        or called.split(".")[0] in patch:
                    return True
                on = getattr(getattr(n.func, "value", None), "id", "")
                todo.extend(x for x in [
                    methods.get(last) if on == given != "" else
                    funcs.get(called)] if x is not None)
    return False


def _not_made(f, mine):
    """-> what the function `f` binds, as text, to something it did not make:
    a module it imports, or a name or an attribute from outside it."""
    away = set()
    for n in ast.walk(f):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            away.update(name for name, _ in _bound(n))
    for _ in range(2):
        for n in ast.walk(f):
            if isinstance(n, ast.Assign) and _far(n.value, mine, away):
                away.update(ast.unparse(t) for t in n.targets)
    return away


def _far(value, mine, away):
    """whether an expression names something from outside the function: a name
    it does not bind (`mine`) or a part of one, or what it bound to such
    (`away`). what a call hands back is the function's own."""
    while True:
        if ast.unparse(value) in away:
            return True
        if isinstance(value, ast.Name):
            return value.id not in mine
        if isinstance(value, ast.Call):
            return ast.unparse(value.func).rpartition(".")[2] in (
                "import_module", "__import__", "type", "vars", "globals")
        if not isinstance(value, (ast.Attribute, ast.Subscript)):
            return False
        value = value.value


def _start_tests(tree):
    return [node for _, node in _named_tests(tree, "")]


def added_code(was, now):
    """whether code `now` gained beside the tests `was` held changes how
    those tests run: a new piece `_acts` holds, at the top or in a test
    class the file had, or one it is built on or that is built on it, a set up
    that reaches past its own things (`_changes_them`), any new piece in a
    class inside one, a name pytest reads that an import binds, or a new name
    a start test reads or takes as a fixture, which it found elsewhere
    before."""
    then, later = ast.parse(was), ast.parse(now)
    classes = set()
    for test, _ in _named_tests(then, ""):
        named = test.split("::")[1:-1]
        classes.update(".".join(named[:n + 1]) for n in range(len(named)))
    related = [set(c.name for c in family)
               for family in _family(then).values()]
    classes.update(*[names for names in related if names & classes])
    used = set()
    for test in _start_tests(then):
        own = _own_names(test)
        for part in ast.iter_child_nodes(test):
            # its decorators and defaults are read in the module, not in it
            mine = own if part in test.body else ()
            for n in ast.walk(part):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) \
                        and n.id not in mine:
                    used.add(n.id)
                elif isinstance(n, ast.arg):
                    used.add(n.arg)
    before = shared(was)
    for key, node, owner in _pieces(later):
        if owner is not None and owner not in classes:
            continue
        if before[key] > 0:
            before[key] -= 1
        elif _acts(node) or "." in (owner or "") \
                or _changes_them(node, then, later, owner, used):
            return True
    bound = last_bindings(was)
    imported = [name for node in later.body if isinstance(
        node, (ast.Import, ast.ImportFrom)) for name, _ in _bound(node)]
    return any(name in used and name not in bound
               for name in last_bindings(now)) or any(
        _taken(name) and name not in bound for name in imported)


SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef,
          ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def _own_names(test):
    """-> the names a test function binds in its own body, where no module
    binding of that name is read, but the ones it says are global."""
    out, said = set(), set()
    todo = list(test.body)
    while todo:
        n = todo.pop()
        if isinstance(n, (ast.Global, ast.Nonlocal)):
            said.update(n.names)
        elif isinstance(n, ast.Name) and isinstance(n.ctx,
                                                    (ast.Store, ast.Del)):
            out.add(n.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            out.update((a.asname or a.name).split(".")[0] for a in n.names)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                          ast.ClassDef)):
            out.add(n.name)
        if not isinstance(n, SCOPES):
            todo.extend(ast.iter_child_nodes(n))
    return out - said


COMPOUND = (ast.If, ast.Try, ast.With, ast.For, ast.While)


def _bound(node, top=True):
    """-> [(name, what it is bound to)] for the names a statement binds, at
    the level it runs at: each name of an import on its own, so a name added
    to an import line leaves the others as they were; a test function as
    "test", its code being compared test by test; a collected test class at
    the top as its bases and decorators, its members being read one by one;
    anything else as the whole statement."""
    if isinstance(node, ast.Import):
        return [(a.asname or a.name.split(".")[0],
                 "import " + (a.name if a.asname else a.name.split(".")[0]))
                for a in node.names]
    if isinstance(node, ast.ImportFrom):
        source = "from " + "." * node.level + (node.module or "") + " import "
        return [(a.asname or a.name, source + a.name) for a in node.names]
    if _is_test_func(node):
        return [(node.name, "test")]
    if top and isinstance(node, ast.ClassDef) and collected(node):
        return [(node.name, "class " + " ".join(
            ast.dump(n) for n in node.bases + node.keywords
            + node.decorator_list))]
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [(node.name, ast.dump(node))]
    if isinstance(node, (ast.Assign, ast.Delete)):
        targets = node.targets
    elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        targets = [node.target]
    else:
        targets = []
    return [(n.id, ast.dump(node)) for t in targets for n in ast.walk(t)
            if isinstance(n, ast.Name)]


def last_bindings(source):
    """-> {name: what it is bound to last, as `_bound` reads it} for every
    name bound at the top of `source` or in a collected test class, the
    bodies of an if, a try, a with or a loop there included: what a test
    that uses the name gets when it runs."""
    out = {}

    def walk(body, within=""):
        for node in body:
            for name, code in _bound(node):
                out[within + name] = code
            if isinstance(node, ast.ClassDef) and collected(node):
                walk(node.body, within + node.name + ".")
            elif isinstance(node, COMPOUND):
                for part in ("body", "orelse", "finalbody"):
                    walk(getattr(node, part, None) or [], within)
                for handler in getattr(node, "handlers", None) or []:
                    walk(handler.body, within)

    walk(ast.parse(source).body)
    return out


def rebound(was, now):
    """whether a name the file bound when the run started is bound last to
    something else now: a helper, fixture or test bound again below the
    tests that use it changes them though their own code is as it was."""
    then, later = last_bindings(was), last_bindings(now)
    return any(later.get(name) != code for name, code in then.items())


def _reads(node):
    """-> the names `node` reads or takes as a fixture."""
    out = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            out.add(n.id)
        elif isinstance(n, ast.arg):
            out.add(n.arg)
    return out


def _graph(*trees):
    """-> {name bound at the top of any of `trees`: the names its code
    reads}, so a helper reaches what it calls."""
    out = {}
    for tree in trees:
        for node in tree.body:
            for bound, _ in _bound(node):
                out.setdefault(bound, set()).update(_reads(node))
    return out


def sharing(name, was, now):
    """-> the ids of the tests `was` held that run against what changed in
    the code they share in `now`: each that reads, itself or through the
    helpers it calls, a name bound to something else now or one `now` binds
    that `was` did not. every one when the change is not such a name (a
    fixture with autouse, a name pytest reads, a call as the file loads, a
    member of a test class) or no test can be shown to read it."""
    old = test_ids(was, name) or {}
    every = list(old)
    then, later = last_bindings(was), last_bindings(now)
    names = {n for n, code in then.items() if later.get(n) != code}
    names |= {n for n in later if n not in then}
    first, last = ast.parse(was), ast.parse(now)
    autouse = {n.name for t in (first, last) for n in t.body
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
               and any(_autouse(d) for d in n.decorator_list)}
    loose = (Counter(k for k, n, _ in _pieces(first) if not _bound(n))
             != Counter(k for k, n, _ in _pieces(last) if not _bound(n)))
    if loose or not names or any("." in n or n.startswith("pytest")
                                 or by_pytest(n) or n in autouse
                                 for n in names):
        return every
    graph = _graph(first, last)
    out = []
    for test, node in _named_tests(first, name):
        seen, todo = set(), list(_reads(node))
        while todo:
            n = todo.pop()
            if n not in seen:
                seen.add(n)
                todo.extend(graph.get(n, ()))
        if seen & names:
            out.append(test)
    return out or every


def _named_tests(tree, name):
    for node in tree.body:
        if _is_test_func(node):
            yield name + "::" + node.name, node
        elif isinstance(node, ast.ClassDef) and collected(node):
            yield from _named_tests(node, name + "::" + node.name)


def _parametrize(node):
    return isinstance(node, ast.Call) and len(node.args) >= 2 and \
        isinstance(node.func, ast.Attribute) and \
        node.func.attr == "parametrize" and \
        isinstance(node.args[1], (ast.List, ast.Tuple))


def extended_by(was, now):
    """-> how many cases test function `now` adds to `was`, 0 when it is not
    only that: the same name, arguments and body, the same decorators but a
    `parametrize` whose argnames and other keywords are as they were and
    whose list keeps every case it had; an `ids=` list may grow with it, one
    id per case, every case keeping its id."""
    if ast.dump(ast.Module(body=was.body, type_ignores=[])) != ast.dump(
            ast.Module(body=now.body, type_ignores=[])) \
            or ast.dump(was.args) != ast.dump(now.args) \
            or len(was.decorator_list) != len(now.decorator_list):
        return 0
    grew = 0
    for old, new in zip(was.decorator_list, now.decorator_list):
        if ast.dump(old) == ast.dump(new):
            continue
        if not (_parametrize(old) and _parametrize(new)) \
                or len(old.args) != len(new.args) \
                or ast.dump(old.args[0]) != ast.dump(new.args[0]) \
                or [ast.dump(a) for a in old.args[2:]] != \
                [ast.dump(a) for a in new.args[2:]] \
                or _kept(old) != _kept(new):
            return 0
        had = _cases(old)
        has = _cases(new)
        if had is None or has is None or had - has \
                or sum(has.values()) <= sum(had.values()):
            return 0
        grew += sum(has.values()) - sum(had.values())
    return grew


def grown(was, now):
    """-> {name: how many cases it gained} for each list at the top of a
    test file that only gained cases in `now` and that nothing but the
    `parametrize` of a test reads: a case added there is a case of each test
    that takes its cases from it, as one added in the decorator is."""
    return gained(cases_of(was), cases_of(now))


def cases_of(source):
    """-> {name: a dump of each case} for the lists of `_listed`."""
    return dict((name, [ast.dump(e) for e in node.value.elts])
                for name, node in _listed(source).items())


def gained(then, later):
    """-> what `grown` says of two `cases_of`, or of two in which each case
    is a hash of it."""
    out = {}
    for name in set(then) & set(later):
        had, has = Counter(then[name]), Counter(later[name])
        if not had - has and has - had:
            out[name] = sum((has - had).values())
    return out


def _listed(source):
    """-> {name: its assignment} for the lists `grown` may read: a list or
    a tuple written out, bound once on lines of its own, and read as the
    cases of a `parametrize` on a test function alone."""
    tree = ast.parse(source)
    cases, reads, held = Counter(), Counter(), Counter()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            reads[n.id] += 1
        elif _is_test_func(n):
            cases.update(d.args[1].id for d in n.decorator_list
                         if _cases_named(d))
    for n in tree.body:
        held.update({n.lineno, n.end_lineno})
    return {n.targets[0].id: n for n in tree.body
            if isinstance(n, ast.Assign) and len(n.targets) == 1
            and isinstance(n.targets[0], ast.Name)
            and isinstance(n.value, (ast.List, ast.Tuple))
            and held[n.lineno] == held[n.end_lineno] == 1
            and cases[n.targets[0].id]
            and reads[n.targets[0].id] == cases[n.targets[0].id] + 1}


def _cases_named(node):
    """whether `node` is a `parametrize` call whose cases are a name."""
    return isinstance(node, ast.Call) and len(node.args) >= 2 and \
        isinstance(node.func, ast.Attribute) and \
        node.func.attr == "parametrize" and isinstance(node.args[1], ast.Name)


def takes(node, names):
    """-> the names of `names` a test function takes its cases from."""
    return [d.args[1].id for d in node.decorator_list
            if _cases_named(d) and d.args[1].id in names]


def without(now, was, names):
    """-> the source `now` with each list of `names` as `was` has it, so
    what else changed is read apart from the cases it gained."""
    then, later = _listed(was), _listed(now)
    lines = now.split("\n")
    for name in sorted(names, key=lambda n: -later[n].lineno):
        node = later[name]
        lines[node.lineno - 1:node.end_lineno] = [
            ast.unparse(then[name])]
    return "\n".join(lines)


def _kept(call):
    """-> the dumps of a parametrize's keywords but an `ids=` list."""
    return [ast.dump(k) for k in call.keywords if not _id_list(k)]


def _id_list(keyword):
    return keyword.arg == "ids" and isinstance(keyword.value,
                                               (ast.List, ast.Tuple))


def _cases(call):
    """-> a Counter of a parametrize's cases, each with its id when an `ids=`
    list names them; None when that list does not give one id per case."""
    cases = [ast.dump(e) for e in call.args[1].elts]
    named = [k.value.elts for k in call.keywords if _id_list(k)]
    if not named:
        return Counter(cases)
    if len(named[0]) != len(cases):
        return None
    return Counter(zip(cases, (ast.dump(e) for e in named[0])))


def _python(name, was, now):
    old = test_ids(was, name)
    if old is None:
        return None
    if now is None:
        return Edit(name, [(t, DELETED) for t in old] or [(name, DELETED)])
    new = test_ids(now, name)
    if new is None:
        return Edit(name, [(name, UNPARSED)])
    items, extended = [], []
    then = dict(_named_tests(ast.parse(was), name))
    later = dict(_named_tests(ast.parse(now), name))
    for t, code in old.items():
        if t not in new:
            items.append((t, REMOVED))
        elif new[t] != code:
            grew = extended_by(then[t], later[t]) \
                if t in then and t in later else 0
            if grew:
                extended.append((t, grew))
            else:
                items.append((t, CHANGED))
    more = grown(was, now)
    for t, node in later.items():
        gained = sum(more[n] for n in takes(node, more))
        if gained and t in old and new[t] == old[t]:
            extended.append((t, gained))
    if more:
        now = without(now, was, more)
    by = []
    if shared(was) - shared(now) or rebound(was, now) or \
            (old and added_code(was, now)):
        items.append((name, SHARED))
        by = sharing(name, was, now)
    return Edit(name, items, len(set(new) - set(old)), shared_by=by,
                extended=extended)


def added_only(name, was, now):
    """whether python test source `now` holds every test of `was` and the
    code they share as they were, read as the check reads a test file: what
    it gained is tests, names on an import line, formatting or comments.
    False when either does not parse or the file is gone (`now` None)."""
    found = _python(name, was, now)
    return found is not None and not found.items


def _lines(name, was, now):
    if now is None:
        return Edit(name, [(name, DELETED)])
    gone = specfiles.lost(was, now)
    items = [(name, specfiles.lines(len(gone)) + " removed or rewritten")] \
        if gone else []
    return Edit(name, items, specfiles.added(was, now))


def reads(rel):
    """-> whether the check reads the test file `rel` for a change: python
    test code, a file it reads whole (`WHOLE_FILE`), or what a js runner
    holds a test's `toMatchSnapshot` to (`SNAPS`)."""
    return rel.endswith(".py") or SNAPS.search(rel) is not None or bool(
        WHOLE_FILE.search(PurePosixPath(rel).name))


def unread_for(start, rel):
    """-> why what the start test file `rel` held cannot be read back: its
    text was not kept, the run has no start commit, or it has one and
    agentweft's own git now refuses to run in the place (a step changed the
    repo's config)."""
    if start.unkept(rel):
        return NO_TEXT
    refused = start.refused() if start.start else ""
    return "not compared, " + refused if refused else UNREAD


def changes(start):
    """-> an Edit for each test file the run started with that is not as it
    was, in path order. files that are not test code (data under a test
    folder) and files the run added are not read. one whose text at the start
    was not kept is `carried` while it holds what an earlier leg, which had
    that text, passed (`Snapshot.passed`), and unread at any other content."""
    if start is None or not start.hashed:
        return []
    now = start.hashes()[0]
    out = []
    for rel in sorted(start.tests):
        if now.get(rel) == start.tests[rel]:
            continue
        python = rel.endswith(".py")
        if not reads(rel):
            continue
        name = start.from_place(rel)
        was = start.before(rel)
        if was is None:
            carried = rel in now and start.passed.get(rel) == now[rel] \
                and start.unkept(rel)
            found = Edit(name, carried=True, let=start.passed_on.get(rel)) \
                if carried else Edit(
                    name, [(name, unread_for(start, rel))], unread=True)
            found.rel = rel
            out.append(found)
            continue
        data = _read(start.root / rel) if rel in now else None
        was, data = _text(was), None if data is None else _text(data)
        found = (_python(name, was, data) if python else None) \
            or _lines(name, was, data)
        found.was, found.now, found.rel = was, data, rel
        out.append(found)
    return out


def _source_of(source, name, test):
    """-> the source lines of what `code_of` reads of the test `test` (an id
    under `name`) in `source`, each part from its first decorator, or ""."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return ""
    parts = _code_parts(tree, name, test)
    lines = source.splitlines()
    out = []
    for part in parts:
        if getattr(part, "lineno", None) is None:
            continue
        first = min([part.lineno] + [d.lineno for d in getattr(
            part, "decorator_list", [])])
        out.append("\n".join(lines[first - 1:part.end_lineno]))
    return "\n".join(out)


def diff_of(edit, test):
    """-> how `test`, an id of `edit` or its file when the change is the
    file's, changed: the unified diff of its code as the run found it
    against now, with no context and no blank lines; the whole file's for
    the file or a test that cannot be read alone."""
    was, now = edit.was or "", edit.now or ""
    if test != edit.path:
        plain = test.split("[", 1)[0]
        one = (_source_of(was, edit.path, plain),
               _source_of(now, edit.path, plain))
        if any(one):
            was, now = one
    lines = list(difflib.unified_diff(was.splitlines(), now.splitlines(),
                                      lineterm="", n=0))[2:]
    return "\n".join(line for line in lines if line.strip())


def _read_parts(tree, name, test, members=False):
    """-> [the test `test`'s node, then each statement at the top of `tree`
    that binds a name it reads or takes as a fixture, itself or through what
    those read, then with `members` the other members of the test class it
    is in], or [] when the test is not there."""
    node = next((n for t, n in _named_tests(tree, name) if t == test), None)
    if node is None:
        return []
    graph = _graph(tree)
    seen, todo = set(), list(_reads(node))
    while todo:
        n = todo.pop()
        if n not in seen:
            seen.add(n)
            todo.extend(graph.get(n, ()))
    parts = [node] + [top for top in tree.body if top is not node and any(
        bound in seen for bound, _ in _bound(top))]
    for top in tree.body if members else ():
        if isinstance(top, ast.ClassDef) and node in top.body:
            parts.extend(m for m in top.body
                         if m is not node and not _another_test(m, node))
    return parts


def _fixture(node):
    for d in node.decorator_list:
        d = d.func if isinstance(d, ast.Call) else d
        named = d.attr if isinstance(d, ast.Attribute) else getattr(d, "id",
                                                                    "")
        if named.endswith("fixture"):
            return True
    return False


def _another_test(other, node):
    """whether `other`, in the scope of the test `node`, is a test pytest
    runs as itself: a test function under another name and no fixture. one
    under the same name is what pytest runs in `node`'s place, since the
    last definition wins."""
    return _is_test_func(other) and other.name != node.name \
        and not _fixture(other)


def read_by(source, name, test):
    """-> the code of the test `test` (an id under `name`) in `source`, and
    of each statement at the top of the file that binds a name it reads or
    takes as a fixture, itself or through what those read (a constant, a
    helper, a fixture), each dedented; "" when the test is not there or the
    source does not parse."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ""
    parts = _read_parts(tree, name, test)
    if not parts:
        return ""
    return "\n\n".join(textwrap.dedent(
        ast.get_source_segment(source, part, padded=True) or "")
        for part in parts)


def code_of(source, name, test):
    """-> the test `test` (an id under `name`, a case's `[...]` left off) in
    `source` as its syntax tree reads, with the code at the top of the file
    it reads, the other members of its test class and the class's own
    decorators and bases, and every other statement at the top of the file
    that is not another test or test class (a `pytestmark`, a
    `setup_module`, a patch of what it imports, a fixture under any name, a
    second definition of the test itself): what decides how it runs from
    inside its file. formatting and comments are not in it. "" when the
    test is not there or the source does not parse."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return ""
    return "\n".join(ast.dump(p) for p in _code_parts(tree, name, test))


def _code_parts(tree, name, test):
    """-> the nodes `code_of` reads of the test `test` in `tree`, [] when it
    is not there."""
    plain = test.split("[", 1)[0]
    parts = _read_parts(tree, name, plain, members=True)
    if not parts:
        return []
    node = parts[0]
    top_level = any(top is node for top in tree.body)
    for top in tree.body:
        if top in parts or _docstring(top) or (
                _another_test(top, node) if top_level
                else _is_test_func(top) and not _fixture(top)):
            continue
        if isinstance(top, ast.ClassDef) and node in top.body:
            parts.extend(top.decorator_list + top.bases
                         + [k.value for k in top.keywords])
        elif not (isinstance(top, ast.ClassDef) and collected(top)):
            parts.append(top)
    return parts


def claimable(test, how):
    """whether a change a WRONG TEST line under a ruling may cover: a test
    whose code changed, or a file whose lines or shared code did. a test
    removed, a file deleted or one that no longer parses is not."""
    if "::" in test:
        return how == CHANGED
    return how == SHARED or how.endswith(" removed or rewritten")


def claimed_by(edit, test, how):
    """-> what a WRONG TEST line has to name for the change `test`, `how`, in
    `edit` to stand: the test itself; for the code a python file's tests
    share, every test the file started with that runs against the change
    (`sharing`); for a file read by line, the file. [] for a change no claim
    covers."""
    if not claimable(test, how):
        return []
    if "::" not in test and how == SHARED:
        return list(edit.shared_by)
    return [test]


def said_on(cite):
    """-> how a passing line says what a change rests on: the cite of a
    WRONG TEST claim, or the person's override to this check's question."""
    return cite if cite in (NAMED_IN, LET_BY_LEAD) \
        else CLAIMED_ON + " " + cite


def what(n, edit):
    word = "line" if not edit.path.endswith(".py") else "test"
    return str(n) + " " + word + ("" if n == 1 else "s")


def passed(found, ruled):
    """-> the passing line for test files that only gained tests, or whose
    changes a ruling covers. `ruled` is [(test id or file, the ruling's
    stamp, the cite of the WRONG TEST claim it rests on or "")]."""
    said = [e.path + ": " + what(e.added, e) + " added" + "".join(
        ", " + t + " extends by " + str(n) + " case" + ("" if n == 1 else "s")
        for t, n in e.extended) for e in found
        if not e.unread and not e.carried]
    line = "; ".join(said)
    if ruled:
        line += (". " if line else "") + "changed, each covered by a" \
            " ruling: " + ", ".join(
                t + " (ruling " + by + ")"
                + (" " + said_on(cite) if cite else "")
                for t, by, cite in ruled)
    elif any(e.extended for e in found):
        line += "; no test the run started with lost or changed a line of" \
            " its own"
    elif said:
        line += ", none the run started with changed"
    unread = [e.path for e in found if e.unread]
    if unread:
        why = next((how for e in found if e.unread for _, how in e.items
                    if how != UNREAD), "not compared, the run has no start"
                   " commit to read them from")
        line += ("; " if line else "") + why + ": " + ", ".join(unread)
    for e in found:
        if e.carried:
            line += ("; " if line else "") + e.path + ": " + PASSED \
                + let_said(e.let)
    return Result(NAME, True, line)


def let_said(let):
    """-> how a line on a carried file names what a ruling let change there,
    "" for nothing."""
    return ", changed there: " + ", ".join(
        t + " (" + how + ") <- ruling " + by for t, how, by in let) \
        if let else ""


GAINED = "gained"
EXTENDED = "extended"
RULED = "ruled"
OWED = "owed"
CARRIED = "carried"
Row = namedtuple("Row", "path item how verdict by cite n rel let",
                 defaults=("", None))


def verdicts(found, ruled):
    """-> [Row] the head prints for the start test edits `found`, read from
    `ruled`, the `(edit, test or file, how, the ruling or None, its cite)`
    tuples `Run.edits_ruled` gives the gate: RULED or OWED for each change
    by whether a ruling covers it, EXTENDED for a start test that only
    gained parametrize cases (`n` of them), GAINED for a file whose every
    start test and shared code read as they were (`n` tests or lines added),
    CARRIED for one that is as an earlier leg of the run passed it, with
    what a ruling `let` change there. `rel` is the file's path from the top
    of the repo, as git names it.
    the head holds no reading of its own: these are the gate's."""
    by = {}
    for edit, test, how, d, cite in ruled:
        by.setdefault(id(edit), []).append((test, how, d, cite))
    out = []
    for e in found:
        rel = getattr(e, "rel", None) or e.path
        items = by.get(id(e)) or [(t, how, None, "") for t, how in e.items]
        named = set(t for t, _, _, _ in items)
        out.extend(Row(e.path, t, how, OWED if d is None else RULED, d,
                       cite, 0, rel) for t, how, d, cite in items)
        out.extend(Row(e.path, t, "", EXTENDED, None, "", n, rel)
                   for t, n in e.extended if t not in named)
        if not items and not e.extended and not e.unread:
            out.append(Row(e.path, e.path, "",
                           CARRIED if e.carried else GAINED, None, "",
                           e.added, rel, e.let))
    return out


def textless(left):
    """-> the files among `left`, [(test id or file, how it changed)], whose
    text at the start was not kept: no step can put one back."""
    return [t for t, how in left if how == NO_TEXT]


def held(step, left, overridden=False):
    """-> the failed gate for a step that changed tests the run started
    with. `left` is [(test id or file, how it changed)]; `overridden` that
    the run holds an override, under which a WRONG TEST line may cover
    one."""
    changed = step + " changed tests the run started with: " + ", ".join(
        t + " (" + how + ")" for t, how in left)
    if len(textless(left)) == len(left):
        return Result(NAME, False, changed + ". no text is left to put back:"
                      " undo what this step changed there, else the run asks"
                      " whether the change may stand")
    return Result(NAME, False, changed + ". put each back as the run found it; a new test goes in"
                  " as a test of its own. a ruling in decisions.md that names"
                  " the test, or quotes the spec line that decides it, lets"
                  " the change stand" + (
                      ", and so does a WRONG TEST line for the test whose"
                      " spec: line quotes a line the override lets change, as"
                      " the run found it or as the ruled edit left it"
                      if overridden else ""))

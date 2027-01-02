"""what the place held when the run started, kept by content.

a gate that has to know which tests the run wrote cannot ask git for it: a
step may commit, may not, or may leave its work half staged, and a flow that
commits nothing has no history to read. so the run writes down, as it starts,
the commit it started from, a sha256 of every test file under the place, and
the bytes of every file that already differed from that commit. after a step,
a test file whose content is not what it was is one the run wrote or changed.

content, never mtimes: a stash and pop rewrites the time of every file it
touches without changing a byte, and an editor can save a file unchanged.

it also hashes the spec files and every other file (the product), keeps the
spec files' bytes when there is no commit to read them back from, and the
run keeps it as runs/<id>/start-snapshot.json, so a run picked up later
compares against the place as it first started and not as it was left. there
a file that may hold a secret is its sha256 and never its bytes, with the
text around the secret when that is one value a name is set to.
"""
import ast
import base64
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path, PurePosixPath

FILE = "start-snapshot.json"
# what is kept of a declared suite, and only of one
SUITE_KEYS = ("left_out", "suite_red", "idle", "skipped", "exits")
SKIP_DIRS = ("__pycache__", "node_modules", "venv", ".venv", "build", "dist",
             "target")
TOOLING_NAMES = ("conftest.py", "pytest.ini")
TOOLING_DIRS = (".hypothesis", ".pytest_cache")
# every file pytest reads its own config or hooks from, which can change what
# a gate runs without a test or the product changing; a step that only writes
# tests may write TOOLING_NAMES alone
RUNNER_CONFIG = TOOLING_NAMES + (".pytest.ini", "pytest.toml", ".pytest.toml",
                                 "pyproject.toml", "setup.cfg", "tox.ini",
                                 "sitecustomize.py", "usercustomize.py",
                                 ".coveragerc")

TEST_PATH = re.compile(r"(^|/)(tests?|spec|__tests__|[^/]+\.\w*Tests?)/"
                       r"|(^|/)test_[^/]*\.py$"
                       r"|_tests?\.py$|\.(test|spec)\.[cm]?[jt]sx?$"
                       r"|Tests?\.cs$|_test\.go$"
                       r"|(^|/)__snapshots__/[^/]+\.snap$")
# a file that is itself one test to run, for the languages whose test ids
# this module cannot read out of the source
TEST_MODULE = re.compile(r"^test_.*\.py$|_test\.py$")
WHOLE_FILE = re.compile(r"\.(test|spec)\.[cm]?[jt]sx?$|Tests?\.cs$|_test\.go$")


def is_bytecode(path):
    return "__pycache__" in path or path.endswith(".pyc")


def is_litter(path):
    """whether a file is one a test run writes on its own, with no step
    asking for it, by a closed list of exact names: bytecode by a
    `__pycache__` path part or a `.pyc` / `.pyo` name, coverage's data file
    (`.coverage`, or `.coverage.<suffix>` in parallel mode; never its config
    `.coveragerc`), the runner's caches (TOOLING_DIRS). a tracked file is
    never litter: `fingerprint` reads this on untracked paths only."""
    parts = path.replace("\\", "/").split("/")
    name = parts[-1]
    return ("__pycache__" in parts[:-1] or name.endswith((".pyc", ".pyo"))
            or name == ".coverage"
            or (name.startswith(".coverage.") and len(name) > 10)
            or any(p in TOOLING_DIRS for p in parts[:-1]))


TEST_SIGN = re.compile(TEST_PATH.pattern.replace("|spec|", "|", 1))


def is_test(path):
    if is_bytecode(path):
        return False
    if TEST_PATH.search(path) is None:
        return False
    # rspec's spec/ folder, where a spec glob names the file, as docs/spec*
    # does, holds the spec and not its tests
    return TEST_SIGN.search(path) is not None or not _spec_named(path)


def _git(place, *args, text=True):
    from agentweft.guardrails import owngit

    try:
        r = subprocess.run(owngit.argv("-C", str(place), *args),
                           capture_output=True, text=False,
                           env=owngit.env())
    except (FileNotFoundError, OSError):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.decode("utf-8", "replace") if text else r.stdout


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _read(path):
    try:
        return Path(path).read_bytes()
    except OSError:
        return None


def code(node):
    """-> a dump of what the test function `node` runs: its docstring and
    what it says it returns are words about the test, so neither is in it,
    but for a call in the second, which runs as the file loads."""
    body = node.body
    runs = [ast.dump(n) for n in ast.walk(node.returns or ast.Pass())
            if isinstance(n, (ast.Call, ast.NamedExpr))]
    if isinstance(body[0], ast.Expr) and isinstance(
            body[0].value, ast.Constant) and isinstance(body[0].value.value,
                                                        str):
        body = body[1:]
    return "\n".join([type(node).__name__, node.name, ast.dump(node.args)]
                     + [ast.dump(n) for n in node.decorator_list] + runs
                     + ["body"] + [ast.dump(n) for n in body])


def test_ids(source, rel):
    """-> {test id: a dump of its code (`code`)} for the pytest tests in
    `source`, or None when it does not parse. an id is `rel::name` or
    `rel::Class::name`, the form `pytest` takes on its command line."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    out = {}

    def walk(body, prefix):
        for node in body:
            if isinstance(node, FUNCTIONS) and node.name.startswith("test"):
                out[prefix + "::" + node.name] = code(node)
            elif isinstance(node, ast.ClassDef) and collected(node):
                walk(node.body, prefix + "::" + node.name)

    walk(tree.body, rel)
    return out


def collected(node):
    """whether pytest collects the class: named Test*, or a unittest case.
    pytest takes a unittest case under any name, so a class that holds tests
    on a base a project named as one of its own (`ApiTest`, `Case`,
    `TestBase`) is one too; a mixin is not."""
    return surely(node) or has_tests(node) and any(
        CASE_BASE.search(base_name(b)) for b in node.bases)


def surely(node):
    """whether pytest collects the class for its own name or for a base
    named as unittest's."""
    return node.name.startswith("Test") or any(
        base_name(b).endswith("TestCase") for b in node.bases)


def has_tests(node):
    return any(isinstance(n, FUNCTIONS) and n.name.startswith("test")
               for n in node.body)


FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
CASE_BASE = re.compile(r"(?:Tests?|Case)(?:Base|Class)?$")


def base_name(base):
    return base.attr if isinstance(base, ast.Attribute) else \
        getattr(base, "id", "")


def plain(source):
    """-> the names of the classes in `source` that pytest leaves alone, or
    may, whatever their base is called: not named Test*, and on bases that
    are all classes of the same file with no base of their own, or a base of
    another class of the file themselves, whose tests that one runs."""
    classes = [n for n in ast.parse(source).body if isinstance(n,
                                                               ast.ClassDef)]
    bare = set(n.name for n in classes if not n.bases)
    shared = set(base_name(b) for n in classes for b in n.bases)
    return set(n.name for n in classes if n.bases
               and not n.name.startswith("Test")
               and (all(base_name(b) in bare for b in n.bases)
                    or n.name in shared and not any(
                        base_name(b).endswith("TestCase") for b in n.bases)))


def built_on(node, classes):
    """-> [`node`, then each class of `classes`, {name: class}, it is built
    on], nearest first."""
    out, todo = [], [node]
    while todo:
        found = todo.pop(0)
        if not any(found is c for c in out):
            out.append(found)
            todo[:0] = [classes[b.id] for b in found.bases
                        if isinstance(b, ast.Name) and b.id in classes]
    return out


def inherited(source, rel):
    """-> ({test id: a dump of its code} for the tests that a class at the
    top of `source` holding none of its own takes from classes of the file,
    whether one there may take its tests from another file). a class pytest
    may leave alone gives no id."""
    try:
        body = ast.parse(source).body
    except (SyntaxError, ValueError):
        return {}, False
    classes = dict((n.name, n) for n in body if isinstance(n, ast.ClassDef))
    out, away = {}, False
    for node in classes.values():
        if not node.bases or has_tests(node):
            continue
        chain = built_on(node, classes)
        case = any(base_name(b).endswith("TestCase")
                   for c in chain for b in c.bases)
        held = {}
        for c in chain:
            for m in c.body:
                for name in [m.name] if hasattr(m, "name") else [
                        getattr(t, "id", "")
                        for t in getattr(m, "targets", ())]:
                    held.setdefault(name, m)
        off = getattr(held.get("__test__"), "value", None)
        if isinstance(off, ast.Constant) and not off.value \
                or not case and "__init__" in held:
            continue
        tests = dict((rel + "::" + node.name + "::" + name, code(m))
                     for name, m in held.items()
                     if name.startswith("test") and isinstance(m, FUNCTIONS))
        if tests and (case or node.name.startswith("Test")):
            out.update(tests)
        elif any(base_name(b) not in classes and base_name(b) != "object"
                 for c in chain for b in c.bases):
            away = True
    return out, away


def listed_cases(source):
    """-> {name: a sha256 of each case, in order} for the lists of cases
    `testedits.grown` reads in `source`, {} when it does not parse."""
    from agentweft.guardrails import testedits

    try:
        lists = testedits.cases_of(source)
    except (SyntaxError, ValueError):
        return {}
    return dict((name, sorted(_sha(c.encode("utf-8", "replace"))
                              for c in cases))
                for name, cases in lists.items())


def _gained(was, now, rel):
    """-> the ids of the tests in `now` whose cases come from a list of the
    file that gained some since the start, which had `was` (`listed_cases`):
    their own code is as it was."""
    from agentweft.guardrails import testedits

    more = testedits.gained(was, listed_cases(now))
    return set(t for t, node in testedits._named_tests(ast.parse(now), rel)
               if testedits.takes(node, more)) if more else set()


def _glob(pattern):
    """a glob as a regex in which `*` and `?` stop at a `/`."""
    out = ""
    for part in re.split(r"(\*|\?)", pattern):
        out += "[^/]*" if part == "*" else "[^/]" if part == "?" \
            else re.escape(part)
    return re.compile(out + r"\Z")


_SPEC_RE = {}
project_globs = None


def spec_globs():
    """-> the globs a spec file is named by: `AGENTWEFT_SPEC_GLOBS` when it
    is set (the operator's `settings.env` or shell), else the `spec:` list
    of the project.yml the run started with, else the default
    (`runner/settings.py`). on Windows a backslash in the environment's
    globs is read as `/`."""
    from agentweft.runner import settings

    said = settings.from_env("spec_globs")
    if said is not None and settings.windows():
        return tuple(g.replace("\\", "/") for g in said)
    return tuple(settings.get("spec_globs", default=project_globs))


def spec_re():
    globs = spec_globs()
    if globs not in _SPEC_RE:
        _SPEC_RE[globs] = [_glob(g) for g in globs]
    return _SPEC_RE[globs]


def is_spec(path):
    """whether a path from the top of the place is a spec file: one a spec
    glob names, or one inside a folder a spec glob names."""
    if is_test(path):
        return False
    return _spec_named(path)


def _spec_named(path):
    parts = path.split("/")
    heads = ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]
    return any(g.match(h) for g in spec_re() for h in heads)


def is_runners(path):
    """whether a path from the place is one the runner itself writes there,
    rulings and facts, between steps and between legs: never a step's
    change to the product."""
    from agentweft.orchestrate import decisions, facts

    return path == decisions.FILE or facts.is_store(path)


# whether a path is a file the runner of a declared suite reads its config or
# a setup from (`suites.configs`), None for a run on no such suite
suite_config = None


def is_runner_config(path):
    """whether a file is one the test runner reads its config or hooks from
    (`RUNNER_CONFIG`), at any depth, either separator, or one a declared
    suite's does."""
    return path.replace("\\", "/").rpartition("/")[2] in RUNNER_CONFIG \
        or suite_config is not None and suite_config(path)


def is_tooling(path):
    """whether a file is the test runner's own: written by a step that only
    writes tests without being product code."""
    parts = path.split("/")
    name = parts[-1]
    return (name in TOOLING_NAMES or name.startswith(".coverage")
            or any(p in TOOLING_DIRS for p in parts[:-1]))


# no settings file a person writes is longer
SETTINGS_MOST = 1 << 20
NOT_KEPT = ("changed since the run started, and its text then was not kept:"
            " it may hold a secret")


class Unkept(object):
    """a loose file whose start is known by its sha256 alone, with, for a
    python test file, `tests`: {test id: sha256 of its code}, and `cases`,
    what `listed_cases` read. one that only sets a name to a secret has
    `around`, its text without the secrets, and `cut`, which one stood
    between each two pieces (`secretline.cut`), and `back`, its bytes once
    they were made again. it is no bytes and not None, so what takes it for
    either breaks instead of writing or deleting the person's file."""

    __slots__ = ("sha", "tests", "cases", "around", "cut", "back")

    def __init__(self, sha, tests=None, cases=None, around=None, cut=None):
        self.sha = sha
        self.tests = tests
        self.cases = cases
        self.around = around
        self.cut = [tuple(k) for k in cut or ()]
        self.back = None

    def to_json(self):
        out = {"sha256": self.sha}
        if self.tests is not None:
            out["tests"] = self.tests
        if self.cases:
            out["cases"] = self.cases
        if self.around is not None:
            out["around"] = self.around
            out["cut"] = [list(k) for k in self.cut]
        return out


def _hashed(found):
    return dict((i, _sha(code.encode("utf-8", "replace")))
                for i, code in found.items())


def coded(source, rel):
    """-> {test id: sha256 of its code} for the tests of `source`, the ones
    a class of it inherits among them (`inherited`), None when `test_ids`
    reads none."""
    found = test_ids(source, rel)
    return None if found is None else _hashed(
        dict(found, **inherited(source, rel)[0]))


def text_of(data):
    """-> the bytes of a file as text. PowerShell writes a settings file as
    UTF-16, where a login read as UTF-8 has a NUL between its letters."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    return data.decode("utf-8", "replace")


def names_set(rel, data, ignored=False):
    """-> {(name, which one): secret} for each name the file `rel`, holding
    `data`, sets to a secret written out (`secretline.values`). a word of
    letters is a test's made-up one there, but in no file git is told to
    ignore (`ignored`)."""
    from agentweft.guardrails import secretline

    return secretline.values(text_of(data), rel, is_test(rel) and not ignored)


def secrets_in(rel, data):
    """-> `names_set`, and each secret another file of the place sets a name
    to (`redact.WRITTEN`) that stands in `data` too, however it is spelt
    there: {(that file, name, which one, which spelling): secret}."""
    from agentweft.guardrails import redact

    out, said = names_set(rel, data), text_of(data)
    for value, where in list(redact.WRITTEN.items()):
        if value not in out.values():
            out.update((where + (n,), spelling) for n, spelling in enumerate(
                redact.spelt(value)) if spelling in said)
    return out


def may_hold_secret(root, rel, data):
    """whether the file `rel` under `root`, holding `data`, may hold a secret:
    anywhere (`secret_throughout`), or where it sets a name to one
    (`secrets_in`)."""
    return secret_throughout(root, rel, data) or bool(secrets_in(rel, data))


def secret_throughout(root, rel, data):
    """whether no part of the file `rel` may be kept: by its name or the one
    of the file a link leads to (`brief.names_secret`), or, whatever its
    name, by a token or a connection string with its password in its
    text."""
    from agentweft.guardrails import briefing
    from agentweft.runner import brief

    root = os.path.realpath(str(root))
    real = os.path.realpath(os.path.join(root, rel))
    try:
        inside = os.path.relpath(real, root)
        real = real if inside.startswith("..") else inside
    except ValueError:
        pass
    if any(brief.names_secret(n) for n in (rel, real.replace("\\", "/"))):
        return True
    said = text_of(data)
    return briefing.holds_token(said) or briefing.holds_connection(said)


class Snapshot(object):
    """the place as the run found it. `why` says why there is no start to
    replay from ("" when there is): not a git work tree, or no commit.
    `hashed` says whether the files were hashed at all, which a place outside
    git still is: an order check needs content, not history."""

    __slots__ = ("place", "root", "start", "tests", "specs", "product",
                 "rest", "loose", "own", "why", "hashed", "ingit", "runner",
                 "passed", "passed_on") + SUITE_KEYS

    def __init__(self, place, own=None, why=""):
        self.place = Path(place).resolve()
        # {path from the top of the repo: sha256} of the files the runner
        # changed for a retro in a leg before this one (`kept_out`)
        self.runner = {}
        # the test files a run of a declared suite left out as the run
        # started, by path from the place, None when it was not run, whether it
        # was red then, the files whose every test was skipped, and how many
        # tests were (`suitegates.ready`)
        self.left_out = self.suite_red = self.idle = self.skipped = None
        # {suite name: green, or what was said of its red} of each suite known
        # by its exit alone
        self.exits = None
        # {path from the top of the repo: the sha256 the test-edits check
        # passed it at} of the test files a later leg cannot compare
        self.passed = {}
        # {the same path: [(test id or file, how it changed, the stamp of the
        # ruling that let it)]}, [] for a file passed with no ruling; one
        # that is not here was kept with no word on it
        self.passed_on = {}
        self.root = None
        self.start = None
        self.tests = {}
        self.specs = {}
        self.product = {}
        # the test runner's own files (`is_tooling`), None in a record of
        # before they were kept
        self.rest = {}
        self.loose = {}
        self.own = None
        self.why = ""
        self.hashed = False
        self.ingit = False
        if why:
            self.why = why
            return
        top = _git(self.place, "rev-parse", "--show-toplevel")
        if top is None:
            self.why = "the place is not in a git work tree"
            self.root = self.place
        else:
            self.root = Path(top.strip()).resolve()
            self.ingit = True
        if own is not None:
            try:
                self.own = Path(own).resolve().relative_to(self.root) \
                    .as_posix() + "/"
            except ValueError:
                self.own = None
        if top is not None:
            head = _git(self.place, "rev-parse", "--verify", "--quiet",
                        "HEAD")
            if head:
                self.start = head.strip()
            else:
                self.why = "the repo has no commit to start from"
        self.tests, self.specs, self.product, self.rest = self.parts()
        self.hashed = True
        if self.start:
            for rel in self._dirty():
                self.loose[rel] = _read(self.root / rel)
        else:
            for rel in self.specs:
                self.loose[rel] = _read(self.root / rel)
        for rel, data in self.loose.items():
            self._hide(rel, data)
        self._hide_ignored()

    def _hide(self, rel, data, ignored=False):
        """have the record hide each secret a loose file sets a name to,
        wherever a test or a step prints it. a test's own made-up values are
        left: they stand in the ids its tests are found by, and git holds
        those, so a file it is told to ignore (`ignored`) has none. one that
        is in the path of the place or of a file is left too: a later leg
        reads those."""
        from agentweft.guardrails import redact

        if isinstance(data, bytes) and (ignored or not is_test(rel)):
            paths = "\n".join([str(self.place), str(self.root), *self.tests,
                               *self.specs, *self.product,
                               *(self.rest or ())])
            for (name, n), value in names_set(rel, data, ignored).items():
                if value not in paths:
                    redact.written(value, (rel, name, n))

    def _hide_ignored(self):
        """`_hide` for the settings files git is told to ignore, which hold
        the live ones most often, and outside git for every settings file.
        none of their bytes is kept, and a folder ignored whole is not looked
        into."""
        from agentweft.guardrails import secretline
        from agentweft.runner import brief

        said = (_git(self.place, "ls-files", "-z", "--full-name", "--others",
                     "--ignored", "--exclude-standard", "--directory", "--",
                     ".") or "").split("\0") if self.ingit else self.files()
        for rel in said:
            if not rel or rel.endswith("/") or self._mine(rel) or not (
                    secretline.kind_of(rel) in ("lined", "config")
                    or rel.lower().endswith((".json", ".toml", ".tfvars"))
                    or brief.names_secret(rel)):
                continue
            path = self.root / rel
            try:
                if path.stat().st_size > SETTINGS_MOST:
                    continue
            except OSError:
                continue
            self._hide(rel, _read(path), ignored=self.ingit)

    def _mine(self, rel):
        return bool(self.own) and rel.startswith(self.own)

    def files(self):
        """-> every file under the place, tracked or not, ignored ones left
        out, as paths from the top of the repo. outside git, every file under
        the place but those in a folder whose name starts with a dot or is
        one of SKIP_DIRS."""
        if not self.ingit:
            found = []
            for top, dirs, names in os.walk(str(self.place)):
                dirs[:] = [d for d in dirs
                           if not d.startswith(".") and d not in SKIP_DIRS]
                for name in names:
                    found.append(Path(top, name).relative_to(self.place)
                                 .as_posix())
        else:
            out = _git(self.place, "ls-files", "-z", "--full-name",
                       "--cached", "--others", "--exclude-standard", "--",
                       ".") or ""
            found = out.split("\0")
        seen = set()
        out = []
        for rel in found:
            if not rel or rel in seen or self._mine(rel) or is_bytecode(rel):
                continue
            seen.add(rel)
            out.append(rel)
        return sorted(out)

    def test_files(self):
        """-> the test files under the place, as paths from the top of the
        repo; the runner's own files (`is_runners`) are none."""
        return [rel for rel in self.files()
                if is_test(rel) and not self.runners(rel)]

    def hashes(self):
        """-> ({test file: sha256}, {spec file: sha256}, {product file:
        sha256}) as the place is now. a product file is every file that is
        neither, the test runner's own files and the runner's left out of
        all three."""
        return self.parts()[:3]

    def parts(self):
        """-> what `hashes` gives and {file of the test runner's own:
        sha256}, but for what a test run leaves by itself (`is_litter`)."""
        tests, specs, product, rest = {}, {}, {}, {}
        for rel in self.files():
            data = _read(self.root / rel)
            if data is None:
                continue
            if self.runner.get(rel) == _sha(data):
                for start, now in ((self.tests, tests), (self.specs, specs),
                                   (self.product, product),
                                   (self.rest or {}, rest)):
                    if rel in start:
                        now[rel] = start[rel]
                continue
            if is_test(rel) and not self.runners(rel):
                tests[rel] = _sha(data)
            elif is_spec(self.from_place(rel)):
                specs[rel] = _sha(data)
            elif not is_tooling(rel) and not self.runners(rel):
                product[rel] = _sha(data)
            elif is_tooling(rel) and not is_litter(rel):
                rest[rel] = _sha(data)
        return tests, specs, product, rest

    def every(self, parts=None):
        """-> {path from the place: sha256} of every file git does not ignore,
        as the place is now or by `parts` (`Snapshot.parts`), but the runner's
        own records and what a test run leaves by itself."""
        return {self.from_place(rel): sha for held in parts or self.parts()
                for rel, sha in held.items() if not self.runners(rel)}

    def at_start(self):
        """-> `every` as the run started. what a record does not hold is taken
        as it is now."""
        return self.every((self.tests, self.specs, self.product,
                           self.parts()[3] if self.rest is None
                           else self.rest))

    def product_now(self):
        return self.hashes()[2]

    def product_changed(self):
        """-> the product files, as paths from the place, that are new, gone
        or not as they were when the run started; [] when nothing was
        hashed."""
        if not self.hashed:
            return []
        now = self.product_now()
        return sorted(self.from_place(rel)
                      for rel in set(now) | set(self.product)
                      if now.get(rel) != self.product.get(rel))

    def to_json(self):
        return {"place": str(self.place),
                "root": str(self.root) if self.root else None,
                "start": self.start, "own": self.own, "why": self.why,
                "hashed": self.hashed, "ingit": self.ingit, "tests": self.tests,
                "specs": self.specs, "product": self.product,
                "rest": self.rest,
                **dict((k, getattr(self, k)) for k in SUITE_KEYS
                       if getattr(self, k) is not None),
                "loose": dict((rel, self._on_disk(rel, data))
                              for rel, data in self.loose.items())}

    def _on_disk(self, rel, data):
        """-> what the run's folder keeps of a loose file: its bytes, its
        hash without them when it may hold a secret (`Unkept`), with the text
        around them when it only sets a name to one, None when it was not
        there."""
        if data is None:
            return None
        if isinstance(data, Unkept):
            return data.to_json()
        if may_hold_secret(self.root, rel, data):
            read = (coded(data, self.from_place(rel)), listed_cases(data)) \
                if rel.endswith(".py") and is_test(rel) else (None, None)
            return Unkept(_sha(data), *read + self._around(
                rel, data)).to_json()
        return base64.b64encode(data).decode("ascii")

    def _around(self, rel, data):
        """-> (the text around the secrets of `data`, which stood between
        each two pieces), (None, None) where no part may be kept."""
        from agentweft.guardrails import secretline

        try:
            text = data.decode("utf-8")
        except ValueError:
            return None, None
        if secret_throughout(self.root, rel, data):
            return None, None
        pieces, keys = secretline.cut(text, secrets_in(rel, data))
        return [base64.b64encode(p.encode("utf-8")).decode("ascii")
                for p in pieces], keys

    def _from_disk(self, rel, said):
        """-> the bytes `_on_disk` was given; for a hash, those of the file
        now when they are still the ones hashed, or those made again from
        the text around its secrets (`_made_again`), else an Unkept."""
        if said is None:
            return None
        if isinstance(said, dict):
            data = self._as_hashed(rel, Unkept(
                said["sha256"], said.get("tests"), said.get("cases"),
                said.get("around"), said.get("cut")))
        else:
            data = base64.b64decode(said)
        self._hide(rel, data if isinstance(data, bytes)
                   else _read(self.root / rel) if self.root else None)
        return data

    def _made_again(self, rel, unkept, now):
        """-> the bytes of a file kept as the text around its secrets, with
        the secrets the file, or the one a secret of it came from, sets the
        same names to now (`now` is the file's own bytes), or did in the
        start commit; None when that is not what was hashed, so a secret
        nobody has any more is never guessed at."""
        from agentweft.guardrails import redact, secretline

        if unkept.around is None or unkept.back is not None:
            return unkept.back
        pieces = [base64.b64decode(p).decode("utf-8") for p in unkept.around]

        def committed(name):
            return _git(self.root, "show", self.start + ":" + name,
                        text=False) if self.start else None

        def held_by(own, read, ignored):
            out = names_set(rel, own) if own is not None else {}
            for name in set(k[0] for k in unkept.cut if len(k) == 4):
                data = read(name)
                for key, value in (names_set(name, data, ignored)
                                   if data is not None else {}).items():
                    out.update(((name,) + key + (n,), spelling) for n, spelling
                               in enumerate(redact.spelt(value)))
            return out

        # whether git was told to ignore the other file then is not kept
        for ignored in (False, True):
            here = held_by(now, lambda name: _read(self.root / name), ignored)
            then = held_by(committed(rel), committed, ignored)
            for held in (here, then, {**then, **here}):
                text = secretline.filled(pieces, unkept.cut, held)
                if text is not None \
                        and _sha(text.encode("utf-8")) == unkept.sha:
                    unkept.back = text.encode("utf-8")
                    return unkept.back
        return None

    def _as_hashed(self, rel, unkept):
        from agentweft.runner import manifest

        try:
            # one another process holds for a moment has not changed
            now = manifest.read_again(self.root / rel) if self.root else None
        except OSError:
            now = None
        if now is not None and _sha(now) == unkept.sha:
            return now
        back = self._made_again(rel, unkept, now) if self.root else None
        return unkept if back is None else back

    def unkept(self, rel):
        """whether `rel` was there, uncommitted, when the run started and its
        text then cannot be told."""
        was = self.loose.get(rel)
        return isinstance(was, Unkept) and self._as_hashed(rel, was) is was

    def sha_at_start(self, rel):
        """-> the sha256 a file of `loose` had when the run started, whether
        its bytes were kept or not; None when it was not there."""
        was = self.loose.get(rel)
        if was is None:
            return None
        return was.sha if isinstance(was, Unkept) else _sha(was)

    def sha_now(self, rel):
        data = _read(self.root / rel)
        return None if data is None else _sha(data)

    def as_loose(self, rel):
        """whether `rel` was uncommitted when the run started and is now as
        it was then."""
        if rel not in self.loose:
            return False
        now = _read(self.root / rel)
        return self.sha_at_start(rel) == (None if now is None else _sha(now))

    def proves(self, rel):
        """whether `rel` is a file a proof rests on: a test, a spec file, or
        what the test runner reads its config or hooks from."""
        return is_test(rel) or is_runner_config(rel) \
            or is_spec(self.from_place(rel))

    def stood_in(self):
        """-> the files, as paths from the place, that `lay_out` sets out as
        they are now for want of their start text."""
        return [self.from_place(rel) for rel in sorted(self.loose)
                if self.unkept(rel) and not self.proves(rel)]

    def stood_in_said(self):
        """-> what a result on the start says of those files, "" for none."""
        names = self.stood_in()
        if not names:
            return ""
        return "; not wholly as the run started: " + ", ".join(names) \
            + (" is laid out as it is now, since it " if len(names) == 1 else
               " are laid out as they are now, since each ") + NOT_KEPT

    def save(self, folder):
        from agentweft.runner.manifest import written_whole

        Path(folder).mkdir(parents=True, exist_ok=True)
        written_whole(Path(folder) / FILE, json.dumps(
            self.to_json(), indent=1, sort_keys=True).encode("utf-8"))

    def _dirty(self):
        out = _git(self.place, "status", "--porcelain", "-z",
                   "--untracked-files=all", "--", ".") or ""
        found = []
        fields = iter(out.split("\0"))
        for entry in fields:
            if not entry:
                continue
            code, rel = entry[:2], entry[3:]
            if "R" in code or "C" in code:
                # -z gives a rename's old path a field of its own, and the old
                # path is as gone from the start state as a deletion
                old = next(fields, None)
                if old and not self._mine(old):
                    found.append(old)
            if not self._mine(rel):
                found.append(rel)
        return found

    def before(self, rel):
        """-> the bytes `rel` had when the run started, None when it was not
        there, there is no start commit that kept them, or only their hash
        was kept and the file has changed (`unkept` tells that one apart)."""
        if rel in self.loose:
            was = self.loose[rel]
            if isinstance(was, Unkept):
                was = self._as_hashed(rel, was)
            return None if isinstance(was, Unkept) else was
        if not self.start:
            return None
        return _git(self.root, "show", self.start + ":" + rel, text=False)

    def refused(self):
        """-> why agentweft's own git reads nothing in the place now, ""
        while it does (`owngit.Refused`)."""
        from agentweft.guardrails import owngit

        try:
            owngit.argv("-C", str(self.place), "status")
        except owngit.Refused as e:
            return "agentweft's own git refused in the place: " + str(e)
        except OSError:
            pass
        return ""

    def ids_before(self, rel):
        """-> {test id: sha256 of its code} for the python test file `rel` as
        the run started, None when that cannot be read. an `Unkept` file
        still has them."""
        if self.unkept(rel):
            return self.loose[rel].tests
        was = self.before(rel)
        return None if was is None else coded(was, self.from_place(rel))

    def cases_before(self, rel):
        """-> what `listed_cases` read off the python test file `rel` as the
        run started, {} when that cannot be read."""
        if self.unkept(rel):
            return self.loose[rel].cases or {}
        was = self.before(rel)
        return {} if was is None else listed_cases(was)

    def test_changes(self):
        """-> [(path from the top of the repo, its bytes now)] for every test
        file under the place that is new since the start or not as it was."""
        if not self.hashed:
            return []
        out = []
        for rel in self.test_files():
            now = _read(self.root / rel)
            if now is not None and self.tests.get(rel) != _sha(now) \
                    and self.runner.get(rel) != _sha(now):
                out.append((rel, now))
        return out

    def kept_out(self, applied):
        """take `applied`, {path from the place: sha256} of the files the
        runner changed for an earlier leg's retro, as no change of this
        run's while each holds those bytes: not product changed, not a test
        the run wrote, not a file a step commit holds."""
        if self.root is None:
            return
        for rel, digest in (applied or {}).items():
            try:
                self.runner[(self.place / rel).resolve().relative_to(
                    self.root.resolve()).as_posix()] = digest
            except (ValueError, OSError):
                continue

    def runners_write(self, rel):
        """whether `rel`, from the top of the repo, holds the bytes the
        runner wrote for an earlier leg's retro."""
        if rel not in self.runner:
            return False
        data = _read(self.root / rel)
        return data is not None and _sha(data) == self.runner[rel]

    def runners(self, rel):
        """whether `rel`, a path from the top of the repo, is the runner's
        own (`is_runners`)."""
        if self.root is None:
            return False
        try:
            return is_runners(self.from_place(rel))
        except ValueError:
            return False

    def from_place(self, rel):
        """a path from the top of the repo, as one from the place."""
        return (self.root / rel).relative_to(self.place).as_posix()

    def new_test_ids(self, changes=None):
        """-> the tests the run added or changed, as ids a test command takes
        from the place, in file order.

        a python test is new when its name was not in the file at the start
        or its code is not what it was. a python test module whose tests are
        not read here (made at import, or not parsing) is one id of its own,
        and so is a file in another language named like a test file; a
        support file (a fixture, a conftest) is a change and no id, and a
        class there that only its base's name makes a test class is one the
        test modules share. a class that only inherits its tests gives the
        ids it runs them under, or its file when they come from another one.
        """
        out = []
        for rel, now in (self.test_changes() if changes is None else changes):
            name = self.from_place(rel)
            if rel.endswith(".py"):
                found = test_ids(now, name)
                if found is None:
                    out.append(name)
                    continue
                module = TEST_MODULE.search(PurePosixPath(rel).name)
                alone = plain(now) if module else set(
                    n.name for n in ast.parse(now).body
                    if isinstance(n, ast.ClassDef) and not surely(n))
                kin, away = inherited(now, name) if module else ({}, False)
                asked = dict((i, code) for i, code in found.items()
                             if i.split("::")[1] not in alone)
                asked = _hashed(dict(asked, **kin))
                if module and not asked and (away or not found):
                    out.append(name)
                    continue
                had = self.ids_before(rel) or {}
                more = _gained(self.cases_before(rel), now, name) if had \
                    else ()
                out.extend(i for i, code in asked.items()
                           if had.get(i) != code or i in more)
            elif WHOLE_FILE.search(PurePosixPath(rel).name):
                out.append(name)
        return out

    def lay_out(self, tree, changes, over=()):
        """write the place's start state and the run's test changes into a
        checkout of the start commit at `tree`, and nothing else. a file whose
        start text was not kept is laid out as it is now, which the caller
        says (`stood_in_said`); ValueError for one a proof rests on
        (`proves`), unless `changes` holds it or the caller settles it after
        (`over`)."""
        tree = Path(tree)
        settled = set(over) | set(rel for rel, _ in changes)
        for rel in self.loose:
            if rel not in settled and self.unkept(rel) and self.proves(rel):
                raise ValueError("the start cannot be set out whole: "
                                 + self.from_place(rel) + " " + NOT_KEPT)
        for rel in self.loose:
            data = _read(self.root / rel) if self.unkept(rel) \
                else self.before(rel)
            target = tree / rel
            if data is None:
                if target.is_file():
                    target.unlink()
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        for rel, now in changes:
            target = tree / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(now)

    def place_in(self, tree):
        """the place, inside a checkout of the same repo at `tree`."""
        there = Path(tree) / self.place.relative_to(self.root)
        COPIED[str(there)] = (str(tree), str(self.root))
        return there


# {a place inside a checkout: (the top of the checkout, the top of the repo
# it was made from)}, so a run there can be kept off the repo's own files
COPIED = {}


def changed(before, now):
    """-> the paths in either {path: sha256} that are not the same in both."""
    return sorted(rel for rel in set(before) | set(now)
                  if before.get(rel) != now.get(rel))


def fingerprint(place, own=None):
    """-> one sha256 of what the place holds now, by content: in git, the
    commit it is on and every file that differs from it or is untracked;
    outside git, every file a snapshot would read; what a test run writes on
    its own (`is_litter`) left out, in git of the untracked files only (a
    tracked file that changed is always a change). `own` is the runner's
    folder, left out. the same before and after a step that left the place
    as it found it, or only ran its tests."""
    place = Path(place).resolve()
    skip = Path(own).resolve() if own is not None else None
    top = _git(place, "rev-parse", "--show-toplevel")
    if top is None:
        root, head = place, ""
        names = [n for n in Snapshot(place, why="read only for its files")
                 .files() if not is_litter(n)]
    else:
        root = Path(top.strip()).resolve()
        head = (_git(place, "rev-parse", "--verify", "--quiet", "HEAD")
                or "").strip()
        listed = _git(place, "diff", "--no-relative", "--name-only", "-z",
                      "HEAD", "--", ".") \
            if head else _git(place, "ls-files", "-z", "--full-name",
                              "--cached", "--", ".")
        untracked = _git(place, "ls-files", "-z", "--full-name", "--others",
                         "--exclude-standard", "--", ".")
        names = sorted(set(n for n in (listed or "").split("\0") if n)
                       | set(n for n in (untracked or "").split("\0")
                             if n and not is_litter(n)))
    parts = ["at " + head]
    for rel in names:
        path = root / rel
        if skip is not None and (path == skip or skip in path.parents):
            continue
        data = _read(path)
        parts.append(rel + " " + (_sha(data) if data is not None else "gone"))
    return _sha("\n".join(parts).encode("utf-8"))


def take(place, own=None):
    """-> a Snapshot of `place` now. it never raises: a place it cannot read
    gives one whose `why` says so."""
    return Snapshot(place, own=own)


def load(folder):
    """-> the Snapshot a run saved in `folder`, or None when it saved none
    or the file does not read as one."""
    try:
        data = json.loads((Path(folder) / FILE).read_text(encoding="utf-8"))
        shot = Snapshot(data["place"], why="loading")
        shot.root = Path(data["root"]) if data.get("root") else None
        shot.start = data.get("start")
        shot.own = data.get("own")
        shot.why = data.get("why") or ""
        shot.hashed = bool(data.get("hashed"))
        shot.ingit = bool(data.get("ingit"))
        shot.tests = dict(data.get("tests") or {})
        shot.specs = dict(data.get("specs") or {})
        shot.rest = None if data.get("rest") is None else dict(data["rest"])
        for k in SUITE_KEYS:
            setattr(shot, k, data.get(k))
        shot.product = dict((rel, sha) for rel, sha
                            in (data.get("product") or {}).items()
                            if not shot.runners(rel))
        # an earlier version may have read one of today's test files as another
        for held in (shot.specs, shot.product):
            for rel in [rel for rel in held if is_test(rel)]:
                shot.tests[rel] = held.pop(rel)
        shot.loose = dict((rel, shot._from_disk(rel, said))
                          for rel, said in (data.get("loose") or {}).items())
        if shot.root is not None:
            shot._hide_ignored()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return shot

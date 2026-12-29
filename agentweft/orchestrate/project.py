"""what agentweft needs to know about ONE codebase, in one file beside it.

the roles, the phases, the gates and the tool grants ship with agentweft and
are meant to be true of any codebase. they are not, quite. every role still
carries a MANDATORY PRE-WORK list, seven of them name a file path, and between
them they name three paths that were true of the codebase the prompts were
written in. two of the three do not exist in this repo. the third does, and it
is about this repo's own layers rather than the layers the role was written to
rule on, which is the worse of the two failures: a missing path stops in front
of you, a path that resolves to the wrong document is read and reported as done.

so the sentence is split. the role says what it needs to have READ - the
layering rules, the test layout, how features are normally built here - and
this file says where that lives in one codebase. the role library already works
that way: four role files under `roles/library/`, not one of them naming a path.

the file carries its own thesis in its section names, and it is the whole
reason `standards` and `gates` are not one key:

    standards:  PROSE. it reaches a prompt. it can be read, agreed with, and
                then not done, and nothing will know.
    coverage:   NUMBERS. one somebody picked while looking at one codebase,
                which is why the number is here and not in the role.
    gates:      PROGRAMS. argv, an exit code, no opinion involved.

a gate here runs only when a flow names it on a step, `gate: project` with
`name:` (`guardrails/gates/project_gate.py`). under all of it is a format and
a loader that refuses a word it has no name for, on the pattern flow.yaml has
used for months - a typo in a file like this would otherwise sit there looking
exactly like a rule.

the two closed vocabularies it does not own are borrowed rather than restated.
a tier is `spec.TIERS` and a grant is `spec.GRANTS`, because a second list of
what `strong` means is how one repo ends up with two answers.
"""
import hashlib
import re
from pathlib import Path

import yaml

from agentweft.flow import reader, spec

from . import workflow

REQUIRED = ("project",)
# "missing project" read as the project itself being missing
NEEDS = {"project": "needs a top-level `project:` block with at least"
                    " `name:` under it, as in"
                    " agentweft/orchestrate/project.example.yml"}
NEEDS_NAME = ("project: needs a `name:`, as in"
              " agentweft/orchestrate/project.example.yml")
KNOWN = ("project", "read_first", "standards", "coverage", "gates", "roles",
         "fence", "spec", "connectors", "env", "commits", "tests")
# the one word `commits:` takes here. the modes a run commits in are the
# flow's to say (`runner/commits.py`)
NEVER = "never"
ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PROJECT_KNOWN = ("name", "stack")
FENCE_KNOWN = ("skip",)
STANDARDS_KNOWN = ("forbidden", "immediate_reject")
REJECT_KNOWN = ("rule", "pattern")
COVERAGE_KNOWN = ("critical", "overall")
ROLE_KNOWN = ("tier", "tools")
# the copy of project.yml a run keeps in runs/<id>/, for a resume
KEPT = "project.yml"
# a project file that may live outside the place
FLAG = "--project"
# the sha256 the file at FLAG had when the operator agreed to it in a session
AGREED = "--project-hash"
COMPLAINS = "project.yml: "

# a path as it appears in a prompt: something in backticks with a separator in
# it. crude, and it only has to find the thing the file exists to take away.
PATH = re.compile(r"`([^`\s]+/[^`\s]+)`")
DRIVE = re.compile(r"[A-Za-z]:")


def in_prose(text):
    """-> the paths a prompt names, sorted, deduplicated."""
    return sorted(set(PATH.findall(text)))


def path(place=None):
    """-> the project.yml of the codebase in `place`, the run's workdir."""
    return Path(place or ".") / workflow.ROOT[0] / "project.yml"


class Unreadable(ValueError):
    """a project.yml that cannot be read, said in one line that names it."""


class Held(object):
    """project.yml as a run read it when it started. the gates, the fence and
    the name check read this, so a step that rewrites the file does not
    rewrite the program that checks it. `named` is True for a file the
    operator named with --project, read in place of the place's own."""

    __slots__ = ("path", "text", "named")

    def __init__(self, where, text, named=False):
        self.path = where
        self.text = text
        self.named = named

    def called(self):
        """-> the one name a message gives the file: `project.yml` for the
        place's own, the path of one the operator named."""
        return str(self.path) if self.named else KEPT

    def read(self):
        whose = self.called() + ": "
        try:
            data = reader.read(self.text)
        except yaml.YAMLError as e:
            raise Unreadable(whose + reader.said(e))
        except ValueError as e:
            raise Unreadable(whose + "not yaml as written: " + str(e))
        bad = check(data or {})
        if bad:
            raise ValueError(whose + "; ".join(bad))
        return Project(data)

    def said(self):
        """-> the head's line on a file named with --project, "" for the
        place's own."""
        return "" if not self.named else (
            "project file: " + str(self.path) + " (" + FLAG + ", in place of"
            " the place's own).")

    def sha256(self):
        """-> the hash of what the run reads of the file."""
        return hashlib.sha256((self.text or "").encode("utf-8")).hexdigest()

    def spec(self):
        """-> the spec globs the file names, None when there is no file or
        it names none."""
        return None if self.text is None else self.read().spec()

    def commits(self):
        """-> NEVER when the file says the project takes no commit from a
        run, None when there is no file or it does not say."""
        return None if self.text is None else self.read().commits()


def _text(where):
    """-> the text of the project file at `where`, one another process holds
    for a moment waited for (`manifest.read_again`)."""
    from agentweft.runner import manifest

    text = manifest.read_again(where).decode("utf-8")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _refused(where, e):
    return str(where) + " cannot be read: " + (e.strerror or str(e))


def _text_or_none(where):
    """-> `_text`, None only when no file is there. raises Unreadable for one
    that is there and cannot be read, a link that leads nowhere among them:
    read as none, all it says would fall away without a word."""
    try:
        return _text(where)
    except (FileNotFoundError, NotADirectoryError) as e:
        if Path(where).is_symlink():
            raise Unreadable(COMPLAINS + _refused(where, e))
        return None
    except OSError as e:
        raise Unreadable(COMPLAINS + _refused(where, e))
    except UnicodeDecodeError:
        raise Unreadable(COMPLAINS + "not utf-8 text")


def hold(place=None, file=None):
    """-> what project.yml in `place` says now, text None when there is none;
    or what `file` says, a path the operator named, which has to be there.
    raises ValueError naming a file that cannot be read."""
    if file is not None:
        try:
            where = Path(file).resolve()
            if not where.is_file():
                raise ValueError(str(where) + " is not a file")
            return Held(where, _text(where), named=True)
        except (OSError, ValueError) as e:
            raise ValueError(FLAG + ": " + (
                str(file) + " is not UTF-8" if isinstance(e, UnicodeError)
                else _refused(file, e) if isinstance(e, OSError)
                else str(e)))
    where = path(place)
    return Held(where, _text_or_none(where))


def keep(folder, held):
    if held is not None and held.text is not None:
        (Path(folder) / KEPT).write_text(held.text, encoding="utf-8")


def kept(folder, place=None, file=None):
    """-> the copy an earlier leg of the run held, its text None when it held
    none: every leg keeps the file it held, so a leg with none in its folder
    started with none, and a project.yml a step made since is not read as the
    one the run started with. `file` is the path the run was given with
    --project, None for the place's own: that run held a text, so a copy
    that is gone is refused, never read as none. one that cannot be read is
    refused for either (`Unreadable`)."""
    text = _text_or_none(Path(folder) / KEPT)
    if file is None:
        return Held(path(place), text)
    if text is None:
        raise ValueError("the copy of " + str(file) + " the run held, "
                         + str(Path(folder) / KEPT) + ", is gone, so what it"
                         " started with is not known")
    return Held(Path(file), text, named=True)


def example():
    return workflow.root() / "project.example.yml"


class Project(object):
    """one codebase's answers. every accessor gives back nothing rather than

    raising, because a project file is allowed to be silent about a role, a
    gate or a number - silence means the shipped default, not an error.
    """

    __slots__ = ("raw", "name", "stack")

    def __init__(self, raw):
        self.raw = raw
        said = raw.get("project") or {}
        self.name = said.get("name", "")
        self.stack = list(said.get("stack") or [])

    def _block(self, key, name):
        return (self.raw.get(key) or {}).get(name)

    def read_first(self, role):
        return list(self._block("read_first", role) or [])

    def standards(self, kind):
        """-> the prose, a checked rule's sentence included, so a role still

        hears every rule and not only the ones nothing can check.
        """
        return [s["rule"] if isinstance(s, dict) else s
                for s in self._block("standards", kind) or []]

    def rejects(self):
        """-> (rule, pattern) for the immediate_reject rules a gate can check."""
        return [(s["rule"], s["pattern"])
                for s in self._block("standards", "immediate_reject") or []
                if isinstance(s, dict)]

    def coverage(self, kind):
        return self._block("coverage", kind)

    def gate(self, name):
        return list(self._block("gates", name) or [])

    def gates(self):
        """-> the names of the gates it declares, sorted."""
        return sorted(self.raw.get("gates") or {}, key=str)

    def role(self, name):
        return dict(self._block("roles", name) or {})

    def fence(self):
        """-> the globs the fence skips, or None when the file declares no
        fence. an empty list is a fence that skips nothing."""
        if self.raw.get("fence") is None:
            return None
        return list(self.raw["fence"].get("skip") or [])

    def spec(self):
        """-> the globs, from the top of the place, that name its spec files,
        or None when the file names none and the default stands."""
        if self.raw.get("spec") is None:
            return None
        return list(self.raw["spec"])

    def env(self):
        """-> the variables the project's own tests read, which a `.env`
        inside the place may set for the gates' child only."""
        return list(self.raw.get("env") or [])

    def commits(self):
        return self.raw.get("commits")

    def tests(self):
        """-> the suites it declares, as written (`guardrails/suites.py`)."""
        return list(self.raw.get("tests") or [])


def _strings(bad, where, value):
    if not isinstance(value, list):
        bad.append(where + " should be a list")
        return
    for item in value:
        if not isinstance(item, str):
            bad.append(where + ": " + str(item) + " should be str")


def _mapping(bad, where, value):
    if isinstance(value, dict):
        return True
    bad.append(where + " should be a mapping")
    return False


def _unknown(bad, where, block, allowed):
    for key in block:
        if key not in allowed:
            bad.append(where + "unknown key " + str(key))


def _check_project(bad, block):
    if not _mapping(bad, "project", block):
        return
    _unknown(bad, "project: ", block, PROJECT_KNOWN)
    if "name" not in block:
        bad.append(NEEDS_NAME)
    elif not isinstance(block["name"], str):
        bad.append("project: name should be str")
    if block.get("stack") is not None:
        _strings(bad, "project: stack", block["stack"])


def _check_read_first(bad, block):
    if not _mapping(bad, "read_first", block):
        return
    for role, paths in block.items():
        _strings(bad, "read_first: " + str(role), paths)


def _check_standards(bad, block):
    if not _mapping(bad, "standards", block):
        return
    _unknown(bad, "standards: ", block, STANDARDS_KNOWN)
    if block.get("forbidden") is not None:
        _strings(bad, "standards: forbidden", block["forbidden"])
    rules = block.get("immediate_reject")
    if rules is None:
        return
    where = "standards: immediate_reject"
    if not isinstance(rules, list):
        bad.append(where + " should be a list")
        return
    for rule in rules:
        if isinstance(rule, dict):
            _check_reject(bad, where, rule)
        elif not isinstance(rule, str):
            bad.append(where + ": " + str(rule) + " should be str")


def _check_reject(bad, where, rule):
    if not isinstance(rule.get("rule"), str):
        bad.append(where + ": missing rule")
        return
    where += ": " + rule["rule"]
    _unknown(bad, where + ": ", rule, REJECT_KNOWN)
    pattern = rule.get("pattern")
    if pattern is None:
        bad.append(where + ": missing pattern")
    elif not isinstance(pattern, str):
        bad.append(where + ": pattern should be str")
    else:
        try:
            re.compile(pattern)
        except re.error as e:
            bad.append(where + ": pattern does not compile, " + str(e))


def _check_coverage(bad, block):
    if not _mapping(bad, "coverage", block):
        return
    _unknown(bad, "coverage: ", block, COVERAGE_KNOWN)
    for key in COVERAGE_KNOWN:
        got = block.get(key)
        if got is None:
            continue
        # `critical: yes` loads as True, and True IS an int in python, so
        # without this it passes the type check and then passes the range
        # check as 1 - a coverage floor of one percent that nobody typed.
        if isinstance(got, bool) or not isinstance(got, int):
            bad.append("coverage: " + key + " should be int")
        elif not 0 <= got <= 100:
            bad.append("coverage: " + key + " should be 0 to 100")


def _check_gates(bad, block):
    if not _mapping(bad, "gates", block):
        return
    for name, argv in block.items():
        where = "gates: " + str(name)
        if not isinstance(argv, list):
            bad.append(where + " should be a list")
            continue
        if not argv:
            bad.append(where + " is empty")
        _strings(bad, where, argv)


def _check_roles(bad, block):
    if not _mapping(bad, "roles", block):
        return
    for role, said in block.items():
        where = "roles: " + str(role)
        if not _mapping(bad, where, said):
            continue
        if spec.OLD_KEY in said:
            bad.append(where + ": " + spec.old_key(said[spec.OLD_KEY]))
        _unknown(bad, where + ": ", {k: v for k, v in said.items()
                                     if k != spec.OLD_KEY}, ROLE_KNOWN)
        if said.get("tier") is not None:
            bad.extend(where + ": " + c for c in spec.tier_refused(said["tier"]))
        # `is not None` rather than truthiness: `tools: []` is a role saying it
        # may touch nothing, which is a grant and not a missing one.
        if said.get("tools") is not None:
            if not isinstance(said["tools"], list):
                bad.append(where + ": tools should be a list")
            else:
                for tool in said["tools"]:
                    if tool not in spec.GRANTS:
                        bad.append(where + ": no such tool " + str(tool)
                                   + ". there is: " + ", ".join(spec.GRANTS))


def _check_fence(bad, block):
    if not _mapping(bad, "fence", block):
        return
    _unknown(bad, "fence: ", block, FENCE_KNOWN)
    if block.get("skip") is not None:
        _strings(bad, "fence: skip", block["skip"])


SPEC_SHAPE = "a glob from the top of the place"


def out_of_shape(glob):
    """whether a spec glob can name no file of the place: a full path, one
    that climbs out, a backslash, or an empty or `.` part, which no path of
    the place holds."""
    return "\\" in glob or DRIVE.match(glob) is not None \
        or any(part in ("", ".", "..") for part in glob.split("/"))


def _check_spec(bad, block):
    if not isinstance(block, list):
        bad.append("spec: should be a list")
        return
    if not block:
        bad.append("spec: names no file; leave it out for the default")
    for glob in block:
        if not isinstance(glob, str):
            bad.append("spec: " + str(glob) + " should be str")
        elif out_of_shape(glob):
            bad.append("spec: " + glob + " should be " + SPEC_SHAPE)


def _check_connectors(bad, block):
    from agentweft.providers import connectors

    bad.extend("connectors: " + c for c in connectors.check_project(block))


def _check_env(bad, block):
    if not isinstance(block, list):
        bad.append("env: should be a list")
        return
    for name in block:
        if not isinstance(name, str) or not ENV_NAME.match(name):
            bad.append("env: " + str(name) + " should be a variable name")


def _check_commits(bad, said):
    if said != NEVER:
        bad.append("commits: should be " + NEVER + ", or left out, not "
                   + repr(said) + ". what a run commits is the flow's"
                   " `commits:`")


def _check_tests(bad, block):
    from agentweft.guardrails import suites

    bad.extend("tests: " + c for c in suites.check(block))


CHECKS = (("project", _check_project), ("read_first", _check_read_first),
          ("standards", _check_standards), ("coverage", _check_coverage),
          ("gates", _check_gates), ("roles", _check_roles),
          ("fence", _check_fence), ("spec", _check_spec),
          ("connectors", _check_connectors), ("env", _check_env),
          ("commits", _check_commits), ("tests", _check_tests))


def check(raw):
    """-> list of complaints, in flow.yaml's words and in the file's order."""
    if not isinstance(raw, dict):
        return ["should be a mapping"]
    bad = []
    for key in REQUIRED:
        # `is None` rather than `not in`: a bare `project:` with nothing under
        # it is in the file and answers for nothing, which is the same hole as
        # leaving it out and would otherwise pass.
        if raw.get(key) is None:
            bad.append(NEEDS[key])
    # the one block whose presence is the switch, so a bare `fence:` would
    # otherwise read as a fence and run as none.
    if "fence" in raw and raw["fence"] is None:
        bad.append("fence: should be a mapping, {} for one that skips nothing")
    # a bare `commits:` would otherwise read as a project that takes commits
    if "commits" in raw and raw["commits"] is None:
        _check_commits(bad, None)
    # a bare `tests:` would otherwise run the flow's pytest
    if "tests" in raw and raw["tests"] is None:
        _check_tests(bad, None)
    _unknown(bad, "", raw, KNOWN)
    for key, checker in CHECKS:
        if raw.get(key) is not None:
            checker(bad, raw[key])
    return bad


def load(raw):
    bad = check(raw)
    if bad:
        raise ValueError(COMPLAINS + "; ".join(bad))
    return Project(raw)


def read(p=None):
    """the file the way a flow file is read: one reader, duplicate keys refused.

    two `gates:` blocks under safe_load would keep the last, which is a file
    running half of what it says it runs - and the gates are the half that is
    supposed to be impossible to ignore.
    """
    p = p or path()
    return load(reader.read(p.read_text(encoding="utf-8")) or {})


def pre_work(agent, proj=None):
    """what one seat is actually handed to read first.

    -> `proj`'s own answer when it has one, in the order it gives it. the
    seat's own prose otherwise, found the way `hardcoded()` finds it: a
    project silent about a role is not a project with nothing to read, it is
    one nobody has answered for yet.
    """
    said = proj.read_first(agent.name) if proj is not None else []
    if said:
        return said
    if not agent.prompt().exists():
        return []
    return in_prose(agent.prompt().read_text(encoding="utf-8"))


def hardcoded(wf=None):
    """seats whose own prompt names a path. -> the seats, in workflow order.

    countable rather than raised, the same as `ungranted()` and `misnamed()`:
    it is a gap in the prompt files, not a failure of a loader. this is the
    number the file exists to bring down, and nothing brings it down yet.
    """
    wf = wf or workflow.load()
    out = []
    for phase in wf.phases:
        for agent in phase.agents:
            prompt = agent.prompt()
            if prompt.exists() and in_prose(prompt.read_text(encoding="utf-8")):
                out.append(agent)
    return out

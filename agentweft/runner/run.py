"""everything a step needs for one run, and the step itself."""
import copy
import json
import re
import threading
import time
from pathlib import Path

from agentweft.roles import resolver

from .config import asks_for_verdict, declared, fanout_step, verdict, where
from agentweft import providers
from agentweft.flow.spec import (MID_BUILD, RED_PROOF, REVIEWER,
                                 TEST_STOPS, brief_on, continues,
                                 check_project_gates, grant_of, lead_of,
                                 off_lead, own_steps, step_id, step_name,
                                 steps_named)
from agentweft.guardrails import (baseline, boundary, briefing, defaults,
                                  fence, gates, redact, redorder, rulings,
                                  shellwrite, snapshot, specfiles, starttests,
                                  suites, testedits, testledger, testlog,
                                  worktree)
from agentweft.guardrails import writes as bounds
from agentweft.guardrails.gates.base import OBSERVED, Result
from agentweft.guardrails.gates.redtest_gate import named_test, truth
from agentweft.guardrails import factsguard, factsread
from agentweft.guardrails.shellwrite import other_share
from agentweft.orchestrate import decisions, facts, project, synthesise
from agentweft.guardrails.budget import Budget
from agentweft.guardrails import police, sacrifice

from .handoff import (EMPTY, Handoff, back, on_record, parse, to_files,
                      transcript)
from . import brief as kept
from . import investigate
from .errors import Fatal, Outage, kind_of
from . import goal, prompts
from .prompts import load_prompt
from . import commits
from . import (acceptance, cachelife, considered, consult, fan, levels,
               manifest, models, retro, ruling, warm)
from . import settings
from . import stands
from . import state
from . import summary
from . import testmap
from . import trace
from . import wrongtest


# seconds after which a kept session is not carried on: the place and the
# files its earlier reads saw have had time to move on
STALE = 24 * 3600
# the step whose `fold:` line takes tickets into the run's plan
PLANNER = "planner.md"
CHILD_HOME = "child-home"
# half of a surrogate pair, which json can spell and utf-8 cannot, and NUL,
# which no path and no argument of a program can hold
UNWRITABLE = re.compile("[\ud800-\udfff\0]")


def writable(text):
    """-> `text` with the replacement character for each character it could
    not be saved, or handed to a program, with."""
    return UNWRITABLE.sub("\ufffd", text)


def mend(said):
    """make what `said`, a reply or the error a call ended on, gives as text
    `writable`: the stop, the handoff and the step line all quote it."""
    for field in ("text", "detail", "outage", "resets"):
        text = getattr(said, field, None)
        if isinstance(text, str) and UNWRITABLE.search(text):
            setattr(said, field, writable(text))
    if isinstance(said, Exception):
        said.args = tuple(writable(a) if isinstance(a, str) else a
                          for a in said.args)


def spec_paths(workdir):
    """-> the spec files in the place, by path from it."""
    root = Path(workdir)
    out = []
    for glob in snapshot.spec_globs():
        if project.out_of_shape(glob):
            continue
        try:
            hits = sorted(root.glob(glob))
        except (OSError, ValueError, NotImplementedError):
            continue
        for hit in hits:
            inside = sorted(p for p in hit.rglob("*") if p.is_file()) \
                if hit.is_dir() else [hit] if hit.is_file() else []
            for p in inside:
                rel = p.relative_to(root).as_posix()
                if rel not in out:
                    out.append(rel)
    return out


def _from(path, root):
    """-> `path` from `root`, "" when it is not under it."""
    try:
        return Path(path).resolve().relative_to(
            Path(root).resolve()).as_posix()
    except (ValueError, OSError, TypeError):
        return ""


def replays(fm):
    """whether any step of the flow has a red-first gate, which needs the
    place as the run found it."""
    return any(g.get("gate") == "red-first" for s in fm.steps
               for g in (s.get("gates") or []))


class Run(object):
    """everything a step needs, built once. fm and by_role were being threaded
    through five functions just so two of them could read a timeout."""

    def __init__(self, flow, fm, by_role, provider=None, workdir=None,
                 task=None, chosen=None, efforts=None, held=None,
                 routes=None, connector=None):
        self.flow = flow
        self.chosen = dict(chosen or {})
        self.efforts = dict(efforts or {})
        self.ups = {}
        self.fm = fm
        self.task_text = task
        self.by_role = by_role
        self.workdir = where(fm, workdir)
        self.timeout = int(settings.get("timeout", flow=fm))
        self.retries = int(settings.get("retries", flow=fm))
        self.fan = fanout_step(flow)
        self.produced = {}
        self.folder = None
        self.reuse = {}
        self.answers = {}
        self.attempts = []
        self.gate_said = {}
        self.ruled = {}
        # every answer each step was given in the run, over its legs
        self.told = {}
        self.ranking = ""
        self.budget = Budget(*defaults.for_flow(fm))
        self.budget.retro = retro.on(fm or {})
        if self.budget.retro and self.budget.max_calls \
                and (fm or {}).get("max_calls") is None:
            self.budget.max_calls += 1
        self.caps = {}
        self.project = held or project.hold(self.workdir)
        self.suites = suites.declared(self.project)
        fm = self.fm = suites.apply(fm, self.project)
        self.ledger = testledger.Ledger(self)
        self.ledger.on(fm)
        named = providers.connectors.declared(fm, self.project)
        self.connectors = named
        # an override replaces the per-step ones too. half a run on the pinned
        # provider and half on the flow's own is not a comparison of anything.
        if isinstance(provider, providers.Provider):
            pinned = provider
            pinned.where = self.workdir
        else:
            pinned = providers.build(provider, where=self.workdir,
                                     connectors=named) if provider else None
        if pinned:
            self.pin(fm, provider, pinned, named)
        else:
            self.route(fm, routes, connector, named)
        # before anything takes the place's start: what heal rewrites is the
        # runner's, not a change any step made
        self.facts = factsguard.Store(self.workdir,
                                      cap=factsguard.cap_of(fm),
                                      tickets=factsguard.tickets_of(fm),
                                      off=factsguard.lane_off(fm),
                                      own=state.RUNS)
        self.healed = self.heal_facts()
        self.briefed = briefing.digest(self.workdir)
        self.handed = briefing.handed(self.workdir, self.briefed)
        bad = check_project_gates(fm.steps, self.workdir, self.project)
        if bad:
            raise ValueError(flow + "/flow.yaml is wrong: " + "; ".join(bad))
        bad = self.cuts_a_check()
        if bad:
            raise ValueError(flow + "/flow.yaml is wrong: " + "; ".join(bad))
        self.fence = fence.at(self.workdir, own=state.RUNS, held=self.project)
        snapshot.project_globs = self.project.spec()
        snapshot.suite_config = suites.configs(self.suites, self.workdir)
        self.start = None
        self.suite = baseline.mode(fm)
        self.baseline = None
        if replays(fm) or self.suite == baseline.ON:
            worktree.prune(self.workdir)
        bad = settings.unread(fm)
        if bad:
            raise ValueError("; ".join(bad))
        self.commits = commits.mode(fm)
        self.unmoved = None
        if self.project.commits() == project.NEVER:
            if self.commits != commits.NONE:
                raise ValueError(
                    self.project.called()
                    + " says commits: never, and the flow (or "
                    + settings.env_name("commits") + ") says commits: "
                    + self.commits + ". this project takes no commit from a"
                    " run: run it with commits: none")
            self.unmoved = commits.Unmoved(self.workdir,
                                           file=self.project.called())
        if replays(fm) or bounds.declared(fm) or fm.get("spec_files") \
                or self.suite == baseline.ON or self.reads_spec() \
                or self.commits != commits.NONE:
            self.start = snapshot.take(self.workdir, own=state.RUNS)
        self.order = redorder.Order(self.start,
                                    additions=fm.get("spec_files")
                                    == specfiles.ADDITIONS,
                                    cmd=redorder.test_command(fm),
                                    own=own_steps({RED_PROOF: fm.get(
                                        RED_PROOF), "steps": fm.steps}))
        self.committer = commits.Committer(commits.NONE, None)
        # what a gate ran and saw, by step, handed to the steps after it
        self.proven = {}
        self.tree = summary.tree(self.workdir)
        # every MUST NOT MISS line any step handed over, as (role, line): a
        # constraint read from the spec by the first step binds the last
        self.constraints = []
        # what the lines each of them cites read as when it was handed over
        # (`stands.seen`), by the constraint
        self.seen_at = {}
        # every QUESTION line any step asked, as (role, question)
        self.questions = []
        # those of them an earlier leg stopped on and the operator answered
        self.answered_asks = []
        self.brief = kept.Brief(self.workdir, [step_id(s) for s in fm.steps])
        self.brief.stands = self.stands
        # the step that first wrote each test file, by path from the place
        self.authors = {}
        self.test_seen = {}
        # the steps that changed each product file, by path from the top of
        # the repo
        self.code_by = {}
        self.start_green = {}
        # the step a question goes to before the operator, and what it
        # decided, by question; `lead_off` when the lead is a library role
        # that no step of the route plays
        off = off_lead(fm)
        self.lead = lead_of(fm) or off
        self.lead_off = self.lead is not None and self.lead == off
        self.retro_edits = retro.edits_mode(fm or {})
        # a cap the flow or the operator set before the page existed has no
        # call for it: the page is asked there only when the cap has room,
        # never kept for
        unset = (fm or {}).get("max_calls") is None
        self.budget.lead_page = retro.pages(fm, self.lead) and not (
            unset and settings.from_env("max_calls") is not None) and (
            unset or (fm or {}).get(retro.EDITS) is not None)
        if self.budget.lead_page and self.budget.max_calls and unset:
            self.budget.max_calls += 1
        self.led = {}
        self.kept = rulings.Kept(self.workdir)
        self.kept.also.append(self.facts)
        self.forged = {}
        # the session each `continue: resume` step carries on, by step, and
        # the steps in a call now; the warmer reads both from its own thread,
        # and leaves the warm calls it made in `warm_calls`, by step
        self.sessions = {}
        self.busy = set()
        self.warm_calls = {}
        # what `cachelife` reads beside the flow: whether `--keep-warm` is on,
        # and the seconds the run's gates' commands took
        self.keeps_warm = False
        self.command_took = {}
        self.lock = threading.Lock()
        self.record = None
        self.policing = police.mode(fm)
        self.network = police.allowed(fm)
        self.policed = []
        self.police_lines = {}
        self.police_lock = threading.Lock()
        self.shadowed = []
        self.shadow_read = 0
        self.shadow_unread = 0
        self.told_read = []
        self.retro_seen = None

    def own_calls(self, fm):
        """-> [(step id, grant)] for every call the runner makes itself."""
        out = [(retro.STEP, retro.GRANT)] if retro.on(fm) else []
        if acceptance.on(fm):
            out.append((acceptance.STEP, acceptance.GRANT))
        off = off_lead(fm)
        if consult.cap_of(fm) or off:
            for role in consult.ROLES:
                if not consult.cap_of(fm) and consult.step_of(role) != off:
                    continue
                out.append((consult.step_of(role), consult.GRANT))
        return out

    def pin(self, fm, provider, pinned, named):
        """every call on the one provider the caller pinned: half a run on
        it and half on the flow's own is not a comparison of anything."""
        self.provider = pinned
        self.by_step = {}
        given = isinstance(provider, providers.Provider)
        for s in fm.steps:
            grant = grant_of(s)
            if not s.get("provider") and grant is None and \
                    not models.choose(s, fm, self.chosen)[0]:
                continue
            self.by_step[step_id(s)] = providers.build(
                provider, where=self.workdir, grant=grant,
                connectors=named) if grant is not None and not given \
                else pinned
        for sid, grant in self.own_calls(fm):
            self.by_step[sid] = pinned if given else providers.build(
                provider, where=self.workdir, grant=grant, connectors=named)

    def route(self, fm, routes, connector, named):
        """each call's provider made from its route (`providers/route.py`),
        the same routes the run's table is made of; `routes` None reads them
        here. calls on one route with no grant share one provider."""
        from agentweft.providers import route as routing

        from . import selection

        world = routing.world(named)
        if routes is None:
            routes = dict(selection.asks(fm, self.chosen, self.efforts,
                                         connector))
            routes = dict((sid, routing.route(a, world))
                          for sid, a in routes.items())
        shared = routing.route(routing.Ask(
            own_call=True, flow=fm.name, flow_provider=fm.get("provider"),
            run_connector=connector), world)
        self.provider = self.made(shared, None)
        self.by_step = {}
        for s in fm.steps:
            r = routes[step_id(s)]
            grant = grant_of(s)
            asked, source = models.choose(s, fm, self.chosen)
            if grant is None and not asked and r.block == shared.block:
                continue
            p = self.made(r, grant)
            if asked:
                p.choice = {"role": s["role"], "asked": asked, "from": source,
                            "applies": p.chooses_model()}
            self.by_step[step_id(s)] = p
        for sid, grant in self.own_calls(fm):
            self.by_step[sid] = self.made(routes[sid], grant)

    def made(self, r, grant):
        from agentweft.providers import route as routing

        return routing.construct(r, self.workdir, grant)

    def heal_facts(self):
        """-> what `facts.heal` changed in the place's facts, each printed. a
        store that cannot be read or written is said, and the run goes on."""
        try:
            made = self.facts.heal()
        except (OSError, ValueError) as e:
            print("facts: not healed: " + type(e).__name__ + ": " + str(e))
            return []
        for change in made:
            print("facts: " + str(change))
        return made

    def conformed(self, step):
        """-> (a line per fact whose check ran because `step` changed a file
        in its scope, the gate the flow's `conformance: fail` makes of them
        or None). a broken check warns by default; with fail it fails the
        step, and one that could not run passes saying so, never as a check
        that held. a store that cannot be read is said, and checks nothing."""
        store = getattr(self, "facts", None)
        if store is None or not hasattr(store, "conform"):
            return [], None
        fail = (getattr(self, "fm", None) or {}).get("conformance") == "fail"
        try:
            lines = store.conform(again=fail)
        except (OSError, ValueError) as e:
            print("facts: checks not run after " + step + ": "
                  + type(e).__name__ + ": " + str(e))
            return [], None
        breaches = getattr(self, "breaches", None)
        if breaches is None:
            breaches = self.breaches = {}
        for c in lines:
            print("  conformance " + c["fact"] + " " + c["result"]
                  + (": " + c["said"] if c["said"] else ""))
            if c["result"] == "broken":
                breaches[c["fact"]] = dict(c)
            elif c["result"] == "held":
                breaches.pop(c["fact"], None)
        if not fail or not lines:
            return lines, None
        broken = [c for c in lines if c["result"] == "broken"]
        unrun = [c for c in lines if c["result"] == "could not run"]
        said = "; ".join(c["fact"] + " on " + ", ".join(c["scope"]) + ": "
                         + c["claim"] + "; " + c["check"] + " - " + c["said"]
                         for c in broken or unrun)
        if broken:
            return lines, Result("conformance", False, said)
        if unrun:
            return lines, Result("conformance", True, said,
                                 issue="could not run a fact's check: " + said)
        return lines, None

    def decided(self):
        """-> the rulings in decisions.md the runner has on record."""
        kept = getattr(self, "kept", None)
        if kept is None:
            return decisions.read(Path(self.workdir))
        return kept.read()

    def spec_rulings(self):
        """-> the rulings that can let a spec line change, or a start test
        change in its file or its result: every one on record but the
        lead's, this run's or an earlier one's, which decides inside
        them."""
        kept = getattr(self, "kept", None)
        if kept is None:
            return [d for d in self.decided() if not rulings.by_lead(d)]
        return kept.read(but=(rulings.LEAD,))

    def rule(self, decided, why, by, **more):
        """write a ruling to decisions.md and to the runner's own record. a
        step that asked and acts on it is held to the file as the runner
        left it, not as it was before the step's first go. `more` goes on
        the record's entry (`rulings.Kept.record`)."""
        kept = getattr(self, "kept", None)
        if kept is None:
            path = decisions.record(Path(self.workdir), decided, why)
            data = snapshot._read(path)
        else:
            path = kept.record(decided, why, by, **more)
            data = kept.data
        order = getattr(self, "order", None)
        if order is not None:
            order.runner_wrote(path, data)
        return path

    def tell(self, step, answer):
        """hand `step`, at the end of its prompt from its next go on,
        `answer`, what its question was told, after each answer it was given
        before in this run (`ruling.earlier`), and keep it for a later leg."""
        from .asking import keep_state

        before = self.told.setdefault(step, [])
        self.ruled[step] = ruling.earlier(before) + answer
        before.append(answer)
        keep_state(self)

    def amended(self, asker, answer):
        """keep `answer`, one that amends the request, as the newest that
        `asker` and each step answered before were given: what it takes back
        may be in an answer of any of them."""
        from .asking import keep_state

        self.told.setdefault(asker, [])
        for given in self.told.values():
            given.append(answer)
        keep_state(self)

    def held_rulings(self, step):
        """note why `step` fails when it changed decisions.md."""
        kept = getattr(self, "kept", None)
        said = kept.check(step) if kept is not None else ""
        if said:
            forged = getattr(self, "forged", None)
            if forged is None:
                forged = self.forged = {}
            forged[step] = said

    def look(self):
        """note the place as it is before a step runs, when the run keeps a
        snapshot of it to compare with."""
        start = getattr(self, "start", None)
        self.looked = start.hashes() if start is not None and start.hashed \
            else None

    def changed_tree(self):
        """-> whether the place differs from when `look` last saw it. False
        when the run keeps no snapshot: it cannot tell."""
        looked = getattr(self, "looked", None)
        return looked is not None and self.start.hashes() != looked

    def changed_in_step(self, rel, data):
        """whether the step that just ran changed the file at `rel`, from the
        top of the place, which holds `data` now: read against the snapshot
        `look` took before it when the run keeps one; else False when git
        shows the file as it was when the run started; None when neither can
        tell."""
        start, looked = getattr(self, "start", None), \
            getattr(self, "looked", None)
        target = Path(self.workdir) / rel
        if start is not None and looked is not None:
            top = _from(target, start.root)
            before = next((d[top] for d in looked if top in d), None) \
                if top else None
            if before is not None:
                return before != snapshot._sha(data)
        tree = getattr(self, "tree", None)
        if tree is None or not tree.git or not tree.start:
            return None
        top = _from(target, tree.root)
        if not top or top in tree.dirty:
            return None
        was = snapshot._git(tree.root, "show", tree.start + ":" + top,
                            text=False)
        if was is None or was.replace(b"\r\n", b"\n") != \
                data.replace(b"\r\n", b"\n"):
            return None
        return False

    def wrote_code(self, step):
        """note `step` as a writer of each product file that differs from
        what `look` saw before it ran."""
        looked = getattr(self, "looked", None)
        if looked is None:
            return
        was, now = looked[2], self.start.hashes()[2]
        for rel in sorted(set(was) | set(now)):
            if was.get(rel) != now.get(rel):
                steps = self.code_by.setdefault(rel, [])
                if step not in steps:
                    steps.append(step)

    def wrote_tests(self, step):
        """note `step` as the writer of each test file it made or changed."""
        start = getattr(self, "start", None)
        if start is None or not start.hashed:
            return
        looked = getattr(self, "looked", None)
        for rel, now in start.test_changes():
            sha = snapshot._sha(now)
            if self.test_seen.get(rel) == sha:
                continue
            # a test an earlier leg left is as it was before this step, and
            # is the step's that writes tests, where the flow names one
            if looked is not None and looked[0].get(rel) == sha \
                    and wrongtest.author({}, self.fm, step, rel):
                continue
            self.test_seen[rel] = sha
            self.authors.setdefault(start.from_place(rel), step)

    def wrong_back(self, step, writer, tests, told):
        """send the tests `step` called wrong back to `writer`: the claims at
        the end of its prompt, and the red proof they gave dropped
        (`Order.called_wrong`), so the corrected tests have to be shown red
        again before product code. each claim goes with its test: it is the
        ruling a test whose red cannot be shown again is rewritten under."""
        self.gate_said[writer] = told
        self.ups[writer] = self.ups.get(writer, 0) + 1
        if writer != step:
            self.gate_said[step] = wrongtest.back_to(writer, tests)
        ruled = {}
        for test, why, spec in wrongtest.claims(told):
            ruled.setdefault(test.partition("::")[0],
                             testlog.hidden(step + " called it wrong by "
                                            + spec
                                            + (" (" + why + ")" if why
                                               else "")))
        self.order.called_wrong(set(
            redorder.norm(t.partition("::")[0]) for t in tests), ruled)

    def keep_in(self, folder, origin=None):
        """every provider of this run notes a refused shell write in folder,
        hands a file's facts on a read from the index written there, and
        passes the place's instruction files from the brief written there.
        a step on a route that takes no login starts the cli in the config
        folder of the run's first leg (`origin`, this one when None), so a
        session a later leg carries on is where it was written."""
        from . import handoff

        index = self.facts_index(folder)
        read = {"place": Path(self.workdir).resolve().as_posix(),
                "index": index.as_posix(),
                "log": (Path(folder) / factsread.FILE).as_posix()} \
            if index is not None else None
        brief = briefing.write(folder, getattr(self, "handed", ()))
        home = (Path(folder).parent / origin if origin else Path(folder)) \
            / CHILD_HOME
        handoff.HOMES[:] = [str(home)]
        for p in list(self.by_step.values()) + [self.provider]:
            p.denials = folder / shellwrite.FILE
            p.facts_read = read
            p.brief_file = brief
            p.child_home = home

    def read_facts(self, tried, used):
        """the facts the on-read hook handed in `tried`'s sessions join the
        ones its brief handed, on its line's `facts_attached`."""
        read = getattr(used, "facts_read", None)
        if not read:
            return
        found = factsread.attached(Path(read["log"]).parent,
                                   trace.sessions([tried]))
        if found:
            tried.facts = list(tried.facts or []) + [
                i for i in found if i not in (tried.facts or [])]

    def facts_index(self, folder):
        """-> the index of the place's live and stale facts the on-read hook
        looks a file up in, written in `folder`; None when the lane is off,
        the place has none, or the store cannot be read. `line` is the fact
        as the hook hands it, what it is and its claim (`Brief.line`); `text`
        is the whole of it, without its anchored lines: the step that opened
        the file has them in front of it. beside that go what each fact is
        (`considered.told_of`) and what the run's start healed, for a person:
        the hook reads neither."""
        self.indexed = 0
        store = getattr(self, "facts", None)
        if store is None or store.off:
            return None
        try:
            found = self.unruled([f for f in store.read() or []
                                  if f.status in (facts.LIVE, facts.STALE)])
        except (OSError, ValueError) as e:
            print("facts: no index for a read: " + type(e).__name__ + ": "
                  + str(e))
            return None
        if not found:
            return None
        plain = kept.Brief(None)
        entries = [{"id": f.id, "scopes": list(f.scopes),
                    "live": f.status == facts.LIVE,
                    "important": f.label == "important",
                    "project_wide": facts.project_wide(f),
                    "ruling": bool(f.get(kept.RULING)),
                    "line": redact.redacted(list(plain.line(f, alone=True))),
                    "text": redact.redact(plain.fact_chunk(f))}
                   for f in found]
        index = {"facts": entries}
        try:
            more = [considered.told_of(store.root, f) for f in found]
            index = {"facts": [dict(e, **m) for e, m in zip(entries, more)],
                     "healed": [[c.id, c.how] for c in
                                getattr(self, "healed", None) or ()]}
        except Exception as e:
            print("facts: the index does not say what each fact is: "
                  + type(e).__name__ + ": " + str(e))
        path = Path(folder) / factsread.INDEX
        manifest.put(path, json.dumps(index, indent=1) + "\n")
        self.indexed = len(entries)
        return path

    def rulings(self):
        """-> the decisions on record in the place, as the lines a step is
        handed, each with the question it answers."""
        return [summary.stamp_and_question(d) for d in self.decided()]

    def suite_baseline(self):
        """-> the state of the suite the run started from, read from the
        cache or run once and kept in the run's folder; None when the flow
        says `baseline: off` or there is none to have."""
        if self.suite == baseline.OFF or self.order.skip:
            return None
        if self.baseline is None:
            found, why = baseline.ensure(self.start,
                                         redorder.test_command(self.fm),
                                         state.RUNS)
            self.baseline = found or {"why": why}
            if found and self.folder is not None:
                baseline.save(found, self.folder)
        return self.baseline if "tests" in self.baseline else None

    def known_at_start(self):
        found = self.suite_baseline()
        if found is None:
            return starttests.tests_in(
                self.start, starttests.modules(self.start),
                starttests.base_of(redorder.test_command(self.fm)),
                starttests.TIMEOUT, now=False)
        return baseline.outcomes(found), ""

    def red_at_start(self, tests):
        """whether every one of `tests`, test ids a suite run named red, was
        a start test red (failed or an error, never flaky) when the run
        started, read from the outcomes the start-tests replay keeps, else
        from the run's suite baseline or one run on the start state. False
        for no tests, a run that skips tests or has no start to read, or
        outcomes it cannot read."""
        start = getattr(self, "start", None)
        order = getattr(self, "order", None)
        if not tests or start is None or not start.hashed or not start.start \
                or order is None or order.skip:
            return False
        green = self.start_green
        if "found" not in green:
            before, _ = self.known_at_start()
            if before is None:
                return False
            green["found"] = before
            green["passed"] = [t for t, (s, _) in before.items()
                               if s == "PASSED"]
        red = {t for t, (s, _) in green["found"].items()
               if s in starttests.RED}
        return all(t in red for t in tests)

    def replayed(self, step, output=""):
        """-> (the start tests' line for the record or None, (why, question)
        when a test green at the start is red now and no ruling covers it,
        else None). only after a `writes: product` step, and never when the
        run skips tests. a test `output` or another answer of this run names
        on a WRONG TEST line quoting spec lines a ruling covers, when the
        claim ties it (`claim_tied`), is covered by that ruling, as
        `tests_held` reads it, and a start test file every
        change of which a ruling covers is replayed as the run left it
        (`as_left`)."""
        if self.writes_for(step) != "product" or self.order.skip:
            return None, None
        known = None if self.suite == baseline.OFF else self.known_at_start
        as_left = self.as_left(output)
        found = starttests.replay(self.start, redorder.test_command(self.fm),
                                  green=self.start_green, known=known,
                                  as_left=as_left, keep=self.tests_kept())
        if not found.red:
            return self.leans(found.result, found, as_left), None
        decided = self.spec_rulings()
        claims = self.answered(output)
        edits = testedits.changes(getattr(self, "start", None))
        dropped = [(test, d) for _, test, how, d, _ in
                   self.edits_ruled(edits, output, decided)
                   if d is not None and how in (testedits.REMOVED,
                                                testedits.DELETED)]
        left, ruled = [], []
        for test, said in found.red:
            d = ruling.covering(decided, test, self.workdir, self.start)
            if d is None:
                d = wrongtest.ruled_claim(claims, test, self.workdir,
                                          self.start, self.spec_line_covered,
                                          self.claim_tied)
                d = d and d[0]
            if d is None:
                d = next((by for gone, by in dropped
                          if wrongtest.same_test(test, gone)
                          or wrongtest.same_test(gone, test)), None)
            if d is None:
                left.append((test, said))
            else:
                ruled.append(test + " (ruling " + summary.stamp(d) + ")")
        if not left:
            return self.leans(Result(
                starttests.NAME, True, "red now, each covered by a ruling: "
                + ", ".join(ruled)), found, as_left), None
        line = Result(starttests.NAME, False, starttests.said_of(left))
        return line, ("spec conflict: " + line.detail,
                      ruling.question_of_start_tests(step, left))

    def leans(self, line, found, as_left):
        """-> `line`, the start tests' own for the record, with what the
        replay `found` says of the red tests the run was given
        (`Order.given`): the ones that only what changed on the test side
        turned green (`starttests.leaning`) go in its `would`, observed only.
        a run that changed no product file has no line and no replay, so it
        gets one when there is something to say. what the read raises is on
        the line too and goes no further."""
        try:
            said, unknown = self.leaning(line, found, as_left)
        except Exception as e:
            said, unknown = [], [starttests.not_known(
                "the red test the run was given", testlog.hidden(
                    type(e).__name__ + ": " + " ".join(str(e).split())))]
        if said or unknown:
            if line is None:
                line = Result(starttests.NAME, True, OBSERVED + "nothing to"
                              " replay", skipped=True)
            line.detail = "; ".join([line.detail] + said + unknown)
            line.would = [starttests.LEANS + s for s in said]
        return line

    def leaning(self, line, found, as_left):
        """-> what `starttests.leaning` says of the red tests the run was
        given, ([], []) with no start commit to lay out, or where the replay
        behind `line` has none of their files red. a test the run turned red
        or changed itself is the replay's and the test-edits check's."""
        given, cmd = self.order.given()[0], redorder.test_command(self.fm)
        tests = [t for t in given and self.order.proof.get("named") or given
                 if t.partition("::")[0].endswith(".py")]
        files = {redorder.norm(t.partition("::")[0]) for t in tests}
        if not tests or not self.start.start or not starttests.base_of(cmd) \
                or line is not None and not any(
                    s in starttests.RED and redorder.norm(
                        t.partition("::")[0]) in files
                    for t, (s, _) in (found.after or {}).items()):
            return [], []
        return starttests.leaning(
            self.start, tests, cmd, as_left=as_left, keep=self.tests_kept(),
            but={t.split("[")[0] for t, _ in found.red}.union(
                t for e in testedits.changes(self.start) for t, _ in e.items))

    def spec_held(self, step, ok=True):
        """-> (the spec files' line for the record or None, (why, question,
        what the run's record keeps of the question) when a line the run
        started with is removed or rewritten and no ruling covers it, else
        None). a `read-only` flow fails the step on
        any change but of the lines `spec_opened` gives; an `additions` flow
        is only read once the step's other
        gates passed, since one that failed sends the step back anyway."""
        mode = self.fm.get("spec_files")
        if not mode:
            return None, None
        found = specfiles.changes(getattr(self, "start", None))
        if not found:
            return None, None
        if mode == specfiles.READ_ONLY:
            may = self.spec_opened()
            left = [at for rel, was, now in found
                    for at in specfiles.closed(rel, was, now, may)]
            if not may or left:
                return specfiles.read_only(step, found, may and left), None
            return specfiles.passed(found, [
                (rel, n, summary.stamp(may[(rel, n)][0]))
                for rel, was, now in found
                for n, _, _ in specfiles.lost(was, now)]), None
        if not ok:
            return None, None
        decided = self.spec_rulings()
        asked = self.runner_asked(ruling.asked_lines)
        specs, request = self.spec_paths(), self.request()
        made = self.ruled_replacement(found)
        handed = self.handed_over()
        left, ruled = [], []
        for rel, was, now in found:
            for n, line, there in specfiles.lost(was, now):
                d = ruling.spec_line_ruled(decided, line, asked, rel,
                                           request, specs, handed)
                same = self.spec_line_replaced(line, there, made) \
                    if d is None else None
                if same is not None:
                    ruled.append((rel, n, summary.stamp(same[0]) + "; "
                                  + specfiles.same_replacement(same[1],
                                                               same[2])))
                    continue
                if d is None:
                    left.append((rel, n, line, there))
                    continue
                by = ruling.files_named(d, asked, request, specs).get(rel)
                ruled.append((rel, n, summary.stamp(d) + (
                    "; " + rel + " named to change by " + by if by else "")))
        if not left:
            return specfiles.passed(found, ruled), None
        line = specfiles.held(left)
        return line, ("needs a ruling: " + line.detail,
                      ruling.question_of_spec_lines(step, left),
                      ruling.lines_asked(was for _, _, was, _ in left))

    def spec_opened(self):
        """-> {(spec file, line number at the start): (the `override:` of the
        operator's, given in this run, that lets the line change, whether the
        question it answers cites it, else its file was named to change)}
        (`ruling.opened`); {} in a flow that is not `read-only`."""
        out = {}
        if self.fm.get("spec_files") != specfiles.READ_ONLY:
            return out
        asked, handed = self.runner_asked(ruling.asked_lines), \
            self.handed_over()
        for d in self.spec_rulings():
            cites, files = ruling.opened(d, asked, handed, self.request(),
                                         self.spec_paths())
            for rel, text in specfiles.texts_at_start(self.start) \
                    if cites or files else ():
                for n, line in enumerate(text.split("\n"), 1):
                    cited = ruling.cited_at(cites, rel, n)
                    if line.strip() and (cited or rel in files):
                        out.setdefault((rel, n), (d, cited))
        return out

    def runner_asked(self, read):
        """-> {run id: what `read` finds in that leg's record of the question
        the runner itself stopped it on}, for this run and every leg before
        it, so an answer is matched to the runner's question by its record
        and never by the question's words."""
        record = getattr(self, "record", None)
        asked = {}
        if getattr(record, "folder", None) is not None:
            for leg in manifest.legs(record.folder)[0]:
                m = manifest.load(leg)
                if m is not None:
                    asked[leg.name] = read(m.data.get("stopped"))
        return asked

    def handed_over(self):
        """-> {run id: what a hand-back to that leg's park lets change}
        (`ruling.handed_asked`), read off each leg's record."""
        lead = getattr(self, "lead", None)
        return self.runner_asked(lambda s: ruling.handed_asked(s, lead))

    def cuts_a_check(self):
        """-> complaints about a `sacrifice:` name whose step checks the spec
        in its prompt: the redo for a spec line moved with no ruling. made
        here and not at load, where the prompt files are not read."""
        bad = []
        for name in sacrifice.listed(self.fm):
            for s in steps_named(self.fm.steps, name):
                try:
                    text = load_prompt(self.flow, step_id(s),
                                       self.by_role.get(s["role"], ""),
                                       s["role"])
                except (FileNotFoundError, KeyError, AttributeError,
                        TypeError):
                    continue
                if asks_for_verdict(text) and prompts.reads_spec(text):
                    bad.append("sacrifice: " + name + " is never cut: "
                               + step_id(s) + " checks the spec for a line"
                               " that moved with no ruling")
                    break
        return bad

    def reads_spec(self):
        """whether any step's prompt names the spec as the run found it."""
        for s in self.fm.steps:
            try:
                text = load_prompt(self.flow, step_id(s),
                                   self.by_role.get(s["role"], ""), s["role"])
            except (FileNotFoundError, KeyError, AttributeError, TypeError):
                continue
            if prompts.reads_spec(text):
                return True
        return False

    def spec_unruled(self):
        """-> "path:line" for each line of the spec that moved since the run
        started, added, removed or rewritten, with no ruling in decisions.md
        quoting it. added lines count only when the flow's `spec_files:` is
        not `additions`."""
        found = specfiles.changes(getattr(self, "start", None))
        if not found:
            return []
        mode = self.fm.get("spec_files")
        decided = self.spec_rulings()
        asked = self.runner_asked(ruling.asked_lines)
        specs, request = self.spec_paths(), self.request()
        by = self.ruled_replacement(found)
        handed = self.handed_over()
        out = []
        for rel, was, now in found:
            standing = dict(((n, line), there) for n, line, there
                            in specfiles.lost(was, now))
            for n, line in specfiles.moved(was, now, mode):
                if ruling.spec_line_ruled(decided, line, asked, rel, request,
                                          specs, handed) is None and \
                        self.spec_line_replaced(line, standing.get(
                            (n, line)), by) is None:
                    out.append(rel + ":" + str(n))
        return out

    def request(self):
        return getattr(self, "task_text", None) or ""

    def spec_paths(self):
        """-> the spec files the run started with, as paths from the
        place."""
        start = getattr(self, "start", None)
        if start is None or not start.hashed:
            return set()
        return set(start.from_place(rel) for rel in start.specs)

    def spec_line_covered(self, rel, line):
        """-> the ruling that already lets `line` of the spec file `rel`, as
        the run found it, change, or None."""
        return ruling.spec_line_ruled(
            self.spec_rulings(), line, self.runner_asked(ruling.asked_lines),
            rel, self.request(), self.spec_paths(), self.handed_over())

    def spec_line_restated(self, rel, line):
        """-> the `override:` answer to the runner's own spec-lines question
        that `line`, a spec line as the run found it, restates the rename
        of: the request as given names one rename, `a` to `b` in code
        spans (`ruling.renames`), and `line` and every line that question
        named hold `a` as a word of their own; else None. a plan mark on
        such a line is not a question of its own: the spec-files check
        still holds the edit to that one replacement (`spec_held`)."""
        found = ruling.renames(self.request())
        if len(found) != 1 or not ruling.holds_word(line, found[0][0]):
            return None
        asked = self.runner_asked(ruling.asked_lines)
        for d in self.spec_rulings():
            lines = ruling.override_lines(d, asked)
            if lines and all(ruling.holds_word(l, found[0][0])
                             for l in lines):
                return d
        return None

    def ruled_replacement(self, found=None):
        """-> (the ruling, a, b) when every spec line an `override:` answer
        to the runner's own spec-lines question named was rewritten by the
        run, each the same one-word replacement of `a` by `b`
        (`ruling.replacement`); else None. `found` is
        `specfiles.changes`, read now when None."""
        if found is None:
            found = specfiles.changes(getattr(self, "start", None))
        asked = self.runner_asked(ruling.asked_lines)
        lost = [(line, there) for _, was, now in found or ()
                for _, line, there in specfiles.lost(was, now)]
        for d in self.spec_rulings():
            named = {ruling.flat(l) for l in ruling.override_lines(d, asked)}
            made = [(line, there) for line, there in lost
                    if ruling.flat(line) in named]
            if not named or len(made) != len(named):
                continue
            pairs = {ruling.replacement(line, there) for line, there in made}
            if len(pairs) == 1 and None not in pairs:
                a, b = next(iter(pairs))
                return d, a, b
        return None

    @staticmethod
    def spec_line_replaced(line, there, by):
        """-> `by`, the ruled replacement (the ruling, a, b) as
        `ruled_replacement` reads it, when `there`, what stands in for
        `line` now, is `line` with each `a` that stands alone replaced by
        `b`, and `line` holds one; else None. a removed line, or one
        changed any other way, is never this."""
        if by is None or there is None:
            return None
        _, a, b = by
        if not ruling.holds_word(line, a) or \
                ruling.replaced(line, a, b).rstrip() != there.rstrip():
            return None
        return by

    def spec_line_held(self, rel, line):
        """-> the `request:` answer to the runner's own question that named
        `line`, as the run found it, so the line holds by it; or None."""
        asked = self.runner_asked(ruling.asked_lines)
        return next((d for d in self.spec_rulings()
                     if ruling.holds_line(d, line, asked)), None)

    def answered(self, output=""):
        """-> `output`, then what every step of this run answered last, then
        the WRONG TEST claims the test-edits check took earlier in the run
        (`keep_claims`)."""
        return [output] + list((getattr(self, "produced", None) or {})
                               .values()) + self.claims_kept()

    def claims_kept(self):
        """-> the WRONG TEST claims kept on the run's record: this leg's,
        and every leg's before it that a resume carried."""
        record = getattr(self, "record", None)
        if record is not None:
            return list(record.data.get("claims") or [])
        return list(getattr(self, "kept_claims", None) or [])

    def keep_claims(self, output, tests):
        """keep each claim in `output` and the run's other answers on a
        WRONG TEST line naming one of `tests` whose spec: line quotes lines a
        ruling covers, once the test-edits check took it, so a later go of
        the step need not repeat it. each is held to the spec as it is when
        it is read again (`wrongtest.ruled_claim`)."""
        kept = self.claims_kept()
        for text in [output] + list((getattr(self, "produced", None) or {})
                                    .values()):
            for said, why, spec in wrongtest.claims(text or "", self.workdir):
                claim = wrongtest.claimed(said, why, spec)
                if claim in kept or not spec or not any(
                        wrongtest.same_test(said, t) for t in tests):
                    continue
                if ruling.ruled_quote(spec, self.workdir,
                                      getattr(self, "start", None),
                                      self.spec_line_covered) is not None \
                        or any(wrongtest.same_test(said, t)
                               and self.wrong_ruled(t, spec) is not None
                               for t in tests):
                    kept.append(claim)
        if kept == self.claims_kept():
            return
        record = getattr(self, "record", None)
        if record is not None:
            record.data["claims"] = kept
        else:
            self.kept_claims = kept

    def claimed(self, said, tests):
        """-> (the ruling, the cite of the claim) of the first of `tests`
        when the answers in `said` name each on a WRONG TEST line under one
        that ties it (`wrongtest.ruled_claim`, `claim_tied`), else None;
        None for no tests."""
        found = None
        for test in tests:
            d = wrongtest.ruled_claim(said, test, self.workdir, self.start,
                                      self.spec_line_covered, self.claim_tied)
            if d is None:
                return None
            found = found or d
        return found

    def tied(self, test, lines, said=()):
        """whether a WRONG TEST claim quoting `lines`, spec lines as the run
        found them, ties `test`, a start test id, to the ruled edit: the
        test's code as the run found it shares a word with the lines
        (`found_words`), the test as the run found it, green at the start, is
        red against the product now (`forced`), and the test as the run left
        it is red against the product as the run found it (`turned`). the
        spec as the run left it is read by none of the three. a test file
        read by line, or a test in one, has no python id to run, so it is
        tied by the start tests it turns instead (`turns`), with every such
        file the answers `said` claim under a ruling laid out as the run left
        it: a python test turns green with them and stays red with all of
        them but this file, and is red on the start state with this file
        alone as left, the others as found (`red_on_start`), so a file never
        rides on another claimed file's read of the run's product; and the
        file's code as the run found it shares a word with the lines
        (`js_words`), as a python test's must."""
        rel = test.partition("::")[0]
        if not rel.endswith(".py"):
            if not self.js_words(test) & ruling.words(" ".join(lines)):
                return False
            files = self.claimed_files(said) | {rel}
            turned = self.turns(files)
            if not turned:
                return False
            rest = files - {rel}
            without = self.turns(rest) if rest else set()
            if without is None:
                return False
            needs = turned - without
            return bool(needs) and self.red_on_start({rel}, needs)
        if "::" not in test:
            return False
        if not self.found_words(test) & ruling.words(" ".join(lines)):
            return False
        return self.forced(test) and self.turned(test)

    def claim_tied(self, test, lines, said=()):
        """`tied` for a claim under a ruling that lets spec lines change:
        besides, each quoted line is one the run's edit removed or rewrote
        under it (`ruled_lines`), so a ruled line the run left as it was ties
        nothing. a later claim under the person's answer to the runner's own
        WRONG TEST question reads `tied` alone: there the line stays and the
        test was wrong about it."""
        changed = {ruling.flat(line) for _, _, line in self.ruled_lines()}
        return bool(lines) and {ruling.flat(l) for l in lines} <= changed \
            and self.tied(test, lines, said)

    def claimed_files(self, said):
        """-> the start test files read by line, as paths from the place,
        that the answers `said` name on a WRONG TEST line whose spec: line
        quotes lines a ruling covers (`ruling.ruled_quote`)."""
        start = getattr(self, "start", None)
        out = set()
        for output in said or ():
            for name, _, spec in wrongtest.claims(output or "", self.workdir):
                path = name.partition("::")[0]
                if spec and not path.endswith(".py") and ruling.ruled_quote(
                        spec, self.workdir, start,
                        self.spec_line_covered) is not None:
                    out.add(path)
        return out

    def turns(self, files):
        """-> the python start tests the product now leaves red (`forced`)
        that laying `files`, start test files read by line, out as the run
        left them turns green: one start-tests replay with them as left, per
        state of the product, the files and the test files. None when the
        run cannot replay or the replay could not run."""
        start = getattr(self, "start", None)
        order = getattr(self, "order", None)
        if start is None or not start.hashed or order is None or order.skip:
            return None
        self.forced("")
        before = [t for t in self.red_as_found[1]
                  if t.partition("::")[0].endswith(".py")]
        if not before:
            return set()
        key = (self.red_as_found[0], tuple(sorted(files)), tuple(sorted(
            (rel, hash(data)) for rel, data in start.test_changes())))
        held = getattr(self, "red_as_laid", None)
        if held is None:
            held = self.red_as_laid = {}
        if key not in held:
            known = None if self.suite == baseline.OFF else \
                self.known_at_start
            found = starttests.replay(start, redorder.test_command(self.fm),
                                      green=self.start_green, known=known,
                                      as_left=set(files))
            ran = found.result is not None and not found.result.issue
            held[key] = [red for red, _ in found.red] if ran else None
        if held[key] is None:
            return None
        return {t for t in before if t not in held[key]}

    def red_on_start(self, files, tests):
        """whether one of `tests`, python start test ids, is red on the start
        state with `files`, start test files read by line, as the run left
        them and every other start file as found
        (`starttests.laid_on_start`): the files as left need the run's
        product. `tied` hands one file, so an emptied or loosened file is
        never tied beside one that reads something new. False when it cannot
        run."""
        start = getattr(self, "start", None)
        key = (tuple(sorted(files)), tuple(sorted(tests)), tuple(sorted(
            (rel, hash(data)) for rel, data in start.test_changes())))
        held = getattr(self, "red_on_start_laid", None)
        if held is None:
            held = self.red_on_start_laid = {}
        if key not in held:
            found, _ = starttests.laid_on_start(
                start, set(files), tests, redorder.test_command(self.fm))
            held[key] = [t for t, (s, _) in (found or {}).items()
                         if s in starttests.RED]
        return any(wrongtest.same_test(red, t) for red in held[key]
                   for t in tests)

    def found_words(self, test):
        """-> the words `test`, a python start test id, reads as the run
        found it: the names and strings of its code and of the code at the
        top of its file it reaches (`testedits.read_by`, `ruling.code_words`),
        never a comment, a docstring, an assert message or a builtin."""
        rel = test.partition("::")[0]
        was = ruling.as_found(self.workdir, rel,
                              getattr(self, "start", None)) or ""
        return ruling.code_words(testedits.read_by(was, rel,
                                                   test.split("[")[0]))

    def js_words(self, test):
        """-> the words a start test file read by line, or a test in one,
        reads as the run found it: the names and string literals of the
        whole file's code (`ruling.js_words`); none for a file the run did
        not find."""
        rel = test.partition("::")[0]
        return ruling.js_words(ruling.as_found(
            self.workdir, rel, getattr(self, "start", None)) or "")

    def turned(self, test):
        """whether `test`, a start test id, as the run left it is red against
        the product as the run found it (`starttests.tests_as_left_on_start`),
        read once per state of the test files. a rewrite that asserts
        nothing the found product fails is green there. never when the run
        skips tests or has no start commit to run on."""
        start = getattr(self, "start", None)
        order = getattr(self, "order", None)
        if start is None or not start.hashed or order is None or order.skip:
            return False
        key = tuple(sorted((rel, hash(data))
                           for rel, data in start.test_changes()))
        held = getattr(self, "red_as_left", None)
        if held is None or held[0] != key:
            found, _ = starttests.tests_as_left_on_start(
                start, redorder.test_command(self.fm))
            held = (key, [t for t, (s, _) in (found or {}).items()
                          if s in starttests.RED])
            self.red_as_left = held
        return any(wrongtest.same_test(red, test) for red in held[1])

    def wrong_ruled(self, test, spec=""):
        """-> the `override:` answer to the runner's own WRONG TEST question
        that lets `test`, a start test id or a file, change, or None: the
        question named the test, or `spec`, the spec: line of a claim on it,
        quotes only lines that question's claims quoted, as the run found
        them, and the claim ties the test to them (`tied`), so the run's
        change is what makes it wrong with that line. a test still green as
        found, one whose rewrite the found product fails nowhere, or one that
        reads nothing of the line is not tied to it by a claim the step
        wrote."""
        asked = self.runner_asked(ruling.asked_wrong)
        if not any(tests for tests, _ in asked.values()):
            return None
        lines = ruling.claim_lines(spec, self.workdir,
                                   getattr(self, "start", None)) \
            if spec else []
        for d in self.spec_rulings():
            found = ruling.answers_wrong(d, asked)
            if found is None:
                continue
            if any(wrongtest.same_test(t, test) for t in found[0]):
                return d
            if lines and set(lines) <= set(found[1]) and self.tied(
                    test, [l.partition(": ")[2] for l in lines]):
                return d
        return None

    def wrong_covered(self, said, tests):
        """-> (the ruling, the cite of the claim or "") that lets every one
        of `tests` change under the runner's own WRONG TEST question
        (`wrong_ruled`), by name or by a claim in the answers `said`; None
        when one is not, or for no tests."""
        found = None
        for test in tests:
            d, cite = self.wrong_ruled(test), ""
            if d is None:
                for output in said:
                    for name, _, spec in wrongtest.claims(output or "",
                                                          self.workdir):
                        if d is None and spec and \
                                wrongtest.same_test(name, test):
                            d = self.wrong_ruled(test, spec)
                            cite = wrongtest.cite_in(spec) if d else ""
            if d is None:
                return None
            found = found or (d, cite)
        return found

    def forced(self, test):
        """whether `test`, a start test id or a file read whole, as the run
        found it and green at the start, is red against the product as it
        is now (`starttests.replay` with no file laid out as the run left
        it), read once per state of the product. never when the run skips
        tests or has no start to replay."""
        start = getattr(self, "start", None)
        order = getattr(self, "order", None)
        if start is None or not start.hashed or order is None or order.skip:
            return False
        key = tuple(sorted(start.product_now().items()))
        held = getattr(self, "red_as_found", None)
        if held is None or held[0] != key:
            known = None if self.suite == baseline.OFF else \
                self.known_at_start
            found = starttests.replay(start, redorder.test_command(self.fm),
                                      green=self.start_green, known=known)
            held = (key, [red for red, _ in found.red])
            self.red_as_found = held
        return any(wrongtest.same_test(red, test) for red in held[1])

    def edits_ruled(self, found, output="", decided=None):
        """-> [(edit, test or file, how it changed, the ruling that covers
        the change or None, the cite of the WRONG TEST claim it rests on,
        `testedits.NAMED_IN` for the person's override to this check's own
        question, or "")] for each change in the start test edits `found`: an
        `override:` answer naming it (`ruling.edit_ruled`), or `output` or
        another answer of this run naming it on a WRONG TEST line under a
        ruling, for a change tied to the ruled edit (`claimed`). the one
        reading both `tests_held` and `replayed` use."""
        start = getattr(self, "start", None)
        if decided is None:
            decided = self.spec_rulings()
        asked = self.runner_asked(ruling.asked_edits)
        handed = self.handed_over()
        said = self.answered(output)
        let = self.lead_let()
        out = []
        for edit in found:
            for test, how in edit.items:
                d = ruling.edit_ruled(decided, test, self.workdir, start,
                                      asked, handed)
                cite = testedits.NAMED_IN if d is not None and \
                    ruling.answers_edits(d, test, asked, handed) else ""
                if d is None and test in let and let[test][1]:
                    diff = testedits.diff_of(edit, test)
                    if let[test][1] in (diff, redact.redact(diff)):
                        d, cite = let[test][0], testedits.LET_BY_LEAD
                if d is None:
                    d, cite = self.claimed(
                        said, testedits.claimed_by(edit, test, how)) \
                        or (None, "")
                if d is None:
                    d, cite = self.wrong_covered(
                        said, testedits.claimed_by(edit, test, how)) \
                        or (None, "")
                out.append((edit, test, how, d, cite))
        return out

    def edit_verdicts(self):
        """-> the test-edits check's verdicts on the start tests as the tree
        is now (`testedits.verdicts` over `edits_ruled`, the gate's own
        reading), for the head; None when there is no hashed start snapshot
        or the read fails, which the head says as not read."""
        start = getattr(self, "start", None)
        if start is None or not start.hashed:
            return None
        try:
            found = testedits.changes(start)
            return testedits.verdicts(found, self.edits_ruled(found))
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            return None

    def lead_let(self):
        """-> {test id or file: (the entry, its diff)} the flow's lead let
        stand under the operator's `you decide` (`ruling.lead_let`), read
        only from entries the run's record says the lead wrote; a later
        entry for the same test wins."""
        kept = getattr(self, "kept", None)
        if kept is None:
            return {}
        led = set(w.get("sha256") for w in kept.written
                  if w.get("by") == rulings.LEAD)
        out = {}
        for d in kept.read():
            if rulings.digest(d) in led:
                for test, diff in ruling.let_tests(d).items():
                    out[test] = (d, diff)
        return out

    def lead_lets(self, step, left, found, question):
        """-> True once the flow's lead, under the operator's `you decide`
        given in this run, picked `override` on the test-edits question and
        it is on record, each test with its diff; else the line the park's
        question gains ("" with no hand-back or no lead: the operator
        answers as before)."""
        from . import asking

        settled = asking.handed_back(self)
        head = getattr(self, "lead", None)
        if not settled or head is None:
            return ""
        diffs = []
        for edit in found:
            for test, _ in edit.items:
                if any(test == t for t, _ in left):
                    diffs.append((test, testedits.diff_of(edit, test)))
        unread = [t for t, diff in diffs if not diff]
        if unread:
            return ("no diff could be read for " + ", ".join(unread)
                    + ", so the flow's lead is not asked to let it stand")
        said, why = asking.hand_back_pick(
            self, asking.EDITS_PICK, step, question + "\n\nhow each changed:\n"
            + "\n".join(t + ":\n" + diff for t, diff in diffs))
        if said is None:
            return ("the flow's lead did not pick under the operator's "
                    + ruling.YOU_DECIDE + ": " + why)
        option, _, reason = said.partition(": ")
        if option + ": " != asking.PICKS[asking.EDITS_PICK][0][1]:
            return ("the flow's lead picked " + said + ", under the"
                    " operator's " + ruling.YOU_DECIDE + "; answer `put them"
                    " back: <why>` to send " + step + " again with it")
        record = getattr(self, "record", None)
        where = getattr(getattr(record, "folder", None), "name", None) or "?"
        self.rule(*ruling.lead_let(head, step, where, question, diffs,
                                   reason, settled[0] + ' "' + settled[1]
                                   + '"'), by=rulings.LEAD)
        print(head + ", the flow's lead, let " + ", ".join(
            t for t, _ in diffs) + " stand under the operator's "
            + ruling.YOU_DECIDE)
        return True

    def as_left(self, output=""):
        """-> the start test files, as paths from the place, every change
        of which a ruling covers (`edits_ruled`), and each an earlier leg
        passed as it is, whose start text this one does not have. a file
        that only gained tests or lines has no change a ruling covers, so it
        is not one."""
        found = testedits.changes(getattr(self, "start", None))
        if not found:
            return set()
        held, unruled = set(e.path for e in found if e.carried), set()
        for edit, _, _, d, _ in self.edits_ruled(found, output):
            (unruled if d is None else held).add(edit.path)
        return held - unruled

    def tests_held(self, step, last=False, output="", ok=False, led=False):
        """-> (the line for the record when a test file the run started with
        changed, else None; (why, question, what the run's record keeps of
        the question) when it changed in a way no ruling covers and this is
        the step's `last` go, or its other gates passed (`ok`) and one of
        the python start tests it changed is green as found and red against
        its product now (`forced`), else None). a step with a go left whose
        changes the product does not force fails like a gate and goes back:
        putting those back costs nothing. one the product forces would only
        leave the start test red when put back, so the run parks on it now,
        the tests named. the lead's decisions
        are not read: one that names the test does not let it change. after
        the operator's `you decide` in this run, the question goes to the
        lead's pick first (`lead_lets`), whose `override` lets each test
        stand while its diff is the one on record. a test
        changed, or a file the check reads whole, that `output` or another
        answer of this run names on a WRONG TEST line quoting spec lines a
        ruling covers is covered by that ruling when the change is tied to
        the run's edit of those lines (`wrongtest.ruled_claim`)."""
        found = testedits.changes(getattr(self, "start", None))
        if not found:
            return None, None
        decided = self.spec_rulings()
        left, ruled, let = [], [], {}
        for edit, test, how, d, cite in self.edits_ruled(found, output,
                                                         decided):
            if d is None:
                left.append((test, how))
            else:
                ruled.append((test, summary.stamp(d), cite))
                let.setdefault(edit.rel, []).append(
                    (test, how, summary.stamp(d)))
        if not left:
            self.keep_claims(output, [test for test, _, _ in ruled])
            self.keep_passed(found, let)
            return testedits.passed(found, ruled), None
        from .asking import handed_back
        if not led and not handed_back(self) and self.claims_tests(decided):
            kept = self.held_claims = getattr(self, "held_claims", None) or {}
            for test, how in left:
                kept.setdefault(test, step)
            return Result(testedits.NAME, True, step + " changed tests the"
                          " run started with after the operator's answer: "
                          + ", ".join(t + " (" + how + ")" for t, how in left)
                          + "; held as one claim, asked once after the last"
                          " gate"), None
        line = testedits.held(step, left, any(
            ruling.kind_of(ruling.answered(d)) == ruling.OVERRIDE
            for d in decided))
        if not last and not (ok and any(
                "::" in test and test.partition("::")[0].endswith(".py")
                and self.forced(test) for test, _ in left)):
            return line, None
        tags, groups = self.evidence(left)
        textless = testedits.textless(left)
        question = ruling.question_of_test_edits(step, left, tags, groups,
                                                 textless)
        picked = self.lead_lets(step, left, found, question) \
            if not led else ""
        if picked is True:
            return self.tests_held(step, last, output, ok, led=True)
        if picked:
            question += "\n\n" + picked
        return line, ("needs a ruling: " + line.detail, question,
                      ruling.edits_asked(
                          (test for test, _ in left), held=True,
                          textless=len(textless) == len(left)))

    def keep_passed(self, found, let):
        """keep the sha256 each file of `found`, the edits the check just
        passed, has now, and what a ruling let change in it (`let`, by its
        `rel`), when no later leg will have its start text: it may hold a
        secret (`testedits.changes` reads what is kept)."""
        from . import asking

        start = self.start
        kept, on = dict(start.passed), dict(start.passed_on)
        for e in found:
            was = start.loose.get(e.rel)
            if e.unread or e.carried or not isinstance(was, bytes) \
                    or not snapshot.may_hold_secret(start.root, e.rel, was):
                continue
            now = start.sha_now(e.rel)
            if now is not None:
                kept[e.rel], on[e.rel] = now, list(let.get(e.rel, ()))
        if (kept, on) != (start.passed, start.passed_on):
            start.passed, start.passed_on = kept, on
            asking.keep_state(self)

    def claims_tests(self, decided=None):
        """whether a start test a step changes is held to one park after the
        last gate (`closing_claim`) rather than stopping the build: the flow
        does not say `test_stops: mid-build`, and the operator answered a
        test question the runner asked in this run (its record names tests,
        `ruling.asked_edits`) with an `override:`, or handed it back to the
        lead (`ruling.hands_back_to`). read from the runner's records, never
        the answer's words."""
        if (getattr(self, "fm", None) or {}).get(TEST_STOPS) == MID_BUILD:
            return False
        if decided is None:
            decided = self.spec_rulings()
        asked = self.runner_asked(ruling.asked_edits)
        handed = self.handed_over()
        for d in decided:
            if ruling.hands_back_to(d, handed)[0]:
                return True
            found = ruling.asked_and_answered(d)
            m = ruling.ASKED_IN.match(d.why)
            if found and m and ruling.kind_of(found[1]) == ruling.OVERRIDE \
                    and asked.get(m.group(1)):
                return True
        return False

    def closing_claim(self):
        """-> (why, the question, what the run's record keeps of it) for the
        one park after the last gate: each start test changed after the
        operator's answer (`claims_tests`) that no ruling covers yet, read
        again on the tree as the build left it, with its diff and the step
        that changed it; None when there is none."""
        kept = getattr(self, "held_claims", None)
        if not kept:
            return None
        found = testedits.changes(getattr(self, "start", None)) or []
        decided = self.spec_rulings()
        cites, left, textless = [], [], []
        for edit, test, how, d, _ in self.edits_ruled(found, "", decided):
            if d is not None:
                continue
            left.append(test)
            textless.extend(testedits.textless([(test, how)]))
            cites.append("- " + test + " - " + how + ", by "
                         + kept.get(test, "a step"))
            cites.extend("  " + l for l in
                         testedits.diff_of(edit, test).split("\n") if l)
        if not left:
            return None
        why = ("start tests changed after the operator's answer, held to the"
               " end: " + ", ".join(left))
        question = "\n".join(
            ["NEEDS: the build is done and every gate passed. "
             + ", ".join(left) + (" was" if len(left) == 1 else " were")
             + " changed after the operator's answer to the run's test"
             " question; may " + ("it" if len(left) == 1 else "they")
             + " change?", "CITES:"] + cites
            + ["OPTIONS:",
               "- override: <why the change holds>. name each test above,"
               " and the change to it stands"]
            + ruling.put_back_option("the step", left, textless)
            + ["- any other answer decides nothing, and the run stays parked"
               " on this question"])
        asked = ruling.edits_asked(left, held=True,
                                   textless=len(textless) == len(left))
        asked["closing"] = True
        return why, question, asked

    def ruled_lines(self):
        """-> [(spec file, its line number as the run found it, the line)]
        for each spec line the run started with that its edit removed or
        rewrote and a ruling lets change."""
        out = []
        for rel, was, now in specfiles.changes(
                getattr(self, "start", None)) or ():
            for n, line, _ in specfiles.lost(was, now):
                if self.spec_line_covered(rel, line) is not None:
                    out.append((rel, n, line))
        return out

    def evidence(self, left):
        """-> (the tags for each of `left`, [(test id or file, how it
        changed)], and [(how many, what they share)] for the groups) the
        test-edits question shows the person: for a python test id, red or
        green as found against the product now (`forced`), a word its found
        code shares with a spec line a ruling lets change and the run's edit
        rewrote (`found_words`, `ruled_lines`), and, for a changed test,
        whether its rewrite is red against the product as found (`turned`);
        a file read by line is read whole. what is found decides nothing:
        only the person's answer covers a test. no tags when the run cannot
        replay its start tests."""
        start = getattr(self, "start", None)
        order = getattr(self, "order", None)
        if start is None or not start.hashed or not start.start \
                or order is None or order.skip:
            return [], []
        lines = self.ruled_lines()
        tags, counts = [], {}
        for test, how in left:
            rel = test.partition("::")[0]
            if "::" not in test or not rel.endswith(".py"):
                tags.append(["file read whole"] if not rel.endswith(".py")
                            and "::" not in test else [])
                counts[testedits.WHOLE] = counts.get(testedits.WHOLE, 0) + 1
                continue
            red = self.forced(test)
            said = [testedits.RED_ONLY if red else testedits.GREEN]
            read = self.found_words(test)
            hit = next(((spec, n, sorted(read & ruling.words(line))[0])
                        for spec, n, line in lines
                        if read & ruling.words(line)), None)
            if hit is not None:
                said.append("reads " + hit[2] + " of " + hit[0] + ":"
                            + str(hit[1]) + " (ruled)")
            if how == testedits.CHANGED and self.turned(test):
                said.append("rewrite red on the start product")
            tags.append(said)
            group = testedits.GREEN if not red else (
                testedits.FOUND_RED if hit is not None
                else testedits.RED_ONLY)
            counts[group] = counts.get(group, 0) + 1
        shown = (testedits.FOUND_RED, testedits.RED_ONLY, testedits.GREEN,
                 testedits.WHOLE)
        return tags, [(counts[g], g) for g in shown if counts.get(g)]

    def stands(self, kept):
        """-> the constraints `kept` as they stand now (`stands.said`), for
        the step they are handed to and for the handoff that carries them."""
        return stands.said(self, kept)

    def keep(self, role, block):
        for line in block.get("must_not_miss", []):
            if (role, line) not in self.constraints:
                self.constraints.append((role, line))
            seen = stands.seen(self.workdir, line)
            if seen:
                self.seen_at[line] = seen
        for q in block.get("questions", []):
            if (role, q["question"]) not in self.questions:
                self.questions.append((role, q["question"]))

    def fenced(self, step):
        """what is gone or changed that git cannot give back, or "" for none.

        the fence was taken when the run started, so a file an earlier step
        created is this run's own and free to touch.
        """
        hit = self.fence.crossed() if self.fence is not None else []
        if not hit:
            return ""
        return (", ".join(p + " (" + what + ")" for p, what in hit)
                + " in " + str(self.workdir) + " by the time " + step
                + " finished. they were there before the run and git has no"
                " copy of them")

    def committed(self, step):
        """why `step` fails for a commit in a project that takes none
        (`commits.Unmoved`), "" for nothing or a project that does not
        say."""
        held = getattr(self, "unmoved", None)
        return held.said(step) if held is not None else ""

    def refused(self, step):
        """why this step may not start, or "" when it may.

        a step whose model is started in the place reads the instruction
        files lying there, so one written after the run started is the
        previous step steering this one. a step that only sends text reads
        nothing there and is never refused for it.

        a step whose provider cannot hold it to its grant is refused too, and
        so is a step on a connector whose cli says it logs in another way
        than the connector's `auth`.
        """
        used = self.by_step.get(step, self.provider)
        held = used.refuses()
        if held:
            return held
        self.read_auth(used)
        held = providers.connectors.method_refused(used)
        if held:
            return held
        if not used.reads_place:
            return ""
        moved = briefing.changed(self.briefed, briefing.digest(self.workdir))
        if not moved:
            return ""
        return (", ".join(moved) + " changed in " + str(self.workdir)
                + " since the run started, and " + step
                + " would start its model there and read it")

    def role_for(self, step):
        """the role this step declared, which the file name only usually says."""
        for s in self.fm.steps:
            if step_id(s) == step:
                return s["role"]
        raise KeyError("no step called " + step + " in " + str(self.fm.name))

    def provider_for(self, step):
        return self.by_step.get(step, self.provider)

    def unheld_calls(self):
        """-> [(step id, why)] for every step and every call the runner makes
        itself whose provider would run a granted call outside its grant
        (`Provider.unheld`) or names no model it may run on
        (`Provider.model_refused`), in the flow's order: the run is refused
        on them before its first leg."""
        out = []
        steps = [step_id(s) for s in self.fm.steps]
        for sid in steps + [k for k in self.by_step if k not in steps]:
            used = self.provider_for(sid)
            why = used.unheld() or used.model_refused()
            if why:
                out.append((sid, why))
        return out

    def read_auth(self, used):
        """puts on `used` how its provider says it logs in, asked once per
        connector a run, by the first step on it. a block written inline is
        not asked: it runs on whatever the run was started with, as before."""
        name = getattr(used, "connector", None)
        if not name:
            return
        with self.lock:
            seen = getattr(self, "auth_read", None)
            if seen is None:
                seen = self.auth_read = {}
            if name not in seen:
                seen[name] = used.read_auth()
            used.auth_method = seen[name]

    def continues(self, step):
        for s in self.fm.steps:
            if step_id(s) == step:
                return continues(s, self.fm)
        return False

    def carry_for(self, step, used, head):
        """-> what the call `step` is about to make carries on: None for a
        step that starts fresh every time, {"from": None} for one that
        starts a session to carry on later, else the session it kept.

        the session is carried on only while the step would be started the
        same way: the same model, and the same words before what is new to
        it. a model change or an amended task starts it fresh, with the
        whole prompt and the handoff in it, and so does a session kept
        longer ago than `STALE`, saying so. one kept past its cache's
        lifetime still carries on, with "lapsed" set to how long it waited:
        its call writes the whole session to the cache again, which is not
        what a warm carry-on costs."""
        if not self.continues(step) or not used.continues():
            return None
        with self.lock:
            kept = dict(self.sessions.get(step) or {})
        if kept and kept.get("model") == used.asks_for() \
                and kept.get("head") == manifest.of_text(head) \
                and used.holds(kept.get("id")):
            idle = time.time() - kept.get("at", time.time())
            if idle >= STALE:
                print(step + " starts fresh from the handoff: the session it"
                      " would carry on was kept " + str(int(idle // 3600))
                      + " h ago, and one is carried on for "
                      + str(STALE // 3600) + " h at most")
                return {"from": None}
            carry = providers.base.carry_of(kept)
            span = kept.get("lifetime")
            if span and idle >= span:
                carry["lapsed"] = int(idle)
            return carry
        return {"from": None}

    def keep_session(self, step, used, head, answer, carry):
        """note the session the step's answer left, for its next call. a
        session that would not carry on is dropped, so the next call starts
        the step fresh rather than failing on it again."""
        if carry is None or answer[1]:
            return
        kept = None
        for reply in getattr(answer, "replies", ()):
            if reply and reply.session and reply.kept is not None:
                kept = reply
        with self.lock:
            was = self.sessions.get(step) or {}
            if kept is not None:
                self.sessions[step] = {
                    "id": kept.session, "model": used.asks_for(),
                    "head": manifest.of_text(head),
                    "usage": kept.kept.get("usage"),
                    "models": kept.kept.get("models"),
                    "cost": kept.kept.get("cost"), "at": time.time(),
                    "effort": used.asks_effort() or "",
                    "lifetime": warm.left(kept, was.get("lifetime"),
                                          carry.get("from")),
                    "warmed": 0}
                if carry.get("from"):
                    self.sessions[step]["after"] = list(
                        carry.get("after") or ()) + [carry["from"]]
            elif carry.get("from"):
                self.sessions.pop(step, None)
            else:
                return
        if self.record is not None:
            self.record.data["sessions"] = self.sessions
            self.record.save(self.budget)

    def advice_for(self, step, answer, carried=False):
        """-> what the step's next go should do with the session this go
        kept, read against the flow's `session_size` (`warm.advice`); None
        when no session was kept or the go said no usage."""
        with self.lock:
            kept = dict(self.sessions.get(step) or {})
        replies = [r for r in getattr(answer, "replies", ()) or ()
                   if r and getattr(r, "session", None) == kept.get("id")]
        if not kept or not replies \
                or getattr(replies[-1], "usage", None) is None:
            return None
        size = warm.context_of(replies[-1], carried=carried)
        line = (self.fm.get("session_size") if self.fm is not None
                else None) or {}
        return warm.advice(size, kept.get("lifetime"),
                           aim=line.get("aim", warm.AIM),
                           edge=line.get("edge", warm.EDGE))

    def preflight_for(self, step):
        for s in self.fm.steps:
            if step_id(s) == step:
                return s.get("preflight")
        return None

    def pause_for(self, step):
        """who the run waits for once this step is done, if anyone."""
        for s in self.fm.steps:
            if step_id(s) == step:
                return s.get("pause")
        return None

    def writes_tests(self, step):
        """whether this step said it writes tests, and so gets the brief."""
        for s in self.fm.steps:
            if step_id(s) == step:
                return bool(s.get("writes_tests"))
        return False

    def supplied(self, step):
        """-> the tests the run's red proof holds when an earlier step's
        red-test gate proved it on tests the run started with and left as
        they were (`redorder`, source `supplied`): by the ids the gate ran in
        those files, which a proof that names none leaves to that step's TEST
        line, else by file. [] for any other proof or none."""
        proof = getattr(getattr(self, "order", None), "proof", None) or {}
        if proof.get("how") != "gate" or proof.get("source") != "supplied" \
                or proof.get("step") == step:
            return []
        files = sorted(proof.get("tests") or {})
        keys = set(redorder.norm(f) for f in files)
        named = proof.get("named") or named_test(
            self.produced.get(proof.get("step"), "")).split()
        ids = [i for i in named if redorder.norm(i.split("::")[0]) in keys]
        return ids or files

    def writes_for(self, step):
        """tests, product or none: what this step said it writes, or "" when
        it did not say."""
        for s in self.fm.steps:
            if step_id(s) == step:
                return s.get("writes") or ""
        return ""

    def held(self, gate, step):
        """the gate built for `step`, or a pass saying it was not run when
        the run skips it by name, or skips tests and it is a test check."""
        reason = (getattr(self, "skipped", None) or {}).get(gate.name)
        if reason:
            return lambda text: Result(gate.name, True, "not run - skipped: "
                                       + reason, skipped=True)
        order = getattr(self, "order", None)
        if order is not None and order.skip and \
                gate.name in redorder.TEST_GATES:
            return lambda text: Result(gate.name, True, "not run - tests"
                                       " skipped: " + order.skip, skipped=True)
        return gate.run

    def grant_for(self, step):
        """what this step may touch, or None when it did not say.

        None and [] are different answers and both of them are returned as
        they are: `boundary` treats the first as no boundary declared and the
        second as a boundary that allows nothing.
        """
        for s in self.fm.steps:
            if step_id(s) == step:
                return grant_of(s)
        return None

    def reports_for(self, step):
        """the reports a step said it judges, in the order it named them.

        a name is a role or a step, and a role is every step that declared it:
        a role run twice from two fixed positions arrives as two reports under
        a name each, which is the only form a judge can do anything with.

        a name that has produced nothing in this process is left out rather
        than sent empty: a resumed run starts in the middle, and a real name
        over an empty report is worse than one report fewer. a step named
        twice, once by its role and once by itself, is sent once - the same
        text under two headings is the judge being told to weigh it heavier.
        """
        for s in self.fm.steps:
            if step_id(s) != step:
                continue
            out = []
            seen = []
            for name in (s.get("reports") or []):
                for other in steps_named(self.fm.steps, name):
                    wrote = self.produced.get(step_id(other))
                    if not wrote or step_id(other) in seen:
                        continue
                    seen.append(step_id(other))
                    out.append(synthesise.Report(step_name(other), wrote))
            return out
        return []

    def gates_for(self, step):
        for s in self.fm.steps:
            if step_id(s) == step:
                earlier = [t for k, t in self.produced.items() if k != step]
                roles = dict((step_id(o), o["role"]) for o in self.fm.steps)
                said_by = [(roles.get(k, k), t)
                           for k, t in self.produced.items() if k != step]
                return [gates.build(g, where=self.workdir, ranking=self.ranking,
                                    earlier=earlier, said_by=said_by,
                                    start=getattr(self, "start", None),
                                    order=getattr(self, "order", None),
                                    project=getattr(self, "project", None),
                                    kept=self.tests_kept())
                        for g in (s.get("gates") or [])]
        return []

    def tests_kept(self):
        """-> the keeper of the test runs this run reads (`testlog.Kept`),
        None until the run has a folder, or when the operator did not ask
        for them (`testlog.asked`)."""
        if getattr(self, "folder", None) is None or not testlog.asked():
            return None
        if getattr(self, "_kept", None) is None:
            self._kept = testlog.Kept(self.folder)
        return self._kept

    def wants_red(self, step):
        """whether `step` is held to a test it shows failing: a red-test gate
        with red on, in a run that does not skip tests."""
        order = getattr(self, "order", None)
        if order is not None and order.skip:
            return False
        return any(g.name == "red-test" and truth(g.opts.get("red", True))
                   for g in self.gates_for(step))

    def asked(self, step, out):
        """-> what `ruling.asked_of` reads in `out`, or, for a step held to
        a red test that shows none failing and asks a question citing a line,
        that question (`ruling.no_red`): the step parks with its reason
        before the red-test gate, rather than failing it. such a step that
        asks nothing ends the run with no change on the ruling or the lead's
        decision it was given (`ruled_no_change`), when there is one; with
        none, a `TEST:` line saying none from a step that changed nothing is
        a claim that there is nothing to prove red (`ruling.no_change_claim`),
        asked of the lead, or of the operator in a flow with no lead, never
        a test for the gate to run. under an `override:` the gate judges it."""
        said = ruling.asked_of(out.output, self.workdir, out.verdict,
                               out.meta.get("allowed"),
                               getattr(self, "start", None))
        if said is None and self.wants_red(step):
            question = ruling.no_red(step, out.output, self.workdir)
            if question:
                return ruling.ASKED, question
            ended = self.ruled_no_change(step, out.output)
            if ended:
                return ended
            claim = ruling.no_change_claim(step, out.output, self.workdir) \
                if self.unchanged() and not self.overridden() else None
            if claim:
                return ruling.ASKED, claim
        return said

    def unchanged(self):
        """whether no file of the place differs from the start, nor from
        what `look` saw before the step that just ran; False when the run
        keeps no snapshot to tell."""
        start = getattr(self, "start", None)
        return not (start is None or not start.hashed
                    or getattr(self, "looked", None) is None
                    or self.changed_tree() or start.product_changed()
                    or start.test_changes())

    def given(self):
        """-> the decisions.md entries answers given with --answer to this
        run, or a leg before it, wrote; [] when it keeps none."""
        kept = getattr(self, "kept", None)
        if kept is None:
            return []
        given = set(w.get("sha256") for w in kept.written
                    if w.get("by") == "answer")
        return [d for d in kept.read() if rulings.digest(d) in given]

    def overridden(self):
        """whether an answer given to this run is an `override:`."""
        return any(ruling.kind_of(ruling.answered(d) or d.decided)
                   == ruling.OVERRIDE for d in self.given())

    def ruled_no_change(self, step, output):
        """-> (ruling.NO_CHANGE, why the run ends with no change), (
        ruling.NONE_AGAIN, why it stops, the no-red question it keeps open
        for the next answer) or None: `step`, held to a
        red test, says on its `TEST:` line that it wrote none and names no
        failure, and neither it nor any step
        before it in this leg changed a file of the place, after an answer
        given with --answer to this run, or a leg before it, that is no
        `override:`, or after the flow's lead closed the question `step`
        parked on when it could not make a test fail with the close option
        (`ruling.lead_closed`); a decision to go on closes nothing. the
        operator's answer to that question closes it only as the close
        option too; any other is NONE_AGAIN, a stop, never a done nobody
        decided and never the same question asked twice.
        the lead's ASSUMED item that answered that question on the line it
        cites does not: that match reads the cite, never whether the item
        says the request already holds. the request was answered, the spec holds or the code already does the
        ask, so there is nothing to build. an `override:` lets the request
        win, so a run holding one never ends this way, and an entry this run
        did not write (one there when it started) is never its answer."""
        if not ruling.unnamed(output, "TEST", missing=False) \
                or not ruling.unnamed(output, "FAILS"):
            return None
        kept = getattr(self, "kept", None)
        if kept is None or not self.unchanged() or self.overridden():
            return None
        led = set(w.get("sha256") for w in kept.written
                  if w.get("by") == rulings.LEAD)
        closed = [d for d in kept.read() if rulings.digest(d) in led
                  and ruling.lead_closed(d, step)]
        if closed:
            return ruling.NO_CHANGE, (
                step + " wrote no failing test and changed nothing, under the"
                " lead's decision of " + summary.stamp(closed[-1]))
        answers = self.given()
        if not answers:
            return None
        to_red = [(d, ruling.no_red_answer(d, step)) for d in answers]
        to_red = [(d, a) for d, a in to_red if a is not None]
        if to_red:
            d, answer = to_red[-1]
            if ruling.close_pick(step, "NEEDS: " + step + ruling.NO_RED)(
                    answer)[0] != ruling.CLOSE:
                return (ruling.NONE_AGAIN,
                        ruling.none_again(step, answer, output),
                        ruling.no_red_asked(d))
            answers = [d]
        return ruling.NO_CHANGE, (
            step + " wrote no failing test and changed nothing, under the"
            " ruling of " + summary.stamp(answers[-1]))

    def suite_of(self, step):
        """-> what `step`'s gates that run the whole suite said of the place
        as it is now, [] when it has none. a gate the run skips says
        nothing."""
        from .gating import clocked

        return [cachelife.noted(self, g, clocked(self.held(g, step), ""))
                for g in self.gates_for(step) if g.name == "command"]

    def effort_for(self, step, used):
        """-> what the step's line keeps about how hard its model is asked to
        think: the level asked ("provider default" for none; the retro's
        from the run's `--effort-for retro=`), the step's own base, how many
        send-backs raised it, and whether the provider acts on it."""
        level = self.efforts.get(retro.ROLE) if step == retro.STEP else None
        for s in self.fm.steps:
            if step_id(s) == step:
                level, _ = models.effort_of(s, self.fm, self.efforts)
        base = level or used.own_effort() or None
        ups = self.ups.get(step, 0) if base else 0
        return {"asked": providers.base.raised(base, ups) if base
                else "provider default",
                "base": base, "raised": ups,
                "applies": used.chooses_effort()}

    def briefs(self, step):
        """whether this step is sent the brief."""
        for s in self.fm.steps:
            if step_id(s) == step:
                return brief_on(s, self.fm)
        return True

    def files_handed(self, step, task=None, extra=""):
        """-> the paths `step` is handed, each once (`files_named`)."""
        return [path for path, _ in self.files_named(step, task, extra)]

    def files_named(self, step, task=None, extra=""):
        """-> [(path, what named it first)] of the paths `step` is handed:
        the ones the task names, the spec files, the ones the steps before it
        named on their MUST NOT MISS, DID and READ lines, and a fanned task's
        own FILES."""
        from agentweft.mcp.preflight import files_mentioned

        out = dict((p, considered.TASK)
                   for p in sorted(files_mentioned(self.task_text or "")))
        for p in spec_paths(self.workdir):
            out.setdefault(p, considered.SPEC)
        notes = getattr(self, "brief", None)
        if notes is not None:
            for p in notes.paths(step):
                out.setdefault(p, considered.STEPS)
        if task is not None:
            for p in sorted(files_mentioned(extra)):
                out.setdefault(p, considered.OWN)
        return list(out.items())

    def facts_handed(self, step, task=None, extra="", seen=None):
        """-> the project's facts for the files `step` is handed, the ones
        the runner has on record, in the order the brief takes them
        (`brief.in_order`). a live fact whose anchored lines this run changed
        is handed stale, after the live ones (`changed_in_run`), and one the
        request names comes whole. the files looked up go on `seen`
        (`considered.Seen`), when given one."""
        from agentweft.orchestrate import facts

        store = getattr(self, "facts", None)
        if store is None:
            return []
        try:
            found = store.read()
            if not found:
                return []
            named = self.files_named(step, task, extra)
            handed = facts.handed(store.root, [p for p, _ in named], found)
            out = self.asked_whole(kept.in_order(self.unruled(
                self.changed_in_run(handed)))
                + self.tickets_by_name(step, found, handed))
            if seen is not None:
                seen.files, seen.unread = named, False
            return out
        except (OSError, ValueError) as e:
            print("facts: not handed to " + step + ": " + type(e).__name__
                  + ": " + str(e))
            return []

    def asked_whole(self, handed):
        """-> `handed` with each fact the request names by its number, and
        each ticket the plan folded, marked to come whole (`brief.WHOLE`)."""
        asked = set(kept.named_tickets(self.task_text))
        asked.update(getattr(getattr(self, "brief", None), "folded", ()))
        return [facts.Fact(f.id, f.status, f.fields + [(kept.WHOLE, "yes")],
                           f.file) if f.id in asked else f for f in handed]

    def tickets_by_name(self, step, found, handed):
        """-> the live tickets of `found`, not in `handed`, that reach `step`
        by name, marked so (`brief.BY_NAME`): for the planner, which touches
        no file, the ones the request names by number, then the first
        TICKETS_BY_NAME on a file it is handed or the text of a spec names;
        for a step after it, the ones the plan folded, and in a flow with no
        planner the ones the request names."""
        from agentweft.mcp.preflight import files_mentioned

        # by the entry, as `facts.handed` takes them: two can share an id
        have = set(id(f) for f in handed)
        tickets = [f for f in found if f.kind in (facts.NICE, facts.TICKET)
                   and f.status == facts.LIVE and id(f) not in have]
        asked = kept.named_tickets(self.task_text)
        if step != PLANNER:
            wanted = set(self.brief.folded) if PLANNER in self.brief.order \
                else set(asked)
            tickets = [f for f in tickets if f.id in wanted]
        elif tickets:
            root = Path(self.workdir)
            named = set()
            for rel in spec_paths(root):
                named |= files_mentioned((snapshot._read(root / rel)
                                          or b"").decode("utf-8", "replace"))
            named |= files_mentioned(self.task_text or "")
            first = [f for f in tickets if f.id in asked]
            tickets = first + facts.handed(
                root, sorted(named), [f for f in tickets if f not in first],
                tickets=True)[:kept.TICKETS_BY_NAME]
        return [facts.Fact(f.id, f.status, f.fields + (
            [("why", "at " + f.get("where") + "; right: " + f.get("right"))]
            if f.kind == facts.TICKET else []) + [(kept.BY_NAME, "yes")],
                           f.file) for f in tickets]

    def fold_kept(self, plan, earlier):
        """take the tickets the `fold:` line of `plan`, an earlier leg's,
        named into this leg's brief: of those, the ones a planner's pass of
        `earlier` folded, which are only ones it was handed (`folded`)."""
        fold = kept.fold_of(plan)
        if getattr(self, "facts", None) is None or not fold:
            return
        taken = [i for p in earlier if p["step"] == PLANNER
                 for i in p["facts"].get("folded") or ()]
        self.brief.fold(i for i in fold[0] if i in taken)

    def unruled(self, handed):
        """-> `handed` with each decision nobody on record made marked so,
        for the brief to hand as a claim, and the others with whose word they
        are (`brief.marked`). on a leg that could not read the rulings record
        of the one it picks up, a stamp is looked for in the whole of
        decisions.md: that no entry there can be told apart says nothing of
        who made a decision."""
        if not any(f.kind == "decision" for f in handed):
            held = []
        elif getattr(getattr(self, "kept", None), "lost", False):
            held = decisions.read(Path(self.workdir))
        else:
            held = self.decided()
        own, leads = set(), set()
        for d in held:
            (leads if rulings.by_lead(d) or ruling.picked(d) else own).add(
                d.at.strftime(decisions.STAMP))
        return [kept.marked(f, own, leads) for f in handed]

    def changed_in_run(self, handed):
        """-> `handed` with each live fact whose anchored lines are no longer
        as they were when the run began handed stale, saying so in the words
        the on-read hook uses (`factsread.CHANGED_MARK`), after the live
        ones. lines that only moved whole are unchanged."""
        from agentweft.orchestrate import facts

        out = []
        for fact in handed:
            at = facts.anchor_of(fact) if fact.status == facts.LIVE else None
            if at is not None and at.sha and not factsread.unchanged(
                    self.workdir, at, facts):
                fact = facts.Fact(fact.id, facts.STALE, list(fact.fields) + [
                    (kept.CHANGED, factsread.CHANGED_MARK.format(
                        at.path + ":" + str(at.first) + "-" + str(at.last)))],
                    fact.file)
            out.append(fact)
        return sorted(out, key=lambda f: f.status != facts.LIVE)

    def read_first(self, step):
        """-> (the line on the files project.yml says `step`'s role reads
        first, "" for none, the ones in the place). an entry outside the
        place, a path on the machine above all, is counted and never
        named."""
        from agentweft.guardrails import factsguard

        held = getattr(self, "project", None)
        if held is None or held.text is None:
            return "", []
        role = self.role_for(step)
        try:
            said = held.read().read_first(role)
        except ValueError:
            return "", []
        if not said:
            return "", []
        root = Path(self.workdir).resolve()
        there, missing, outside = [], [], 0
        for entry in said:
            rel = entry.replace("\\", "/")
            try:
                inside = not factsguard.machine_path(entry) \
                    and not Path(rel).is_absolute() and not rel.startswith("/")
                if inside:
                    target = (root / rel).resolve()
                    target.relative_to(root)
            except (ValueError, OSError):
                inside = False
            try:
                lies = inside and target.is_file()
            except OSError:
                # a name too long for the disk names no file of it
                lies = False
            if not inside:
                outside = outside + 1
            elif lies:
                there.append(rel)
            else:
                missing.append(rel)
        named = there + [m + " (not in the place)" for m in missing]
        line = ("read these first, as the project names them for the " + role
                + ": " + (", ".join(named) if named else "none"))
        if outside:
            line = line + "; " + str(outside) + (" entry" if outside == 1
                                                  else " entries") \
                + " outside the place left out"
        return line, there

    def docs_handed(self, step, task=None, extra="", seen=None):
        """-> (the lines on the project's docs for `step`, the docs they
        name): the files its role reads first, then the docs that name a
        file of the place it is handed, the nearest first, under their own
        cap; a handed path that is no file of the place names nothing. with
        the lane off no doc is searched. the docs left out at the cap go on
        `seen` (`considered.Seen`), when given one."""
        from agentweft.guardrails import retroedits

        line, first = self.read_first(step)
        lines = [line] if line else []
        store = getattr(self, "facts", None)
        if store is not None and not store.off:
            try:
                files = [f for f in self.files_handed(step, task, extra)
                         if not other_share(f, store.root)
                         and (Path(store.root) / f).is_file()]
                lines.extend(retroedits.named(
                    store.root, files,
                    own=store.own, docs=retroedits.DOCS_HANDED,
                    chars=retroedits.CHARS_HANDED, near=True,
                    cut=seen.docs_cut if seen is not None else None))
            except OSError as e:
                print("docs: not handed to " + step + ": " + str(e))
        names = list(first)
        names.extend(d for d in retroedits.handed_docs(lines)
                     if d not in names)
        return lines, names

    def lens_for(self, step):
        """-> what this reviewer reads for and what the others in the run
        read for, or "" when it is not one of two or more with a lens."""
        mine, others = None, []
        for s in self.fm.steps:
            if s.get("role") != REVIEWER or not s.get("lens"):
                continue
            if step_id(s) == step:
                mine = s["lens"].strip()
            else:
                others.append(s["lens"].strip())
        if mine is None or not others:
            return ""
        return ("\n\nyou are one of " + str(len(others) + 1) + " reviewers of"
                " this change, and each reads for something the others do"
                " not.\nyou read for: " + mine + "\nthe others read for: "
                + "; ".join(others) + "\nleave their part to them. something"
                " plainly wrong outside your part still goes in.\n")

    def verbosity_for(self, step):
        """-> the step's `verbosity`, None when it names none."""
        for s in self.fm.steps:
            if step_id(s) == step:
                return s.get("verbosity")
        return None

    def width_for(self, step):
        for s in self.fm.steps:
            if step_id(s) == step:
                said = settings.get("workers", step=s, flow=self.fm)
                try:
                    return int(said)
                except ValueError:
                    # the environment's, as a flow file's is checked when it
                    # is read. it says only how many tasks run at once, and
                    # the step before them is paid for, so it ends no run
                    width = settings.DEFAULTS["workers"]
                    print(settings.env_name("workers") + " should be a whole"
                          " number, not " + repr(said) + ", so "
                          + str(width) + " tasks run at once")
                    return width
        return 1

    def calls_for(self, step, handed):
        """-> the calls `step` is about to make on what it was handed: one,
        or one per task of the fanned step not already done."""
        if step != self.fan:
            return 1
        plan, done = handed, getattr(self, "reuse", {})
        if handed.verdict == "redo" and getattr(self, "plan", None) is not None:
            plan, done = self.plan, {}
        return max(1, len(fan.tasks(plan.output)) - len(done))

    def charge(self, prompt, answer, provider, model=None):
        """every go the answer took, the failed ones too: each was paid for."""
        replies = getattr(answer, "replies", None)
        if replies is None:
            self.budget.charge(prompt, answer[0], provider=provider,
                               model=model)
            return
        model = trace.or_answered(replies, model)
        for reply in replies:
            error = None if reply else kind_of(reply).__name__.lower()
            self.budget.charge(prompt, reply, provider=provider, error=error,
                               model=model)

    def ask(self, prompt, step, used):
        """a redo re-runs most of a flow unchanged, so inside one run the same
        prompt to the same provider is the same answer. the answers are the
        run's own: a second run or a second eval case handed the first one's
        answer was scored on work it never did. an answer given up on is not
        kept, so the next time it is asked again."""
        # read off engine at each go, not imported: a fake put in its place
        # there has to be the one asked
        from . import engine

        prompt = writable(prompt)
        key = (getattr(used, "copy_of", used), prompt, used.going,
               (used.carry or {}).get("from"))
        if key in self.answers:
            print("step " + step + " came from the cache")
            return engine.Answer(self.answers[key], True)
        used.cache = cachelife.chosen(self, step, used)
        record = getattr(self, "record", None)
        if record is not None and used.cache is not None:
            record.data.setdefault("cache", {}).setdefault(step, []).append(
                {"for": used.cache.span, "why": used.cache.why})
        if record is not None and record.data.get("at_work") != step:
            # what a status line names while the call goes (`said.step_now`),
            # and no more: the next save writes one that fails here. another
            # task of a fan-out can change the record as it is read
            record.data["at_work"] = step
            try:
                record.save(self.budget, secs=0)
            except (OSError, RuntimeError):
                pass
        try:
            answer = engine.call(prompt, timeout=self.timeout_for(step),
                                 cap=self.retries, step=step, provider=used)
        except (Outage, Fatal) as e:
            for said in [e] + e.replies:
                mend(said)
            raise
        for reply in getattr(answer, "replies", ()):
            mend(reply)
        text = writable(answer[0] or "")
        if text != (answer[0] or ""):
            answer = engine.Answer(text, answer[1],
                                   getattr(answer, "replies", ()),
                                   getattr(answer, "retries", None))
        if answer[0]:
            self.answers[key] = answer[0]
        return answer

    def save_spent(self):
        """put what the run has spent on its record while a fan-out's other
        tasks go on: a run killed in them is carried on with the tasks it
        finished. one that cannot be written fails at the next save, where
        the loop says so."""
        record = getattr(self, "record", None)
        if record is None:
            return
        # one at a time, or a task's older count could land on a newer one
        with self.lock:
            try:
                record.save(self.budget, secs=0)
            except (OSError, RuntimeError):
                pass

    def timeout_for(self, step):
        """-> a step's timeout; the retro's too, lowered only by the flow's
        `retro_timeout`, never past a step's."""
        from . import retro

        if step != retro.STEP:
            return self.timeout
        said = (getattr(self, "fm", None) or {}).get("retro_timeout")
        own = said if isinstance(said, int) and not isinstance(said, bool) \
            and said > 0 else self.timeout
        return min(own, self.timeout)

    def policed_now(self):
        """-> what the off task check found since this was last asked."""
        with self.police_lock:
            out, self.policed = self.policed, []
        return out

    def taken(self):
        """-> the goes made since this was last asked, for the trace line."""
        out, self.attempts = self.attempts, []
        return out

    def step(self, step, previous=EMPTY, extra="", task=None, last=""):
        import time as _t

        began = _t.monotonic()
        role = self.role_for(step)
        prompt = load_prompt(self.flow, step, self.by_role[role], role)
        terse = self.verbosity_for(step) == "terse"
        if terse:
            prompt = prompt + resolver.fragment("terse")
        prompt = prompt + self.lens_for(step)
        if step == getattr(self, "lead", None) and not getattr(
                self, "lead_off", False) and consult.cap_of(self.fm):
            prompt = prompt + resolver.fragment("consult")
        # read before anything is appended or the task is put in: what an
        # earlier step produced, or a task quoting a review, can carry its own
        # verdict line, and that does not ask this one for one
        asked = asks_for_verdict(prompt)
        reviews_spec = asked and prompts.reads_spec(prompt)
        found = self.produced.get(investigate.STEP, "") \
            if step != investigate.STEP else ""
        prompt = investigate.scope(prompt, found)
        if step == investigate.STEP:
            prompt = prompt + investigate.plan_words(self.fm)
        values = prompts.spec_of(prompt, getattr(self, "start", None))
        lead = getattr(self, "lead", None)
        led = bool(lead) and not getattr(self, "lead_off", False)
        values.update(prompts.plan_of(prompt, (
            self.produced.get(lead) or getattr(self, "plan_kept", ""))
            if led else "", led))
        notes = getattr(self, "brief", None)
        briefed = ""
        handed = []
        docs, docs_named = [], []
        reached, takes_brief = considered.Seen(), self.briefs(step)
        if not takes_brief:
            prompt = prompts.drop_brief(prompt, resolver.fragment("brief"))
        else:
            handed = self.facts_handed(step, task, extra, reached) \
                if notes else []
            if notes:
                docs, docs_named = self.docs_handed(step, task, extra, reached)
            briefed = notes.text(step, handed, docs) if notes else ""
            values.update(prompts.brief_of(briefed))
        if self.task_text is not None:
            values[prompts.MARK] = self.task_text
        prompt = prompts.fill(prompt, values)
        prompt = prompt + goal.fragment(getattr(self, "goal", None))
        if self.writes_tests(step):
            prompt = prompt + levels.as_prompt(self.fm, self.workdir)
        if self.writes_for(step) == "spec":
            prompt = prompt + bounds.as_prompt(snapshot.spec_globs())
        if self.writes_for(step) == "tests" and getattr(self, "coverage",
                                                        None):
            prompt = prompt + kept.steer(self.coverage)
        if self.writes_for(step) == "tests" or self.writes_tests(step):
            prompt = prompt + testmap.as_prompt(self.workdir, [
                self.task_text or "", self.produced.get(PLANNER, "")])
            prompt = prompt + testmap.supplied(self.supplied(step))
        prompt = prompt + suites.told(getattr(self, "suites", None))
        if getattr(self, "unmoved", None) is not None:
            prompt = prompt + commits.TOLD
        # the grant goes out with the role's own rules, before whatever this
        # particular call is about. it is the only half of a boundary that can
        # happen before the answer exists, and a step that was never told its
        # grant is one this cannot fairly hold to it afterwards.
        said = self.by_step.get(step, self.provider).granted()
        prompt = prompt + boundary.as_prompt(
            self.grant_for(step),
            shell_writes=said.get("shell_writes") if said else None)
        # everything after this is what a step carrying its session on has
        # not been sent already
        head = prompt
        # the brief quotes files as they are now, so a step's own edit between
        # its goes would move a head that holds nothing new for it
        held = head.replace(briefed, notes.key(step, handed, docs_named),
                            1) if briefed else head
        if extra:
            prompt = prompt + extra
        from .gating import breach_brief, handed_brief
        prompt = prompt + breach_brief(self, step) + handed_brief(self, step)
        ran = [line for k, lines in getattr(self, "proven", {}).items()
               if k != step for line in lines]
        if ran:
            prompt = (prompt + "\n\nwhat the runner ran and saw itself, not"
                      " what a step said:\n" + "\n".join(ran))
        block = investigate.handed(found)
        prompt = prompt + block
        reports = self.reports_for(step)
        if reports:
            prompt = prompt + synthesise.brief(reports)
        elif block and previous.role == investigate.INVESTIGATOR:
            # the investigator's findings are handed as its labelled lines;
            # its account of how it got them still travels
            prompt = prompt + previous.as_brief(self.stands)
        elif previous:
            prompt = prompt + previous.as_prompt(self.stands)
        else:
            ruled = on_record(self.rulings())
            if ruled:
                prompt = prompt + "\n" + "\n".join(ruled) + "\n"
        # last, so every go at the step shares the whole prompt before it
        prompt = prompt + self.gate_said.get(step, "")
        prompt = prompt + getattr(self, "ruled", {}).get(step, "") + last
        tried = trace.Attempt(task)
        tickets, fit = [], ([], [], [])
        if handed:
            fit = notes.fit(handed)
            fitted = [f for f, _ in fit[0]]
            tried.facts = [f.id for f in fitted]
            tickets = [f.id for f in fitted
                       if f.kind in (facts.NICE, facts.TICKET)]
            if step == PLANNER:
                tried.by_name = [f.id for f in fitted if f.get(kept.BY_NAME)]
        if docs_named:
            tried.docs = docs_named
        self.attempts.append(tried)
        used = self.by_step.get(step, self.provider)
        if step == getattr(self, "fan", None):
            # its tasks run side by side, and what one call is handed is set
            # on the provider: on a shared one a task was told what another
            # was handed, or nothing once that one had answered
            used, shared = copy.copy(used), used
            used.copy_of = shared
        used.at(step, task)
        self.read_auth(used)
        tried.effort = self.effort_for(step, used)
        used.going = tried.effort["base"] and tried.effort["asked"]
        used.terse = terse
        if terse:
            limit = used.output_limit()
            tried.verbosity = {"asked": "terse", "limit": limit,
                               "applies": limit is not None}
        carry = getattr(self, "sessions", None) is not None \
            and self.carry_for(step, used, held)
        if carry:
            tried.lapsed = carry.pop("lapsed", None)
        used.carry = carry or None
        sent = prompt
        if carry and carry.get("from"):
            tried.continued = carry["from"]
            sent = prompts.CARRIED_ON + prompt[len(head):]
        tried.considered = considered.of(self, reached, handed, fit,
                                         takes_brief, tried.continued, sent)
        if step != getattr(self, "fan", None):
            getattr(self, "forged", {}).pop(step, None)
        if carry:
            with self.lock:
                self.busy.add(step)
        used.facts_handed = list(tried.facts or [])
        try:
            answer = tried.answered(self.ask(sent, step, used))
        except (Outage, Fatal) as e:
            from .engine import Answer

            refused = tried.answered(Answer("", False, e.replies, e.retries))
            self.charge(sent, refused, providers.connectors.label(used), used.asks_for())
            if carry and isinstance(e, Fatal):
                self.keep_session(step, used, held, refused, carry)
            tried.replies[:0] = warm.taken(self, step)
            raise
        finally:
            used.facts_handed = None
            # the provider object is shared: a call the runner makes on it
            # after this one (a consult, the retro, the acceptance checks)
            # would otherwise fork this step's session
            used.carry = None
            if carry:
                with self.lock:
                    self.busy.discard(step)
            self.held_rulings(step)
        if carry:
            self.keep_session(step, used, held, answer, carry)
            tried.advice = self.advice_for(step, answer,
                                           carried=bool(tried.continued))
        self.read_facts(tried, used)
        text, cached = answer
        self.produced[step] = text
        if getattr(self, "policing", police.OFF) != police.OFF and not cached:
            seen = police.report(step, used, self.grant_for(step),
                                 trace.sessions([tried]), self.network,
                                 prompt)
            with self.police_lock:
                self.policed.append(seen)
        if not cached:
            # a cached answer costs nothing and was counting against the cap,
            # so a flow with a redo in it hit the ceiling on work it never did
            self.charge(sent, answer, providers.connectors.label(used), used.asks_for())
        said = verdict(text, asked=asked)
        left = self.spec_unruled() if reviews_spec and said == "ok" else []
        if left:
            said = "redo"
            rest = text.strip().split("\n", 1)
            text = ("VERDICT: redo\n\n" + specfiles.unruled_redo(left)
                    + "\n\n" + (rest[1].strip() if len(rest) > 1 else "")
                    ).rstrip() + "\n"
            self.produced[step] = text
        start = getattr(self, "start", None)
        block = to_files(back(parse(text),
                              transcript(trace.last(tried, "session"),
                                         tried.continued),
                              self.workdir, start),
                         self.workdir, start)
        self.keep(role, block)
        fold = kept.fold_of(text) if step == PLANNER and tickets else None
        if fold is not None:
            asked = kept.named_tickets(self.task_text)
            tried.folded = [i for i in fold[0] if i in tickets and i in asked]
            tried.fold_why = fold[1]
        named = kept.coverage_of(text) if self.writes_for(step) != "tests" \
            else []
        if named:
            tried.coverage = named
            with self.lock:
                self.coverage = [n for n in getattr(self, "coverage", [])
                                 if n not in named] + named
        if notes is not None:
            notes.fold(getattr(tried, "folded", None) or ())
            notes.add(step, task, role, block)
            if getattr(self, "folder", None) is not None:
                notes.save(self.folder)
        # after the police and the transcript have read this go's own
        # sessions: a warm call's copy is never written to disk
        tried.replies[:0] = warm.taken(self, step)
        return Handoff(role, text, said,
                       meta={"seconds": round(_t.monotonic() - began, 1),
                             "cached": cached, "provider": used.name,
                             "asked": asked,
                             "allowed": declared(prompt) if asked else (),
                             "rulings": self.rulings()},
                       block=block, carried=list(self.constraints),
                       asked=list(self.questions),
                       answered=list(self.answered_asks))

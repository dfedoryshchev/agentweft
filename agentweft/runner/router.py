"""what runs next.

the step list has been a straight line since july: do these, in this order,
every time. that was fine until a step could come back and say the work is
wrong, which the reviewer has been able to do since september - and then the
straight line had a special case bolted onto the side of it.

so: the flow says where a verdict sends you, and the runner asks instead of
walking a list.

a step is named here by the file its words are in, because that is the only
name that tells two steps of the same role apart. `on_redo` names a ROLE
though - it is a person writing down who has to go again - so it is looked up
rather than turned into a file name.

two steps can answer to that role, and then the lookup has to pick one. it
picks the last one BEFORE the step sending the work away, which is the answer
this file already gives when nothing is declared at all: `_back_to` walks
backwards for a worker. a redo is work going back the way it came, so the one
it goes back to is the nearest, not the earliest. a target with nothing behind
it is a role the run has not reached, which has no nearest, so that one stays
the flow's first step of the role.
"""
from agentweft.flow.spec import step_id

from .config import SPEC_CHANGE, VERDICTS

REDO_CAP = 2
GATE_CAP = 1


class Router(object):
    def __init__(self, spec, cap=None):
        self.order = [step_id(s) for s in spec.steps]
        self.roles = {step_id(s): s["role"] for s in spec.steps}
        first_for_role = {}
        for s in spec.steps:
            first_for_role.setdefault(s["role"], step_id(s))
        self.on_redo = {}
        for i, s in enumerate(spec.steps):
            target = s.get("on_redo")
            if target:
                self.on_redo[step_id(s)] = \
                    self._earlier(i, lambda role: role == target) \
                    or first_for_role.get(target, target + ".md")
        # where a reviewer's WOULD PASS line goes (`wouldpass.py`): only to a
        # step before it, the one that wrote the tests it read
        self.on_missed = {}
        for i, s in enumerate(spec.steps):
            target = s.get("on_missed")
            found = self._earlier(i, lambda role: role == target) \
                if target else None
            if found:
                self.on_missed[step_id(s)] = found
        self.must = {}
        for s in spec.steps:
            if s.get("must_produce"):
                self.must[step_id(s)] = s["must_produce"]
        said = spec.get("send_backs") if hasattr(spec, "get") else None
        self.cap = cap if cap is not None else \
            (REDO_CAP if said is None else said)
        self.gate_limit = GATE_CAP if said is None else said
        # what the caps are counted against, in one table a run's record can
        # hold (`carry`)
        self.counts = {"sent_back": 0, "missed": 0, "gate_tries": {},
                       "wrong_tries": {}}
        self.gate_tries = self.counts["gate_tries"]
        self.wrong_tries = self.counts["wrong_tries"]
        # how often each step has been sent back, by any route: its next go
        # thinks that many levels harder
        self.ups = {}

    @property
    def sent_back(self):
        return self.counts["sent_back"]

    @sent_back.setter
    def sent_back(self, n):
        self.counts["sent_back"] = n

    @property
    def missed(self):
        return self.counts["missed"]

    @missed.setter
    def missed(self, n):
        self.counts["missed"] = n

    def carry(self, kept):
        """go on from the counts of the leg before, `kept` as its record
        holds them; one that is missing or no count stays at none."""
        def count(n):
            return isinstance(n, int) and not isinstance(n, bool) and n > 0

        for key, now in self.counts.items():
            said = kept.get(key) if isinstance(kept, dict) else None
            if isinstance(now, dict) and isinstance(said, dict):
                now.update((k, n) for k, n in said.items() if count(n))
            elif not isinstance(now, dict) and count(said):
                self.counts[key] = said

    def sent_to(self, step):
        """note that the work went back to `step`, and hand it back."""
        self.ups[step] = self.ups.get(step, 0) + 1
        return step

    def first(self):
        return self.order[0] if self.order else None

    def gate(self, step, handoff):
        """a step can be required to have produced something. red before green
        is not a preference in fix-with-test, it is the flow."""
        want = self.must.get(step)
        if want and want not in handoff.output:
            return "step " + step + " did not produce " + want
        return self.unread(step, handoff)

    def unread(self, step, handoff):
        """a step told which verdicts it may give that answered something
        else. only redo is acted on, so any other word would walk on as an
        ok, and a word its file never offered is not an answer to it either.

        an empty answer is left to the check that stops a run on nothing.
        """
        if not handoff.meta.get("asked") or not handoff.output:
            return None
        allowed = handoff.meta.get("allowed") or VERDICTS
        if handoff.verdict in allowed and handoff.verdict in VERDICTS:
            return None
        asked = "step " + step + " was asked for a verdict and "
        if not handoff.verdict:
            return asked + "its answer has no verdict line"
        if handoff.verdict == SPEC_CHANGE and SPEC_CHANGE in allowed:
            return (asked + 'answered "' + SPEC_CHANGE + '", and the run did'
                    " not stop for the ruling it asks for")
        return (asked + 'answered "' + handoff.verdict + '", which is not '
                + " or ".join(allowed) + ", the verdicts its file lists")

    def out_of_redos(self, handoff):
        """a redo the cap will not send anywhere. asked before `next`, which
        is what spends the cap."""
        return handoff.verdict == "redo" and self.sent_back >= self.cap

    def next(self, step, handoff):
        """-> the next step, or None when there is nothing left."""
        if handoff.verdict == "redo" and self.sent_back < self.cap:
            target = self.sends_to(step)
            if target:
                self.sent_back = self.sent_back + 1
                return self.sent_to(target)
        i = self.order.index(step)
        return self.order[i + 1] if i + 1 < len(self.order) else None

    def sends_to(self, step):
        """-> the step a redo from `step` goes to, None for none."""
        return self.on_redo.get(step) or self._back_to(step)

    def missed_to(self, step):
        """-> the step a WOULD PASS line from `step` goes to, None when `step`
        sends none or one has gone this run. asked once per line, which is
        what spends it."""
        target = self.on_missed.get(step)
        if not target or self.missed:
            return None
        self.missed += 1
        return target

    def gate_cap(self, step):
        """how many times a failed gate sends this step back before the run
        stops on it: the flow's `send_backs`, or once when it has none. the
        verdict cap reads the same key but counts trips for the whole run,
        which is why the two defaults differ."""
        return self.gate_limit

    def gate_back(self, step):
        """-> the step a failed gate sends the work to, or None when it has
        gone back as often as the cap allows. asked once per failure, which is
        what spends it.

        it is the step itself: the gate failed what that step produced, and
        the `on_redo` target is where a judge's verdict sends work, which
        here would redo a step that did nothing wrong. it counts per step, so
        one step's failures never use up another's.
        """
        tries = self.gate_tries.get(step, 0)
        if tries >= self.gate_cap(step):
            return None
        self.gate_tries[step] = tries + 1
        return self.sent_to(step)

    def wrong_back(self, test):
        """whether a test a step called wrong may go back to the step that
        wrote it: the flow's `send_backs` times per test, and per test file
        on a declared suite once code is written (`wrongtest.judge`), once
        when it has none. asked once per claim, which is what spends it."""
        tries = self.wrong_tries.get(test, 0)
        if tries >= self.gate_limit:
            return False
        self.wrong_tries[test] = tries + 1
        return True

    def _back_to(self, step):
        # nothing declared, so back to whoever produced the thing being judged
        i = self.order.index(step)
        return self._earlier(i, lambda role: role.startswith("worker")) \
            or (self.order[0] if i else None)

    def _earlier(self, i, fits):
        """-> the last step before the one at i whose role fits, or None."""
        for step in reversed(self.order[:i]):
            if fits(self.roles.get(step, "")):
                return step
        return None

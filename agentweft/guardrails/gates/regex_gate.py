import re

from .base import Gate, register
from .redtest_gate import truth


@register
class RegexGate(Gate):
    """must match, or must not match. the two cover most of what i want."""

    name = "regex"
    options = ("pattern", "present")
    # the options read as true or false (`truth`), checked as the flow loads
    truths = ("present",)

    def run(self, text):
        odd = [k for k in self.opts if k not in self.options]
        if odd:
            return self.broke("unknown option " + ", ".join(map(str, odd))
                              + ". it takes: " + ", ".join(self.options))
        pattern = self.opts.get("pattern")
        if not isinstance(pattern, str) or not pattern:
            return self.broke("no pattern, so nothing is checked")
        want = truth(self.opts.get("present", True))
        if want is None:
            return self.broke("present: " + repr(self.opts.get("present"))
                              + " is not true or false")
        try:
            compiled = re.compile(pattern, re.M)
        except re.error as e:
            return self.broke("pattern " + pattern + ": " + str(e))
        if not (text or "").strip():
            return self.fail("the step answered nothing")
        found = compiled.search(text) is not None
        if found == want:
            return self.ok()
        if want:
            return self.fail("no match for " + pattern)
        return self.fail("matched " + pattern + " and should not have")

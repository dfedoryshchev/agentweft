from .base import Gate, register


def count(value):
    """-> a line count from an option: an int, or digits as a string. None
    when it is neither."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return None


@register
class LengthGate(Gate):
    """the digest that ran to four pages is why this exists."""

    name = "length"
    options = ("max_lines", "min_lines")

    def run(self, text):
        odd = [k for k in self.opts if k not in self.options]
        if odd:
            return self.broke("unknown option " + ", ".join(map(str, odd))
                              + ". it takes: " + ", ".join(self.options))
        limits = []
        for key in ("max_lines", "min_lines"):
            value = self.opts.get(key)
            n = 0 if value is None else count(value)
            if n is None:
                return self.broke(key + ": " + repr(value)
                                  + " is not a count of lines")
            limits.append(n)
        most, least = limits
        if not most and not least:
            return self.broke("no max_lines or min_lines, so nothing is"
                              " checked")
        lines = [l for l in (text or "").split("\n") if l.strip()]
        if not lines:
            return self.fail("the step answered nothing")
        if most and len(lines) > most:
            return self.fail(str(len(lines)) + " lines, cap is " + str(most))
        if least and len(lines) < least:
            return self.fail(str(len(lines)) + " lines, wanted " + str(least))
        return self.ok(str(len(lines)) + " lines")

"""what kind of wrong it was. the runner only retries one of these.

a reply that says whether going again can help is taken at its word. the
markers below are for a provider that has no such field, a plain command
that only prints text.
"""
import datetime
import errno
import os
import re

FULL = tuple(n for n in (errno.ENOSPC, getattr(errno, "EDQUOT", None))
             if n is not None)


def disk_full(e):
    """-> what to say of `e` when it is a write the disk had no room for,
    "" when it is anything else."""
    if not isinstance(e, OSError) or e.errno not in FULL:
        return ""
    return ("the disk is full (" + (e.strerror or os.strerror(e.errno))
            + (": " + str(e.filename) if e.filename else "") + ")")


class Transient(Exception):
    """the cli fell over and it is worth going again. timeout, rate limit."""


class Fatal(Exception):
    """going again will not help. no credentials, flow does not exist.

    `replies` and `retries` are as on Outage: the goes made before it gave
    up, which were paid for all the same.
    """

    def __init__(self, detail="", replies=(), retries=None):
        Exception.__init__(self, detail)
        self.detail = detail
        self.replies = list(replies)
        self.retries = dict(retries or {})


class Blocked(Fatal):
    """the provider answered without the model running: a prompt hook or a
    policy in the operator's own settings refused the prompt. not a fault of
    the run or of agentweft, so it stops under a cause of its own and prints
    no traceback."""


class BadPrompt(Exception):
    """it ran fine and gave me something i cannot use. a redo is the fix, not
    a retry - the same prompt gets the same answer."""


class Outage(Exception):
    """the account's own limit refused the call: a session, weekly or usage
    limit. going again before it resets is refused the same way, and the
    empty answer it leaves is not something any gate should be judging.

    `resets` is when the provider said it resets, "unknown" when it did not.
    `replies` is every go that was made, this one included: each was paid
    for, even the refused ones.
    """

    def __init__(self, detail, resets="unknown", replies=(), retries=None):
        Exception.__init__(self, detail)
        self.detail = detail
        self.resets = resets or "unknown"
        self.replies = list(replies)
        self.retries = dict(retries or {})


# an api key's prepaid balance ran out: nothing goes through until it is
# topped up, so a run waits for that like for any other limit
CREDIT = "credit balance is too low"
TOPPED_UP = "when the credit balance is topped up"

TRANSIENT_MARKERS = ("timeout", "timed out", "rate limit", "429", "connection reset",
                     "temporarily unavailable")
# a message the provider's safeguards flagged is flagged again the same way,
# and each go is charged for its whole prompt
FATAL_MARKERS = ("not found", "no such", "unauthorized", "invalid api key",
                 "permission denied", "safeguards flagged")
# what a plain-text command says when the account's limit refused it. a reply
# that says so in its own fields is read from those first; these are for
# whatever cannot.
OUTAGE_MARKERS = ("usage limit", "session limit", "weekly limit",
                  "hit your limit", "limit reached|", CREDIT,
                  "spend limit reached", "monthly spend limit",
                  "individual spend limit", "shared budget",
                  "group's budget")


def classify(stderr):
    low = (stderr or "").lower()
    for m in FATAL_MARKERS:
        if m in low:
            return Fatal
    for m in OUTAGE_MARKERS:
        if m in low:
            return Outage
    for m in TRANSIENT_MARKERS:
        if m in low:
            return Transient
    # unknown means transient. going again is cheap, giving up is not.
    return Transient


def kind_of(reply):
    """-> the kind of a failed reply: its own word for an outage first, then
    its own word on whether going again can help, and only when it has
    neither, what its text reads as. a test log with "500" in it is not a
    server error."""
    if getattr(reply, "outage", None):
        return Outage
    again = getattr(reply, "retryable", None)
    if again is True:
        return Transient
    if again is False:
        return Fatal
    return classify(getattr(reply, "detail", ""))


def when(epoch):
    """-> an epoch in seconds as local time, or None for anything else."""
    if isinstance(epoch, bool) or not isinstance(epoch, (int, float)):
        return None
    try:
        return datetime.datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M")
    except (OverflowError, OSError, ValueError):
        return None


# a quote ends it: an error body quotes the provider's own message
RESETS = re.compile(r"\bresets?\s+(?:at\s+)?\"?([^\"\r\n]+)[^\r\n]*",
                    re.IGNORECASE)
# an older claude cli put the reset after a bar, as an epoch
EPOCH = re.compile(r"limit reached\|(\d{9,})", re.IGNORECASE)


def resets(text):
    """-> when the limit in text says it resets, "unknown" when it does not."""
    text = (text or "").strip()
    if CREDIT in text.lower():
        return TOPPED_UP
    said = EPOCH.search(text)
    if said and when(int(said.group(1))):
        return when(int(said.group(1)))
    # the last line that has one: a "connection reset by peer" can come first
    said = RESETS.findall(text)
    if said:
        out = said[-1].strip().rstrip(".")
        # the cli appends "(exit 1)" to a failed call's words
        out = re.sub(r"\s*\(exit -?\d+\)$", "", out).strip()
        if out:
            return out
    return "unknown"

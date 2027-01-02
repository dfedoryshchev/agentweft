"""a shell step writes files with the write tool, not the shell.

a step granted `shell` gets Bash, and Bash can write any file: a redirect, a
heredoc, `sed -i`, a one-line python script. those are also where the time
goes. a heredoc turns the escapes in what it carries into real newlines, a
`sed` that matches nothing changes nothing and says nothing, and a script run
on Windows can flip every line end in the file, and each of those costs the
step turns to notice and undo. the Write and Edit tools have none of them.

so `claude` is handed this module as a PreToolUse hook on Bash and PowerShell
(`providers/cli_provider.py`), in the run's own `--settings`. permission rules
cannot say "Bash, but not the Bash that writes": they match a command by its
prefix. the hook reads the command, and when it writes a file it exits 2 with
a reason naming Write and Edit, which the cli takes as a refusal and shows the
model. every refusal is one json line in the run's `tool-denials.jsonl`, whose
path is the hook's one argument.

it reads the shell's own write syntax and the few programs whose whole job is
writing (`tee`, `cp`, `sed -i`, ...), in each command, in each command a
`$(...)` or backquotes run, and in the command a shell is handed by `-c` or
by a heredoc (`bash -c '...'`, `sh <<EOF`). it reads quotes as the shell
does: a `\\"` inside double quotes, a `$'...'` and a quote inside a
substitution do not end a word, a `<<` inside quotes or an arithmetic
`$((...))` opens no heredoc, and operators written together (`;>`, `)>`)
are read one by one. a program that writes files as a side effect of
something else is not seen, and neither is a command `eval` builds or a
script file a shell runs. anything the hook cannot read, a quote left open, input that is not a
call or an error of its own, is refused too, and its line in the denials file
says `unread` with the error's kind: a check that crashes and lets the call
through is no check, and a refusal nobody can count is no record.

a call that writes nothing is read for a shell reader (`cat`, `head`,
`sed`, `grep`, `rg`, `Get-Content`, ...: READ_SHAPES) on a file of the
place, each simple command matched whole against its reader's shape. such a
call is one json line in the run's `shell-reads.jsonl`, beside the denials
file: let through and marked `observed`, or, handed `--deny-reads`, refused
with a reason naming Read and Grep. a file git does not track (one it ignores,
one the run has just made), the run's tmp and a command's own output stay the
shell's.

a write into the system's temp folder (`/tmp`, which Git Bash maps onto
the user's temp folder, `$TMPDIR`, `$TEMP`, or the folder by its path) is
outside the place like any other: refused, the reason naming the run's own
`tmp/` beside the denials file, where a write is let through, and its line
marked `outside` with the path.

the same hook also stands on Write, Edit, MultiEdit and NotebookEdit for a
step that has them in a place: one granted `write` or `edit`, or one granted
nothing, which has every tool. it holds those tools to two things. each
`--place <path>` argument is the place the step works in, and a path outside
every one of them is refused, unless it is under the run's own `tmp/`, the
folder beside the denials file, where a step may keep a scratch file. the
fence compares the tree inside the place only, so a helper written beside it
would go unseen. each `--keep <path>` argument is a file no tool may write,
or a folder, ending in `/`, inside which no tool may write a `.md` file, and
the runner passes decisions.md and facts/ in the place (any other file there
is the project's own). a ruling there lets a change stand and a fact tells
the next step its way, so a step writing either would be ruling on its own
work (`guardrails/rulings.py` and `guardrails/factsguard.py` catch whatever
gets past). each `--keep-all <path>` is a path no tool may write, nor any
file under it: the runner passes the place's `.git`, whose config and hooks
git runs as the person (`guardrails/owngit.py`).

the retro's call is handed `--retro` as well, and with it the edit tools are
held to what the retro's fence can put back: a path whose way passes a link
or a junction (each part below the place is read for what it is, never by
its spelling, so a link that leads out is caught where the spelling stays
inside), a target that is there and is no plain file, a file over HOLD_MAX,
a path git ignores, and on Windows a name with a stream (`a.md:b`), a path
past 259 characters (a read of it fails as "not found" on a machine without
the long-path setting) and a name ending in a dot or a space (Windows drops
it, so the write lands on another name) are each refused with its own
reason. a git that cannot say whether the path is
ignored refuses the call as unread. for that call the runner also passes
the paths its fence could not hold as `--keep`, and the repos of their own
inside the place (a submodule, a nested repo) as `--keep-all`.

handed `--journal <folder>` too, the hook keeps, for each path in the place
it lets an edit tool write, what the path held before that write: one json
line in the folder's journal (the path, `absent` or a file's exec bits and
the sha of its bytes) and the bytes under `pre/`, by their sha. the first
write to a path keeps its copy; a later one keeps nothing more, and one that
spells a kept name another way in case or accents is refused. the runner
opens the journal before the call, and a journal that is not there, or that
cannot take the copy, refuses the write: a write with no copy kept could not
be put back. the retro's fence puts back from this journal
(`guardrails/retrofence.py`), and since it is on disk, a runner that dies
during the retro leaves it to the next start.

the module runs as a script, by path, in a process of its own, so nothing at
its top level may import from the package.
"""
import datetime
import hashlib
import json
import os
import posixpath
import re
import stat
import subprocess
import sys
import tempfile
import unicodedata

FILE = "tool-denials.jsonl"

TOOLS = ("Bash", "PowerShell")
# MultiEdit is an older name the cli still maps onto Edit
EDITORS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
KEEP = "--keep"
KEEP_ALL = "--keep-all"
PLACE = "--place"
RETRO = "--retro"
JOURNAL = "--journal"
JOURNAL_FILE = "journal.jsonl"
PRE = "pre"
SCRATCH = "tmp"
# the biggest file the retro's fence keeps a copy of to put back
HOLD_MAX = 1 << 20
RULINGS = "decisions.md"

SEPARATORS = {";", ";;", "&", "&&", "|", "||", "|&", "(", ")", "{", "}"}
REDIRECTS = {">", ">>", ">|", "&>", "&>>", ">&"}
SINKS = {"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty", "nul", "nul:",
         "$null"}
TEMP = re.compile(r"^(\$\{?(TMPDIR|TEMP|TMP)\}?|\$env:(TEMP|TMP)|/tmp)"
                  r"([\\/]|$)", re.I)
WRAPPERS = {"sudo", "env", "command", "nohup", "time", "exec", "builtin"}
# a wrapper's options that take the next word as their value
WRAPPED = {"sudo": ("-u", "-g", "-p", "-C", "-D", "-r", "-t", "-T", "-U",
                    "--user", "--group", "--prompt", "--close-from",
                    "--chdir", "--role", "--type", "--command-timeout",
                    "--other-user", "--host"),
           "env": ("-u", "-C", "-S", "--unset", "--chdir", "--split-string"),
           "time": ("-f", "-o", "--format", "--output"),
           "exec": ("-a",), "command": (), "nohup": (), "builtin": ()}
COPIERS = {"cp", "mv", "install", "copy-item", "move-item", "copy", "move"}
PS_WRITERS = {"set-content", "out-file", "add-content", "tee-object", "sc",
              "ac"}
# a whole string that is a mode to write in, tarfile's `w:gz`, h5py's `w-` and
# gzip's `w9` too: a file's own name (`open('app.py')`) can open on the same
# letters
PY_MODE = r"""['"][rbtU+]*[wax][bt+\d-]*(?:[:|]\w*)?\\?['"]"""
PY_WRITE = re.compile(r"""\bopen\s*\((?:[^()]|\([^()]*\))*?""" + PY_MODE
                      + r"""|\bmode\s*=\s*\\?(?:['"](?:(?:over)?write"""
                      + r"""|append)|""" + PY_MODE + r""")|\.write_(?:text|bytes)\s*\("""
                      + r"""|\bO_(?:WRONLY|RDWR|CREAT|APPEND|TRUNC)\b""")
NET_WRITE = re.compile(r"\bWriteAll(?:Text|Lines|Bytes)\b|\bAppendAll"
                       r"(?:Text|Lines)\b")
HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")

REASON = ("refused: `{0}` writes a file from the shell. create a file with the"
          " Write tool and change one with Edit; a step granted neither may"
          " not write files. if the change cannot be made that way, say what"
          " you needed on a NEEDS: line and stop.")
KEPT = ("refused: `{0}` is the run's record of rulings, and only the runner"
        " writes it. a ruling comes from the operator or the lead: ask on a"
        " NEEDS: line and stop.")
KEPT_FACTS = ("refused: `{0}` is in the project's facts, and only the runner"
              " writes them. say what you found in your handoff block, on a"
              " DECIDED or DOUBTS line.")
KEPT_GIT = ("refused: `{0}` is in the place's `.git/`, which no step writes:"
            " its config and hooks run as the operator on the runner's next"
            " git. change the project's files; if the repo's git needs"
            " changing, say so on a NEEDS: line and stop.")
OUTSIDE = ("refused: `{0}` is outside the place this step works in, and"
           " nothing outside it is the step's to change. write the project's"
           " files inside the place{1}.")
SCRATCH_SAID = ", and a scratch file under `{0}`"
TEMP_SAID = ("refused: `{0}` writes into the system's temp folder, outside the"
             " place this step works in. a scratch file goes under `{1}`, the"
             " run's own tmp, written with the Write tool.")
KEPT_HELD = ("refused: `{0}` is held as it is for this call: the runner could"
             " not keep a copy of it to put back, so no tool writes it. say"
             " the change it needs in your answer.")
KEPT_REPO = ("refused: `{0}` is inside `{1}`, a repo of its own inside the"
             " place, which no tool of this call writes. say the change it"
             " needs in your answer.")
LINKED = ("refused: `{0}` goes through `{1}`, a link, so the write would land"
          " where the link points. write a file by its own path, with no link"
          " on the way.")
NOT_FILE = ("refused: `{0}` is there and is not a plain file (a folder, a link"
            " or a device), and this call writes plain files only.")
OVER_CAP = ("refused: `{0}` is over {1} MiB, too big for the runner to keep a"
            " copy of, so a change to it could not be put back. say the change"
            " it needs in your answer.")
IGNORED = ("refused: git ignores `{0}`, so the runner holds no copy of it and"
           " could not put a change back. change only files git lists or"
           " would list.")
STREAM = ("refused: `{0}` names a stream of a file (the part after `:`), which"
          " no listing of the place shows. write the file by its own name.")
TOO_LONG = ("refused: `{0}` is {1} characters, past the {2} a path can have on"
            " Windows for the runner to read it back, so a change to it could"
            " not be put back. say the change it needs in your answer.")
ALIAS = ("refused: `{0}` has a name ending in a dot or a space, which Windows"
         " drops, so the write would land on another name than the one it"
         " spells. write the file by its own name.")
# past this a read on Windows fails as "not found" on a machine without the
# long-path setting, so the runner would see an absent file it cannot put back
WINDOWS_PATH_MAX = 259
NO_COPY = ("refused: the runner could not keep a copy of `{0}` before this"
           " write ({1}), so a change to it could not be put back. say the"
           " change it needs in your answer.")
SPELT = ("refused: `{0}` spells a name this call already wrote as `{1}` in"
         " another way (case or accents), which one file system reads as the"
         " same file and another as two. write it as `{1}`.")
UNREAD = ("refused: the shell-write check could not read this call ({0}), so"
          " it is not let through. create or change files with the Write or"
          " Edit tool.")
READS_FILE = "shell-reads.jsonl"
DENY_READS = "--deny-reads"
READ_SAID = ("refused: `{0}` reads `{1}`, a file of the place, from the shell."
             " open a file with the Read tool and search the place with Grep;"
             " change a file with Edit and create one with Write. a command's"
             " own output, a file git does not track (a log, a file this run"
             " made) and the run's tmp stay open to the shell.")
UNPARSED_SAID = ("refused: `{0}` runs a reader on a file this check cannot"
                 " name (a variable, a substitution, a folder it cannot"
                 " follow), so it is not let through. open a file with the"
                 " Read tool and search the place with Grep.")


def heredocs(command, expanded=None):
    """-> (the command with every heredoc body taken out, [the bodies]). a
    list handed as `expanded` gets, per body, whether its word is unquoted,
    so that the shell runs the substitutions in it."""
    lines = command.split("\n")
    kept, bodies = [], []
    state = [None, 0]
    i = 0
    while i < len(lines):
        line = lines[i]
        bare_at = open_at(line, state)
        found = [m for m in HEREDOC.finditer(line) if m.start() in bare_at]
        for m in reversed(found):
            # a backslash-newline after a `<<` whose body is taken out: the
            # words stay as they were, and a `$(...)` read again opens no
            # second heredoc that would eat the lines after it
            line = line[:m.start() + 2] + "\\\n" + line[m.start() + 2:]
        kept.append(line)
        i = i + 1
        for m in found:
            word, dash = m.group(3), m.group(1)
            if expanded is not None:
                expanded.append(not m.group(2))
            body = []
            while i < len(lines):
                end = lines[i].lstrip("\t") if dash else lines[i]
                i = i + 1
                if end.rstrip("\r") == word:
                    break
                body.append(lines[i - 1])
            bodies.append("\n".join(body))
    return "\n".join(kept), bodies


def open_at(line, state):
    """-> the indices of `line` that stand outside any quote, arithmetic
    `$((...))` or comment, where a `<<` opens a heredoc. `state`, [the
    open quote or None, the arithmetic's paren depth], carries a quote or
    an arithmetic across lines and is updated."""
    out = set()
    i, n = 0, len(line)
    while i < n:
        c, quote = line[i], state[0]
        if quote == "'":
            state[0] = None if c == "'" else quote
        elif quote in ('"', "$'"):
            if c == "\\":
                i = i + 1
            elif c == quote[-1]:
                state[0] = None
        elif c == "\\":
            i = i + 1
        elif c == "'" or c == '"':
            state[0] = c
        elif line.startswith("$'", i):
            state[0] = "$'"
            i = i + 1
        elif line.startswith("$((", i):
            state[1] = state[1] + 2
            i = i + 2
        elif state[1] and c in "()":
            state[1] = state[1] + (1 if c == "(" else -1)
        elif c == "#" and not state[1] and (i == 0 or line[i - 1] in
                                            " \t;&|("):
            break
        elif not state[1]:
            out.add(i)
        i = i + 1
    return out


PUNCTUATION = "();<>|&"
# longest first, so `;>` is a separator then a redirect, never one word
OPERATORS = ("&>>", "<<<", ";;", "&&", "||", "|&", ">>", ">|", "&>", ">&",
             "<&", "<<", "<>", "<(", ">(")
ARITH_WORDS = re.compile(r"[A-Za-z_]\w*\s+[A-Za-z_$]")


def arithmetic(inner):
    """whether the text inside a `$(...)` is an arithmetic `((...))`: the
    shell reads `$((x << 2))` as numbers, never as a command that writes.
    a body holding one word right after another (`cd a`) or a `;` is read
    as a command instead."""
    return inner.startswith("(") and inner.endswith(")") \
        and ";" not in inner and not ARITH_WORDS.search(inner)


def substituted(body, inner, ps=False, depth=0):
    """put on `inner` the text inside `$(...)` at `body`: the whole of it
    when it is a command, and when it is an arithmetic each command a
    `$(...)` or backquotes inside it run, which can write as any other.
    powershell (`ps`) has no arithmetic: its `$((...))` runs a command."""
    if arithmetic(body) and not ps:
        tokens(body, inner, depth=nested(depth))
    else:
        inner.append(body)


def single_end(text, i):
    """-> the index of the `'` that closes a quote opened before `i`."""
    end = text.find("'", i)
    if end < 0:
        raise ValueError("no closing quotation")
    return end


def ansi_end(text, i):
    """-> the index of the `'` that closes a `$'...'`, where a backslash
    escapes the next character."""
    while i < len(text):
        if text[i] == "\\":
            i = i + 2
            continue
        if text[i] == "'":
            return i
        i = i + 1
    raise ValueError("no closing quotation")


def tick_end(text, i):
    while i < len(text):
        if text[i] == "\\":
            i = i + 2
            continue
        if text[i] == "`":
            return i
        i = i + 1
    raise ValueError("no closing backquote")


NESTING = 100


def nested(depth):
    """-> `depth` one level deeper; raises ValueError past NESTING levels of
    substitution and quote, which no command a step runs comes near."""
    if depth > NESTING:
        raise ValueError("nested too deep")
    return depth + 1


def double_end(text, i, inner, depth=0, ps=False):
    """-> the index of the `"` that closes a quote opened before `i`; each
    command substituted inside it joins `inner`."""
    depth = nested(depth)
    while i < len(text):
        c = text[i]
        if c == "\\":
            i = i + 2
            continue
        if c == '"':
            return i
        if c == "$" and text[i + 1:i + 2] == "(":
            end = paren_end(text, i + 2, depth)
            substituted(text[i + 2:end], inner, ps, depth)
            i = end + 1
            continue
        if c == "`":
            end = tick_end(text, i + 1)
            inner.append(text[i + 1:end])
            i = end + 1
            continue
        i = i + 1
    raise ValueError("no closing quotation")


def paren_end(text, i, nesting=0):
    """-> the index of the `)` that closes a `$(` opened before `i`."""
    nesting = nested(nesting)
    depth = 1
    while i < len(text):
        c = text[i]
        if c == "\\":
            i = i + 2
            continue
        if c == "'":
            i = single_end(text, i + 1) + 1
            continue
        if c == "$" and text[i + 1:i + 2] == "'":
            i = ansi_end(text, i + 2) + 1
            continue
        if c == '"':
            i = double_end(text, i + 1, [], nesting) + 1
            continue
        if c == "`":
            i = tick_end(text, i + 1) + 1
            continue
        if c == "(":
            depth = depth + 1
        elif c == ")":
            depth = depth - 1
            if depth == 0:
                return i
        i = i + 1
    raise ValueError("no closing parenthesis")


# no comparison a command holds is longer, and to look no further keeps a line
# of open brackets from being read again from each
COMPARED = 400


def compared_end(text, i, last):
    """-> the index past the `((...))` at `i`, bash's own arithmetic command,
    0 when it is not one: `last`, the token ahead of it, is no place for a
    command, the two closing brackets do not stand together within COMPARED
    characters, or its body reads as a command (`arithmetic`), as
    `((cd a; ls))` does. after `for` the body holds its own `;`."""
    if not text.startswith("((", i) or not (
            last is None or last in SEPARATORS or last in KEYWORDS
            or last == "for"):
        return 0
    near = text[i:i + COMPARED]
    try:
        end = paren_end(near, 1)
        if paren_end(near, 2) != end - 1:
            return 0
    except ValueError:
        return 0
    return i + end + 1 if last == "for" or arithmetic(near[1:end]) else 0


def tokens(text, inner, ps=False, depth=0, compares=False):
    """-> the words and operators of a command, each word with its quotes as
    written. an unquoted newline is `;`, a comment and a backslash-newline
    go, and each command substituted by `$(...)`, backquotes, `<(...)` or
    `>(...)` joins `inner`. `compares`, for bash, reads a `((...))` as one
    word (`compared_end`). raises ValueError on a quote or a substitution
    left open."""
    out, word = [], []

    def flush():
        if word:
            out.append("".join(word))
            del word[:]

    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t":
            flush()
            i = i + 1
        elif c == "\n":
            flush()
            out.append(";")
            i = i + 1
        elif c == "#" and not word:
            while i < n and text[i] != "\n":
                i = i + 1
        elif c == "\\":
            if text[i + 1:i + 2] != "\n":
                word.append(text[i:i + 2])
            i = i + 2
        elif c == "'":
            end = single_end(text, i + 1)
            word.append(text[i:end + 1])
            i = end + 1
        elif c == "$" and text[i + 1:i + 2] == "'":
            end = ansi_end(text, i + 2)
            word.append(text[i:end + 1])
            i = end + 1
        elif c == '"':
            end = double_end(text, i + 1, inner, depth, ps)
            word.append(text[i:end + 1])
            i = end + 1
        elif c == "$" and text[i + 1:i + 2] == "(":
            end = paren_end(text, i + 2, depth)
            substituted(text[i + 2:end], inner, ps, depth)
            word.append(text[i:end + 1])
            i = end + 1
        elif text.startswith(("<(", ">("), i) and not ps:
            end = paren_end(text, i + 2, depth)
            inner.append(text[i + 2:end])
            word.append(text[i:end + 1])
            i = end + 1
        elif c == "`":
            end = tick_end(text, i + 1)
            inner.append(text[i + 1:end])
            word.append(text[i:end + 1])
            i = end + 1
        elif c in PUNCTUATION:
            flush()
            end = compared_end(text, i, out[-1] if out else None) \
                if compares else 0
            if end:
                tokens(text[i + 2:end - 2], inner, depth=nested(depth))
                out.append(text[i:end])
                i = end
                continue
            op = next((o for o in OPERATORS if text.startswith(o, i)), c)
            out.append(op)
            i = i + len(op)
        else:
            word.append(c)
            i = i + 1
    flush()
    return out


def segments(command, piped=None, shells=None, ps=False, depth=0,
             compares=False):
    """-> ([[word]] one list per simple command, those inside a `$(...)` or
    backquotes too, [heredoc bodies]). raises ValueError on a quote or a
    substitution left open, which the shell could not run either. a list
    handed as `piped` gets, per simple command, whether a pipe feeds it, and
    one handed as `shells` gets (the subshells it runs in, outermost first,
    whether it feeds a pipe). `compares` is `tokens`' own."""
    depth = nested(depth)
    expanded = []
    body, bodies = heredocs(command.replace("\r\n", "\n"), expanded)
    inner = []
    for text, live in zip(bodies, expanded):
        if live:
            heredoc_substituted(text, inner)
    out, now, fed, last = [], [], [], None
    opened, open_now, feeds = 0, [], []
    for token in tokens(body, inner, ps, compares=compares):
        if token in SEPARATORS or (set(token) <= set(";&|()")
                                   and ">" not in token):
            if now:
                out.append(now)
                fed.append(last in ("|", "|&"))
                feeds.append((tuple(open_now), token in ("|", "|&")))
            if token == "(":
                opened = opened + 1
                open_now.append(opened)
            elif token == ")" and open_now:
                open_now.pop()
            now = []
            last = token
        else:
            if not now and last not in ("|", "|&"):
                last = None
            now.append(token)
    if now:
        out.append(now)
        fed.append(last in ("|", "|&"))
        feeds.append((tuple(open_now), False))
    for n, text in enumerate(inner):
        within = []
        more, found = segments(text, None, within, ps, depth, compares)
        out.extend(more)
        fed.extend([False] * len(more))
        feeds.extend((("$%d" % n,) + o, f) for o, f in within)
        bodies.extend(found)
    if piped is not None:
        piped.extend(fed)
    if shells is not None:
        shells.extend(feeds)
    return out, bodies


def heredoc_substituted(text, inner):
    """put on `inner` each command a `$(...)` or backquotes run in the body
    `text` of a heredoc whose word is unquoted."""
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\":
            i = i + 2
        elif c == "$" and text[i + 1:i + 2] == "(":
            end = paren_end(text, i + 2)
            substituted(text[i + 2:end], inner)
            i = end + 1
        elif c == "`":
            end = tick_end(text, i + 1)
            inner.append(text[i + 1:end])
            i = end + 1
        else:
            i = i + 1


def bare(word):
    if len(word) >= 2 and word[0] == word[-1] and word[0] in "'\"":
        return word[1:-1]
    return word


def named_as(word):
    """-> a command's name as the shell runs it: quotes anywhere in it taken
    off (`a'wk'`, `$'awk'`), a backslash kept for a Windows path."""
    if "'" in word or '"' in word:
        return unquoted(word)
    return word


def program(words):
    """-> (its name, lowercased and without a path or .exe, its arguments).
    a wrapper ahead of it (WRAPPERS) is skipped with its own options, and so
    is a keyword that opens a compound command ahead of it (KEYWORDS)."""
    k = 0
    while k < len(words) - 1 and words[k] in KEYWORDS:
        k = k + 1
    while k < len(words) and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[k])
                              or named_as(words[k]).lower() in WRAPPERS):
        wrapper = named_as(words[k]).lower()
        k = k + 1
        valued = WRAPPED.get(wrapper, ())
        while wrapper in WRAPPED and k < len(words):
            flag = named_as(words[k])
            if not flag.startswith("-") or flag == "-":
                break
            k = k + 1
            if flag == "--":
                break
            if flag in valued:
                k = k + 1
    if k >= len(words):
        return "", []
    name = os.path.basename(named_as(words[k]).replace("\\", "/")).lower()
    if name.endswith(".exe"):
        name = name[:-4]
    return name, words[k + 1:]


PLATFORM = sys.platform


def temp_named(target):
    """-> `target` with a temp folder's name read as the folder it is, None
    when it names none. Git Bash on Windows maps `/tmp` onto the user's temp
    folder; elsewhere `/tmp` is itself."""
    m = TEMP.match(target)
    if not m:
        return None
    head = m.group(1)
    base = head if head.lower() == "/tmp" and PLATFORM != "win32" \
        else tempfile.gettempdir()
    return base + target[len(head):]


def under(path, folder):
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def is_sink(target, cwd, scratch=None, temps=None):
    """whether a write to `target` writes no file of the step's: a device,
    or the run's own tmp. a write into the system's temp folder, outside the
    tree, is a write like any other, and its target joins `temps`."""
    t = bare(target).strip()
    if t.lower() in SINKS or t.startswith("/dev/"):
        return True
    if ".." in re.split(r"[\\/]", t):
        return False
    named = temp_named(t)
    path = t if named is None else named
    if scratch and not outside(path, scratch, cwd):
        return True
    if share_of(path) not in ("", share_of(str(cwd))):
        return False
    # real paths: a temp folder reached through a link (macos's /var is one)
    # is named either way, by the model and by gettempdir
    full = os.path.normcase(os.path.realpath(os.path.join(cwd, path)))
    tree = os.path.normcase(os.path.realpath(cwd))
    if temps is not None and not under(full, tree) and (
            named is not None or any(
                under(full, os.path.normcase(os.path.realpath(top)))
                for top in [tempfile.gettempdir()]
                + (["/tmp"] if PLATFORM != "win32" else []))):
        temps.append(t)
    return False


def cut(words, upto):
    return " ".join(words[:upto])


def is_redirect(token):
    return set(token) <= set("<>&|") and ("<" in token or ">" in token)


def tested_span(words):
    """-> the indexes of the words inside a `[[ ... ]]` that opens the
    command, where `>` and `<` compare and redirect nothing."""
    k = 0
    while k < len(words) - 1 and words[k] in KEYWORDS:
        k = k + 1
    if k >= len(words) or words[k] != "[[" or "]]" not in words[k:]:
        return set()
    return set(range(k, words.index("]]", k) + 1))


def writes_in(words, bodies, cwd, scratch=None, temps=None, tests=True):
    """-> the words of one simple command that write a file, or "". `tests`
    is whether its shell knows `[[ ... ]]`."""
    def sink(target):
        return is_sink(target, cwd, scratch, temps)

    rest = []
    skip = False
    tested = tested_span(words) if tests else ()
    for j, t in enumerate(words):
        if skip:
            skip = False
            continue
        if j in tested or not is_redirect(t):
            nxt = words[j + 1] if j + 1 < len(words) else ""
            if not (t.isdigit() and is_redirect(nxt)):
                rest.append(t)
            continue
        skip = True
        if ">" not in t:
            continue
        if j + 1 >= len(words):
            return cut(words, j + 1)
        target = words[j + 1]
        if t.endswith("&") and (target.isdigit() or target == "-"):
            continue
        if not sink(target):
            return cut(words, j + 2)
    name, args = program(rest)
    plain = [bare(a) for a in args]
    loose = [a for a in plain if not a.startswith("-")]
    if name in ("sed", "gsed") and any(
            a == "--in-place" or a.startswith("--in-place=")
            or re.match(r"^-[nrEsuzl]*i", a) for a in plain):
        return cut(words, 3)
    if name == "perl" and any(re.match(r"^-[aclnpsuUwWtTXv0-9]*i", a)
                              for a in plain):
        return cut(words, 3)
    if name == "tee" or name == "tee-object":
        if any(not sink(a) for a in loose):
            return cut(words, 3)
    if name in COPIERS:
        dest = None
        for k, a in enumerate(plain):
            if a in ("-t", "--target-directory", "-destination") \
                    and k + 1 < len(plain):
                dest = plain[k + 1]
            elif a.startswith("--target-directory="):
                dest = a.split("=", 1)[1]
        if dest is None and len(loose) >= 2:
            dest = loose[-1]
        if dest is not None and not sink(dest):
            return cut(words, len(words))
    if name in PS_WRITERS or name == "truncate":
        return cut(words, 3)
    if name == "dd" and any(a.startswith("of=") and not sink(a[3:])
                            for a in plain):
        return cut(words, 3)
    if any(NET_WRITE.search(w) for w in words):
        return cut(words, 3)
    if name.startswith("python") or name in ("py", "py3"):
        code = [plain[k + 1] for k, a in enumerate(plain)
                if a == "-c" and k + 1 < len(plain)]
        if not code and "<<" in words:
            code = list(bodies)
        if any(PY_WRITE.search(c) for c in code):
            return cut(words, 2) + " <code that writes a file>"
    if name in SHELLS:
        code = [unquoted(args[k + 1]) for k, a in enumerate(plain)
                if SHELL_C.match(a) and k + 1 < len(args)]
        if not code and "<<" in words:
            code = list(bodies)
        for text in code:
            # to a plain sh `[[` is a program's name, and `>` after it writes
            hit = writes(text, cwd, scratch, temps, name not in PLAIN_SH)
            if hit:
                return hit
    return ""


SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
PLAIN_SH = ("sh", "dash")
SHELL_C = re.compile(r"^-[A-Za-z]*c[A-Za-z]*$")


def unquoted(word):
    """-> one shell word as the program it is handed to receives it: its
    quotes taken off, each escape read."""
    out, i, n = [], 0, len(word)
    while i < n:
        c = word[i]
        if c == "'":
            end = single_end(word, i + 1)
            out.append(word[i + 1:end])
            i = end + 1
        elif word.startswith("$'", i):
            end = ansi_end(word, i + 2)
            out.append(word[i + 2:end])
            i = end + 1
        elif c == '"':
            end = double_end(word, i + 1, [])
            out.append(re.sub(r'\\([\\"$`\n])', r"\1", word[i + 1:end]))
            i = end + 1
        elif c == "\\":
            out.append(word[i + 1:i + 2])
            i = i + 2
        else:
            out.append(c)
            i = i + 1
    return "".join(out)


def writes(command, cwd=None, scratch=None, temps=None, tests=True, ps=False):
    """-> the part of a shell command that writes a file, "" when none does.
    a write into `scratch`, the run's own tmp, is let through; one into the
    system's temp folder is not, and its target joins `temps`. raises
    ValueError when the command cannot be read."""
    cwd = cwd or os.getcwd()
    # a plain sh and powershell (`ps`) have no `((`: they run the words
    # inside, and a `>` there writes
    found, bodies = segments(command, compares=tests and not ps)
    for words in found:
        hit = writes_in(words, bodies, cwd, scratch, temps, tests)
        if hit:
            return hit
    return ""


# each reader: (its options that take the next word as their value, the
# options that hand it its script or pattern, whether its first operand is
# the script or pattern when none of those is given)
GREP_VALUED = ("-e", "-f", "-m", "-A", "-B", "-C", "-d", "-D", "--regexp",
               "--file", "--max-count", "--after-context", "--before-context",
               "--context", "--label", "--binary-files", "--devices",
               "--directories")
RG_VALUED = GREP_VALUED + ("-g", "-t", "-T", "-M", "-j", "-E", "-r", "--glob",
                           "--iglob", "--type", "--type-not", "--max-columns",
                           "--threads", "--sort", "--sortr", "--max-depth",
                           "--encoding", "--replace", "--type-add")
SED_VALUED = ("-e", "-f", "-l", "--expression", "--file", "--line-length")
AWK_VALUED = ("-f", "-v", "-F", "--file", "--assign", "--field-separator")
GC_VALUED = ("-totalcount", "-head", "-tail", "-first", "-last", "-encoding",
             "-delimiter", "-readcount")
READ_SHAPES = {
    "cat": ((), (), False), "tac": ((), (), False),
    "less": ((), (), False), "more": ((), (), False),
    "bat": (("-l", "-H", "-r", "-m", "--language", "--highlight-line",
             "--line-range", "--map-syntax", "--file-name", "--style",
             "--theme", "--tabs", "--wrap", "--terminal-width", "--color",
             "--paging", "--pager", "--decorations", "--italic-text"), (),
            False),
    "nl": (("-b", "-d", "-f", "-h", "-i", "-l", "-n", "-s", "-v", "-w"), (),
           False),
    "head": (("-n", "-c", "--lines", "--bytes"), (), False),
    "tail": (("-n", "-c", "--lines", "--bytes", "-s", "--sleep-interval",
              "--pid"), (), False),
    "sed": (SED_VALUED, ("-e", "-f", "--expression", "--file"), True),
    "awk": (AWK_VALUED, ("-f", "--file"), True),
    "gawk": (AWK_VALUED, ("-f", "--file"), True),
    "grep": (GREP_VALUED, ("-e", "-f", "--regexp", "--file"), True),
    "egrep": (GREP_VALUED, ("-e", "-f", "--regexp", "--file"), True),
    "fgrep": (GREP_VALUED, ("-e", "-f", "--regexp", "--file"), True),
    "rg": (RG_VALUED, ("-e", "-f", "--regexp", "--file"), True),
    "get-content": (GC_VALUED, (), False), "gc": (GC_VALUED, (), False),
    "select-string": (("-pattern", "-encoding", "-context", "-include",
                       "-exclude"), ("-pattern",), True),
}
# the readers a folder is an operand of, read file by file
SEARCHERS = {"grep", "egrep", "fgrep", "rg", "select-string", "sls",
             "findstr"}
# powershell's options name the file outright, in any case
PS_PATHS = ("-path", "-literalpath")
DYNAMIC = re.compile(r"[$`]")
# words that open a compound command ahead of the command it runs
KEYWORDS = {"do", "then", "else", "elif", "if", "while", "until", "!"}
GLOB = re.compile(r"[*?[]")


class Unparsed(Exception):
    """a reader's operand the check cannot name a file for; `named` holds
    the files its other operands name."""

    named = ()


def operand(word, cwd, ps=False):
    """-> [the paths, whole and with `/`, the shell word `word` names], [] for
    `-` (the input) and a `<(...)` (a pipe); raises Unparsed for a word the
    shell fills in (a variable, a substitution) or a relative one with no
    known folder.
    powershell, `ps`, takes a backslash as a separator, never an escape."""
    if word.startswith(("<(", ">(")):
        return []
    if DYNAMIC.search(word) and not word.startswith("'"):
        raise Unparsed(word)
    said = bare(word) if ps else unquoted(word)
    if said == "-":
        return []
    if said.startswith("~"):
        said = os.path.expanduser(said)
    if cwd is None and not (said.startswith(("/", "\\"))
                            or DRIVE.match(said.replace("\\", "/"))):
        raise Unparsed(word)
    whole = posixpath.normpath(as_written(said, cwd or ""))
    if GLOB.search(said) and word == said:
        import glob

        return sorted(p.replace("\\", "/") for p in glob.glob(whole))
    return [whole]


def ps_operands(word, cwd):
    """-> [the paths a powershell word names]: `a.py, b.py` is one list of
    two files, split on each comma outside quotes."""
    items, now, quote = [], [], None
    for c in word:
        if quote:
            quote = None if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c == ",":
            items.append("".join(now))
            now = []
            continue
        now.append(c)
    items.append("".join(now))
    out = []
    for item in items:
        if item:
            out.extend(operand(item, cwd, True))
    return out


def findstr_operands(args, cwd):
    """-> [the paths `findstr` reads] of its arguments: `/x` options, the
    first operand its pattern unless `/c:` or `/g:` names it, the rest
    files; `/s` with no file reads the folder."""
    given, rest, deep = False, [], False
    for w in args:
        said = bare(w)
        if re.match(r"^/[A-Za-z](:.*)?$", said) or re.match(
                r"^/[A-Za-z]{2,4}$", said):
            low = said.lower()
            given = given or low.startswith(("/c:", "/g:"))
            deep = deep or "s" in low[1:].split(":")[0]
            continue
        rest.append(w)
    if not given and rest:
        rest = rest[1:]
    files = []
    for w in rest:
        files.extend(operand(w, cwd, True))
    if not files and deep:
        files = folder_of(cwd)
    return files


def folder_of(cwd):
    """-> [the folder a reader with no file reads]; raises Unparsed when it
    is not known."""
    if cwd is None:
        raise Unparsed(".")
    return [posixpath.normpath(as_written(".", cwd))]


def recursive(args):
    """whether grep's arguments `args` ask it to read folders (`-r`, `-R`)."""
    for w in args:
        flag = unquoted(w)
        if flag in ("--recursive", "--dereference-recursive"):
            return True
        if flag.startswith("-") and not flag.startswith("--"):
            for c in flag[1:]:
                if c in "rR":
                    return True
                if "-" + c in GREP_VALUED:
                    break
    return False


def reader_operands(name, args, cwd, ps=False, piped=False):
    """-> [the paths a reader named `name` reads] of its arguments `args`,
    matched whole: each word an option, an option's value, the script or
    pattern, or a file. a `<` hands its file to the reader; an output
    redirect and its target are the shell-write check's. powershell (`ps`)
    takes a backslash as a separator. a searcher handed no file reads the
    folder it runs in when it reads folders (`rg` unless a pipe feeds it,
    `grep -r`)."""
    if name == "findstr":
        return findstr_operands(args, cwd)
    valued, scripted, leading = READ_SHAPES[name]
    ps = ps or name in ("get-content", "gc", "select-string")
    files, given, rest = [], False, []
    k, ended = 0, False
    while k < len(args):
        w = args[k]
        flag = bare(w) if ps else unquoted(w)
        low = flag.lower() if ps else flag
        if is_redirect(w):
            if w == "<" and k + 1 < len(args):
                files.extend(operand(args[k + 1], cwd, ps))
            k = k + 2
            continue
        if w.isdigit() and k + 1 < len(args) and is_redirect(args[k + 1]):
            k = k + 1
            continue
        if not ended and name in ("head", "tail") and re.match(r"^-\d+$",
                                                               flag):
            k = k + 1
            continue
        if ended or not flag.startswith("-") or flag == "-":
            rest.append(w)
            k = k + 1
            continue
        if flag == "--":
            ended = True
            k = k + 1
            continue
        if ps and low in PS_PATHS:
            if k + 1 < len(args):
                files.extend(ps_operands(args[k + 1], cwd))
            k = k + 2
            continue
        key, said, _ = low.partition("=")
        if ps and not said:
            key, said, _ = low.partition(":")
            if key in PS_PATHS:
                files.extend(ps_operands(flag[len(key) + 1:], cwd))
                k = k + 1
                continue
        if key in scripted:
            given = True
        if low.startswith("--") or ps:
            k = k + (2 if key in valued and not said else 1)
            continue
        took = 1
        for i in range(1, len(flag)):
            if "-" + flag[i] in valued:
                if "-" + flag[i] in scripted:
                    given = True
                if i == len(flag) - 1:
                    took = 2
                break
        k = k + took
    if leading and not given and rest:
        rest = rest[1:]
    lost = None
    for w in rest:
        try:
            files.extend(ps_operands(w, cwd) if ps else operand(w, cwd))
        except Unparsed as e:
            lost = lost or e
    if lost is not None:
        lost.named = files
        raise lost
    if not files and not ended and (
            name == "rg" and not piped
            or name in ("grep", "egrep", "fgrep") and recursive(args)):
        files = folder_of(cwd)
    return files


# powershell's own names for a reader and a folder change, and cmd's
PS_READERS = {"cat": "get-content", "type": "get-content",
              "gc": "get-content", "get-content": "get-content",
              "more": "get-content", "sls": "select-string",
              "select-string": "select-string", "findstr": "findstr"}
PS_CD = ("cd", "chdir", "sl", "set-location", "pushd", "push-location")
PS_BACK = ("popd", "pop-location")
POWERSHELLS = ("pwsh", "powershell")
PS_COMMAND = ("-command", "-c", "-com")
# code run inline: the option that hands it, and a call in it that reads a
# file, whose path is read when it is spelt out
INTERPRETERS = {"python": ("-c",), "python3": ("-c",), "py": ("-c",),
                "node": ("-e", "-p", "--eval", "--print"),
                "ruby": ("-e",), "perl": ("-e", "-E")}
READ_CALL = re.compile(r"\bopen\s*\(|\bread_(text|bytes)\s*\(|\breadFileSync"
                       r"\s*\(|\bcreateReadStream\s*\(|\bFile\.(read|open|"
                       r"readlines|foreach)\b|\bIO\.read\b|\breadlines\s*\(")
READ_LITERAL = re.compile(r"""(?:\bopen|\bPath|\breadFileSync|"""
                          r"""\bcreateReadStream|\bFile\.(?:read|open|"""
                          r"""readlines|foreach)|\bIO\.read)\s*\(\s*"""
                          r"""[rbuRBU]{0,2}(['"])([^'"]+)\1""")


def launched_reader(name, args):
    """-> (the words a launcher runs, whether it may hand them operands it
    does not show) for a launcher (`timeout`, `nice`, `xargs`, `find
    -exec`, ...) that runs a reader, a shell or an interpreter, (None,
    False) otherwise."""
    if name not in LAUNCHERS:
        return None, False
    known = set(READ_SHAPES) | set(SHELLS) | set(INTERPRETERS) \
        | set(POWERSHELLS) | {"findstr", "cmd"}
    at = None if name == "start-process" else launched_at(name, args)
    for k, word in enumerate(args):
        if at is not None and k != at:
            continue
        base = os.path.basename(named_as(word).replace("\\", "/")).lower()
        if base.endswith(".exe"):
            base = base[:-4]
        if base in known or at is not None and base in LAUNCHERS | WRAPPERS:
            rest = list(args[k + 1:])
            fed = name in FEEDERS
            if name == "find":
                cut_at = [i for i, w in enumerate(rest)
                          if unquoted(w) in (";", "+", "\\;")]
                rest = rest[:cut_at[0]] if cut_at else rest
                fed = fed or any(unquoted(w) == "{}" for w in rest)
                rest = [w for w in rest if unquoted(w) != "{}"]
            return [word] + rest, fed
    return None, False


# a launcher's options that take the next word as their value, and how many
# operands it takes ahead of the program it runs (`timeout 5 cat a.py`)
LAUNCHED = {
    "nice": (("-n", "--adjustment"), 0),
    "timeout": (("-s", "-k", "--signal", "--kill-after"), 1),
    "stdbuf": (("-i", "-o", "-e", "--input", "--output", "--error"), 0),
    "ionice": (("-c", "-n", "-p", "-P", "-u", "--class", "--classdata",
                "--pid", "--pgid", "--uid"), 0),
    "nohup": ((), 0),
    "chrt": (("-T", "-P", "-D", "--sched-runtime", "--sched-period",
              "--sched-deadline"), 1),
    "taskset": ((), 1),
    "xargs": (("-a", "-d", "-E", "-I", "-L", "-n", "-P", "-s", "--arg-file",
               "--delimiter", "--max-lines", "--max-args", "--max-procs",
               "--max-chars", "--process-slot-var"), 0),
    "parallel": (("-a", "-d", "-I", "-j", "-L", "-n", "-N", "-S", "-C",
                  "--arg-file", "--delimiter", "--jobs", "--max-lines",
                  "--max-args", "--max-replace-args", "--sshlogin",
                  "--colsep", "--joblog", "--tmpdir", "--results",
                  "--timeout", "--delay", "--halt"), 0),
}


def launched_at(name, args):
    """-> the index in `args` of the program a launcher runs: for `find`
    the word after its `-exec`, for the others the first operand after the
    launcher's own options and the operands it takes ahead (LAUNCHED); None
    when there is none."""
    if name == "find":
        at = [k for k, w in enumerate(args) if unquoted(w) in
              ("-exec", "-execdir", "-ok", "-okdir")]
        return at[0] + 1 if at else None
    valued, ahead = LAUNCHED[name]
    k, ended = 0, False
    while k < len(args):
        flag = unquoted(args[k])
        if not ended and flag == "--":
            ended = True
            k = k + 1
        elif ended or not flag.startswith("-") or flag == "-":
            if not ahead:
                return k
            ahead = ahead - 1
            k = k + 1
        else:
            k = k + (2 if flag in valued else 1)
    return None


def inline_reads(code, cwd):
    """-> [the paths a reading call in inline code `code` spells out];
    raises Unparsed when it reads a file it does not spell out."""
    if not READ_CALL.search(code):
        return []
    named = [m.group(2) for m in READ_LITERAL.finditer(code)]
    if not named:
        raise Unparsed(code[:40])
    out = []
    for path in named:
        out.extend(operand("'" + path.replace("'", "") + "'", cwd))
    return out


def shell_reads(command, cwd, ps=False):
    """-> ([(the reader's words, [the paths it reads])], whether a reader
    names a file the check cannot) for every simple command of `command`
    whose program is a reader (READ_SHAPES; under powershell, `ps`, its own
    names too: PS_READERS), one a launcher runs, the code a shell, a
    powershell or cmd runs, an interpreter's inline code, and a `<` into any
    command. a `cd` to a folder it can name moves the folder later commands
    are read from, a `popd` moves it back, and in bash a `cd` in a pipe or
    in a subshell (`( ... )`, `$(...)`) moves it for that subshell only.
    raises ValueError when the command cannot be read."""
    piped, shells = [], []
    found, bodies = segments(command, piped, shells, ps)
    out, unparsed = [], False
    pushed, opened = [], []
    for words, fed, (path, feeds) in zip(found, piped, shells):
        if not ps:
            keep = 0
            while keep < min(len(opened), len(path)) \
                    and opened[keep][0] == path[keep]:
                keep = keep + 1
            while len(opened) > keep:
                _, cwd, pushed = opened.pop()
            for frame in path[keep:]:
                opened.append((frame, cwd, list(pushed)))
        more, lost, moved = command_reads(words, cwd, ps, bodies, fed,
                                          pushed)
        out.extend(more)
        unparsed = unparsed or lost
        if ps or not (fed or feeds):
            cwd = moved
    return out, unparsed


def command_reads(words, cwd, ps, bodies, piped=False, pushed=None):
    """-> ([(words, paths)], whether a file could not be named, the folder
    later commands run in) for one simple command `words`. a `pushd` puts
    the folder it leaves on `pushed`, and a `popd` takes it back off."""
    k = 0
    while k < len(words) - 1 and words[k] in KEYWORDS:
        k = k + 1
    words = words[k:]
    out, lost = [], False
    name, args = program([w for w in words])
    if ps and name in PS_BACK or not ps and name == "popd":
        if args or not pushed:
            return out, lost, None
        return out, lost, pushed.pop()
    if ps and name in PS_CD or not ps and name in ("cd", "pushd"):
        if pushed is not None and name in ("pushd", "push-location"):
            pushed.append(cwd)
        plain, j = [], 0
        while j < len(args):
            said = bare(args[j]) if ps else unquoted(args[j])
            if ps and said.lower() in PS_PATHS:
                plain.extend(args[j + 1:j + 2])
                j = j + 2
                continue
            if not said.startswith("-"):
                plain.append(args[j])
            j = j + 1
        try:
            named = operand(plain[0], cwd, ps) if len(plain) == 1 else []
        except Unparsed:
            named = []
        return out, lost, (named[0] if len(named) == 1 else None)
    reader = PS_READERS.get(name, name) if ps else name
    if reader not in READ_SHAPES and reader != "findstr":
        for i, w in enumerate(words[:-1]):
            if w != "<":
                continue
            try:
                paths = operand(words[i + 1], cwd, ps)
            except Unparsed:
                lost = True
                continue
            if paths:
                out.append((words, paths))
    run, fed = launched_reader(name, args)
    if run is not None:
        more, gone, _ = command_reads(run, cwd, ps, bodies, piped)
        return out + more, lost or gone or (fed and _reads_any(run, ps)), \
            cwd
    if name in SHELLS:
        plain = [unquoted(a) for a in args]
        at = [j + 1 + (plain[j + 1:j + 2] == ["--"])
              for j, a in enumerate(plain) if SHELL_C.match(a)]
        code = [unquoted(args[j]) for j in at if j < len(args)]
        if not code and "<<" in words:
            code = list(bodies)
        for text in code:
            more, gone = shell_reads(text, cwd)
            out.extend(more)
            lost = lost or gone
        return out, lost, cwd
    if name in POWERSHELLS:
        code = [bare(args[j + 1]) for j, a in enumerate(args)
                if bare(a).lower() in PS_COMMAND and j + 1 < len(args)]
        for text in code:
            more, gone = shell_reads(text, cwd, ps=True)
            out.extend(more)
            lost = lost or gone
        return out, lost, cwd
    if name == "cmd":
        at = [j for j, a in enumerate(args) if bare(a).lower() in ("/c", "/k")]
        if at:
            text = " ".join(bare(a) for a in args[at[0] + 1:])
            more, gone = shell_reads(text, cwd, ps=True)
            out.extend(more)
            lost = lost or gone
        return out, lost, cwd
    if name in INTERPRETERS:
        flags = INTERPRETERS[name]
        for j, a in enumerate(args[:-1]):
            if unquoted(a) in flags:
                try:
                    paths = inline_reads(unquoted(args[j + 1]), cwd)
                except Unparsed:
                    lost = True
                    continue
                if paths:
                    out.append((words, paths))
        return out, lost, cwd
    if reader not in READ_SHAPES and reader != "findstr":
        return out, lost, cwd
    try:
        paths = reader_operands(reader, args, cwd, ps, piped)
    except Unparsed as e:
        if e.named:
            out.append((words, e.named))
        return out, True, cwd
    if paths:
        out.append((words, paths))
    return out, lost, cwd


def _reads_any(words, ps):
    """whether `words`, run by a launcher that may add operands, run a
    reader."""
    name = program(words)[0]
    if ps:
        name = PS_READERS.get(name, name)
    return name in READ_SHAPES or name == "findstr"


def tracked_of(top, rels):
    """-> the ones of `rels` git tracks under `top`: a file in its index, a
    folder with one below it, "." for `top` itself, and a path in a
    submodule, which the index holds by its folder. where the disk folds case
    a name spelt in another one is the same file. raises GitUnread when git
    cannot say."""
    try:
        done = subprocess.run(own_git("-C", str(top), "ls-files", "-z"),
                              capture_output=True, timeout=30,
                              env=owngit().env())
    except (OSError, subprocess.SubprocessError) as e:
        raise GitUnread(type(e).__name__)
    if done.returncode:
        raise GitUnread("exit " + str(done.returncode))
    key = folded if PLATFORM in ("win32", "darwin") else str
    files, folders = set(), set()
    for raw in done.stdout.split(b"\0"):
        name = key(raw.decode("utf-8", errors="replace"))
        if not name:
            continue
        files.add(name)
        folders.add(".")
        while "/" in name:
            name = name.rpartition("/")[0]
            if name in folders:
                break
            folders.add(name)

    def tracked(rel):
        parts = key(rel).split("/")
        return "/".join(parts) in folders or any(
            "/".join(parts[:n]) in files for n in range(1, len(parts) + 1))

    return set(rel for rel in rels if tracked(rel))


def read_in_place(command, cwd, places, scratch, ps=False):
    """-> (the words of the first reader in `command` (`shell_reads`, `ps`
    for powershell) on a file of the place, or on a folder of it for a
    searcher, [the paths below the place every reader reads, in order],
    whether a reader names a file the check cannot); (None, [], that) for
    none. a file git does not track (`tracked_of`), one in `.git` or in the
    run's tmp (`scratch`) is no file of the place; a place git cannot read
    keeps every file."""
    found, lost = shell_reads(command, cwd, ps)
    hits = []
    for words, paths in found:
        searches = any(os.path.basename(bare(w).replace("\\", "/")).lower()
                       .replace(".exe", "") in SEARCHERS for w in words)
        for path in paths:
            root, rel = within(path, places)
            if root is None or rel.split("/")[0].lower() == ".git":
                continue
            if scratch and not outside(path, scratch, cwd):
                continue
            if not (os.path.isfile(path) or searches
                    and os.path.isdir(path)):
                continue
            hits.append((words, root, rel or "."))
    ours = set()
    for root in dict.fromkeys(r for _, r, _ in hits):
        rels = [rel for _, r, rel in hits if r == root]
        try:
            rels = tracked_of(root, rels)
        except (GitUnread, OSError):
            pass
        ours.update((root, rel) for rel in rels)
    kept = [(words, rel) for words, root, rel in hits if (root, rel) in ours]
    if not kept:
        return None, [], lost
    return kept[0][0], list(dict.fromkeys(rel for _, rel in kept)), lost


UNDO = ("refused: `{0}` throws away or hides work in the place's tree (git"
        " stash, restore, reset, clean; checkout of paths, with `--`, `-f` or"
        " `-p`; switch with `-f` or `--discard-changes`; or a git alias), and"
        " the runner's record of what the step changed would no longer hold."
        " change files with the edit tool; to take a change back, edit it"
        " back")
# the verbs that drop or hide a change in the work tree or the index; a verb
# in the second set only reads
UNDOING = ("stash", "restore", "reset", "clean")
STASH_READS = ("list", "show", "create")
# git's own options before the verb that take the next word as their value
GIT_VALUED = ("-C", "-c", "--git-dir", "--work-tree", "--namespace",
              "--exec-path", "--config-env", "--super-prefix")
# programs that run the git named among their words with arguments of their
# own around it; the ones in the second set may add operands git is not shown
LAUNCHERS = {"nice", "timeout", "stdbuf", "ionice", "nohup", "chrt",
             "taskset", "start-process", "xargs", "find", "parallel"}
FEEDERS = {"xargs", "find", "parallel"}


DRIVE_SPELT = re.compile(r"^(?:/(?:(?:proc/)?cygdrive/|mnt/)?([A-Za-z])|"
                         r"(?://[?.]|/\?\?)/(?:.*/)?([A-Za-z]):)(?=/|$)")
KEPT_DEVICE = re.compile(r"^(?:[\\/]{2}\?|[\\/]\?\?)[\\/](?!UNC(?:[\\/]|$))",
                         re.I)


def readings(tops, path):
    """-> [`path` as it is written, read from the first folder of `tops`,
    `path` as a shell or windows can mean it, read from the last]. the words
    do not say who reads them: on windows Git Bash hands git `/d/x` as `D:/x`,
    PowerShell as a folder `d` of the drive it is on, and `realpath` gives a
    `//?/` name back as another path than the disk's own. never more than two:
    a list that grew with each such word would outlast the hook, and the cli
    lets a call run then."""
    meant = path
    if path.startswith("~"):
        meant = os.path.expanduser(path)
    elif PLATFORM == "win32":
        said = path.replace("\\", "/")
        m = DRIVE_SPELT.match(posixpath.normpath(said)) \
            or DRIVE_SPELT.match(said)
        meant = (m[1] or m[2]) + ":" + (m.string[m.end():] or "/") if m \
            else KEPT_DEVICE.sub("//./", path)
    return list(dict.fromkeys([os.path.join(tops[0], path),
                               os.path.join(tops[-1], meant)]))


def git_verb(args, cwd, env=None):
    """-> ([the folders a git call can work in] (`readings`), its verb, the
    words after it, the `-c` settings it carries) of git's arguments `args`;
    the verb "" when there is none. the work tree named by `--work-tree` or
    GIT_WORK_TREE is the folder over `-C`. with none named and a git folder by
    `--git-dir` or GIT_DIR, git takes the folder it runs in as the work tree,
    and one its config names otherwise: that folder and the git folder's
    parent both count."""
    env = env or {}
    where, k, tree, gitdir, settings = [cwd], 0, None, None, []
    while k < len(args) and unquoted(args[k]).startswith("-"):
        flag = unquoted(args[k])
        key, _, value = flag.partition("=")
        if key in GIT_VALUED and not value and k + 1 < len(args):
            value = unquoted(args[k + 1])
        if key == "-C" and value:
            where = readings(where, value)
        elif key == "-c":
            settings.append(value)
        elif key == "--work-tree":
            tree = value
        elif key == "--git-dir":
            gitdir = value
        k = k + (2 if flag in GIT_VALUED else 1)
    tree = tree or env.get("GIT_WORK_TREE")
    gitdir = gitdir or env.get("GIT_DIR")
    if tree:
        where = readings(where, tree)
    elif gitdir:
        where = where + [os.path.dirname(w.rstrip("/\\"))
                         for w in readings(where, gitdir)]
    if k >= len(args):
        return where, "", [], settings
    return (where, unquoted(args[k]).lower(),
            [unquoted(a) for a in args[k + 1:]], settings)


def launched(words):
    """-> (the words of the git call a launcher runs, whether the launcher
    may hand it operands it does not show), or (None, False) when `words` run
    no git."""
    name, args = program(words)
    if name == "git":
        return words, False
    if name not in LAUNCHERS:
        return None, False
    for k, word in enumerate(args):
        base = os.path.basename(bare(word).replace("\\", "/")).lower()
        if base in ("git", "git.exe"):
            rest = list(args[k + 1:])
            if name == "find":
                rest = [w for w in rest if unquoted(w) not in
                        (";", "+", "{}", "\\;")]
            if name == "start-process":
                at = [i for i, w in enumerate(rest)
                      if unquoted(w).lower() in ("-argumentlist", "-args")]
                rest = [] if not at else [
                    p.strip() for w in rest[at[0] + 1:at[0] + 2]
                    for p in unquoted(w.replace("','", " ")).split()]
            return [word] + rest, name in FEEDERS
    return None, False


# no branch can be named so: git reads such a word as paths, or for `:/words`
# as a commit by its message, which the words alone do not tell apart
PATTERN = re.compile(r"^:|[*?[]")
# no pattern: what the shell fills in before git reads the word, powershell's
# `$b[0].Name` and `$b?.Name` too, and the `?` that opens a windows device
# name. a `$(` or `${` never closed must not be looked for again from each one,
# or a long run of them outlasts the hook
FILLED = re.compile(r"(?:\$\((?:.*\)|.*)|\$\w+)"
                    r"(?:\??\.\w+|\??\[(?:-?\d+|\$\w+)\])*"
                    r"|\$\{[^{}]*\}|`.*?`|^[\\/]+\?+(?=[\\/])", re.S)


def throws_away(verb, rest, where, fed):
    """whether git's `verb` with the words `rest` after it, working in
    `where`, drops or hides work in its tree. a checkout of a lone branch, a
    new branch, a dry-run clean and a help page keep it."""
    if any(a in ("-h", "--help") for a in rest):
        return False
    if verb == "stash":
        return not (rest and rest[0].lower() in STASH_READS)
    if verb == "clean":
        return not any(a == "--dry-run" or (re.match(r"^-[A-Za-z]+$", a)
                                            and "n" in a) for a in rest)
    if verb in UNDOING:
        return True
    if verb == "switch":
        return any(a in ("-f", "--force", "--discard-changes") for a in rest)
    if verb != "checkout":
        return False
    if any(a in ("--", "-f", "--force", "-p", "--patch") or
           (re.match(r"^-[A-Za-z]+$", a) and set(a[1:]) & set("fp"))
           for a in rest):
        return True
    if any(a in ("-b", "-B", "--orphan") for a in rest):
        return False
    if fed:
        return True
    return any(not a.startswith("-") and (PATTERN.search(FILLED.sub("", a))
               or any(os.path.lexists(p) for p in readings([where], a)))
               for a in rest)


def undoes(command, cwd=None, places=()):
    """-> the part of a shell command that runs git which throws away or
    hides work in the place (`throws_away`), or carries a git alias, "" when
    none does. a shell handed a command by `-c` or a heredoc is read the
    same way, and so is git run by a launcher (`launched`). git pointed at a
    folder outside every spelling of the place passes; with no place named,
    every such call is the place's. raises ValueError when the command
    cannot be read."""
    cwd = cwd or os.getcwd()
    found, bodies = segments(command)
    tops = []
    for words in found:
        name, args = program(words)
        if name in SHELLS:
            plain = [unquoted(a) for a in args]
            code = [unquoted(args[k + 1]) for k, a in enumerate(plain)
                    if SHELL_C.match(a) and k + 1 < len(args)]
            if not code and "<<" in words:
                code = list(bodies)
            for text in code:
                hit = undoes(text, cwd, places)
                if hit:
                    return hit
            continue
        call, fed = launched(words)
        if call is None:
            continue
        env = {}
        for w in words:
            if not re.match(r"^[A-Za-z_]\w*=", w):
                break
            env[w.split("=", 1)[0]] = unquoted(w.split("=", 1)[1])
        folders, verb, rest, settings = git_verb(program(call)[1], cwd, env)
        alias = any(s.lower().startswith("alias.") for s in settings)
        tops = tops or [full(p, cwd) for p in places]
        for where in folders:
            if (alias or throws_away(verb, rest, where, fed)) and (
                    not tops or any(under(at, t) for at in [full(where, cwd)]
                                    for t in tops)):
                return " ".join(words)
    return ""


def snippet(text, most=120):
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 3] + "..."


def path_snippet(text, most=120):
    """`snippet` for a path, cut from the front: its end names the file."""
    text = " ".join(text.split())
    return text if len(text) <= most else "..." + text[-(most - 3):]


def note(path, data, hit, more=None):
    if not path:
        return
    data = data if isinstance(data, dict) else {}
    given = data.get("tool_input")
    given = given if isinstance(given, dict) else {}
    command = given.get("command")
    line = {"time": datetime.datetime.now().isoformat(timespec="seconds"),
            "session": data.get("session_id"),
            "tool": data.get("tool_name"),
            "command": snippet(command if isinstance(command, str) else "",
                               500),
            "refused": hit}
    line.update(more or {})
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


def arguments(argv):
    """-> (the denials file or None, [the files no tool may write], [the
    place's spellings], [the paths no tool may write, nor anything under
    them], whether this is the retro's call, the journal folder or None)."""
    denials, kept, places, whole, retro = None, [], [], [], False
    journal = []
    into = {KEEP: kept, PLACE: places, KEEP_ALL: whole, JOURNAL: journal}
    i = 0
    while i < len(argv):
        if argv[i] == RETRO:
            retro = True
            i = i + 1
            continue
        if argv[i] in into and i + 1 < len(argv):
            into[argv[i]].append(argv[i + 1])
            i = i + 2
            continue
        if denials is None:
            denials = argv[i]
        i = i + 1
    return denials, kept, places, whole, retro, (journal or [None])[-1]


DRIVE = re.compile(r"^[A-Za-z]:/")
SHELL_DRIVE = re.compile(r"^/([A-Za-z])(?=/|$)")


ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                             "abcdefghijklmnopqrstuvwxyz")


def below(whole, top):
    """-> the part of the normalised path `whole` under the folder `top`, ""
    for `top` itself, None for a path not inside it. beside a drive letter
    only ASCII case is folded: a sharp s, a dotted capital i or an accent
    spelt another way can name another folder on disk, so it is never read
    as inside."""
    a, b = whole, top.rstrip("/")
    if DRIVE.match(b + "/") or DRIVE.match(a):
        a, b = a.translate(ASCII_LOWER), b.translate(ASCII_LOWER)
    if a == b:
        return ""
    if a.startswith(b + "/"):
        return whole[len(b) + 1:]
    return None


UNC = re.compile(r"^//[?.]/UNC(?=/|$)", re.I)
DEVICE_DRIVE = re.compile(r"^//[?.]/[A-Za-z]:(?=/|$)")


def share_of(path):
    """-> the share a path names as it is written, as `//host/share` in lower
    case, "" for a path on none. windows asks the host for one as soon as
    anything resolves it, so who may name one is judged on the words."""
    said = path.replace("\\", "/")
    if not said.startswith("//") or DEVICE_DRIVE.match(said):
        return ""
    return "/".join(UNC.sub("/", said).split("/")[:4]).lower()


def other_share(path, place):
    """whether `path` names a share `place`, as it is written or as it
    resolves (a mapped drive), is not on. judged before the path is resolved,
    since windows asks the host it names as soon as it is (`share_of`)."""
    from pathlib import Path

    share = share_of(path)
    return bool(share) and share not in (
        share_of(str(place)), share_of(str(Path(place).resolve())))


def outside(path, place, base=None):
    """whether a path a tool writes is outside the place. a relative one is
    read from `base`, the place when none is given; either separator splits
    it. on a place with a drive letter, Git Bash's `/d/...` is read as that
    drive, and ASCII case does not tell two paths apart (`below`). a path
    that opens on `~` is outside: a shell, and maybe a tool, reads it from
    a home folder."""
    said = path.replace("\\", "/")
    if said.startswith("~"):
        return True
    if not said.startswith("/") and not DRIVE.match(said):
        said = str(base if base is not None else place).replace(
            "\\", "/").rstrip("/") + "/" + said
    whole = posixpath.normpath(said)
    for root in dict.fromkeys([str(place), os.path.realpath(str(place))]):
        top = posixpath.normpath(root.replace("\\", "/"))
        got = whole
        if DRIVE.match(top):
            got = SHELL_DRIVE.sub(r"\1:", got)
        if below(got, top) is not None:
            return False
    return True


def scratch_of(denials):
    """-> the run's own tmp folder, beside its denials file, or None."""
    if not denials:
        return None
    return os.path.join(os.path.dirname(os.path.abspath(denials)), SCRATCH)


def fenced(data, places, scratch):
    """-> the path an edit tool call writes outside every place and outside
    the run's tmp, "" for one inside."""
    given = data["tool_input"]
    path = given.get("file_path") or given.get("notebook_path")
    if not isinstance(path, str) or not path:
        raise TypeError("no file path")
    cwd = data.get("cwd") or places[0]
    roots = list(places) + ([scratch] if scratch else [])
    if all(outside(path, root, cwd) for root in roots):
        return path
    return ""


def full(p, cwd):
    """-> `p` as one comparable path. beside a working folder with a drive
    letter, Git Bash's `/d/...` is that drive, as `outside` reads it."""
    said = p
    if DRIVE.match(str(cwd).replace("\\", "/")):
        said = SHELL_DRIVE.sub(r"\1:", p.replace("\\", "/"))
    return os.path.normcase(os.path.realpath(os.path.join(cwd, said)))


def same(path, other, cwd):
    return full(path, cwd) == full(other, cwd)


def inside(path, folder, cwd):
    top = full(folder.rstrip("/\\"), cwd)
    return full(path, cwd).startswith(top + os.sep)


def edited(data, kept):
    """-> (the path an edit tool call writes, the kept file or folder it
    falls under), ("", "") for a path none is."""
    given = data["tool_input"]
    path = given.get("file_path") or given.get("notebook_path")
    if not isinstance(path, str) or not path:
        raise TypeError("no file path")
    cwd = data.get("cwd") or os.getcwd()
    ways = readings([cwd], path)
    for k in kept:
        if k.endswith(("/", "\\")):
            if path.lower().endswith(".md") and any(
                    inside(w, k, cwd) for w in ways):
                return path, k
        elif any(same(w, k, cwd) for w in ways):
            return path, k
    return "", ""


def held(data, whole):
    """-> (the path an edit tool call writes, the one of `whole` it is or is
    under), ("", "") for a path that is neither."""
    given = data["tool_input"]
    path = given.get("file_path") or given.get("notebook_path")
    if not isinstance(path, str) or not path:
        raise TypeError("no file path")
    cwd = data.get("cwd") or os.getcwd()
    ways = readings([cwd], path)
    for top in whole:
        if any(same(w, top, cwd) or inside(w, top, cwd) for w in ways):
            return path, top
    return "", ""


def named(path):
    return posixpath.basename(path.replace("\\", "/").rstrip("/")).lower()


class GitUnread(Exception):
    """git could not say whether a path is ignored."""


OWNGIT = []


def owngit():
    """-> the `owngit` module, loaded from the file beside this one: run as
    a script this module has no package to import from."""
    if not OWNGIT:
        import importlib.util

        here = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "owngit.py")
        spec = importlib.util.spec_from_file_location("owngit", here)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        OWNGIT.append(module)
    return OWNGIT[0]


def own_git(*args):
    """-> `owngit.argv(*args)` (`owngit`)."""
    return owngit().argv(*args)


def ignored(top, rel):
    """whether git ignores `rel` under `top`. raises GitUnread when git
    cannot say."""
    try:
        done = subprocess.run(own_git("-C", str(top), "check-ignore", "-q",
                                      "--", rel),
                              capture_output=True, timeout=30,
                              env=owngit().env())
    except (OSError, subprocess.SubprocessError) as e:
        raise GitUnread(type(e).__name__)
    if done.returncode not in (0, 1):
        raise GitUnread("exit " + str(done.returncode))
    return done.returncode == 0


def as_written(path, cwd):
    """-> the path whole, with `/`, read from `cwd` when relative and Git
    Bash's `/d/...` read as its drive beside a working folder with one;
    nothing in it is collapsed."""
    said = path.replace("\\", "/")
    if DRIVE.match(str(cwd).replace("\\", "/")):
        said = SHELL_DRIVE.sub(r"\1:", said)
    if not said.startswith("/") and not DRIVE.match(said):
        said = str(cwd).replace("\\", "/").rstrip("/") + "/" + said
    return said


def within(said, places):
    """-> (the place's spelling, the path below it with `/`) for the first
    place `said` is inside by its spelling (`below`, as `outside` reads it),
    "" below for the place itself; (None, None) for a path in none."""
    whole = posixpath.normpath(said)
    for place in places:
        for root in dict.fromkeys([str(place), os.path.realpath(str(place))]):
            rel = below(whole, posixpath.normpath(root.replace("\\", "/")))
            if rel is not None:
                return root, rel
    return None, None


def is_link(st):
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return stat.S_ISLNK(st.st_mode) or bool(
        getattr(st, "st_file_attributes", 0) & reparse)


def what_is(prefix):
    """-> the lstat of `prefix`, None when nothing is there."""
    try:
        return os.lstat(prefix)
    except (FileNotFoundError, NotADirectoryError):
        return None


def unholdable(data, places):
    """-> (the path, the kind, the reason) when the retro's fence could not
    put back what an edit tool call writes, ("", "", "") when it could. each
    part of the way below the place is read by lstat, as the file system
    has it, never by its spelling."""
    given = data["tool_input"]
    path = given.get("file_path") or given.get("notebook_path")
    if not isinstance(path, str) or not path:
        raise TypeError("no file path")
    said = as_written(path, data.get("cwd") or places[0])
    root, below = within(said, places)
    if root is None:
        return "", "", ""
    shown = path_snippet(path)
    if PLATFORM == "win32" and ":" in (said[2:] if DRIVE.match(said)
                                       else said):
        return path, "stream", STREAM.format(shown)
    whole = posixpath.normpath(said)
    if PLATFORM == "win32" and len(whole) > WINDOWS_PATH_MAX:
        return path, "too long", TOO_LONG.format(shown, len(whole),
                                                 WINDOWS_PATH_MAX)
    if PLATFORM == "win32" and any(
            p.endswith((".", " ")) for p in below.split("/")):
        return path, "alias", ALIAS.format(shown)
    parts = said.rstrip("/").split("/")
    for n in range(1, len(parts) + 1):
        prefix = "/".join(parts[:n])
        if not parts[n - 1] or not within(prefix, [root])[1]:
            continue
        st = what_is(prefix)
        if st is None:
            continue
        if n < len(parts):
            if is_link(st):
                return path, "link", LINKED.format(shown,
                                                   path_snippet(prefix))
            continue
        if is_link(st) or not stat.S_ISREG(st.st_mode):
            return path, "not a file", NOT_FILE.format(shown)
        if st.st_size > HOLD_MAX:
            return path, "over the cap", OVER_CAP.format(
                shown, HOLD_MAX >> 20)
    _, rel = within(said, [root])
    if rel and ignored(root, rel):
        return path, "ignored", IGNORED.format(shown)
    return "", "", ""


class Spelt(ValueError):
    """a path the journal kept already under another spelling of its name."""


def folded(path):
    return unicodedata.normalize("NFKC", path).casefold()


def journal(folder, data, places):
    """keep, in the journal `folder` the runner opened, what the path an
    edit tool call writes holds before the write: its bytes and exec bits,
    or that it is absent. a path kept already keeps its first copy and
    gets a `seen` line for the call, and a path outside every place is not
    kept. raises Spelt for a path the
    journal holds under another spelling (one file system folds the two
    names onto one file, another keeps two), OSError or ValueError when the
    journal is not there or cannot take the copy."""
    given = data["tool_input"]
    path = given.get("file_path") or given.get("notebook_path")
    root, rel = within(as_written(path, data.get("cwd") or places[0]),
                       places)
    if not rel:
        return
    log = os.path.join(folder, JOURNAL_FILE)
    with open(log, "r", encoding="utf-8") as f:
        lines = [json.loads(l) for l in f.read().splitlines() if l.strip()]
    for line in lines:
        kept = str(line.get("path")) if isinstance(line, dict) else ""
        if kept == rel:
            with open(log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"path": rel, "seen": True},
                                   ensure_ascii=False) + "\n")
            return
        if folded(kept) == folded(rel):
            raise Spelt(kept)
    full = os.path.join(root, *rel.split("/"))
    try:
        st = os.lstat(full)
    except (FileNotFoundError, NotADirectoryError):
        entry = {"path": rel, "kind": "absent"}
    else:
        with open(full, "rb") as f:
            held = f.read()
        sha = hashlib.sha256(held).hexdigest()
        blob = os.path.join(folder, PRE, sha)
        if not os.path.isfile(blob):
            os.makedirs(os.path.dirname(blob), exist_ok=True)
            with open(blob, "wb") as f:
                f.write(held)
        entry = {"path": rel, "kind": "file", "sha256": sha,
                 "mode": st.st_mode & 0o111 if os.name != "nt" else 0}
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def decide(argv, raw):
    """-> (exit code, what to print on stderr) for one PreToolUse call. 0 lets
    it run, 2 refuses it."""
    deny = DENY_READS in argv
    denials, kept, places, whole, retro, copies = arguments(
        [a for a in argv if a != DENY_READS])
    scratch = scratch_of(denials)
    more = None
    data = None
    try:
        data = json.loads(raw)
        tool = data.get("tool_name")
        if tool in EDITORS:
            hit = fenced(data, places, scratch) if places else ""
            if hit:
                more = {"path": hit, "outside": True}
                tail = SCRATCH_SAID.format(scratch.replace("\\", "/")) \
                    if scratch else ""
                said = OUTSIDE.format(path_snippet(hit), tail)
            else:
                hit, top = held(data, whole) if whole else ("", "")
                said = (KEPT_GIT if named(top) == ".git" else KEPT_REPO) \
                    .format(path_snippet(hit), path_snippet(top))
            if not hit:
                hit, under = edited(data, kept) if kept else ("", "")
                said = (KEPT_FACTS if under.endswith(("/", "\\"))
                        else KEPT if named(under) == RULINGS
                        else KEPT_HELD).format(path_snippet(hit))
            if not hit and retro and places:
                hit, kind, said = unholdable(data, places)
                if hit:
                    more = {"path": hit, "retro": kind}
            if not hit and retro and places and copies:
                try:
                    journal(copies, data, places)
                except Spelt as e:
                    given = data["tool_input"]
                    hit = given.get("file_path") or given.get(
                        "notebook_path")
                    more = {"path": hit, "retro": "spelling"}
                    said = SPELT.format(path_snippet(hit),
                                        path_snippet(str(e)))
                except (OSError, ValueError) as e:
                    given = data["tool_input"]
                    hit = given.get("file_path") or given.get(
                        "notebook_path")
                    more = {"path": hit, "retro": "journal"}
                    said = NO_COPY.format(path_snippet(hit),
                                          type(e).__name__)
        elif tool in TOOLS:
            command = data["tool_input"]["command"]
            if not isinstance(command, str):
                raise TypeError("the command is not text")
            temps = []
            hit = writes(command, data.get("cwd") or None, scratch, temps,
                         ps=tool == "PowerShell")
            said = REASON.format(snippet(hit))
            if not hit:
                hit = undoes(command, data.get("cwd") or None, places)
                said = UNDO.format(snippet(hit))
            if hit and temps:
                more = {"path": temps[0], "outside": True}
                if scratch:
                    said = TEMP_SAID.format(snippet(hit),
                                            scratch.replace("\\", "/"))
        else:
            return 0, ""
    except Exception as e:
        try:
            note(denials, data, "", {"unread": type(e).__name__})
        except Exception:
            pass
        return 2, UNREAD.format(type(e).__name__)
    if not hit and tool in TOOLS:
        return read_decided(data, command, places, scratch, denials, deny)
    if not hit:
        return 0, ""
    try:
        note(denials, data, hit, more)
    except OSError:
        pass
    return 2, said


def read_decided(data, command, places, scratch, denials, deny):
    """-> (exit code, what to print) for a shell call that writes nothing:
    a reader on a file of the place (`read_in_place`) is noted in the run's
    READS_FILE, and refused only when `deny`. with no place handed, the
    folder the call runs in is the place. an error of the check's own is
    noted as `unread`, and refuses the call only when `deny`."""
    cwd = data.get("cwd") or os.getcwd()
    reads = os.path.join(os.path.dirname(os.path.abspath(denials)),
                         READS_FILE) if denials else None
    try:
        words, rels, lost = read_in_place(
            command, cwd, places or [cwd], scratch,
            data.get("tool_name") == "PowerShell")
    except Exception as e:
        try:
            note(reads, data, "", {"unread": type(e).__name__,
                                   "observed": not deny})
        except Exception:
            pass
        return (2, UNREAD.format(type(e).__name__)) if deny else (0, "")
    if not rels and not lost:
        return 0, ""
    if not rels:
        try:
            note(reads, data, "", {"unparsed": True, "observed": not deny})
        except OSError:
            pass
        return (2, UNPARSED_SAID.format(snippet(command))) if deny \
            else (0, "")
    hit = " ".join(words)
    more = {"path": rels[0], "paths": rels, "observed": not deny}
    if lost:
        more["unparsed"] = True
    try:
        note(reads, data, hit, more)
    except OSError:
        pass
    if not deny:
        return 0, ""
    return 2, READ_SAID.format(snippet(hit), path_snippet(rels[0]))


def refusals(folder, sessions):
    """-> every line of the run folder's denials file from these sessions."""
    path = folder / FILE
    if not path.is_file():
        return []
    out = []
    for raw in path.read_text(encoding="utf-8", errors="replace").split("\n"):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("session") in sessions:
            out.append(data)
    return out


def read_refusals(folder, sessions):
    """-> every line of the run folder's READS_FILE from these sessions: a
    shell reader on a file of the place, refused or, `observed`, let
    through."""
    path = os.path.join(str(folder), READS_FILE)
    if not os.path.isfile(path):
        return []
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    for raw in text.split("\n"):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("session") in sessions:
            out.append(data)
    return out


def denied(folder, sessions):
    """-> how many calls the hook refused in these sessions, from the run
    folder's denials file."""
    return len(refusals(folder, sessions))


def refused_outside(folder, sessions):
    """-> the paths the hook refused in these sessions as outside the
    place, in order."""
    return [str(d.get("path")) for d in refusals(folder, sessions)
            if d.get("outside") is True]


def outside_said(paths):
    """-> the step's why line for writes refused outside the place."""
    more = len(paths) - 1
    return ("the cli refused a write outside the place: " + paths[0]
            + (" (and " + str(more) + " more)" if more else ""))


# what a model says when it has just walked into one of the traps above
TRAPS = (
    re.compile(r"\b(sed|perl|awk|substitution|replacement|regex)\b[^\n]{0,60}?"
               r"\b(didn'?t|did not|doesn'?t|does not|failed to) match", re.I),
    re.compile(r"\bhere-?doc\b[^\n]{0,120}?(escape|backslash|newline|\\n)"
               r"|(escape|backslash|newline|\\n)[^\n]{0,120}?\bhere-?doc\b",
               re.I),
    re.compile(r"\bCRLF\b|\bline[- ]endings?\b", re.I),
)


def recovered(session):
    """-> how many of the model's messages in a session's transcript name a
    shell trap it walked into, None when there is no transcript to read."""
    from agentweft.runner import handoff
    from agentweft.runner.handoff import _text

    if not session:
        return None
    found = handoff.found("*/" + session + ".jsonl")
    if not found:
        return None
    hit = set()
    try:
        raw = found[0].read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for n, line in enumerate(raw.split("\n")):
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        message = data.get("message")
        if data.get("type") != "assistant" or not isinstance(message, dict):
            continue
        content = message.get("content")
        pieces = content if isinstance(content, list) else [content]
        said = "\n".join(_text(p.get("text", "")) if isinstance(p, dict)
                         else _text(p) for p in pieces
                         if not isinstance(p, dict) or p.get("type") == "text")
        if any(t.search(said) for t in TRAPS):
            hit.add(message.get("id") or n)
    return len(hit)


def main():
    code, said = decide(sys.argv[1:], sys.stdin.read())
    if said:
        sys.stderr.write(said + "\n")
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:
        sys.stderr.write(UNREAD.format("an error of its own") + "\n")
        sys.exit(2)

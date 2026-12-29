"""stands in for vitest in the tests of a declared suite, so none of them
needs node: `python stub_vitest.py <log> run [file] <options>`.

it picks its files as vitest does, every `*.test.*` file of the folder whose
whole path holds the word asked for, and writes for each what vitest 4.0.18 was
recorded writing (fixtures/vitest-4.0.18). a test file here is one word that
src/util.ts has to hold for it to pass, or a line that says what it does:
`!load <word>` does not load until the word is there, `!skipif <word>` fails
until it is there and is skipped from then on, beside a test that passes,
`!partoff <word>` is the same but passes until then, `!offif <word>` passes
until the word is there and is skipped whole from then on, and `!skip`, `!stray`, `!hookall`, `!hookafter`, `!pass`, `!fail`, `!only`,
`!empty`, `!hang` and `!die` do that whatever the code holds. words after
`!fail` are what the test that failed says. while
src/__tests__/setup.ts holds `throw` no file loads, and a line `exclude <file>`
in vitest.config.ts leaves that file out.
"""
import re
import sys
import time
from pathlib import Path
from xml.sax.saxutils import escape

RECORDED = Path(__file__).resolve().parent / "fixtures" / "vitest-4.0.18"
SKIP = ("node_modules", ".git")
# the state a file is in, the recording of it, and whether vitest exits 1
AS = {"pass": ("ok", 0), "fail": ("red", 1), "load": ("load", 1),
      "skip": ("skip", 0), "stray": ("stray", 1), "hookall": ("hookall", 1),
      "hookafter": ("hookafter", 1), "only": ("only", 1),
      "empty": ("empty-describe", 1), "skipif": ("red", 0),
      "mended": ("red", 0),
      "setup": ("setup-throws", 1)}


def state_of(text, code):
    said = text.strip()
    if not said.startswith("!"):
        return "mended" if said in code else "fail"
    how, _, word = said[1:].partition(" ")
    if how == "skipif" and word not in code:
        return "fail"
    if how in ("offif", "partoff"):
        return "pass" if word not in code else \
            "skip" if how == "offif" else "skipif"
    return "pass" if how == "load" and word in code else how


def main(argv):
    log, words = Path(argv[0]), argv[1:]
    with log.open("a", encoding="utf-8") as f:
        f.write(ascii(words) + "\n")
    if words[:1] != ["run"]:
        return 1
    asked = [w for w in words[1:] if not w.startswith("-")]
    code = Path("src/util.ts")
    code = code.read_text(encoding="utf-8") if code.is_file() else ""
    setup = Path("src/__tests__/setup.ts")
    thrown = setup.is_file() and "throw" in setup.read_text(encoding="utf-8")
    config = Path("vitest.config.ts")
    config = config.read_text(encoding="utf-8").splitlines() \
        if config.is_file() else []
    suites, exit = [], 0
    for path in sorted(Path(".").rglob("*.test.*")):
        file = path.as_posix()
        if any(p in SKIP for p in path.parts) or path.suffix == ".snap" \
                or "exclude " + file in config \
                or asked and not any(a in path.resolve().as_posix()
                                     for a in asked):
            continue
        held = path.read_text(encoding="utf-8")
        how = "setup" if thrown else state_of(held, code)
        if how == "hang":
            time.sleep(60)
        if how == "die":
            print("Error: the config does not load", file=sys.stderr)
            return 1
        name, bad = AS[how]
        text = (RECORDED / (name + ".xml")).read_text(encoding="utf-8")
        if how in ("skipif", "mended"):
            text = re.sub(r"<failure.*?</failure>", "<skipped/>"
                          if how == "skipif" else "", text, flags=re.S)
        if held.startswith("!fail "):
            text = text.replace("expected 3 to be 4", escape(
                held[len("!fail "):].strip(), {'"': "&quot;"}))
        suites.append(re.search(r"<testsuite .*</testsuite>", text, re.S)
                      .group(0).replace("src/" + name + ".test.js",
                                        escape(file, {'"': "&quot;"})))
        exit = exit or bad
    if not suites:
        exit = 1
    out = next((w.partition("=")[2] for w in words
                if w.startswith("--outputFile=")), "")
    if out:
        Path(out).write_text("<testsuites>" + "".join(suites)
                             + "</testsuites>", encoding="utf-8")
    return exit


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

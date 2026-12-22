# contributing

early days. the shape is settled, the edges are not.

## running the tests

from the top of a clone, in a virtual environment:

    pip install -e .
    pip install -r requirements-dev.txt
    pytest

`pip install -e .` brings agentweft's own dependencies (`requirements-dev.txt`
holds what the tests alone import: pytest, hypothesis and setuptools); without it the run stops at
`tests/conftest.py` with `No module named 'httpx'`.

they run on the fake provider, so nothing is called and nothing costs anything.
the whole suite run serially takes long (`pytest --collect-only -q` counts
it); run the test files that name what you changed while you work, and the
whole suite before a change goes in.

a property test (`tests/test_*_fuzz.py`, `tests/test_step_text_props.py`)
gets 200 examples, the same ones every run. a longer look at a reader you
changed is `AGENTWEFT_FUZZ_EXAMPLES=5000 pytest tests/test_prices_fuzz.py`.

a change that moves what a shipped flow does fails its golden in
`tests/golden/`. read the changed lines it prints, then rewrite that golden
by name: `pytest tests/test_golden.py --update-golden build-feature/pass`.
a bare `--update-golden` only writes goldens that do not exist yet. a
prompt edit alone moves no golden, only that golden's line of prompt hashes
in `tests/golden/prompts.json`, rewritten by the same option.

## the two extension points

if you want a check i have not thought of, write a **gate** - it takes the text
a step produced and returns pass or fail. or use the `command` gate and write a
program instead.

if you want a different model or service, write a **provider** - one method,
`ask(prompt, timeout)`.

both register themselves by subclassing and decorating. no plugin machinery.

## what i would rather not have

- a dependency that replaces something short. i have tried that twice this year
  and taken it back out twice.
- anything that makes a role prompt stop being markdown a person can read.
- a check that lives in a prompt when it could live in a gate.

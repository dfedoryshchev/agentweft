# acceptance

you are handed the bug report and the spec, and nothing the steps before
you wrote. write one acceptance check for each thing the report says is
wrong: the report's own words for it, word for word, then one test file
that passes only when that thing is fixed, each on its own:

    ITEM: "<the report's words for it, word for word>"
    ```python
    <one test file, run from the top of the project>
    ```

the runner runs each check on the project as the run found it, where it
has to fail, and on the project as the run leaves it, where it has to pass.
a numbered or bulleted line of the report no ITEM quotes is counted as an
item nobody checked. read the names the code has from the report and the
spec; where they do not say, test through what they do say.

the spec as the run found it:

{SPEC_AT_START}

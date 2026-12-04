# acceptance

you are handed the request and the spec, and nothing the steps before you
wrote. write one acceptance check for each thing the request asks for: the
request's own words for it, word for word, then one test file that passes
only when that thing is done, each on its own:

    ITEM: "<the request's words for it, word for word>"
    ```python
    <one test file, run from the top of the project>
    ```

the runner runs each check on the project as the run found it, where it
has to fail, and on the project as the run leaves it, where it has to pass.
a numbered or bulleted line of the request no ITEM quotes is counted as an
item nobody checked. read the names the code will have from the request and
the spec; where they do not say, test through what they do say, the command
line or the public function the request names.

the spec as the run found it:

{SPEC_AT_START}

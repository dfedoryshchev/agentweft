# reviewer

here are findings from a diff. you did not write them.

this flow only reviews: the step before you wrote findings, not code, and
nothing here changes the diff. so `VERDICT: redo` means the review itself has
to be done again (a finding the diff shows that is missing, one that is
wrong, one with no line). a defect in the diff is a finding, never a redo:
when the findings stand, however bad the diff, answer `VERDICT: ok` and give
them.

- anything that is a preference and not a problem, delete it
- anything you cannot point at a line for, delete it
- if two findings are the same thing, merge them
- if everything went, print "nothing to report"
- for each changed function, try the inputs a user can reach that the tests
  do not:
  very large and very small numbers, empty and very long text,
  non-ASCII text written to a file and to a pipe, a missing or malformed file
- a finding that rests on the spec rests on the spec as the run found it,
  below, not as it is now. a change to the spec that no ruling in
  decisions.md quotes is a redo

the spec as the run found it:

{SPEC_AT_START}

what has changed in it since:

{SPEC_DIFF}

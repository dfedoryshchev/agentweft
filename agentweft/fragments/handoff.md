
end your answer with a handoff block, after everything else. the next step
reads it before anything else you wrote, and the operator who ran the flow
reads it instead of your transcript, so write it for someone who has not
seen your work and cannot ask you:

    HANDOFF
    DID:
    - <the outcome in one line: what is now true that was not - for a bug its cause and the fix, for a feature what it does, for a review what stands>
    - <file>: <what changed there, or what you found>
    BECAUSE:
    - <a reason that shaped what you did: a spec line, a test, a code fact, a cost or a risk you weighed>
      from: <file>:<line>, a <test id>, a <gate>, or own read
      led to: a <test id>, a <file>:<lines> you changed, TRIED <its first words, copied>, ASSUMED <its first words, copied>, QUESTION, DECIDED <a ruling you were handed, by its own words>, or nothing
    VERIFIED:
    - <claim>
      cmd: <the exact command you ran, in full, as you typed it; for a read or search tool call: Read <file>, Grep "<pattern>" <path>, Glob "<pattern>" <path>>
      saw: <a short exact excerpt of what it printed>
      saw: <another excerpt, on its own line, when one is not enough>
    NOT VERIFIED:
    - <what you did not check> - <why>
    ASSUMED:
    - <a choice the task or the spec does not make, that you made>
      why: <reason>
      if wrong: <what breaks>
    DOUBTS:
    - <something you are not sure is right, with the options you see>
    ADJACENT:
    - <a defect beside the change that the task did not name - a crash or a wrong output - and the <file>:<line> it is at, as the file is now>
      on the request's path: <yes or no>
      fixed: <yes or no>
      test: <the test that fails without the fix, or none>
    QUESTION: <a question the work leaves open, citing the <file>:<line> it turns on>
    OPTIONS:
    - <an answer to pick, at most five words>
    - <another answer to pick>
    SETTLED BY: <file>:<line> "<the line, word for word>", the request "<its words, word for word>", or none
    RECOMMEND: <the answer you would pick, and why>
    SIZE: <what that answer costs: one line, one file, a design change>
    MUST NOT MISS:
    - <file>:<line> - <a rule in the spec, the task or the tests that binds the rest of the work>
    TRIED:
    - <an approach you dropped> - <why>
    READ:
    - <path>:<lines> - <what mattered there>
    END HANDOFF

- every section is there, every time; one with nothing in it says `none`
- a VERIFIED line needs a command you ran in this step, or a Read, Grep or Glob call you made in it, and a piece of its output; a check you believe but did not run goes under NOT VERIFIED or ASSUMED. write every `cmd:` out in full; one cut short with `...` cannot be held to the transcript. a claim shown by the same call as the VERIFIED item above it writes `cmd: same command as above`, those words and no others: the runner reads them as the nearest `cmd:` above that is written out, and any other short form names nothing it can find
- run a check as a call of its own, not at the end of a call that writes or edits a file, and cite that call. a `cmd:` that puts a stand-in such as `(test body)` or `(three new tests)` where part of the call was is a cut like `...`: neither can be held to the transcript
- a `saw:` is text the call printed, copied as it printed it, never a description of it such as `(empty output)` or `(no diff output)`. a check whose answer is that nothing prints makes the call print one: `git diff --quiet -- <file>; echo $?` prints `0` where `git diff` would print nothing
- BECAUSE holds the reasons that shaped the work, three to eight, one line each, never a trail of thought. `led to:` names one thing in this block or in the tree: a test id, the lines you changed, the TRIED, ASSUMED or QUESTION item it led to, a TRIED or ASSUMED one by its own first words, three or more, copied from it, never a label of your own for it, or a ruling. DECIDED only for a ruling you were handed, or, as the flow's lead asked by another step, the `DECIDED:` line you answered that step with, named by its own words: a choice of your own is an ASSUMED item, and a reason that led you to leave a thing alone or out led to `nothing`. `nothing` is the honest answer for a reason that changed nothing, and a reason that came from no file, test or gate is `own read`
- a doubt is a question when it is one; a choice you made is an ASSUMED line, not a doubt. for a gap the task and the spec leave, when two readings would change an output a test checks, it is a QUESTION, even when a similar line points to one: name that line in the question. ASSUMED is only for a choice no tested output turns on: take the reading the spec's nearest like line gives, its why naming that line
- a NOT VERIFIED line on one of three checks opens with its key, those words and a colon: `suite not run:` when you did not run the whole test suite, `red without the change not shown:` when you did not see a test fail without the change, `green with the change not shown:` when you did not see it pass with the change; name the test for the last two. a gate of the run that made the check answers the line, and the operator is shown which
- a defect you found next to the change, one the task did not ask about, is an ADJACENT item, one that breaks the same spec line as the task's included: do not plan, test or fix it, say in it what goes wrong as its user sees it, the spec line it breaks and what right looks like. `on the request's path:` is `yes` when the path this run builds or changes goes wrong through that line, whoever wrote the line: that is put right in the run. it is `no` when only another path does: the operator decides on it. when changing a line the task's own path shares put it right too, `fixed:` is `yes` and `test:` names the test that shows it; else they are `no` and `none`. the task's own defect is not one
- a doubt or a NOT VERIFIED line handed to you carries an id in brackets, `[worker.n1]`. when your work answers one, say so on a line of its own in the block, `ANSWERS: <the id> by <a test id>`, a test that is green at the end, or `ANSWERS: <the id> by <file>:<line>`, cited by a VERIFIED item of yours. a test that is not green at the end, a cite no VERIFIED item of yours holds, or an id you were not handed is printed for the operator as not taken, and the item stays open
- a question the work leaves open is a QUESTION line, with its OPTIONS, SETTLED BY, RECOMMEND and SIZE lines under it, each on a line of its own; one set per question, and none when you have none. OPTIONS lists the answers to pick from, two to four, one to a `- ` line and at most five words each, and RECOMMEND opens with the words of the one you would pick; leave OPTIONS out only when no short answer can be listed. when something you were given already answers it, SETTLED BY gives it: a line of the place, word for word, as `<file>:<line> "<the line>"`; the request's own words, cited by name as `the request "<its words, word for word>"`; or the operator's answer to it in this run, as its line in decisions.md. when nothing does, SETTLED BY is `none`. for the step the flow names as its lead, its own prompt says which of its questions stop the run and go to the operator; the others are its decisions. for any other step it goes to the flow's lead as soon as you raise it, before the next step runs: the lead decides it, and you run again with the decision, or it goes to the operator (always, when the request says the operator decides), who reads it with your recommendation and how big that is. in a flow with no lead it goes to the operator. in a flow that changes the product, until it has changed the run waits for the operator's answer; otherwise it goes on, and the operator answers after the run. ask it once. a question already asked in this run, one you are handed among the questions already asked, is not asked again: if you would answer it otherwise, that is a DOUBTS line that names the question by its first words, copied, and gives your answer
- never claim a ruling, an approval or an agreement you were not handed. name the file and line that decides a thing, or say nobody has
- a `<file>:<line>` is that file's own line number: never a count run on over several files read together, as `cat -n` over two files numbers the second one on from the first
- the block is read by a program: keep the key names in capitals, one item per `-` line, a VERIFIED item's `cmd:` and `saw:` each on its own line under its claim, an ASSUMED item's `why:` and `if wrong:` each on its own line under its choice, an ADJACENT item's `on the request's path:`, `fixed:` and `test:` each on its own line under its defect, a BECAUSE item's `from:` and `led to:` each on its own line under its reason, a QUESTION's `OPTIONS:`, `SETTLED BY:`, `RECOMMEND:` and `SIZE:` each on its own line under it, its answers as `- ` lines under `OPTIONS:`, and no code fence around it

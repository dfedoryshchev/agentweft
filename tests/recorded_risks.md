@@ 01 | needs | build-feature | tester.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given docs/a.md:3 and docs/b.md:2?
SETTLED BY: none
RECOMMEND: keep the request as it is
SIZE: one line
END HANDOFF
@@ 02 | needs | build-feature | worker.md | sent to the lead | - | 1
NEEDS: should the change go ahead, given (TASK.md:3)?
@@ 03 | needs | build-feature | worker.md | sent to the lead | - | 4
NEEDS: should the change go ahead, given TASK.md:3?
@@ 04 | needs | build-feature | worker.md | sent to the lead | - | 1
NEEDS: should the change go ahead, given tests/test_new.py:6 and tests/test_new.py:10?
@@ 05 | needs | build-feature | worker.md | sent to the lead | - | 1
NEEDS: should the change go ahead, given tests/test_new.py::test_new and TASK.md:3 and (tests/conftest.py:5-9)?
@@ 06 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given (TASK.md:3) and tests/test_a.py?
SETTLED BY: none
RECOMMEND: keep the request as it is
SIZE: TASK.md and a.py and b.py
END HANDOFF
@@ 07 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given (TASK.md:3)?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py and TASK.md:3-4
SIZE: a.py and b.py
END HANDOFF
@@ 08 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py::test_one, tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given (tests/test_a.py:11) and docs/a.md:5?
SETTLED BY: none
RECOMMEND: keep the request as it is, and test_one
SIZE: a.py
END HANDOFF
@@ 09 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3 and TASK.md:5 and TASK.md?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py
SIZE: a.py and b.py
END HANDOFF
@@ 10 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3 and TASK.md:5?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py
SIZE: TASK.md and a.py
END HANDOFF
@@ 11 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 2
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3 and TASK.md:5?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py
SIZE: a.py and b.py
END HANDOFF
@@ 12 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 2
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3 and tests/test_a.py?
SETTLED BY: none
RECOMMEND: keep the request as it is
SIZE: a.py and b.py
END HANDOFF
@@ 13 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3 and tests/test_a.py?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py
SIZE: TASK.md:5-6 and a.py
END HANDOFF
@@ 14 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3 and tests/test_a.py?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py
SIZE: a.py
END HANDOFF
@@ 15 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-4 and TASK.md?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py
SIZE: a.py and tests/test_a.py
END HANDOFF
@@ 16 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-4 and tests/test_a.py?
SETTLED BY: none
RECOMMEND: keep the request as it is
SIZE: one line
END HANDOFF
@@ 17 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-4 and tests/test_a.py?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md:3-4
SIZE: tests/test_a.py and a.py
END HANDOFF
@@ 18 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-4 and tests/test_a.py?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py
SIZE: a.py
END HANDOFF
@@ 19 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py::test_one, tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-4?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md
SIZE: a.py:1-7 and test_a.py:11
END HANDOFF
@@ 20 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 2
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-4?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py
SIZE: TASK.md:3-4 and a.py
END HANDOFF
@@ 21 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is
SIZE: a.py and tests/test_a.py and TASK.md
END HANDOFF
@@ 22 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py::test_one, tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is
SIZE: a.py:9 and tests/test_a.py:11
END HANDOFF
@@ 23 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py, tests/test_b.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md
SIZE: a.py and b.py and tests/test_a.py and tests/test_b.py
END HANDOFF
@@ 24 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md
SIZE: a.py and tests/test_a.py
END HANDOFF
@@ 25 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md:3 and test_one
SIZE: TASK.md:3 and a.py and tests/test_a.py
END HANDOFF
@@ 26 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md:3 and test_one
SIZE: a.py and tests/test_a.py
END HANDOFF
@@ 27 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py::test_one, tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md:3 and tests/test_a.py:11
SIZE: a.py
END HANDOFF
@@ 28 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py
SIZE: TASK.md and a.py
END HANDOFF
@@ 29 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 3
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py
SIZE: a.py and b.py
END HANDOFF
@@ 30 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py, tests/test_b.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py
SIZE: a.py and tests/test_b.py
END HANDOFF
@@ 31 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py
SIZE: one line
END HANDOFF
@@ 32 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is, and tests/test_a.py and TASK.md:3
SIZE: a.py and b.py
END HANDOFF
@@ 33 | needs | fix-with-test | worker.md | held for the operator | tests/test_a.py::test_one, tests/test_a.py | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given tests/test_a.py:11?
SETTLED BY: none
RECOMMEND: keep the request as it is
SIZE: a.py
END HANDOFF
@@ 34 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given (TASK.md:3)?
SETTLED BY: none
RECOMMEND: keep the request as it is
SIZE: TASK.md:5-12
END HANDOFF
@@ 35 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given (TASK.md:3)?
SETTLED BY: none
RECOMMEND: keep the request as it is, and test_one
SIZE: one line
END HANDOFF
@@ 36 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given (TASK.md:3-6) and (TASK.md:5)?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md
SIZE: TASK.md and a.py
END HANDOFF
@@ 37 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given (TASK.md:3-6) and (TASK.md:5)?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md:3-6
SIZE: one line
END HANDOFF
@@ 38 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given (TASK.md:3-6)?
SETTLED BY: none
RECOMMEND: keep the request as it is, and (TASK.md:5)
SIZE: one line
END HANDOFF
@@ 39 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3 and (TASK.md:5)?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md
SIZE: a.py and b.py
END HANDOFF
@@ 40 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-4 and TASK.md?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md
SIZE: a.py
END HANDOFF
@@ 41 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-4?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md
SIZE: TASK.md and a.py and b.py
END HANDOFF
@@ 42 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-4?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md
SIZE: TASK.md and a.py:8-9 and b.py
END HANDOFF
@@ 43 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-4?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md and test_one
SIZE: a.py
END HANDOFF
@@ 44 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-4?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md:3-4
SIZE: a.py:8 and b.py
END HANDOFF
@@ 45 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-6 and (TASK.md:5)?
SETTLED BY: none
RECOMMEND: keep the request as it is
SIZE: TASK.md and a.py and b.py
END HANDOFF
@@ 46 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-6 and (TASK.md:5)?
SETTLED BY: none
RECOMMEND: keep the request as it is
SIZE: TASK.md:3-10 and a.py and b.py
END HANDOFF
@@ 47 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-6 and (TASK.md:5)?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md
SIZE: a.py and `test_one`
END HANDOFF
@@ 48 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-6 and TASK.md:5?
SETTLED BY: none
RECOMMEND: keep the request as it is, and (TASK.md:5)
SIZE: a.py and b.py
END HANDOFF
@@ 49 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3-6?
SETTLED BY: none
RECOMMEND: keep the request as it is, and (TASK.md:5)
SIZE: TASK.md:3-8 and a.py and b.py
END HANDOFF
@@ 50 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is
SIZE: `a.py`
END HANDOFF
@@ 51 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is
SIZE: a.py
END HANDOFF
@@ 52 | needs | fix-with-test | worker.md | sent to the lead | - | 2
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is
SIZE: a.py and b.py
END HANDOFF
@@ 53 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md
SIZE: a.py
END HANDOFF
@@ 54 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md
SIZE: one line
END HANDOFF
@@ 55 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given TASK.md:3?
SETTLED BY: none
RECOMMEND: keep the request as it is, and TASK.md and TASK.md:5
SIZE: a.py:1-7
END HANDOFF
@@ 56 | needs | fix-with-test | worker.md | sent to the lead | - | 1
FAILS: none
TEST: none

HANDOFF
DID:
- no failing test
QUESTION: should the change go ahead, given a.py:1-12 and decisions.md:4?
SETTLED BY: none
RECOMMEND: keep the request as it is, and decisions.md and decisions.md:9
SIZE: decisions.md
END HANDOFF
@@ 57 | decision | build-feature | worker.md | held for the operator | tests/test_a.py::test_one, tests/test_a.py | 1
DECIDED: keep the change
why: it holds, as tests/test_a.py and (tests/test_a.py:11) and a.py:4 and a.py:9
@@ 58 | decision | build-feature | worker.md | sent to the lead | - | 1
DECIDED: keep the change
why: it holds, as `tests/test_new.py:6`
@@ 59 | decision | build-feature | worker.md | sent to the lead | - | 1
DECIDED: keep the change
why: it holds, as docs/a.md:3 and docs/b.md:2
@@ 60 | decision | build-feature | worker.md | sent to the lead | - | 1
DECIDED: keep the change, and TASK.md
why: it holds, as TASK.md:3 and a.py:2-11 and (b.py:7)
@@ 61 | decision | build-feature | worker.md | sent to the lead | - | 1
DECIDED: keep the change, and `a.py:4-8`
why: it holds, as TASK.md:3 and (`a.py:2`) and a.md

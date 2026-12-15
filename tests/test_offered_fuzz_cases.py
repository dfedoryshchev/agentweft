from agentweft.runner import question
import pytest


@pytest.mark.parametrize("text, want", [
    ("Should it either 0 OR None?", ["0", "None"]),
    ("Which mode: 0, OR None?", ["0", "None"]),
    ("Is it `0`, OR `None`", ["0", "None"]),
    ("options are 0, OR a different exception such as ValueError?",
     ["0", "raise ValueError"]),
    ("Is it `0`, or `x or y`?", ["0", "x or y"]),
    ("Is it `0`, or `f(a, b)`?", ["0", "f(a, b)"]),
    ("Which name wins: `0`, `a?`?", ["0", "a?"]),
    ("Which name wins: `0`, or `;`", ["0", ";"]),
    ("Options are `0`, or `a. b`", ["0", "a. b"]),
    ("options are 0, or an exceptional warning such as UserWarning",
     ["0", "warn UserWarning"]),
    ("Options are 0, or an exceptional value such as NaN.", ["0", "NaN"]),
    ("Options: (a) 0; (b) None? see (a) above and (b) below for why it"
     " fails.", ["(a) 0", "(b) None"]),
])
def test_a_known_shape_reads_its_options_in_order(text, want):
    assert question.offered(text) == want


@pytest.mark.parametrize("text", [
    "either way the test fails or hangs.",
    "Either way, the test fails or it hangs.",
])
def test_prose_with_no_list_cue_reads_nothing(text):
    assert question.offered(text) == []

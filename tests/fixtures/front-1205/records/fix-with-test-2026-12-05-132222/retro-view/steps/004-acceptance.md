ITEM: "calc.total crashes on an empty list"
```python
# test_acceptance_total_empty_list.py
# Run from the top of the project:  python -m pytest test_acceptance_total_empty_list.py
#                              or:  python test_acceptance_total_empty_list.py
import os
import sys

sys.path.insert(0, os.getcwd())

import calc


def test_total_of_empty_list_does_not_crash_and_returns_0():
    try:
        result = calc.total([])
    except Exception as exc:  # the reported bug: it crashes
        raise AssertionError(
            f"calc.total([]) raised {type(exc).__name__}: {exc}"
        ) from exc
    assert result == 0, f"calc.total([]) returned {result!r}, expected 0"


if __name__ == "__main__":
    test_total_of_empty_list_does_not_crash_and_returns_0()
    print("ok")
```

The request has a single complaint, so there is one check. It imports `calc` and calls `total` as the report names them. It fails if the call raises, which is the crash, or if the call returns anything other than `0`, which the request asks for. I didn't look at the project's code or any earlier steps' output. The test relies only on the names and behaviour in the request.
"""Canaries for the tests that say a value is never echoed, printed or logged.

A canary has to be a value that can't turn up in other output by chance. The CI failure that led to
this used `-x`, which matched the `-x` in `linux-x86_64-gnu`, a path inside an unrelated traceback.
The rule: build the value around `TOKEN` and keep the shape under test (a leading dash, `..`, `@{`,
a quote, `${{ }}`, `$(...)`), as in `-brgzq9`, `brgzq9..x` or `$(brgzq9)`. A value with no token
must be long (`MIN_LENGTH`), like the fixed `CANARY` strings. When the shape itself is the point and
can't carry a token (a decimal such as `NaN`), assert the whole fixed message instead of "not in".
"""

TOKEN = "brgzq9"  # noqa: S105  # a marker for the tests, not a credential
MIN_LENGTH = 16


def never_shown(value: str, *texts: str) -> None:
    """Fail if `value`, or the token inside it, appears in any of `texts`. A weak `value` fails
    first, so a test can't pass for the wrong reason."""
    assert TOKEN in value or len(value) >= MIN_LENGTH, (
        f"canary too weak: {value!r} has no {TOKEN!r} and is shorter than {MIN_LENGTH}"
    )
    for text in texts:
        assert value not in text
        if TOKEN in value:
            assert TOKEN not in text

"""tests/_canary.py: what makes a canary usable, and what `never_shown` checks."""

import pytest
from _canary import MIN_LENGTH, TOKEN, never_shown

LONG = "a-long-value-with-no-token"


@pytest.mark.parametrize("weak", ["-x", "x", "a..b", "a@{b", 'main"', "has space", "x" * 10, ""])
def test_a_short_value_with_no_token_is_refused_as_a_canary(weak: str) -> None:
    assert len(weak) < MIN_LENGTH
    with pytest.raises(AssertionError, match="canary too weak"):
        never_shown(weak, "anything")


@pytest.mark.parametrize(
    "value",
    [f"-{TOKEN}", f"{TOKEN}..x", f"{TOKEN}@{{x", f'{TOKEN}"x', f"${{{{ {TOKEN} }}}}", TOKEN],
)
def test_a_value_built_around_the_token_is_usable_whatever_its_shape(value: str) -> None:
    never_shown(value, "nothing of the sort here")


def test_a_long_value_without_the_token_is_usable() -> None:
    assert len(LONG) >= MIN_LENGTH
    never_shown(LONG, "nothing of the sort here")


def test_the_value_in_any_of_the_texts_fails() -> None:
    value = f"-{TOKEN}"
    with pytest.raises(AssertionError):
        never_shown(value, "clean", f"before {value} after")
    with pytest.raises(AssertionError):
        never_shown(LONG, "clean", f"before {LONG} after")


def test_the_token_alone_in_a_text_fails_so_a_partial_echo_is_found() -> None:
    with pytest.raises(AssertionError):
        never_shown(f"-{TOKEN}-more", f"only {TOKEN} was echoed")


def test_the_x_that_matched_a_ci_path_is_not_a_canary_and_the_token_is_not_in_that_path() -> None:
    path = "/python/cpython-3.14.8-linux-x86_64-gnu/lib/python3.14/logging/__init__.py"
    assert "-x" in path
    with pytest.raises(AssertionError, match="canary too weak"):
        never_shown("-x", path)
    never_shown(f"-{TOKEN}", path)

"""`core/renumber.py`: which file `brg renumber` may change, the new file name, and what counts as a
mention of an ID in free text. Pure: no files, no git."""

import pytest

from bearing_register.core.renumber import (
    CANT_TELL,
    MERGED,
    NO_SUCH_RECORD,
    candidates,
    mentions,
    new_filename,
)
from bearing_register.errors import InputError

A = "risks/R-0001-first.yaml"
B = "risks/R-0001-second.yaml"
C = "risks/R-0001-third.yaml"


@pytest.mark.parametrize(
    ("paths", "merged", "expected"),
    [
        ([A], None, (A,)),  # new on this branch, no clash
        ([B, A], None, (A, B)),  # two new files: both offered, sorted
        ([C, B, A], None, (A, B, C)),
        ([A, B], A, (B,)),  # the merged one never changes
        ([B, A], A, (B,)),
        ([A, B, C], B, (A, C)),  # a third file is a candidate too
    ],
)
def test_the_files_that_may_change(
    paths: list[str], merged: str | None, expected: tuple[str, ...]
) -> None:
    assert candidates(paths, merged) == expected


@pytest.mark.parametrize(
    ("paths", "merged", "message"),
    [
        ([], None, NO_SUCH_RECORD),
        ([], A, NO_SUCH_RECORD),
        ([A], A, MERGED),  # the merged record itself
        ([B], A, MERGED),  # the merged record with a new slug: still the same record
        ([B, C], A, CANT_TELL),  # two files and neither is the merged one
    ],
)
def test_what_is_refused(paths: list[str], merged: str | None, message: str) -> None:
    with pytest.raises(InputError) as raised:
        candidates(paths, merged)
    assert str(raised.value) == message


def test_the_new_file_name_keeps_the_slug() -> None:
    assert new_filename("R-0001-stolen-password.yaml", "R-0002") == "R-0002-stolen-password.yaml"
    assert new_filename("I-0042-a-b-c.yaml", "I-10000") == "I-10000-a-b-c.yaml"


def test_a_bad_file_name_is_refused() -> None:
    with pytest.raises(InputError):
        new_filename("../R-0001-x.yaml", "R-0002")


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("see R-0001", True),
        ("R-0001", True),
        ("(R-0001)", True),
        ("R-0001, and R-0002", True),
        ("R-0001.", True),
        ("see R-00012", False),  # a longer number is another ID
        ("see R-00010", False),
        ("see AR-0001", False),  # part of a longer word
        ("see XR-0001", False),
        ("see R-0002", False),
        ("see r-0001", False),  # IDs are upper case
        ("R-000", False),
        ("", False),
    ],
)
def test_a_mention_is_a_whole_id(text: str, found: bool) -> None:
    assert mentions(text, "R-0001") is found


def test_the_id_is_matched_as_text_not_as_a_pattern() -> None:
    assert mentions("R.0001", "R-0001") is False

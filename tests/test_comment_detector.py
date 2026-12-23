"""`yamlio.loader.has_comment`: a comment is a `#` between tokens, or in a block scalar's header.

PyYAML's parser drops comments before any event exists, so the detector scans tokens. These cases
pin what that scan does with every place a `#` can sit, because `brg edit` refuses a file that has a
comment and must not refuse one that only has a `#` in its text.
"""

import pytest

from bearing_register.errors import RecordFileError
from bearing_register.yamlio.loader import MAX_BYTES, has_comment

COMMENTS = {
    "own line first": "# note\na: b\n",
    "trailing": "a: b # note\n",
    "after document start": "--- # note\na: b\n",
    "own line last": "a: b\n# note\n",
    "between keys": "a: b\n# note\nc: d\n",
    "nested": "a:\n  b: c\n  # note\n  d: e\n",
    "in a flow list": "a: [b, # note\n  c]\n",
    "after a list item": "a:\n  - b # note\n",
    "after a quoted value": 'a: "b" # note\n',
    "after a block scalar": "a: |\n  b\nc: d # note\n",
    "block header": "a: | # note\n  b\n",
    "folded header with chomping": "a: >- # note\n  b\n",
    "block header with indent": "a: |2 # note\n   b\n",
    "block header with both": "a: |+2 # note\n   b\n",
    "empty comment": "a: b #\n",
    "no space before the hash in a header": "a: |  # note\n  b\n",
    "crlf": "a: b\r\n# note\r\n",
}
NOT_COMMENTS = {
    "plain scalar with a hash": "a: b#c\n",
    "single quoted": "a: 'b # c'\n",
    "double quoted": 'a: "b # c"\n',
    "double quoted with escape": 'a: "b \\" # c"\n',
    "quoted key": '"a#b": c\n',
    "block body": "a: |\n  b # c\n",
    "block body line that starts with a hash": "a: |\n  b\n  # c\n",
    "folded body": "a: >\n  b # c\n  # d\n",
    "block body then a key": "a: |\n  b # c\nd: e\n",
    "nothing": "a: b\nc:\n  - d\n  - e\n",
    "a url fragment": "a: https://example.org/x#frag\n",
    "multi-line plain": "a: b\n  c#d\n",
}


@pytest.mark.parametrize("text", COMMENTS.values(), ids=COMMENTS.keys())
def test_a_comment_is_found(text: str) -> None:
    assert has_comment(text.encode()) is True


@pytest.mark.parametrize("text", NOT_COMMENTS.values(), ids=NOT_COMMENTS.keys())
def test_a_hash_in_text_is_not_a_comment(text: str) -> None:
    assert has_comment(text.encode()) is False


def test_a_file_with_no_hash_at_all_has_no_comment() -> None:
    assert has_comment(b"a: b\nc: d\n") is False


def test_invalid_yaml_is_refused_the_way_the_loader_refuses_it() -> None:
    with pytest.raises(RecordFileError) as caught:
        has_comment(b"a: 'unterminated\n")
    assert caught.value.code == "BRG-E001"


def test_a_file_the_loader_would_refuse_for_its_bytes_is_refused_here_too() -> None:
    for data in (b"\xef\xbb\xbfa: b\n", b"a: \xff\n", b"x" * (MAX_BYTES + 1)):
        with pytest.raises(RecordFileError):
            has_comment(data)

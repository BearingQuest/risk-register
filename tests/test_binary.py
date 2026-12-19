"""core/binary.py: git's own test for a binary file, a NUL byte in the first 8,000 bytes."""

from bearing_register.core.binary import HEAD_BYTES, looks_binary


def test_the_window_is_the_one_git_uses() -> None:
    assert HEAD_BYTES == 8000


def test_a_nul_byte_makes_a_file_binary() -> None:
    assert looks_binary(b"\x89PNG\r\n\x1a\n\x00\x00\x00")
    assert looks_binary(b"\x00")


def test_text_and_an_empty_file_are_not_binary() -> None:
    assert not looks_binary(b"")
    assert not looks_binary("id: R-0001\ntitle: Résumé\n".encode())


def test_the_last_byte_of_the_window_counts_and_the_next_does_not() -> None:
    inside = b"a" * (HEAD_BYTES - 1) + b"\x00"
    outside = b"a" * HEAD_BYTES + b"\x00"
    assert looks_binary(inside)
    assert not looks_binary(outside)


def test_bytes_past_the_window_are_ignored_even_if_the_caller_passes_them() -> None:
    assert not looks_binary(b"a" * HEAD_BYTES + b"\x00" * 100)

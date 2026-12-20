"""Whether a file is binary (R14), by the rule git itself uses.

A file is binary when a NUL byte is among its first 8,000 bytes. Only that much of a file is ever
read for the check, so a large file costs no more than a small one. Standard library only.
"""

HEAD_BYTES = 8000


def looks_binary(head: bytes) -> bool:
    """Whether the start of a file has a NUL byte in its first `HEAD_BYTES` bytes."""
    return b"\x00" in head[:HEAD_BYTES]

"""A tiny package for the harness's self-test: one function per verdict."""

LABEL = "a"


def add(a: int, b: int) -> int:
    return a + b


def double(n: int) -> int:
    return n * 2


def spin() -> int:
    return 1

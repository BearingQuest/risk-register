"""Glob patterns for repository paths (R14's allow-list).

A pattern is matched against a path relative to the repository root, written with `/`, one folder
or file name at a time. Within a name, `*`, `?` and `[...]` work as in `fnmatch` and never cross a
`/`. A name that is exactly `**` matches one or more whole folders or files at the end of a
pattern, and zero or more folders anywhere else. A pattern must match the whole path: `docs` does
not allow `docs/logo.png`, but `docs/**` does, and `**/*.png` allows a `.png` file anywhere.

The match walks the names with a set of pattern positions, so its work is bounded by the number
of names in the pattern times the number in the path whatever the pattern says: a pattern written
into bearing.yaml by a pull request can't make lint slow. Standard library only; nothing here
touches the file system.
"""

from collections.abc import Iterable
from fnmatch import fnmatchcase

DOUBLE_STAR = "**"


def matches(path: str, patterns: Iterable[str]) -> bool:
    """Whether any pattern matches the whole of `path`."""
    names = path.split("/")
    return any(_matches(names, pattern.split("/")) for pattern in patterns)


def _matches(names: list[str], pattern: list[str]) -> bool:
    last = len(pattern) - 1
    states = _skip({0}, pattern, last)
    for name in names:
        ahead: set[int] = set()
        for position in states:
            if position == len(pattern):
                continue
            part = pattern[position]
            if part == DOUBLE_STAR:
                ahead.add(position)  # takes this name and may take the next
                if position < last:
                    continue
                ahead.add(position + 1)  # a trailing `**` takes at least one name, then is done
            elif fnmatchcase(name, part):
                ahead.add(position + 1)
        states = _skip(ahead, pattern, last)
    return len(pattern) in states


def _skip(states: set[int], pattern: list[str], last: int) -> set[int]:
    """Add the positions reached by letting a `**` before the last name take nothing."""
    reached = set(states)
    for position in sorted(states):
        while position < last and pattern[position] == DOUBLE_STAR:
            position += 1
            reached.add(position)
    return reached

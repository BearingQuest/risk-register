"""core/globs.py: path patterns from the repository root (R14's allow-list)."""

import time

import pytest

from bearing_register.core.globs import matches


@pytest.mark.parametrize(
    ("path", "pattern", "expected"),
    [
        ("docs/logo.png", "docs/**", True),
        ("docs/a/b/logo.png", "docs/**", True),
        ("docs/a/logo.png", "docs/*", False),  # * stays inside one folder
        ("docs/logo.png", "docs/*", True),
        ("logo.png", "*.png", True),
        ("docs/logo.png", "*.png", False),
        ("docs/logo.png", "**/*.png", True),
        ("logo.png", "**/*.png", True),
        ("docs/logo.png", "docs", False),  # the whole path, not a prefix
        ("docs/logo.png", "doc", False),
        ("docs/logo.png", "docs/logo", False),
        ("docs/logo.png", "docs/logo.png", True),
        ("a/b.png", "a/?.png", True),
        ("a/bc.png", "a/?.png", False),
        (".github/logo.png", ".github/**", True),
        ("Docs/logo.png", "docs/**", False),  # case matters
    ],
)
def test_a_pattern_matches_the_whole_path(path: str, pattern: str, expected: bool) -> None:
    assert matches(path, [pattern]) is expected


def test_any_pattern_in_the_list_allows_the_path() -> None:
    assert matches("img/a.png", ["docs/**", "img/**"])
    assert not matches("src/a.png", ["docs/**", "img/**"])


def test_an_empty_list_allows_nothing() -> None:
    assert not matches("docs/logo.png", [])


@pytest.mark.parametrize(
    ("path", "pattern", "expected"),
    [
        ("a/b/c/d.png", "a/**/d.png", True),
        ("a/d.png", "a/**/d.png", True),  # ** may take no folder at all
        ("a/b/c/e.png", "a/**/d.png", False),
        ("a/b/c/d.png", "**/c/**", True),
        ("a/b", "a/**", True),
        ("a", "a/**", False),  # a trailing ** needs at least one name
        ("a/b/c", "**/b", False),  # it must end where the pattern ends
        ("x.bin", "[xy].bin", True),
        ("z.bin", "[xy].bin", False),
    ],
)
def test_double_star_takes_whole_folders_and_nothing_else(
    path: str, pattern: str, expected: bool
) -> None:
    assert matches(path, [pattern]) is expected


def test_a_hostile_pattern_cannot_make_the_match_slow() -> None:
    pattern = "/".join(["**", "a"] * 100 + ["b"])  # backtracks badly in a regular expression
    path = "/".join(["a"] * 400)
    started = time.monotonic()
    assert not matches(path, [pattern])
    assert time.monotonic() - started < 2

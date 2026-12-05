import pytest

from bearing_register.core.slug import (
    FALLBACK_SLUG,
    SLUG_MAX,
    SLUG_PATTERN,
    parse_record_filename,
    slugify,
)
from bearing_register.errors import InputError


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("Phished credentials", "phished-credentials"),
        ("  Lots   of -- punctuation!! ", "lots-of-punctuation"),
        ("UPPER and lower", "upper-and-lower"),
        ("Café résumé", "cafe-resume"),
        ("ﬁle ①", "file-1"),  # NFKD folds ligatures and circled digits
        ("Straße", "strae"),  # the sharp s has no ASCII form and is dropped
        ("R-0042 backup", "r-0042-backup"),
        ("a.b/c\\d", "a-b-c-d"),
    ],
)
def test_slugify_gives_lower_case_ascii_words_joined_by_hyphens(title: str, slug: str) -> None:
    assert slugify(title) == slug


@pytest.mark.parametrize("title", ["日本語のリスク", "!!!", "...", "", "   ", "---", "☕☕"])
def test_a_title_with_nothing_usable_gives_the_fallback(title: str) -> None:
    assert slugify(title) == FALLBACK_SLUG


def test_slugify_cuts_at_forty_characters_without_a_trailing_hyphen() -> None:
    title = "word " * 20
    slug = slugify(title)
    assert len(slug) <= SLUG_MAX
    assert not slug.endswith("-")
    # "word-" repeated: the 40th character is a hyphen, which is trimmed
    assert slug == "word-word-word-word-word-word-word-word"
    assert slugify("x" * 100) == "x" * SLUG_MAX


@pytest.mark.parametrize("title", ["  .hidden", "..", "-lead", "trail-", ".", "x" * 80, "é.é"])
def test_a_slug_never_starts_with_a_dot_or_hyphen_and_always_matches_the_pattern(
    title: str,
) -> None:
    slug = slugify(title)
    assert not slug.startswith((".", "-"))
    assert SLUG_PATTERN.fullmatch(slug)
    assert len(slug) <= SLUG_MAX


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("R-0042-phished-credentials.yaml", ("R-0042", "phished-credentials")),
        ("I-0001-x.yaml", ("I-0001", "x")),
        ("A-10000-a1-b2.yaml", ("A-10000", "a1-b2")),
        ("C-0003-" + "long-" * 20 + "end.yaml", ("C-0003", "long-" * 20 + "end")),
    ],
)
def test_record_file_names_split_into_id_and_slug(name: str, expected: tuple[str, str]) -> None:
    assert parse_record_filename(name) == expected


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("../R-0042-x.yaml", "path separator"),
        ("risks/R-0042-x.yaml", "path separator"),
        ("R-0042-x\\y.yaml", "path separator"),
        ("R-0042-a..b.yaml", "'..'"),
        ("..yaml", "'..'"),
        ("R-0042-x\x00.yaml", "NUL"),
        (".R-0042-x.yaml", "start with a dot"),
        (".brg-tmp-abcdef0123456789", "start with a dot"),
        ("R-0042-x.yml", "end in .yaml"),
        ("R-0042-x.yaml.bak", "end in .yaml"),
        ("R-0042-x", "end in .yaml"),
        ("R-0042-" + "a" * 300 + ".yaml", "too long"),
        ("R-0042.yaml", "looks like"),
        ("R-0042-.yaml", "looks like"),
        ("R-0042-Upper.yaml", "looks like"),
        ("R-0042-a_b.yaml", "looks like"),
        ("R-00042-x.yaml", "looks like"),
        ("R-042-x.yaml", "looks like"),
        ("AS-0001-x.yaml", "looks like"),
        ("R-0000-x.yaml", "start at 1"),
        ("R-0042--x.yaml", "looks like"),
        ("R-0042-x\n.yaml", "looks like"),
        ("", "end in .yaml"),
    ],
)
def test_unsafe_or_misshapen_file_names_are_refused_with_their_own_message(
    name: str, message: str
) -> None:
    with pytest.raises(InputError, match=message):
        parse_record_filename(name)


def test_errors_never_repeat_the_name() -> None:
    with pytest.raises(InputError) as caught:
        parse_record_filename("../etc/passwd-canary.yaml")
    assert "canary" not in str(caught.value)

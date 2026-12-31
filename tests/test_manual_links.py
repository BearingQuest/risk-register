"""R112, R115: the manual is Markdown under `docs/manual/` with an index; the README,
docs/fields.md and the manual have no broken link, heading link or image, no link that isn't
https, and no page the index can't reach. The checker is tested on small trees."""

import re
from pathlib import Path

import pytest
from _markdown import anchors, headings, link_problems, links, prose, slug, unreached

from bearing_register.lint.registry import RULES

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "docs" / "manual"


def scanned() -> list[Path]:
    return [ROOT / "README.md", ROOT / "docs" / "fields.md", *sorted(MANUAL.rglob("*.md"))]


def test_the_readme_the_field_reference_and_the_manual_have_no_broken_link() -> None:
    assert link_problems(ROOT, scanned()) == []


def test_every_manual_page_can_be_reached_from_the_index() -> None:
    assert (MANUAL / "README.md").is_file()
    assert unreached(MANUAL, MANUAL / "README.md") == []


def test_the_manual_has_no_html_and_no_github_only_alert() -> None:
    for page in sorted(MANUAL.rglob("*.md")):
        text = page.read_text(encoding="utf-8")
        outside = "\n".join(line for _, line in prose(text))
        assert "> [!" not in outside, page
        assert not re.search(r"</?[A-Za-z]", outside), page


def tree(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def problems(root: Path, files: dict[str, str], *pages: str) -> list[str]:
    tree(root, files)
    return link_problems(root, [root / page for page in pages])


@pytest.mark.parametrize(
    ("heading", "expected"),
    [
        ("Hello, World!", "hello-world"),
        ("BRG-E104", "brg-e104"),
        ("`brg init`", "brg-init"),
        ("What can go wrong?", "what-can-go-wrong"),
        ("my_field", "my_field"),
        ("_emphasis_ here", "emphasis-here"),
        ("**Bold** words", "bold-words"),
        ("A -- B", "a----b"),
        ("Café", "café"),
        ("1. Step one", "1-step-one"),
        ("[Link](https://example.com/x) text", "link-text"),
    ],
)
def test_slug_follows_githubs_rule(heading: str, expected: str) -> None:
    assert slug(heading) == expected


def test_a_repeated_heading_gets_a_numbered_suffix_in_document_order() -> None:
    text = "# Foo\n\n## Foo\n\n### Foo\n\n## Foo 1\n"
    assert anchors(text) == {"foo", "foo-1", "foo-2", "foo-1-1"}


def test_headings_in_code_blocks_and_setext_headings_are_not_read() -> None:
    text = "```text\n# Not a heading\n```\n\nTitle\n=====\n\n    # indented code\n\n# Real\n"
    assert headings(text) == ["Real"]


def test_a_closing_hash_run_is_not_part_of_the_heading() -> None:
    assert headings("## Title ##\n") == ["Title"]


def test_links_in_code_spans_and_fences_are_ignored() -> None:
    text = "`[a](missing.md)`\n\n```text\n[b](missing.md)\n```\n\n[c](real.md)\n"
    assert [link.target for link in links(text)] == ["real.md"]


def test_every_link_form_is_read() -> None:
    text = (
        "[a](one.md) ![alt](two.png) <https://example.com/x>\n\n"
        "[ref]: three.md\n\n"
        '<a href="four.md">x</a>\n'
    )
    assert [link.target for link in links(text)] == [
        "one.md",
        "two.png",
        "https://example.com/x",
        "three.md",
    ]
    assert "four.md" in [link.target for link in links(text, html=True)]


def test_a_good_tree_has_no_problem(tmp_path: Path) -> None:
    files = {
        "README.md": "# Top\n\n[a](docs/a.md#section) [b](#top) [c](src/code.py#L10-L12)\n",
        "docs/a.md": "# A\n\n## Section\n\n[up](../README.md) ![x](pic.png) [web](https://example.org/p)\n",
        "docs/pic.png": "x",
        "src/code.py": "x = 1\n",
    }
    assert problems(tmp_path, files, "README.md", "docs/a.md") == []


def test_a_link_to_a_missing_file_is_noticed(tmp_path: Path) -> None:
    found = problems(tmp_path, {"README.md": "[x](gone.md)\n"}, "README.md")
    assert found == ["README.md:1: a link to a file that doesn't exist"]


def test_a_link_to_a_missing_heading_is_noticed(tmp_path: Path) -> None:
    files = {"README.md": "[x](a.md#nope) [y](#nowhere)\n", "a.md": "# A\n"}
    found = problems(tmp_path, files, "README.md")
    assert found == ["README.md:1: a link to a heading that doesn't exist"] * 2


def test_the_anchor_must_match_exactly(tmp_path: Path) -> None:
    files = {"README.md": "[x](a.md#Section)\n", "a.md": "# A\n\n## Section\n"}
    assert problems(tmp_path, files, "README.md")


@pytest.mark.parametrize(
    "target",
    [
        "http://example.com",
        "mailto:a@example.com",
        "ftp://example.com",
        "javascript:x",
        "data:text/plain,x",
    ],
)
def test_a_link_that_isnt_https_is_noticed(tmp_path: Path, target: str) -> None:
    assert problems(tmp_path, {"README.md": f"[x]({target})\n"}, "README.md") == [
        "README.md:1: a link that isn't https"
    ]


def test_an_https_link_with_no_host_is_noticed(tmp_path: Path) -> None:
    assert problems(tmp_path, {"README.md": "[x](https:///path)\n"}, "README.md")


def test_an_image_with_no_alt_text_or_no_file_is_noticed(tmp_path: Path) -> None:
    files = {"README.md": "![](pic.png)\n\n![ ok ](missing.png)\n", "pic.png": "x"}
    found = problems(tmp_path, files, "README.md")
    assert found == [
        "README.md:1: an image with no alt text",
        "README.md:3: a link to a file that doesn't exist",
    ]


def test_a_link_out_of_the_repository_is_noticed(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (tmp_path / "outside.md").write_text("# O\n", encoding="utf-8")
    found = problems(root, {"README.md": "[x](../outside.md)\n"}, "README.md")
    assert found == ["README.md:1: a link that leaves the repository"]


def test_a_fragment_on_a_file_that_is_not_markdown_must_be_a_line_number(tmp_path: Path) -> None:
    files = {"README.md": "[x](a.py#L3) [y](a.py#top)\n", "a.py": "x\n"}
    assert problems(tmp_path, files, "README.md") == [
        "README.md:1: a fragment on something that isn't a Markdown page or a line number"
    ]


def test_hrefs_are_read_in_the_readme_only(tmp_path: Path) -> None:
    files = {"README.md": '<a href="gone.md">x</a>\n', "docs/a.md": '<a href="gone.md">x</a>\n'}
    assert problems(tmp_path, files, "README.md", "docs/a.md") == [
        "README.md:1: a link to a file that doesn't exist"
    ]


def test_a_page_the_index_does_not_reach_is_noticed(tmp_path: Path) -> None:
    manual = tmp_path / "manual"
    tree(
        manual,
        {
            "README.md": "[a](a.md) [out](../outside.md)\n",
            "a.md": "[b](sub/b.md#x) [web](https://example.com/c.md)\n",
            "sub/b.md": "[back](../README.md)\n",
            "sub/c.md": "nobody links here\n",
            "d.md": "[c](sub/c.md)\n",
        },
    )
    assert unreached(manual, manual / "README.md") == [manual / "d.md", manual / "sub" / "c.md"]


def test_a_how_to_page_that_nothing_links_to_is_noticed(tmp_path: Path) -> None:
    manual = tmp_path / "manual"
    files = {"README.md": "[a](how-to/a.md)\n", "how-to/a.md": "# A\n", "how-to/b.md": "# B\n"}
    tree(manual, files)
    assert unreached(manual, manual / "README.md") == [manual / "how-to" / "b.md"]


def test_the_address_in_e106s_detail_names_a_page_and_a_heading_that_exist() -> None:
    detail = RULES["BRG-E106"].detail
    found = re.search(
        r"https://github\.com/BearingQuest/risk-register/blob/main/(\S+\.md)#(\S+)", detail
    )
    assert found, "the detail has no address of the recovery steps"
    page = ROOT / found.group(1)
    assert page.is_file()
    assert found.group(2) in anchors(page.read_text(encoding="utf-8"))

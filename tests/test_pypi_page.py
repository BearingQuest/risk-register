"""R117, R118: docs/pypi.md is the page PyPI shows, and what pyproject.toml points at is real.

The repository README is full of relative links that break on PyPI, so the package has its own
short page. Every address in it, and in `[project.urls]`, is https. An address that names a file in
this repository points at a file that exists here. No document suggests TestPyPI as a package index.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "pypi.md"
REPO = "https://github.com/BearingQuest/risk-register"
FILE_ADDRESS = re.compile(rf"^{re.escape(REPO)}/(blob|tree)/main/(?P<path>[^?#]+)$")
# Addresses that are not files in the repository, by name.
ALLOWED_OTHER = {REPO, f"{REPO}/issues"}
ADDRESSES = re.compile(r"https?://[^\s)>\"']+")


def project() -> dict[str, object]:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def addresses(text: str) -> list[str]:
    return [found.rstrip(".,;:") for found in ADDRESSES.findall(text)]


def test_the_readme_of_the_package_is_this_page() -> None:
    assert project()["readme"] == "docs/pypi.md"
    assert PAGE.is_file()


def test_the_page_says_alpha_and_not_ready_for_real_use_and_how_to_install_and_check() -> None:
    text = PAGE.read_text(encoding="utf-8")
    for needed in (
        "This is an alpha",
        "not ready for real use",
        "uv tool install bearing-register",
        "gh attestation verify",
        "What is not built",
    ):
        assert needed in text, needed


def test_every_address_in_the_page_is_https_and_none_is_relative() -> None:
    text = PAGE.read_text(encoding="utf-8")
    assert "http://" not in text
    for target in re.findall(r"\]\(([^)]*)\)", text):
        assert target.startswith("https://"), target
    assert not re.search(r"(?m)^\s*\[[^\]]+\]:\s*(?!https://)", text)


@pytest.mark.parametrize("source", ["page", "pyproject"])
def test_every_address_in_this_repository_points_at_a_file_that_exists(source: str) -> None:
    if source == "page":
        found = addresses(PAGE.read_text(encoding="utf-8"))
    else:
        found = [str(url) for url in project()["urls"].values()]  # type: ignore[attr-defined]
    own = [url for url in found if url.startswith(REPO)]
    assert own
    for url in own:
        if url in ALLOWED_OTHER:
            continue
        match = FILE_ADDRESS.match(url)
        assert match, f"{url} is neither a file in the repository nor an allowed address"
        assert (ROOT / match["path"]).exists(), url


def test_project_urls_are_https_and_under_this_repository() -> None:
    urls = project()["urls"]
    assert set(urls) == {  # type: ignore[arg-type]
        "Homepage",
        "Source",
        "Documentation",
        "Changelog",
        "Issues",
        "Security",
    }
    for name, url in urls.items():  # type: ignore[attr-defined]
        assert url.startswith(REPO), (name, url)


def test_no_document_suggests_testpypi_as_a_package_index() -> None:
    documents = [
        ROOT / "README.md",
        ROOT / "CHANGELOG.md",
        PAGE,
        *sorted((ROOT / "docs" / "manual").rglob("*.md")),
    ]
    for path in documents:
        text = path.read_text(encoding="utf-8")
        assert "test.pypi.org" not in text, path.name
        assert not re.search(r"testpypi", text, re.IGNORECASE), path.name

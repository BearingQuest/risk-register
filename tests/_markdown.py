"""What the manual's tests need to read Markdown: fences, headings, anchors, links (R115).

Standard library only, no network. The checks are stricter than GitHub where that is simpler: an
anchor must match exactly, in lower case. What it does not read is listed in `docs/plans` and in
the tests: setext and HTML headings, HTML entities in a heading, headings or links in an indented
code block, and the alt text of a reference-style image.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
CODE_SPAN = re.compile(r"(`+)(.+?)\1")
INLINE_LINK = re.compile(
    r"(!?)\[((?:[^\[\]]|\[[^\]]*\])*)\]\(\s*(<[^>]*>|[^)\s]*)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"
)
REFERENCE_DEFINITION = re.compile(r"^ {0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s+.*)?$")
AUTOLINK = re.compile(r"<([A-Za-z][A-Za-z0-9+.-]*:[^\s<>]*)>")
HREF = re.compile(r"""\bhref\s*=\s*["']([^"']*)["']""")
SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")
LINE_ANCHOR = re.compile(r"^L\d+(-L\d+)?$")
_INLINE_LINK_TEXT = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_EMPHASIS_UNDERSCORE = re.compile(r"(?<!\w)_+(?=\S)|(?<=\S)_+(?!\w)")


@dataclass(frozen=True)
class Fence:
    info: str
    lines: tuple[str, ...]
    line: int


@dataclass(frozen=True)
class Link:
    target: str
    line: int
    image: bool = False
    alt: str = ""


def _opens(match: re.Match[str] | None) -> bool:
    """A backtick fence's info string can't hold a backtick, or it is an inline code span."""
    return bool(match) and not (match.group(1)[0] == "`" and "`" in match.group(2))  # type: ignore[union-attr]


def _closes(match: re.Match[str] | None, opener: re.Match[str]) -> bool:
    return bool(
        match
        and match.group(1)[0] == opener.group(1)[0]
        and len(match.group(1)) >= len(opener.group(1))
        and not match.group(2).strip()
    )


def _scan(text: str) -> Iterator[tuple[int, str, bool]]:
    """Each line with its number and whether it is inside a fenced code block (the fence lines
    themselves count as inside)."""
    opener: re.Match[str] | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        match = FENCE.match(line)
        if opener is None:
            if _opens(match):
                opener = match
            yield number, line, opener is not None
        else:
            yield number, line, True
            if _closes(match, opener):
                opener = None


def fences(text: str) -> list[Fence]:
    """Every fenced code block, with its info string (`text`, `console`, `mermaid`)."""
    found: list[Fence] = []
    opener: re.Match[str] | None = None
    start = 0
    body: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        match = FENCE.match(line)
        if opener is None:
            if _opens(match):
                opener, start, body = match, number, []
        elif _closes(match, opener):
            found.append(Fence(opener.group(2).strip(), tuple(body), start))
            opener = None
        else:
            body.append(line)
    if opener is not None:
        found.append(Fence(opener.group(2).strip(), tuple(body), start))
    return found


def _blank_code_spans(line: str) -> str:
    return CODE_SPAN.sub(lambda match: " " * len(match.group(0)), line)


def prose(text: str) -> Iterator[tuple[int, str]]:
    """The lines outside fenced code, with inline code spans blanked."""
    for number, line, inside in _scan(text):
        if not inside:
            yield number, _blank_code_spans(line)


def headings(text: str) -> list[str]:
    """The ATX headings outside fenced code, with their code spans kept (a slug needs them)."""
    found = []
    for _, line, inside in _scan(text):
        match = None if inside else HEADING.match(line)
        if match and match.group(2).strip():
            found.append(match.group(2).strip())
    return found


def slug(heading: str) -> str:
    """The anchor GitHub gives a heading, before any repeat suffix."""
    text = _INLINE_LINK_TEXT.sub(r"\1", heading)
    text = text.replace("`", "").replace("*", "")
    text = _EMPHASIS_UNDERSCORE.sub("", text).lower()
    kept = (
        char
        for char in text
        if char in " -"
        or unicodedata.category(char)[0] in "LMN"
        or unicodedata.category(char) == "Pc"
    )
    return "".join(kept).replace(" ", "-")


def anchors(text: str) -> set[str]:
    """Every anchor a page offers. A repeated heading gets `-1`, `-2` in document order."""
    seen: dict[str, int] = {}
    found: set[str] = set()
    for heading in headings(text):
        base = slug(heading)
        candidate = base
        while candidate in found:
            seen[base] = seen.get(base, 0) + 1
            candidate = f"{base}-{seen[base]}"
        found.add(candidate)
    return found


def links(text: str, *, html: bool = False) -> list[Link]:
    """Inline links and images, reference definitions and autolinks; with `html`, `href`s too."""
    found: list[Link] = []
    for number, line in prose(text):
        for match in INLINE_LINK.finditer(line):
            target = match.group(3).strip("<>")
            found.append(Link(target, number, image=bool(match.group(1)), alt=match.group(2)))
        definition = REFERENCE_DEFINITION.match(line)
        if definition:
            found.append(Link(definition.group(1), number))
        found += [Link(m.group(1), number) for m in AUTOLINK.finditer(line)]
        if html:
            found += [Link(m.group(1), number) for m in HREF.finditer(line)]
    return found


def _target_problem(root: Path, page: Path, link: Link) -> str | None:
    """What is wrong with one link, or None."""
    target = link.target
    scheme = SCHEME.match(target)
    if scheme:
        if scheme.group(1).lower() != "https":
            return "a link that isn't https"
        return None if urlsplit(target).netloc else "an https link with no host"
    path_part, _, fragment = target.partition("#")
    fragment = unquote(fragment)
    if path_part.startswith("/"):
        resolved = (root / unquote(path_part).lstrip("/")).resolve()
    else:
        resolved = (page.parent / unquote(path_part)).resolve() if path_part else page.resolve()
    if not resolved.is_relative_to(root.resolve()):
        return "a link that leaves the repository"
    if not resolved.exists():
        return "a link to a file that doesn't exist"
    if not fragment:
        return None
    if resolved.suffix == ".md":
        text = resolved.read_text(encoding="utf-8")
        return None if fragment in anchors(text) else "a link to a heading that doesn't exist"
    if resolved.is_file() and LINE_ANCHOR.match(fragment):
        return None
    return "a fragment on something that isn't a Markdown page or a line number"


def link_problems(root: Path, files: Iterable[Path]) -> list[str]:
    """Every broken link, image or scheme in `files`, one line each: `path:line: what`."""
    problems = []
    for page in files:
        text = page.read_text(encoding="utf-8")
        html = page == root / "README.md"
        for link in links(text, html=html):
            where = f"{page.relative_to(root)}:{link.line}"
            if link.image and not link.alt.strip():
                problems.append(f"{where}: an image with no alt text")
            problem = _target_problem(root, page, link)
            if problem:
                problems.append(f"{where}: {problem}")
    return problems


def unreached(manual: Path, index: Path) -> list[Path]:
    """The pages under `manual` that no chain of relative links from `index` reaches."""
    base = manual.resolve()
    seen = {index.resolve()}
    queue = [index]
    while queue:
        page = queue.pop()
        for link in links(page.read_text(encoding="utf-8")):
            path_part = link.target.partition("#")[0]
            if not path_part or SCHEME.match(link.target):
                continue
            target = (page.parent / unquote(path_part)).resolve()
            if (
                target.suffix == ".md"
                and target.is_file()
                and target.is_relative_to(base)
                and target not in seen
            ):
                seen.add(target)
                queue.append(target)
    return sorted(page for page in manual.rglob("*.md") if page.resolve() not in seen)

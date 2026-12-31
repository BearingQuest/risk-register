"""Text helpers the two generators share.

Output is plain Markdown: no HTML tags. A `<` outside a code span would start one, so it is
written as an entity there, and a `*` as an escape.
"""

import inspect
import re

_CODE_SPAN = re.compile(r"(`[^`]*`)")


def escape(text: str) -> str:
    """Escape what Markdown would read as markup, leaving code spans as they are."""
    parts = _CODE_SPAN.split(text)
    return "".join(
        part if index % 2 else part.replace("<", "&lt;").replace("*", "\\*")
        for index, part in enumerate(parts)
    )


def cell(text: str) -> str:
    """Text for a table cell: escaped, on one line, with no bare pipe."""
    return escape(" ".join(text.split())).replace("|", "\\|")


def paragraphs(text: str) -> list[str]:
    """A help text as paragraphs, each on one line, so the output does not depend on wrapping."""
    blocks = inspect.cleandoc(text).split("\n\n")
    return [escape(" ".join(block.split())) for block in blocks if block.strip()]

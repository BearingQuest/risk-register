"""The owning roles `brg init` offers, the starting approvers and the CODEOWNERS text (R3, OQ10).

Pure: names and text in, text out. Nothing here reads a file, checks that a role or a user is
valid (the schema does), or knows what a GitHub team is beyond the shape of its name.
"""

import re
from collections.abc import Sequence

from bearing_register.errors import InputError

# The eight owning roles of the Lantern Bay sample (R88) and its governance role: slug, label.
SAMPLE_ROLES: tuple[tuple[str, str], ...] = (
    ("security", "Security"),
    ("it-operations", "IT Operations"),
    ("platform-engineering", "Platform Engineering"),
    ("product-ai", "Product/AI"),
    ("finance", "Finance"),
    ("legal-and-compliance", "Legal & Compliance"),
    ("hr", "HR"),
    ("facilities", "Facilities"),
    ("risk-committee", "Risk Committee"),
)

OWNING_ROLE = "owning-role"

# `user` or `org/team-slug`, as GitHub writes them after the @ in a CODEOWNERS line.
_OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:/[A-Za-z0-9][A-Za-z0-9._-]*)?")

# What a change to which the governance role approves (R98) and the folder that holds the workflow.
GOVERNED_PATHS = ("/bearing.yaml", "/roles.yaml", "/appetite.yaml", "/.github/")


def starting_approvals(governance: str) -> dict[str, tuple[str, ...]]:
    """Who approves each tier at the start: the owning role for Low and Medium, the governance
    role for High and Critical, so an owner can't accept a Critical risk alone."""
    return {
        "low": (OWNING_ROLE,),
        "medium": (OWNING_ROLE,),
        "high": (governance,),
        "critical": (governance,),
    }


def split_names(text: str) -> tuple[str, ...]:
    """The names in a comma- or space-separated answer, in order, each once."""
    seen: dict[str, None] = {}
    for name in re.split(r"[\s,]+", text):
        if name:
            seen.setdefault(name)
    return tuple(seen)


def codeowners(owners: Sequence[str]) -> str:
    """The CODEOWNERS file: the governed paths, each owned by `owners` (user names or org/team)."""
    if not owners or any(_OWNER.fullmatch(owner) is None for owner in owners):
        raise InputError("a code owner is a GitHub username or an org/team name")
    names = " ".join(f"@{owner}" for owner in owners)
    lines = [
        "# Written by `brg init` from roles.yaml.",
        "# These paths are the governance role's to review (R98). A code owner is only asked for a",
        "# review until the branch ruleset turns on 'Require review from Code Owners'.",
        *(f"{path} {names}" for path in GOVERNED_PATHS),
    ]
    return "\n".join(lines) + "\n"

"""The text files `brg init` writes that are not register config: the workflow, CODEOWNERS and the
pull request template.

They are not models, so `emit` doesn't apply. Each is fixed template text plus values that were
checked first, and `Rendered` is its holder: `registerfs` writes nothing else for these files, the
same guardrail `Emitted` is for config. Only the `render_*` functions here make one.

The workflow takes two values, the brg version and the default branch name. The branch is checked
against the same pattern as `default_branch` (git.py's ref rule) and written in double quotes; the
version must be three whole numbers, optionally followed by a, b or rc and a number. Nothing else
is ever put into the template.
"""

import re
from typing import final

from pydantic_core import PydanticCustomError

from bearing_register.core.roles import codeowners
from bearing_register.data import read_data_file
from bearing_register.errors import InputError
from bearing_register.schema.config import RolesConfig, parse_branch

WORKFLOW_TEMPLATE = "templates/bearing.yml"
PULL_REQUEST_TEMPLATE = "templates/pull_request_template.md"
VERSION_MARK = "@@BRG_VERSION@@"
BRANCH_MARK = "@@DEFAULT_BRANCH@@"

# X.Y.Z, or X.Y.Z followed by a, b or rc and a number: ASCII digits only. The release workflows' tag
# patterns are tested against this one.
VERSION_PATTERN = r"[0-9]+\.[0-9]+\.[0-9]+(?:(?:a|b|rc)[0-9]+)?"
_VERSION = re.compile(VERSION_PATTERN)

# Held by this module alone: only a `render_*` function can make a `Rendered`.
_RENDER_TOKEN = object()


@final
class Rendered:
    """The text of a file `brg init` writes, as a `render_*` function made it.

    A guardrail, not a guarantee, as `Emitted` is: the constructor wants a module-private token,
    the object can't be changed, the writers' parameters are typed `Rendered`, and an architecture
    test keeps the token and the class out of every other module.
    """

    __slots__ = ("_text",)
    _text: str

    def __init__(self, text: str, token: object) -> None:
        if token is not _RENDER_TOKEN:
            raise TypeError("only a render function makes a Rendered")
        object.__setattr__(self, "_text", text)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("a Rendered can't be changed")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("a Rendered can't be changed")

    @property
    def content(self) -> bytes:
        return self._text.encode("utf-8")

    def __repr__(self) -> str:
        return f"Rendered({len(self._text)} characters)"


def _template(name: str) -> str:
    return read_data_file(name).decode("utf-8")


def render_workflow(version: str, branch: str) -> Rendered:
    """`.github/workflows/bearing.yml` for brg `version` and the default `branch`."""
    if _VERSION.fullmatch(version) is None:
        raise InputError(
            "the brg version is not X.Y.Z or X.Y.Z followed by a, b or rc and a number, "
            "so it can't be pinned"
        )
    try:
        parse_branch(branch)
    except PydanticCustomError:
        raise InputError("the default branch is not a branch name brg can write") from None
    template = _template(WORKFLOW_TEMPLATE)
    if template.count(VERSION_MARK) != 1 or template.count(BRANCH_MARK) != 1:
        raise InputError("the workflow template does not have its two marks")
    text = template.replace(VERSION_MARK, version).replace(BRANCH_MARK, branch)
    if "@@" in text:
        raise InputError("the workflow template has a mark brg does not fill")
    return Rendered(text, _RENDER_TOKEN)


def render_pull_request_template() -> Rendered:
    """`.github/pull_request_template.md`: fixed text."""
    return Rendered(_template(PULL_REQUEST_TEMPLATE), _RENDER_TOKEN)


def render_codeowners(roles: RolesConfig) -> Rendered:
    """`.github/CODEOWNERS`: the governed paths, owned by the governance role's team if it has
    one (a team only requests reviews), otherwise by its members."""
    entry = roles.roles[roles.governance]
    owners = (entry.team,) if entry.team else entry.members
    return Rendered(codeowners(owners), _RENDER_TOKEN)

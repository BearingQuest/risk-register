"""The three config files at the register root: bearing.yaml, roles.yaml and appetite.yaml.

Same rules as a record (R7): no unknown fields, no edits, no type coercion, every field
described, and fixed error sentences that never repeat a value. Field names are fixed here
and can't change once released; a name the PRD doesn't give is marked `proposal: name` in the
field reference, and a type or bound it doesn't give `proposal: type`.

`bearing.yaml` is read first. Its adopter categories reach `CategoryId` through the
validation context (`taxonomy.CATEGORY_IDS`), so a record or an appetite entry can use them.
"""

import re
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import (
    AfterValidator,
    BeforeValidator,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from bearing_register.core.scales import check_edges
from bearing_register.errors import ScaleError
from bearing_register.schema.common import (
    MAX_ITEMS,
    Bool,
    CsfId,
    Items,
    NonEmptyItems,
    PositiveDecimalText,
    RecordModel,
    Role,
    Text,
    Title,
    TypeInfo,
    enum_parser,
    optional,
    parse_decimal,
    parse_role,
    require_unambiguous_text,
    required,
)
from bearing_register.schema.taxonomy import (
    Category,
    CategoryId,
    CategorySlug,
    category_ids,
    load_taxonomy,
)

MAX_BRANCH = 255
MAX_USER = 39
MAX_TEAM_SLUG = 100
MAX_HOSTNAME = 253
MAX_GLOB = 255
MAX_LABEL = 63
RESERVED_APPROVERS = ("owning-role", "owning-executive")
SIMILARITY_MIN = Decimal("0.50")
SIMILARITY_MAX = Decimal("1.00")
DEFAULT_SIMILARITY = Decimal("0.85")

_BRANCH_CHARS = re.compile(r"[A-Za-z0-9._/-]+")
_GITHUB_USER = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
_TEAM_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?")


class Mode(StrEnum):
    LIVE = "live"
    DEMO = "demo"


class EvidenceAction(StrEnum):
    WARN = "warn"
    FAIL = "fail"


ModeField = Annotated[Mode, enum_parser(Mode), TypeInfo("mode", "live | demo")]
EvidenceActionField = Annotated[
    EvidenceAction, enum_parser(EvidenceAction), TypeInfo("action", "warn | fail")
]


def parse_branch(value: object) -> str:
    """A branch name inside a safe subset of `git check-ref-format` (see the field bound)."""
    text = require_unambiguous_text(value)
    parts = text.split("/")
    if (
        len(text) > MAX_BRANCH
        or _BRANCH_CHARS.fullmatch(text) is None
        or text[0] in "-/"
        or ".." in text
        or "//" in text
        or text[-1] in "/."
        or any(part.startswith(".") or part.endswith(".lock") for part in parts)
    ):
        raise PydanticCustomError(
            "bad_branch",
            "write a branch name such as main or release/2026.1: letters, digits, dots, "
            "underscores, hyphens and slashes, with git's limits on dots and slashes",
        )
    return text


BranchName = Annotated[
    str,
    BeforeValidator(parse_branch),
    TypeInfo(
        "branch name",
        f"up to {MAX_BRANCH} characters; letters, digits, . _ - /; not starting with - or /; "
        "no `..` or `//`; not ending in `/`, `.` or `.lock`; no part starting with `.`",
    ),
]


def parse_similarity(value: object) -> Decimal:
    number = parse_decimal(value)
    if not SIMILARITY_MIN <= number <= SIMILARITY_MAX:
        raise PydanticCustomError("bad_threshold", "write a number from 0.50 to 1.00")
    return number


Similarity = Annotated[
    Decimal, BeforeValidator(parse_similarity), TypeInfo("decimal", "0.50 to 1.00")
]


def parse_hostname(value: object) -> str:
    text = require_unambiguous_text(value)
    labels = text.split(".")
    if (
        len(text) > MAX_HOSTNAME
        or len(labels) < 2
        or any(len(label) > MAX_LABEL or _HOST_LABEL.fullmatch(label) is None for label in labels)
        or labels[-1].isdigit()
    ):
        raise PydanticCustomError(
            "bad_hostname",
            "write a lowercase host name such as example.com, "
            "with no scheme, port, path or wildcard",
        )
    return text


Hostname = Annotated[
    str,
    BeforeValidator(parse_hostname),
    TypeInfo("host name", "lowercase, at least two labels; no scheme, port, path or wildcard"),
]


def parse_glob(value: object) -> str:
    """A path pattern relative to the repository root: written with `/`, no `..`, no leading or
    trailing `/`, no backslash, nothing unprintable."""
    text = require_unambiguous_text(value)
    if (
        not text
        or len(text) > MAX_GLOB
        or not text.isprintable()
        or "\\" in text
        or text[0] == "/"
        or text[-1] == "/"
        or ".." in text.split("/")
    ):
        raise PydanticCustomError(
            "bad_glob",
            "write a path pattern from the repository root, such as docs/** or *.png, "
            "with / between folders, no leading or trailing / and no `..`",
        )
    return text


Glob = Annotated[
    str,
    BeforeValidator(parse_glob),
    TypeInfo(
        "path pattern",
        f"up to {MAX_GLOB} characters, from the repository root; * and ? stay in one folder, "
        "** crosses folders; no `..`, backslash, or leading or trailing /",
    ),
]


def parse_github_user(value: object) -> str:
    text = require_unambiguous_text(value)
    if len(text) > MAX_USER or _GITHUB_USER.fullmatch(text) is None:
        raise PydanticCustomError(
            "bad_user",
            "write a GitHub username: up to {maximum} letters, digits and single hyphens, "
            "with no hyphen at either end",
            {"maximum": MAX_USER},
        )
    return text


GitHubUser = Annotated[
    str,
    BeforeValidator(parse_github_user),
    TypeInfo("GitHub username", f"1 to {MAX_USER}; letters, digits, single hyphens inside"),
]


def parse_team(value: object) -> str:
    text = require_unambiguous_text(value)
    org, slash, slug = text.partition("/")
    if (
        not slash
        or len(org) > MAX_USER
        or _GITHUB_USER.fullmatch(org) is None
        or len(slug) > MAX_TEAM_SLUG
        or _TEAM_SLUG.fullmatch(slug) is None
    ):
        raise PydanticCustomError("bad_team", "write a team as org/team-slug")
    return text


Team = Annotated[
    str,
    BeforeValidator(parse_team),
    TypeInfo("team", "org/team-slug; used only to request reviews"),
]


def _not_reserved(value: str) -> str:
    if value in RESERVED_APPROVERS:
        raise PydanticCustomError("reserved_role", "this name is reserved for approval rules")
    return value


# A role that roles.yaml may define: any Role except the two names an approval list reserves.
DefinedRole = Annotated[Role, AfterValidator(_not_reserved)]

Approver = Annotated[
    str,
    BeforeValidator(parse_role),
    TypeInfo("approver", "a role, or owning-role or owning-executive"),
]

type Keyed[K, V] = Annotated[dict[K, V], Field(max_length=MAX_ITEMS)]


def _at_least_one_entry(value: dict[Any, Any]) -> dict[Any, Any]:
    if not value:
        raise PydanticCustomError("empty_list", "write at least one entry, or leave this field out")
    return value


type NonEmptyKeyed[K, V] = Annotated[
    dict[K, V], Field(max_length=MAX_ITEMS), AfterValidator(_at_least_one_entry)
]


# -- bearing.yaml ----------------------------------------------------------------------------


class CategoryRename(RecordModel):
    id: CategorySlug = required("The shipped category to rename. Its id never changes.")
    name: Title = required("The name this register shows for the category.")


class AdopterCategory(RecordModel):
    id: CategorySlug = required("The id of a new category; it must not be a shipped id.")
    name: Title = required("The category's display name.")
    covers: Text = required("What the category covers, in a few words.")
    csf_anchors: Items[CsfId] | None = optional("NIST CSF 2.0 category IDs the category maps to.")


class CategoryChanges(RecordModel):
    rename: Items[CategoryRename] | None = optional(
        "Shipped categories this register shows under another name.", proposal_name=True
    )
    add: Items[AdopterCategory] | None = optional(
        "Categories this register adds to the shipped ones.", proposal_name=True
    )

    @model_validator(mode="after")
    def _no_clash(self) -> Self:
        shipped = category_ids()
        renamed = [item.id for item in self.rename or ()]
        added = [item.id for item in self.add or ()]
        if (
            any(item not in shipped for item in renamed)
            or len(set(renamed)) != len(renamed)
            or any(item in shipped for item in added)
            or len(set(added)) != len(added)
        ):
            raise PydanticCustomError(
                "category_clash",
                "a renamed id must be a shipped category, and an added id must be new; "
                "no id may repeat",
            )
        return self


class EvidenceDomains(RecordModel):
    allow: NonEmptyItems[Hostname] = required(
        "Host names an evidence link may point to (R68).", proposal_name=True, proposal_type=True
    )
    action: EvidenceActionField = required(
        "What lint does with a link to any other host.", proposal_name=True
    )


class BearingConfig(RecordModel):
    mode: ModeField = required("Whether this register is live or a demo (R3, R5, R51).")
    default_branch: BranchName | None = optional(
        "The default branch's name, used only when neither the --default-branch flag nor the "
        "remote's HEAD gives one.",
        proposal_name=True,
        proposal_type=True,
    )
    categories: CategoryChanges | None = optional(
        "Renames of shipped categories and categories this register adds.", proposal_name=True
    )
    title_similarity: Similarity | None = optional(
        "How alike two risk titles must be, from 0.50 to 1.00, before lint warns (R12). "
        "Left out means 0.85. Read from the default branch, so a change takes effect after it "
        "merges.",
        proposal_name=True,
        proposal_type=True,
    )
    evidence_domains: EvidenceDomains | None = optional(
        "Limits evidence links to listed hosts (R68). Left out means no limit. Read from the "
        "default branch, so a change takes effect after it merges.",
        proposal_name=True,
    )
    binary_allow: Items[Glob] | None = optional(
        "Paths from the repository root where a tracked binary file is allowed, such as "
        "docs/readme/** (R14). Left out means none is allowed. Read from the default branch, so "
        "a change takes effect after it merges.",
        proposal_name=True,
        proposal_type=True,
    )


# -- roles.yaml ------------------------------------------------------------------------------


class RoleEntry(RecordModel):
    members: NonEmptyItems[GitHubUser] = required("The GitHub usernames of the role's members.")
    team: Team | None = optional(
        "A GitHub team to request reviews from. Never used to decide who may approve.",
        proposal_type=True,
    )
    executive: DefinedRole | None = optional(
        "The role of the executive over this role.", proposal_type=True
    )


class Approvals(RecordModel):
    low: NonEmptyItems[Approver] = required("Who approves a Low risk.", proposal_name=True)
    medium: NonEmptyItems[Approver] = required("Who approves a Medium risk.", proposal_name=True)
    high: NonEmptyItems[Approver] = required("Who approves a High risk.", proposal_name=True)
    critical: NonEmptyItems[Approver] = required(
        "Who approves a Critical risk.", proposal_name=True
    )


def _unknown_role() -> PydanticCustomError:
    return PydanticCustomError("unknown_role", "a role named here isn't defined under roles")


class RolesConfig(RecordModel):
    roles: NonEmptyKeyed[DefinedRole, RoleEntry] = required(
        "The roles, each under its own name (R49)."
    )
    approvals: Approvals = required("The approvers for each risk tier (R49).", proposal_name=True)
    governance: DefinedRole = required(
        "The role whose approval a change to roles, appetite, scales or mode needs (R98).",
        proposal_name=True,
    )

    # The checks below read `info.data["roles"]`, which is absent when `roles` itself failed:
    # then there is nothing to compare with and the real error is already reported.

    @field_validator("roles")
    @classmethod
    def _executives_are_defined(cls, roles: dict[str, RoleEntry]) -> dict[str, RoleEntry]:
        if any(entry.executive and entry.executive not in roles for entry in roles.values()):
            raise _unknown_role()
        return roles

    @field_validator("approvals")
    @classmethod
    def _approvers_are_defined(cls, approvals: Approvals, info: ValidationInfo) -> Approvals:
        roles = info.data.get("roles")
        if roles is None:
            return approvals
        tiers = (approvals.low, approvals.medium, approvals.high, approvals.critical)
        named = {name for tier in tiers for name in tier if name not in RESERVED_APPROVERS}
        if not named <= set(roles):
            raise _unknown_role()
        return approvals

    @field_validator("governance")
    @classmethod
    def _governance_is_defined(cls, governance: str, info: ValidationInfo) -> str:
        roles = info.data.get("roles")
        if roles is not None and governance not in roles:
            raise _unknown_role()
        return governance


# -- appetite.yaml ---------------------------------------------------------------------------


class BandSet(RecordModel):
    medium_from: PositiveDecimalText = required(
        "The dollar loss where Medium starts (E1). Above 0.", proposal_name=True
    )
    high_from: PositiveDecimalText = required(
        "The dollar loss where High starts (E2). Above medium_from.", proposal_name=True
    )
    critical_from: PositiveDecimalText = required(
        "The dollar loss where Critical starts (E3). Above high_from.", proposal_name=True
    )
    objective: Text | None = optional("What the band set is meant to achieve.")
    tolerance: Text | None = optional("The tolerance or limit.", proposal_name=True)
    indicator: Text | None = optional("What is watched to see where the register stands.")
    escalation: Text | None = optional("Who is told when a limit is crossed.")
    response: Text | None = optional("What happens when a limit is crossed.")
    sample: Bool | None = optional(
        "true marks a sample band set shipped with Bearing. Left out means the adopter's own.",
        proposal_name=True,
    )

    @model_validator(mode="after")
    def _edges_increase(self) -> Self:
        try:
            check_edges(self.medium_from, self.high_from, self.critical_from)
        except ScaleError:
            raise PydanticCustomError(
                "band_order", "the edges must be above 0 and rise: medium, then high, then critical"
            ) from None
        return self


class AppetiteConfig(RecordModel):
    default: BandSet = required("The band set every category uses unless it has its own.")
    categories: Keyed[CategoryId, BandSet] | None = optional(
        "Band sets for single categories, keyed by category id. A category's set wins over the "
        "default.",
        proposal_name=True,
    )


# -- helpers for the loaded config -----------------------------------------------------------


def adopter_category_ids(config: BearingConfig | None) -> frozenset[str]:
    """The ids `bearing.yaml` adds. The shipped ids are always allowed on top of these."""
    if config is None or config.categories is None:
        return frozenset()
    return frozenset(item.id for item in config.categories.add or ())


def effective_categories(config: BearingConfig | None) -> tuple[Category, ...]:
    """The shipped categories (renames applied to the name), then the adopter's own."""
    categories = load_taxonomy()
    if config is None or config.categories is None:
        return categories
    names = {item.id: item.name for item in config.categories.rename or ()}
    result = [
        category.model_copy(update={"name": names[category.id]})
        if category.id in names
        else category
        for category in categories
    ]
    result.extend(
        Category(
            id=item.id,
            name=item.name,
            covers=item.covers,
            csf_anchors=item.csf_anchors or (),
        )
        for item in config.categories.add or ()
    )
    return tuple(result)

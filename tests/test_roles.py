"""core/roles.py: the role list, the starting approvers, name lists and the CODEOWNERS text."""

import pytest

from bearing_register.core.roles import (
    GOVERNED_PATHS,
    OWNING_ROLE,
    SAMPLE_ROLES,
    codeowners,
    split_names,
    starting_approvals,
)
from bearing_register.errors import InputError
from bearing_register.schema.common import parse_role
from bearing_register.schema.config import RESERVED_APPROVERS


def test_the_role_list_is_the_eight_sample_roles_and_the_risk_committee() -> None:
    assert [label for _, label in SAMPLE_ROLES] == [
        "Security",
        "IT Operations",
        "Platform Engineering",
        "Product/AI",
        "Finance",
        "Legal & Compliance",
        "HR",
        "Facilities",
        "Risk Committee",
    ]


def test_every_listed_role_is_a_valid_role_name_and_none_is_reserved_or_repeated() -> None:
    slugs = [slug for slug, _ in SAMPLE_ROLES]
    assert len(set(slugs)) == len(slugs)
    for slug in slugs:
        assert parse_role(slug) == slug
        assert slug not in RESERVED_APPROVERS


def test_low_and_medium_start_as_the_owning_role_and_high_and_critical_as_governance() -> None:
    assert OWNING_ROLE in RESERVED_APPROVERS
    assert starting_approvals("risk-committee") == {
        "low": ("owning-role",),
        "medium": ("owning-role",),
        "high": ("risk-committee",),
        "critical": ("risk-committee",),
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("alice", ("alice",)),
        ("alice, bob", ("alice", "bob")),
        ("alice bob,carol ,, dave", ("alice", "bob", "carol", "dave")),
        ("alice, alice, bob, alice", ("alice", "bob")),
        ("", ()),
        (" ,, ", ()),
    ],
)
def test_names_split_on_commas_and_spaces_in_order_each_once(
    text: str, expected: tuple[str, ...]
) -> None:
    assert split_names(text) == expected


def test_codeowners_gives_every_governed_path_the_same_owners() -> None:
    text = codeowners(["alice", "bob-b"])
    lines = text.splitlines()
    assert lines[-len(GOVERNED_PATHS) :] == [f"{path} @alice @bob-b" for path in GOVERNED_PATHS]
    assert GOVERNED_PATHS == ("/bearing.yaml", "/roles.yaml", "/appetite.yaml", "/.github/")
    assert text.endswith("\n")
    assert all(line.startswith("#") or line.startswith("/") for line in lines)


def test_codeowners_takes_a_team_written_as_org_slash_team() -> None:
    assert "/roles.yaml @acme/risk-team" in codeowners(["acme/risk-team"])


@pytest.mark.parametrize(
    "owner",
    [
        "",
        "@alice",
        "alice bob",
        "alice\n/other @x",
        "-alice",
        "alice-",
        "a/b/c",
        "a/",
        "/b",
        "ali ce",
    ],
)
def test_codeowners_refuses_an_owner_that_is_not_a_user_or_a_team(owner: str) -> None:
    with pytest.raises(InputError):
        codeowners([owner])


def test_codeowners_refuses_no_owners() -> None:
    with pytest.raises(InputError):
        codeowners([])

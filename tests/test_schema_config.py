"""The three config models: strict fields, the cross-checks, and adopter categories."""

from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from bearing_register.register import load_register
from bearing_register.schema.common import RecordModel, plain_tree
from bearing_register.schema.config import (
    AppetiteConfig,
    BandSet,
    BearingConfig,
    CategoryChanges,
    RoleEntry,
    RolesConfig,
    adopter_category_ids,
    effective_categories,
)
from bearing_register.schema.taxonomy import CATEGORY_IDS, CategoryId, load_taxonomy
from bearing_register.yamlio.loader import load_mapping

CONFIG = Path(__file__).parent / "fixtures" / "config"
MODELS: dict[str, type[BaseModel]] = {
    "bearing.yaml": BearingConfig,
    "roles.yaml": RolesConfig,
    "appetite.yaml": AppetiteConfig,
}

BEARING = "mode: live\n"
ROLES = """\
roles:
  engineering:
    members: ["alice-dev"]
approvals:
  low: [owning-role]
  medium: [owning-role]
  high: [owning-role]
  critical: [engineering]
governance: engineering
"""
BANDS = "medium_from: 100000\nhigh_from: 1000000\ncritical_from: 5000000\n"
APPETITE = "default:\n" + "".join(f"  {line}\n" for line in BANDS.splitlines())


def check(
    model: type[BaseModel], text: str, context: dict[str, object] | None = None
) -> list[tuple[str, tuple[int | str, ...], str]]:
    """Every error as (type, location, message); empty when the text is valid."""
    try:
        model.model_validate(plain_tree(load_mapping(text.encode())), context=context)
    except ValidationError as error:
        return [(d["type"], d["loc"], d["msg"]) for d in error.errors(include_url=False)]
    return []


def types(model: type[BaseModel], text: str, context: dict[str, object] | None = None) -> list[str]:
    return [found[0] for found in check(model, text, context)]


# -- the fixtures ----------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["minimal", "full"])
@pytest.mark.parametrize("name", list(MODELS))
def test_each_fixture_file_fits_its_model(kind: str, name: str) -> None:
    text = (CONFIG / kind / name).read_text(encoding="utf-8")
    context = {CATEGORY_IDS: frozenset({"physical-security"})}
    assert check(MODELS[name], text, context) == []


def unset(model: BaseModel, where: str = "") -> list[str]:
    found: list[str] = []
    for name in type(model).model_fields:
        value = getattr(model, name)
        path = f"{where}{name}"
        if value is None:
            found.append(path)
        elif isinstance(value, BaseModel):
            found.extend(unset(value, f"{path}."))
        elif isinstance(value, tuple) and value and isinstance(value[0], BaseModel):
            found.extend(unset(value[0], f"{path}[]."))
        elif (
            isinstance(value, dict) and value and isinstance(next(iter(value.values())), BaseModel)
        ):
            found.extend(unset(next(iter(value.values())), f"{path}.<key>."))
    return found


def test_the_full_set_uses_every_field_and_the_minimal_set_only_the_required_ones() -> None:
    full = load_register(CONFIG / "full")
    assert full.bearing is not None and full.roles is not None and full.appetite is not None
    for config in (full.bearing, full.roles, full.appetite):
        assert unset(config) == []

    minimal = load_register(CONFIG / "minimal")
    assert (
        minimal.bearing is not None and minimal.roles is not None and minimal.appetite is not None
    )
    assert unset(minimal.bearing) == [
        "default_branch",
        "categories",
        "title_similarity",
        "evidence_domains",
        "binary_allow",
    ]
    assert {path for path in unset(minimal.roles) if "." not in path} == set()
    assert {path for path in unset(minimal.appetite) if "." not in path} == {"categories"}


# -- unknown fields --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("model", "text"),
    [
        (BearingConfig, BEARING + "extra: 1\n"),
        (
            BearingConfig,
            BEARING + "evidence_domains:\n  allow: [example.org]\n  action: warn\n  x: 1\n",
        ),
        (BearingConfig, BEARING + "categories:\n  other: []\n"),
        (RolesConfig, ROLES + "extra: 1\n"),
        (RolesConfig, ROLES.replace('members: ["alice-dev"]', 'members: ["alice-dev"]\n    x: 1')),
        (RolesConfig, ROLES.replace("  low:", "  other: [engineering]\n  low:")),
        (AppetiteConfig, APPETITE + "extra: 1\n"),
        (AppetiteConfig, APPETITE + "  extra: 1\n"),
    ],
)
def test_an_unknown_field_is_refused_in_every_config_model(
    model: type[BaseModel], text: str
) -> None:
    assert "extra_forbidden" in types(model, text)


def test_every_config_model_forbids_extras_and_is_frozen() -> None:
    for model in (
        BearingConfig,
        RolesConfig,
        AppetiteConfig,
        BandSet,
        RoleEntry,
        CategoryChanges,
    ):
        assert issubclass(model, RecordModel)
        assert model.model_config["extra"] == "forbid"
        assert model.model_config["frozen"] is True
        assert model.model_config["strict"] is True


# -- bearing.yaml ----------------------------------------------------------------------------


def test_mode_is_required_and_is_live_or_demo() -> None:
    assert types(BearingConfig, "{}\n") == ["missing"]
    assert check(BearingConfig, "mode: demo\n") == []
    for bad in ("Live", "test", "''", "true"):
        assert types(BearingConfig, f"mode: {bad}\n") == ["bad_choice"], bad


BRANCH_OK = ["main", "master", "release/2026.1", "feature_x/y-z", "v1.0", "a", "x" * 255, "a.b/c"]
BRANCH_BAD = [
    "-main",
    "/main",
    "main/",
    "main.",
    "main.lock",
    "a/b.lock",
    "a..b",
    "a//b",
    ".hidden",
    "a/.hidden",
    "x" * 256,
    "has space",
    "tab\\there",
    "ref@{1}",
    "a~b",
    "a^b",
    "a:b",
    "a?b",
    "a*b",
    "a[b",
    "back\\\\slash",
    "naïve",
    "",
]


@pytest.mark.parametrize("name", BRANCH_OK)
def test_a_safe_branch_name_is_accepted(name: str) -> None:
    assert check(BearingConfig, f'{BEARING}default_branch: "{name}"\n') == []


@pytest.mark.parametrize("name", BRANCH_BAD)
def test_each_refused_branch_name_gives_one_fixed_error(name: str) -> None:
    found = check(BearingConfig, f'{BEARING}default_branch: "{name}"\n')
    assert [item[0] for item in found] in (["bad_branch"], ["too_short"])
    assert all(name not in item[2] for item in found if name)


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("0.50", True),
        ("0.85", True),
        ("1", True),
        ("1.00", True),
        ("0.499999", False),
        ("1.000001", False),
        ("0", False),
        ("2", False),
        ("abc", False),
        ("-0.9", False),
        ("0,85", False),
        ("85%", False),
    ],
)
def test_the_similarity_threshold_is_bounded(value: str, ok: bool) -> None:
    found = types(BearingConfig, f'{BEARING}title_similarity: "{value}"\n')
    assert (found == []) is ok
    if not ok:
        assert found[0] in ("bad_threshold", "bad_decimal")


def test_the_similarity_threshold_is_a_decimal_not_a_float() -> None:
    config = BearingConfig.model_validate({"mode": "live", "title_similarity": "0.85"})
    assert config.title_similarity == Decimal("0.85")
    assert isinstance(config.title_similarity, Decimal)


@pytest.mark.parametrize("host", ["example.com", "docs.example.org", "a-b.c1.io", "x.y"])
def test_an_exact_lowercase_host_is_accepted(host: str) -> None:
    assert (
        check(BearingConfig, f"{BEARING}evidence_domains:\n  allow: [{host}]\n  action: fail\n")
        == []
    )


@pytest.mark.parametrize(
    "host",
    [
        "Example.com",
        "https://example.com",
        "example.com:443",
        "example.com/path",
        "*.example.com",
        "localhost",
        "-a.example.com",
        "a-.example.com",
        "a..com",
        "example.com.",
        "10.0.0.1",
        "exa mple.com",
        "a" * 64 + ".com",
        ("a" * 60 + ".") * 5 + "com",
    ],
)
def test_a_host_with_a_scheme_port_path_or_wildcard_is_refused(host: str) -> None:
    text = f'{BEARING}evidence_domains:\n  allow: ["{host}"]\n  action: fail\n'
    assert types(BearingConfig, text) == ["bad_hostname"]


def test_evidence_domains_need_a_host_and_a_known_action() -> None:
    assert types(BearingConfig, f"{BEARING}evidence_domains:\n  allow: []\n  action: warn\n") == [
        "empty_list"
    ]
    assert types(BearingConfig, f"{BEARING}evidence_domains:\n  allow: [example.org]\n") == [
        "missing"
    ]
    assert types(
        BearingConfig, f"{BEARING}evidence_domains:\n  allow: [example.org]\n  action: block\n"
    ) == ["bad_choice"]


# -- binary_allow ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "pattern", ["docs/**", "*.png", "docs/readme/*.png", "**/*.ico", "a?.bin", "x" * 255, "docs"]
)
def test_a_path_pattern_from_the_repository_root_is_accepted(pattern: str) -> None:
    assert check(BearingConfig, f'{BEARING}binary_allow: ["{pattern}"]\n') == []


@pytest.mark.parametrize(
    "pattern",
    [
        "",
        "/docs/**",
        "docs/",
        "../secrets/*",
        "docs/../x",
        "docs\\\\logo.png",
        "a\\u0007b",
        "x" * 256,
    ],
)
def test_a_pattern_that_is_absolute_climbs_out_or_is_not_plain_text_is_refused(
    pattern: str,
) -> None:
    text = f'{BEARING}binary_allow: ["{pattern}"]\n'
    assert types(BearingConfig, text) == ["bad_glob"]


def test_binary_allow_is_a_list_of_text_and_a_bare_star_must_be_quoted() -> None:
    assert types(BearingConfig, f"{BEARING}binary_allow: docs/**\n") != []
    assert types(BearingConfig, f"{BEARING}binary_allow: [3]\n") != []
    assert check(BearingConfig, f"{BEARING}binary_allow: []\n") == []


def test_a_bad_pattern_is_a_fixed_e005_sentence_that_never_repeats_the_pattern(
    tmp_path: Path,
) -> None:
    (tmp_path / "bearing.yaml").write_text(
        f'{BEARING}binary_allow: ["../hunter2-do-not-echo"]\n', encoding="utf-8"
    )
    problems = load_register(tmp_path).problems
    assert [(p.code, p.field) for p in problems] == [("BRG-E005", "binary_allow[0]")]
    assert "hunter2" not in problems[0].message
    assert "repository" in problems[0].message


# -- adopter categories ----------------------------------------------------------------------

SHIPPED = load_taxonomy()[0].id


def cat(body: str) -> str:
    return BEARING + "categories:\n" + "".join(f"  {line}\n" for line in body.splitlines())


NEW = '- id: physical-security\n  name: "Physical security"\n  covers: "sites"\n'


def test_adopter_categories_can_rename_shipped_ones_and_add_new_ones() -> None:
    added = NEW.replace("\n", "\n  ")
    text = cat(f'rename:\n  - id: {SHIPPED}\n    name: "Renamed"\nadd:\n  {added}')
    assert check(BearingConfig, text.rstrip() + "\n") == []


@pytest.mark.parametrize(
    "body",
    [
        f'add:\n  - id: {SHIPPED}\n    name: "x"\n    covers: "y"\n',  # clashes with a shipped id
        'add:\n  - id: mine\n    name: "x"\n    covers: "y"\n'
        '  - id: mine\n    name: "x"\n    covers: "y"\n',
        'rename:\n  - id: not-a-shipped-id\n    name: "x"\n',
        f'rename:\n  - id: {SHIPPED}\n    name: "x"\n  - id: {SHIPPED}\n    name: "y"\n',
    ],
)
def test_a_category_that_clashes_or_renames_a_missing_id_is_one_clash_error(body: str) -> None:
    found = check(BearingConfig, cat(body))
    assert [(item[0], item[1]) for item in found] == [("category_clash", ("categories",))]
    assert "mine" not in found[0][2]


def test_a_malformed_category_is_a_plain_schema_error_not_a_clash() -> None:
    assert types(BearingConfig, cat('add:\n  - id: Bad_Id\n    name: "x"\n    covers: "y"\n')) == [
        "bad_category_id"
    ]
    assert types(BearingConfig, cat("add:\n  - id: mine\n    name: x\n")) == ["missing"]
    assert types(
        BearingConfig,
        cat('add:\n  - id: mine\n    name: "x"\n    covers: "y"\n    csf_anchors: [ZZ.ZZ]\n'),
    ) == ["bad_csf_id"]


def test_effective_categories_apply_renames_to_the_name_and_never_the_id() -> None:
    added = "".join(f"  {line}\n" for line in NEW.splitlines())
    body = f'rename:\n  - id: {SHIPPED}\n    name: "Renamed"\nadd:\n{added}'
    config = BearingConfig.model_validate(plain_tree(load_mapping(cat(body).encode())))
    shipped = load_taxonomy()
    result = effective_categories(config)
    assert [item.id for item in result] == [*(item.id for item in shipped), "physical-security"]
    assert result[0].name == "Renamed"
    assert result[0].covers == shipped[0].covers
    assert result[1:-1] == shipped[1:]
    assert result[-1].csf_anchors == ()
    assert adopter_category_ids(config) == frozenset({"physical-security"})


def test_with_no_config_only_the_shipped_categories_exist() -> None:
    assert effective_categories(None) == load_taxonomy()
    assert adopter_category_ids(None) == frozenset()
    assert adopter_category_ids(BearingConfig.model_validate({"mode": "live"})) == frozenset()
    assert effective_categories(BearingConfig.model_validate({"mode": "live"})) == load_taxonomy()


# -- CategoryId and the validation context -----------------------------------------------------


class Holder(RecordModel):
    category: CategoryId


@pytest.mark.parametrize(
    "context", [None, {}, {CATEGORY_IDS: "mine"}, {CATEGORY_IDS: ["mine"]}, "x"]
)
def test_without_a_usable_context_only_shipped_ids_are_allowed(context: object) -> None:
    assert Holder.model_validate({"category": SHIPPED}, context=context).category == SHIPPED
    with pytest.raises(ValidationError) as caught:
        Holder.model_validate({"category": "mine"}, context=context)
    assert caught.value.errors()[0]["type"] == "bad_category"


def test_a_context_adds_the_adopter_ids_to_the_shipped_ones() -> None:
    context = {CATEGORY_IDS: frozenset({"mine"})}
    assert Holder.model_validate({"category": "mine"}, context=context).category == "mine"
    assert Holder.model_validate({"category": SHIPPED}, context=context).category == SHIPPED
    with pytest.raises(ValidationError):
        Holder.model_validate({"category": "other"}, context=context)


# -- roles.yaml ------------------------------------------------------------------------------

USER_OK = ["a", "A", "alice", "alice-dev", "a-b-c", "x1", "1x", "x" * 39, "UPPER-lower-9"]
USER_BAD = [
    "-alice",
    "alice-",
    "a--b",
    "-",
    "",
    "x" * 40,
    "al_ice",
    "al ice",
    "alice!",
    "ali.ce",
    "@alice",
    "alicé",
]


def roles_with(members: str) -> str:
    return ROLES.replace('["alice-dev"]', members)


@pytest.mark.parametrize("name", USER_OK)
def test_a_github_username_is_accepted(name: str) -> None:
    assert check(RolesConfig, roles_with(f'["{name}"]')) == []


@pytest.mark.parametrize("name", USER_BAD)
def test_a_github_username_with_a_bad_hyphen_or_character_is_refused(name: str) -> None:
    found = check(RolesConfig, roles_with(f'["{name}"]'))
    assert [item[0] for item in found] in (["bad_user"], ["too_short"])


def test_members_need_at_least_one_user() -> None:
    assert types(RolesConfig, roles_with("[]")) == ["empty_list"]
    assert types(RolesConfig, roles_with("[true]")) == ["ambiguous_plain"]


@pytest.mark.parametrize("team", ["example-org/engineering", "a/b", "org1/team-2", "x" * 39 + "/y"])
def test_a_team_is_org_slash_slug(team: str) -> None:
    text = ROLES.replace('["alice-dev"]', f'["alice-dev"]\n    team: "{team}"')
    assert check(RolesConfig, text) == []


@pytest.mark.parametrize(
    "team",
    [
        "engineering",
        "/engineering",
        "org/",
        "org/Team",
        "-org/team",
        "org/te am",
        "a/b/c",
        "o_g/team",
    ],
)
def test_a_malformed_team_is_refused(team: str) -> None:
    text = ROLES.replace('["alice-dev"]', f'["alice-dev"]\n    team: "{team}"')
    assert types(RolesConfig, text) == ["bad_team"]


@pytest.mark.parametrize("name", ["owning-role", "owning-executive"])
def test_a_role_cannot_be_named_with_a_reserved_approver_token(name: str) -> None:
    text = ROLES.replace("roles:\n", f'roles:\n  {name}:\n    members: ["bob"]\n')
    found = check(RolesConfig, text)
    assert [(item[0], item[1][-1]) for item in found] == [("reserved_role", "[key]")]
    assert check(RolesConfig, ROLES) == []


def test_a_role_key_must_be_a_role_name() -> None:
    text = (
        ROLES.replace("  engineering:\n", '  "Bad Name":\n')
        .replace("critical: [engineering]", "critical: [owning-role]")
        .replace("governance: engineering", "governance: owning-role")
    )
    assert "bad_role" in types(RolesConfig, text)


def test_the_reserved_tokens_are_valid_approvers_and_nothing_else_is_special() -> None:
    text = ROLES.replace("low: [owning-role]", "low: [owning-role, owning-executive, engineering]")
    assert check(RolesConfig, text) == []


@pytest.mark.parametrize(
    ("old", "new", "where"),
    [
        ("low: [owning-role]", "low: [ghost]", ("approvals",)),
        ("critical: [engineering]", "critical: [engineering, ghost]", ("approvals",)),
        ("governance: engineering", "governance: ghost", ("governance",)),
        ('["alice-dev"]', '["alice-dev"]\n    executive: ghost', ("roles",)),
    ],
)
def test_a_role_named_but_not_defined_fails_the_cross_check_with_a_fixed_message(
    old: str, new: str, where: tuple[str, ...]
) -> None:
    found = check(RolesConfig, ROLES.replace(old, new))
    assert [(item[0], item[1]) for item in found] == [("unknown_role", where)]
    assert found[0][2] == "a role named here isn't defined under roles"
    assert "ghost" not in found[0][2]


def test_the_four_tiers_and_the_governance_role_are_required() -> None:
    assert types(RolesConfig, ROLES.replace("governance: engineering\n", "")) == ["missing"]
    assert types(RolesConfig, ROLES.replace("  high: [owning-role]\n", "")) == ["missing"]
    assert types(RolesConfig, ROLES.replace("  low: [owning-role]", "  low: []")) == ["empty_list"]


def test_roles_must_not_be_empty() -> None:
    text = ROLES.replace('  engineering:\n    members: ["alice-dev"]\n', "").replace(
        "roles:\n", "roles: {}\n"
    )
    assert "empty_list" in types(RolesConfig, text)


# -- appetite.yaml ---------------------------------------------------------------------------


def appetite_edges(e1: str, e2: str, e3: str) -> str:
    return f"default:\n  medium_from: {e1}\n  high_from: {e2}\n  critical_from: {e3}\n"


def test_the_prds_sample_edges_are_valid() -> None:
    config = AppetiteConfig.model_validate(plain_tree(load_mapping(APPETITE.encode())))
    assert (config.default.medium_from, config.default.high_from, config.default.critical_from) == (
        Decimal(100000),
        Decimal(1000000),
        Decimal(5000000),
    )


@pytest.mark.parametrize(
    ("e1", "e2", "e3"),
    [
        ("100", "100", "200"),  # E1 = E2
        ("100", "200", "200"),  # E2 = E3
        ("200", "100", "300"),
        ("300", "200", "100"),
        ("100", "300", "200"),
        ("0", "100", "200"),  # E1 must be above zero
        ("100", "100", "100"),
    ],
)
def test_edges_that_do_not_strictly_increase_are_refused(e1: str, e2: str, e3: str) -> None:
    found = check(AppetiteConfig, appetite_edges(e1, e2, e3))
    assert [(item[0], item[1]) for item in found] == [("band_order", ("default",))]


def test_an_edge_is_a_decimal_of_dollars_not_a_float_or_a_signed_number() -> None:
    config = AppetiteConfig.model_validate(
        plain_tree(load_mapping(appetite_edges("0.5", "1.25", "2.000001").encode()))
    )
    assert config.default.high_from == Decimal("1.25")
    for bad in ("-1", "1e6", "1,000", "$5", "abc"):
        assert "bad_decimal" in types(AppetiteConfig, appetite_edges(bad, "1000", "2000")), bad


def test_only_the_three_edges_are_required() -> None:
    assert types(AppetiteConfig, "default:\n  medium_from: 1\n  high_from: 2\n") == ["missing"]
    assert types(AppetiteConfig, "{}\n") == ["missing"]


def test_sample_marks_a_shipped_band_set_and_is_a_strict_bool() -> None:
    config = AppetiteConfig.model_validate(
        plain_tree(load_mapping((APPETITE + "  sample: true\n").encode()))
    )
    assert config.default.sample is True
    assert (
        AppetiteConfig.model_validate(plain_tree(load_mapping(APPETITE.encode()))).default.sample
        is None
    )
    for bad in ("yes", "True", "1", "tru"):
        assert types(AppetiteConfig, APPETITE + f"  sample: {bad}\n") == ["bad_bool"], bad


def test_a_category_entry_uses_the_context_for_adopter_ids() -> None:
    entry = f"categories:\n  mine:\n    {BANDS.replace(chr(10), chr(10) + '    ').rstrip()}\n"
    text = APPETITE + entry
    assert [(item[0], item[1][-1]) for item in check(AppetiteConfig, text)] == [
        ("bad_category", "[key]")
    ]
    assert check(AppetiteConfig, text, {CATEGORY_IDS: frozenset({"mine"})}) == []
    shipped = text.replace("mine", SHIPPED)
    assert check(AppetiteConfig, shipped) == []


def test_a_category_band_set_is_checked_like_the_default() -> None:
    bad = f"categories:\n  {SHIPPED}:\n    medium_from: 5\n    high_from: 4\n    critical_from: 9\n"
    found = check(AppetiteConfig, APPETITE + bad)
    assert [(item[0], item[1]) for item in found] == [("band_order", ("categories", SHIPPED))]

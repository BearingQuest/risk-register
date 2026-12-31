"""scaffold.py: the three text files `brg init` writes, `Rendered`, and the values that go in."""

import dataclasses
from pathlib import Path

import pytest
from _canary import never_shown
from _emitted import forge_rendered_for_tests

from bearing_register import scaffold
from bearing_register.data import read_data_file
from bearing_register.errors import InputError
from bearing_register.scaffold import (
    BRANCH_MARK,
    VERSION_MARK,
    Rendered,
    render_codeowners,
    render_pull_request_template,
    render_workflow,
)
from bearing_register.schema.common import plain_tree
from bearing_register.schema.config import RolesConfig
from bearing_register.yamlio.loader import load_mapping

ROLES = """\
roles:
  security:
    members: ["alice-dev", "bob"]
  brgzq9-finance:
    members: ["brgzq9-carol"]
    team: acme/finance
approvals:
  low: [owning-role]
  medium: [owning-role]
  high: [security]
  critical: [security]
governance: security
"""


def roles(text: str = ROLES) -> RolesConfig:
    return RolesConfig.model_validate(plain_tree(load_mapping(text.encode())))


def test_a_rendered_cannot_be_made_without_the_token() -> None:
    with pytest.raises(TypeError, match="only a render function"):
        Rendered("text", object())


def test_a_rendered_cannot_be_changed_and_its_repr_holds_no_text() -> None:
    value = render_pull_request_template()
    with pytest.raises(AttributeError):
        value.content = b"x"  # type: ignore[misc]
    with pytest.raises(AttributeError):
        del value._text
    with pytest.raises(AttributeError):
        value.other = 1  # type: ignore[attr-defined]
    assert repr(value).startswith("Rendered(") and "Pull" not in repr(value)
    assert not dataclasses.is_dataclass(value)


def test_the_workflow_template_has_each_mark_once() -> None:
    template = read_data_file("templates/bearing.yml").decode()
    assert template.count(VERSION_MARK) == 1
    assert template.count(BRANCH_MARK) == 1


def test_the_workflow_takes_the_version_and_the_branch_and_nothing_else() -> None:
    template = read_data_file("templates/bearing.yml").decode()
    text = render_workflow("1.2.3", "release/2026.1").content.decode()
    assert text == template.replace(VERSION_MARK, "1.2.3").replace(BRANCH_MARK, "release/2026.1")
    assert "@@" not in text
    assert 'branches: ["release/2026.1"]' in text
    assert '--from "bearing-register==1.2.3"' in text


@pytest.mark.parametrize(
    "branch",
    [
        "",
        'main"',
        "main'",
        "main\n",
        "main\nevil: 1",
        "main branch",
        "main;",
        "${{ github.token }}",
        "$(id)",
        "-main",
        "/main",
        "main/",
        "a..b",
        "a//b",
        "a@{b",
        "x.lock",
        ".hidden",
        "main.",
        "a\\b",
        "mäin",
        "main‮",
        "x" * 256,
    ],
)
def test_a_branch_name_that_is_not_safe_is_refused_and_never_written(branch: str) -> None:
    with pytest.raises(InputError, match="branch"):
        render_workflow("1.2.3", branch)


@pytest.mark.parametrize(
    "version",
    [
        "",
        "1",
        "1.2",
        "1.2.3.4",
        "v1.2.3",
        "1.2.3 ",
        "1.2.3\n",
        "1.2.x",
        "\u0661.\u0662.\u0663",
        '0.1.0"; x',
        "1.2.3a",
        "1.2.3rc",
        "1.2.3alpha1",
        "1.2.3c1",
        "1.2.3A1",
        "1.2.3RC1",
        "1.2.3.a1",
        "1.2.3-a1",
        "1.2.3a1.post1",
        "1.2.3a1.dev1",
        "1.2.3+local",
        "1.2.3a\u0661",
        "1.2.3rc1\n",
        "1.2.3rc1 ",
        '1.2.3a1"; x',
    ],
)
def test_a_version_that_is_not_a_plain_or_alpha_beta_rc_version_is_refused(version: str) -> None:
    with pytest.raises(InputError, match="version"):
        render_workflow(version, "main")


@pytest.mark.parametrize("version", ["1.2.3", "0.1.0a1", "1.2.3b2", "1.2.3rc1", "0.1.0a10"])
def test_a_plain_or_alpha_beta_rc_version_is_pinned_once(version: str) -> None:
    text = render_workflow(version, "main").content.decode()
    assert text.count(f'--from "bearing-register=={version}"') == 1


def test_a_template_that_lost_a_mark_or_gained_one_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    template = read_data_file("templates/bearing.yml").decode()
    for changed in (
        template.replace(VERSION_MARK, "0.1.0"),
        template + f"# {BRANCH_MARK}\n",
        template.replace(BRANCH_MARK, f"{BRANCH_MARK}{BRANCH_MARK}"),
    ):
        monkeypatch.setattr(scaffold, "_template", lambda name, text=changed: text)
        with pytest.raises(InputError, match="template"):
            render_workflow("1.2.3", "main")


def test_a_leftover_mark_after_rendering_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    template = read_data_file("templates/bearing.yml").decode() + "# @@OTHER@@\n"
    monkeypatch.setattr(scaffold, "_template", lambda name: template)
    with pytest.raises(InputError, match="mark brg does not fill"):
        render_workflow("1.2.3", "main")


def test_the_pull_request_template_is_the_packaged_text() -> None:
    assert render_pull_request_template().content == read_data_file(
        "templates/pull_request_template.md"
    )


def test_codeowners_names_the_governance_roles_members() -> None:
    text = render_codeowners(roles()).content.decode()
    assert "/roles.yaml @alice-dev @bob\n" in text
    never_shown("brgzq9-carol", text)
    never_shown("brgzq9-finance", text)


def test_codeowners_uses_the_governance_roles_team_when_it_has_one() -> None:
    text = render_codeowners(
        roles(ROLES.replace("governance: security", "governance: brgzq9-finance"))
    )
    assert "/roles.yaml @acme/finance\n" in text.content.decode()
    never_shown("brgzq9-carol", text.content.decode())


def test_the_forged_rendered_the_tests_use_is_a_rendered() -> None:
    assert forge_rendered_for_tests("x").content == b"x"


def test_the_templates_are_inside_the_package_folder() -> None:
    folder = Path(scaffold.__file__).parent / "data" / "templates"
    assert sorted(path.name for path in folder.iterdir()) == [
        "bearing.yml",
        "pull_request_template.md",
    ]

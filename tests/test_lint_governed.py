"""The bearing.yaml settings that loosen a check (evidence_domains, title_similarity, binary_allow)
are read from the default branch, so a pull request can't relax the checks it is judged by."""

from collections.abc import Mapping
from pathlib import Path

import pytest
from _git import commit, init_repo, repo_with_history
from _golden import write_register
from typer.testing import CliRunner

from bearing_register.cli import app
from bearing_register.lint.baseline import BaselineOptions
from bearing_register.lint.examples import RISK, risk_with
from bearing_register.lint.report import Finding
from bearing_register.lint.runner import exit_status, lint

runner = CliRunner()
MAIN = "mode: live\ndefault_branch: main\n"
STOLEN = "Attacker signs in with a stolen password"
STOLEN_PLURAL = "Attacker signs in with stolen passwords"
BACKUPS = "Backups cannot be restored after a ransomware attack"
OPTIONS = BaselineOptions()
BY_FLAG = BaselineOptions(default_branch="main")


def domains(allow: list[str], action: str) -> str:
    hosts = "".join(f"    - {host}\n" for host in allow)
    return f"{MAIN}evidence_domains:\n  allow:\n{hosts}  action: {action}\n"


FAIL_ON_EXAMPLE = domains(["example.org"], "fail")
WIDENED = domains(["example.org", "other.example.net"], "fail")
WARN_ONLY = domains(["example.org"], "warn")


def risk(number: int, title: str = STOLEN, link: str | None = None) -> tuple[str, str]:
    text = RISK.replace("R-0001", f"R-000{number}").replace(STOLEN, title)
    if link is not None:
        text = (
            risk_with(f"evidence:\n  - url: {link}\n    collected_on: 2026-12-01\n")
            .replace("R-0001", f"R-000{number}")
            .replace(STOLEN, title)
        )
    return f"risks/R-000{number}-risk.yaml", text


def pull_request(tmp_path: Path, main: Mapping[str, str], change: Mapping[str, str]) -> Path:
    """`main` committed on the default branch; HEAD on a branch cut there, `change` committed."""
    root = repo_with_history(tmp_path / "pr", (main,), 0)
    commit(root, {**main, **change}, "the pull request")
    return root


def codes(root: Path, options: BaselineOptions | None = OPTIONS) -> list[str]:
    return [finding.code for finding in lint(root, options).findings]


def found(root: Path, code: str, options: BaselineOptions | None = OPTIONS) -> list[Finding]:
    return [finding for finding in lint(root, options).findings if finding.code == code]


def tree(*records: tuple[str, str], bearing: str) -> dict[str, str]:
    return {"bearing.yaml": bearing, **dict(records)}


OUTSIDE = "https://other.example.net/report"
INSIDE = "https://example.org/report"


# -- evidence_domains (E405, W405) --------------------------------------------------------------


def test_a_pull_request_that_widens_the_allowed_hosts_is_still_judged_by_the_default_branchs(
    tmp_path: Path,
) -> None:
    base = risk(1, BACKUPS, INSIDE)
    new = risk(2, STOLEN, OUTSIDE)
    root = pull_request(
        tmp_path, tree(base, bearing=FAIL_ON_EXAMPLE), tree(base, new, bearing=WIDENED)
    )
    assert [(f.path, f.field) for f in found(root, "BRG-E405")] == [(new[0], "evidence[0].url")]


def test_a_pull_request_that_sets_the_action_to_warn_is_still_an_error(tmp_path: Path) -> None:
    base = risk(1, BACKUPS, INSIDE)
    new = risk(2, STOLEN, OUTSIDE)
    root = pull_request(
        tmp_path, tree(base, bearing=FAIL_ON_EXAMPLE), tree(base, new, bearing=WARN_ONLY)
    )
    assert len(found(root, "BRG-E405")) == 1
    assert found(root, "BRG-W405") == []
    assert exit_status(lint(root, OPTIONS)) == 1


def test_a_pull_request_that_drops_the_limit_altogether_is_still_judged_by_it(
    tmp_path: Path,
) -> None:
    new = risk(2, STOLEN, OUTSIDE)
    base = risk(1, BACKUPS, INSIDE)
    root = pull_request(
        tmp_path, tree(base, bearing=FAIL_ON_EXAMPLE), tree(base, new, bearing=MAIN)
    )
    assert len(found(root, "BRG-E405")) == 1


def test_the_default_branchs_warn_setting_is_a_warning_even_if_the_pull_request_says_fail(
    tmp_path: Path,
) -> None:
    base, new = risk(1, BACKUPS, INSIDE), risk(2, STOLEN, OUTSIDE)
    root = pull_request(
        tmp_path, tree(base, bearing=WARN_ONLY), tree(base, new, bearing=FAIL_ON_EXAMPLE)
    )
    assert found(root, "BRG-E405") == []
    assert len(found(root, "BRG-W405")) == 1
    assert exit_status(lint(root, OPTIONS)) == 0


def test_without_baseline_options_the_working_trees_settings_are_used(tmp_path: Path) -> None:
    write_register(tmp_path, tree(risk(1, STOLEN, OUTSIDE), bearing=FAIL_ON_EXAMPLE))
    assert codes(tmp_path, None) == ["BRG-E405"]


# -- title_similarity (W120) --------------------------------------------------------------------


def test_a_pull_request_that_raises_title_similarity_to_one_still_gets_w120(
    tmp_path: Path,
) -> None:
    base, new = risk(1), risk(2, STOLEN_PLURAL)
    strict = f"{MAIN}title_similarity: 1.00\n"
    root = pull_request(tmp_path, tree(base, bearing=MAIN), tree(base, new, bearing=strict))
    assert [f.path for f in found(root, "BRG-W120")] == [new[0]]


def test_the_default_branchs_threshold_is_the_one_used(tmp_path: Path) -> None:
    base, new = risk(1), risk(2, STOLEN_PLURAL)
    strict = f"{MAIN}title_similarity: 1.00\n"
    root = pull_request(tmp_path, tree(base, bearing=strict), tree(base, new, bearing=MAIN))
    assert found(root, "BRG-W120") == []  # the default branch asks for identical titles


# -- the fallbacks: the default branch has no bearing.yaml, or there is no history ---------------


def test_a_default_branch_with_no_bearing_yaml_falls_back_to_the_working_trees_settings(
    tmp_path: Path,
) -> None:
    base, new, close = risk(1, BACKUPS, INSIDE), risk(2, STOLEN, OUTSIDE), risk(3, BACKUPS + "!")
    main = {"README.md": "text\n"}
    root = pull_request(tmp_path / "evidence", main, tree(base, new, bearing=FAIL_ON_EXAMPLE))
    assert len(found(root, "BRG-E405", BY_FLAG)) == 1  # the branch's own list is used
    strict = f"{MAIN}title_similarity: 1.00\n"
    root = pull_request(tmp_path / "strict", main, tree(base, close, bearing=strict))
    assert found(root, "BRG-W120", BY_FLAG) == []  # the branch's own threshold is used
    loose = f"{MAIN}title_similarity: 0.50\n"
    root = pull_request(tmp_path / "loose", main, tree(base, close, bearing=loose))
    assert len(found(root, "BRG-W120", BY_FLAG)) == 2  # (a first commit: every record is new)


def test_a_repository_with_no_commits_uses_the_working_trees_settings(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "fresh")
    write_register(root, tree(risk(1, STOLEN, OUTSIDE), bearing=FAIL_ON_EXAMPLE))
    assert codes(root) == ["BRG-E405"]


def test_a_folder_that_is_not_a_repository_runs_the_evidence_check_on_its_own_settings(
    tmp_path: Path,
) -> None:
    write_register(tmp_path, tree(risk(1, STOLEN, OUTSIDE), bearing=FAIL_ON_EXAMPLE))
    assert sorted(codes(tmp_path)) == ["BRG-E405", "BRG-W301"]


# -- the default branch's bearing.yaml does not load, or the baseline is skipped -----------------


@pytest.mark.parametrize(
    "tip_bearing", ["mode: [\n", f"{MAIN}surprise: 1\n"], ids=["yaml", "field"]
)
def test_a_default_branch_bearing_yaml_that_does_not_load_runs_none_of_the_checks(
    tmp_path: Path, tip_bearing: str
) -> None:
    base, new = risk(1, BACKUPS, INSIDE), risk(2, STOLEN_PLURAL, OUTSIDE)
    widened = f"{WIDENED}title_similarity: 1.00\nbinary_allow:\n  - '**'\n"
    root = pull_request(
        tmp_path,
        {"bearing.yaml": tip_bearing, "logo.png": "\x00", **dict([base])},
        tree(base, new, bearing=widened),
    )
    assert codes(root, BY_FLAG) == ["BRG-W301"]
    required = lint(root, BaselineOptions(default_branch="main", require=True))
    assert [f.code for f in required.findings] == ["BRG-E301"]


def test_a_skipped_baseline_with_history_runs_no_evidence_check(tmp_path: Path) -> None:
    # The default branch can't be named (bearing.yaml has no default_branch): skipped.
    bearing = "mode: live\nevidence_domains:\n  allow:\n    - example.org\n  action: fail\n"
    root = init_repo(tmp_path / "unnamed")
    commit(root, tree(risk(1, STOLEN, OUTSIDE), bearing=bearing))
    assert codes(root) == ["BRG-W301"]
    required = lint(root, BaselineOptions(require=True))
    assert [f.code for f in required.findings] == ["BRG-E301"]


# -- what the user is told -----------------------------------------------------------------------


def test_w301_and_e301_name_every_check_that_did_not_run() -> None:
    for code in ("BRG-W301", "BRG-E301"):
        out = runner.invoke(app, ["explain", code]).stdout
        for named in ("E106", "E310", "W120", "E202", "E109", "E405", "W405"):
            assert f"BRG-{named}" in out, (code, named)
        assert "no git history" in out


@pytest.mark.parametrize(
    ("code", "setting"),
    [
        ("BRG-W120", "title_similarity"),
        ("BRG-E405", "evidence_domains"),
        ("BRG-W405", "evidence_domains"),
        ("BRG-E109", "binary_allow"),
    ],
)
def test_each_rules_detail_says_its_settings_come_from_the_default_branch(
    code: str, setting: str
) -> None:
    out = runner.invoke(app, ["explain", code]).stdout
    assert setting in out
    assert "default branch" in out
    assert "merges" in out or "merged" in out

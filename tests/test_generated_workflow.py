"""R70, R101 and R103 on the workflow `brg init` writes: the rendered file, parsed.

Every property is read from the YAML, not searched for in the text, except the ones that are about
text (no `secrets.`, the version appears once). The pins are compared with this repository's own
`ci.yml`, so a Dependabot bump there that the template doesn't follow fails here.
"""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from _emitted import forge_rendered_for_tests  # noqa: F401  (documents that nothing is forged here)

from bearing_register.data import read_data_file
from bearing_register.scaffold import render_workflow

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"
VERSION = "7.8.9"
BRANCH = "release/9.9"
USES = re.compile(r"(?P<action>[^@\s]+)@(?P<sha>[0-9a-f]{40}) # v\d+\.\d+\.\d+")


def text_of(branch: str = BRANCH, version: str = VERSION) -> str:
    return render_workflow(version, branch).content.decode()


def load(text: str) -> dict[str, Any]:
    loaded = yaml.safe_load(text)
    assert isinstance(loaded, dict)
    return loaded


def triggers(document: dict[str, Any]) -> dict[str, Any]:
    """The `on` block: YAML 1.1 reads the key `on` as True."""
    block = document.get("on", document.get(True))
    assert isinstance(block, dict)
    return block


def steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    found = job["steps"]
    assert isinstance(found, list)
    return found


def every_step(document: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [(name, step) for name, job in document["jobs"].items() for step in steps(job)]


def pins(text: str) -> dict[str, set[str]]:
    """Every `uses:` line of a workflow: action name to its commit SHAs (comment included)."""
    found: dict[str, set[str]] = {}
    for line in text.splitlines():
        if "uses:" in line and not line.lstrip().startswith("#"):
            match = USES.search(line)
            assert match, f"a uses: that is not a commit SHA with a version comment: {line!r}"
            found.setdefault(match["action"], set()).add(match["sha"])
    return found


def ci_document() -> dict[str, Any]:
    return load(CI.read_text(encoding="utf-8"))


@pytest.fixture
def generated() -> dict[str, Any]:
    return load(text_of())


def test_the_workflow_runs_on_pull_requests_and_pushes_to_the_default_branch_only(
    generated: dict[str, Any],
) -> None:
    block = triggers(generated)
    assert set(block) == {"pull_request", "push"}
    assert block["pull_request"] is None  # no filter: every pull request, whatever its base
    assert block["push"] == {"branches": [BRANCH]}


def test_the_branch_is_written_quoted_and_survives_a_round_trip() -> None:
    assert f'branches: ["{BRANCH}"]' in text_of()
    for branch in ("main", "release/2026.1", "a.b_c-d", "123", "true", "null", "1.0", "no"):
        assert triggers(load(text_of(branch)))["push"] == {"branches": [branch]}


def code_of(text: str) -> str:
    """The file without its comments (the header says what the file never does)."""
    return "\n".join(
        line.split(" #")[0] for line in text.splitlines() if not line.lstrip().startswith("#")
    )


def test_the_dangerous_triggers_are_nowhere_in_the_file() -> None:
    text = code_of(text_of())
    assert "pull_request_target" not in text
    assert "workflow_run" not in text
    assert "issue_comment" not in text


def test_the_workflow_grants_nothing_and_every_job_grants_itself_contents_read(
    generated: dict[str, Any],
) -> None:
    assert generated["permissions"] == {}
    assert set(generated["jobs"]) == {"lint", "gitleaks"}
    for name, job in generated["jobs"].items():
        assert job["permissions"] == {"contents": "read"}, name


def test_no_permission_anywhere_is_more_than_read() -> None:
    text = text_of()
    for line in text.splitlines():
        stripped = line.split("#", 1)[0]
        assert "write" not in stripped
        assert "id-token" not in stripped
    assert "upload-sarif" not in text
    assert "security-events" not in text.replace("`security-events: write`", "")


def test_every_action_is_a_full_commit_sha_with_a_version_comment() -> None:
    found = pins(text_of())
    assert set(found) == {"actions/checkout", "astral-sh/setup-uv"}
    assert all(len(shas) == 1 for shas in found.values())


def test_each_action_is_pinned_to_the_same_sha_as_ci_yml() -> None:
    ours = pins(text_of())
    theirs = pins(CI.read_text(encoding="utf-8"))
    for action, shas in ours.items():
        assert len(theirs[action]) == 1, f"ci.yml uses {action} at more than one commit"
        assert shas == theirs[action], action


def test_the_template_pins_equal_ci_yml_including_the_version_comment() -> None:
    def comments(text: str) -> dict[str, set[str]]:
        found: dict[str, set[str]] = {}
        for line in text.splitlines():
            match = re.search(r"uses: (?P<action>[^@\s]+)@[0-9a-f]{40} # (?P<tag>v\S+)", line)
            if match:
                found.setdefault(match["action"], set()).add(match["tag"])
        return found

    ours = comments(text_of())
    theirs = comments(CI.read_text(encoding="utf-8"))
    assert all(tags == theirs[action] for action, tags in ours.items())


def test_setup_uv_is_the_same_uv_version_as_ci_yml(generated: dict[str, Any]) -> None:
    def uv_versions(document: dict[str, Any]) -> set[str]:
        return {
            step["with"]["version"]
            for _, step in every_step(document)
            if str(step.get("uses", "")).startswith("astral-sh/setup-uv@")
        }

    assert uv_versions(generated) == uv_versions(ci_document()) != set()


def test_gitleaks_is_the_version_and_checksum_ci_yml_pins(generated: dict[str, Any]) -> None:
    ours = generated["jobs"]["gitleaks"]["env"]
    theirs = ci_document()["jobs"]["gitleaks"]["env"]
    assert ours["GITLEAKS_VERSION"] == theirs["GITLEAKS_VERSION"]
    assert ours["GITLEAKS_SHA256"] == theirs["GITLEAKS_SHA256"]
    assert re.fullmatch(r"[0-9a-f]{64}", ours["GITLEAKS_SHA256"])


def test_the_gitleaks_install_checks_the_release_list_and_then_the_tarball(
    generated: dict[str, Any],
) -> None:
    install = next(
        s for s in steps(generated["jobs"]["gitleaks"]) if "Install" in s.get("name", "")
    )
    script = install["run"]
    assert 'if [ "$published" != "$GITLEAKS_SHA256" ]' in script
    assert "exit 1" in script
    assert 'echo "${GITLEAKS_SHA256}  ${tarball}" | sha256sum --check' in script
    assert script.index("sha256sum --check") < script.index("tar -xzf")
    ours = next(
        s for s in steps(ci_document()["jobs"]["gitleaks"]) if "Install" in s.get("name", "")
    )["run"]
    assert script == ours


def test_gitleaks_fails_the_job_on_any_finding_and_uploads_nothing(
    generated: dict[str, Any],
) -> None:
    scan = next(s for s in steps(generated["jobs"]["gitleaks"]) if "Scan" in s.get("name", ""))
    assert scan["run"].startswith("./gitleaks git ")
    assert "continue-on-error" not in scan
    assert "if" not in scan
    assert "--exit-code" not in scan["run"]  # the default, 1 on a finding, is what fails the job
    assert "sarif" not in scan["run"].lower()


def test_no_secret_is_read_anywhere() -> None:
    text = text_of()
    assert "secrets." not in text
    assert "secrets[" not in text
    assert "GITHUB_TOKEN" not in text
    assert "${{ secrets" not in text


def test_every_checkout_keeps_no_credentials_and_fetches_the_whole_history(
    generated: dict[str, Any],
) -> None:
    checkouts = [
        (name, step)
        for name, step in every_step(generated)
        if str(step.get("uses", "")).startswith("actions/checkout@")
    ]
    assert {name for name, _ in checkouts} == {"lint", "gitleaks"}
    for name, step in checkouts:
        assert step["with"]["persist-credentials"] is False, name
        assert step["with"]["fetch-depth"] == 0, name


def test_lint_runs_with_require_baseline_and_the_default_branch_from_the_event(
    generated: dict[str, Any],
) -> None:
    job = generated["jobs"]["lint"]
    run = next(s["run"] for s in steps(job) if "Lint" in s.get("name", ""))
    assert run == (
        f'uvx --from "bearing-register=={VERSION}" brg lint --require-baseline '
        '--default-branch "$DEFAULT_BRANCH"'
    )
    assert job["env"] == {"DEFAULT_BRANCH": "${{ github.event.repository.default_branch }}"}


def test_nothing_can_skip_a_job_or_a_step(generated: dict[str, Any]) -> None:
    """Lint runs on both triggers (R101) because no condition stops it."""
    for name, job in generated["jobs"].items():
        assert "if" not in job, name
        assert "continue-on-error" not in job, name
        for step in steps(job):
            assert "if" not in step and "continue-on-error" not in step, (name, step)


def test_no_expression_is_ever_put_into_a_script() -> None:
    document = load(text_of())
    for name, step in every_step(document):
        assert "${{" not in str(step.get("run", "")), name


def test_the_version_appears_once_and_only_in_the_install_source() -> None:
    text = text_of()
    assert text.count(VERSION) == 1
    assert text.count(f"bearing-register=={VERSION}") == 1


def test_the_branch_name_appears_only_in_the_push_trigger() -> None:
    assert text_of().count(BRANCH) == 1


def test_the_unrendered_template_is_valid_yaml_for_zizmor() -> None:
    document = load(read_data_file("templates/bearing.yml").decode())
    assert triggers(document)["push"] == {"branches": ["@@DEFAULT_BRANCH@@"]}


def test_no_copy_of_the_template_sits_in_the_repositorys_own_workflows() -> None:
    for path in (ROOT / ".github" / "workflows").iterdir():
        assert "@@DEFAULT_BRANCH@@" not in path.read_text(encoding="utf-8"), path.name
    assert not (ROOT / ".github" / "workflows" / "bearing.yml").exists()


def test_an_alpha_version_is_pinned_once_in_a_valid_workflow() -> None:
    text = text_of(version="0.1.0a1")
    assert text.count("bearing-register==0.1.0a1") == 1
    assert load(text)["jobs"]["lint"]["steps"]

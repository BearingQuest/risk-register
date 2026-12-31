"""R93, R103, R118: guards on .github/workflows/pypi.yml.

The structure is read from the parsed YAML; the checks `fetch` makes in shell (the tag, the draft
and pre-release flags, the attestations, the file names) are tested by running the real step with a
stub `gh`. Each guard was checked by breaking the matching line (tests/mutation/mutants/pr53.py).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from _workflow_run import gh_calls, run_script, step_script, tools
from test_workflows import PYPI, load, on_block

from bearing_register.scaffold import VERSION_PATTERN

SHA_PIN = "7245906fb61fa33a13554f9d5fb856fe61758086"
SIGNER = "BearingQuest/risk-register/.github/workflows/release.yml"
PUBLISH_JOBS = {
    "publish-pypi": ("pypi", "https://pypi.org/p/bearing-register", "release"),
    "publish-testpypi": (
        "testpypi",
        "https://test.pypi.org/p/bearing-register",
        "workflow_dispatch",
    ),
}
TAG_STEP = "Check the tag is vX.Y.Z or vX.Y.ZaN, bN or rcN"
DRAFT_STEP = "Check the release is published, not a draft, and its pre-release flag matches"
VERIFY_STEP = "Verify the attestations"
NAMES_STEP = "Check the files are one wheel and one sdist for this version"

# Each is accepted by `brg init`'s version rule exactly when the tag `v<version>` passes `fetch`.
VERSIONS = [
    ("0.1.0", True),
    ("0.1.0a1", True),
    ("1.2.3b2", True),
    ("10.20.30rc11", True),
    ("0.1.0a10", True),
    ("0.1", False),
    ("0.1.0a", False),
    ("0.1.0alpha1", False),
    ("0.1.0.dev1", False),
    ("0.1.0a1.post1", False),
    ("0.1.0-rc1", False),
    ("0.1.0A1", False),
    ("0.1.0a1 ", False),
    ("0.1.0a1\n", False),
    (" 0.1.0a1", False),
    ("0.1.0a\u0661", False),
    ("\u0660.1.0", False),
    ("0.1.0+local", False),
    ("", False),
]


def jobs() -> dict[str, Any]:
    return load(PYPI)["jobs"]


def runs(job: str) -> str:
    return "\n".join(step["run"] for step in jobs()[job]["steps"] if "run" in step)


def test_only_a_published_release_and_a_manual_run_start_it() -> None:
    triggers = on_block(PYPI)
    assert set(triggers) == {"release", "workflow_dispatch"}
    assert triggers["release"] == {"types": ["published"]}
    tag = triggers["workflow_dispatch"]["inputs"]["tag"]
    assert tag["required"] is True and tag["type"] == "string"
    assert set(triggers["workflow_dispatch"]["inputs"]) == {"tag"}


def test_the_workflow_token_is_read_only_and_runs_never_cancel() -> None:
    document = load(PYPI)
    assert document["permissions"] == {"contents": "read"}
    assert document["concurrency"]["cancel-in-progress"] is False


def test_the_concurrency_group_has_the_event_name_and_the_tag() -> None:
    group = load(PYPI)["concurrency"]["group"]
    assert group == (
        "pypi-${{ github.event_name }}-${{ github.event.release.tag_name || inputs.tag }}"
    )


def test_fetch_has_no_oidc_no_write_grant_and_no_checkout() -> None:
    fetch = jobs()["fetch"]
    assert "permissions" not in fetch  # inherits contents: read
    assert "environment" not in fetch
    assert "id-token" not in PYPI.read_text(encoding="utf-8").split("  publish-pypi:\n")[0]
    for job in jobs().values():
        assert not any(s.get("uses", "").startswith("actions/checkout@") for s in job["steps"])


def test_each_publish_job_has_exactly_the_oidc_grant_its_environment_and_condition() -> None:
    for name, (environment, url, event) in PUBLISH_JOBS.items():
        job = jobs()[name]
        assert job["permissions"] == {"id-token": "write"}, name
        assert job["environment"] == {"name": environment, "url": url}, name
        assert job["if"] == f"github.event_name == '{event}'", name
        assert job["needs"] == "fetch", name
    assert re.search(r"^ {6}id-token: write # \S", PYPI.read_text(encoding="utf-8"), re.MULTILINE)


def test_publish_jobs_only_download_and_upload() -> None:
    for name in PUBLISH_JOBS:
        steps = jobs()[name]["steps"]
        assert all("run" not in step for step in steps), name
        assert [step["uses"].split("@")[0] for step in steps] == [
            "actions/download-artifact",
            "pypa/gh-action-pypi-publish",
        ], name
        assert steps[1]["uses"] == f"pypa/gh-action-pypi-publish@{SHA_PIN}"
        assert steps[1]["with"]["print-hash"] is True
        assert steps[0]["with"] == {"name": "dist", "path": "dist"}


def test_only_testpypi_sets_a_repository_url_and_its_address_is_only_in_that_job() -> None:
    assert "repository-url" not in jobs()["publish-pypi"]["steps"][1]["with"]
    assert jobs()["publish-testpypi"]["steps"][1]["with"]["repository-url"] == (
        "https://test.pypi.org/legacy/"
    )
    text = PYPI.read_text(encoding="utf-8")
    assert "test.pypi.org" not in text.split("  publish-testpypi:\n")[0]
    assert f"pypa/gh-action-pypi-publish@{SHA_PIN} # v1.14.3" in text


def test_the_tag_reaches_the_shell_only_through_env() -> None:
    env = jobs()["fetch"]["env"]
    assert env["TAG"] == "${{ github.event.release.tag_name || inputs.tag }}"
    assert env["LC_ALL"] == "C"
    for name in jobs():
        assert "${{" not in runs(name), name


def test_fetch_downloads_only_the_wheel_and_sdist_and_uploads_them_for_seven_days() -> None:
    script = runs("fetch")
    assert "gh release download" in script
    assert "--pattern '*.whl' --pattern '*.tar.gz'" in script
    assert "sbom" not in script.lower() and "release-notes" not in script
    upload = next(s for s in jobs()["fetch"]["steps"] if "upload-artifact" in s.get("uses", ""))
    assert upload["with"]["name"] == "dist"
    assert upload["with"]["path"] == "dist/*"
    assert upload["with"]["retention-days"] == 7
    assert upload["with"]["if-no-files-found"] == "error"
    names = [s.get("name") or s["uses"].split("@")[0] for s in jobs()["fetch"]["steps"]]
    assert names.index(VERIFY_STEP) < names.index("actions/upload-artifact")
    assert names.index(VERIFY_STEP) < names.index("Print the sha256 of each file")


def make_dist(cwd: Path, names: tuple[str, ...]) -> None:
    (cwd / "dist").mkdir(exist_ok=True)
    for name in names:
        (cwd / "dist" / name).write_text(name, encoding="utf-8")


@pytest.mark.parametrize(("version", "passes"), VERSIONS)
def test_the_tag_check_runs_for_real_and_agrees_with_brg_inits_version_rule(
    tmp_path: Path, version: str, passes: bool
) -> None:
    result = run_script(
        step_script(PYPI, "fetch", TAG_STEP),
        tmp_path,
        tools(tmp_path / "bin"),
        {"TAG": f"v{version}", "LC_ALL": "C"},
    )
    assert (result.returncode == 0) is passes, result.stderr
    assert (re.fullmatch(VERSION_PATTERN, version) is not None) is passes


def test_a_tag_without_the_v_is_refused(tmp_path: Path) -> None:
    for tag in ("0.1.0a1", "V0.1.0a1"):
        result = run_script(
            step_script(PYPI, "fetch", TAG_STEP),
            tmp_path,
            tools(tmp_path / "bin"),
            {"TAG": tag, "LC_ALL": "C"},
        )
        assert result.returncode != 0, tag


@pytest.mark.parametrize(
    ("tag", "view", "passes"),
    [
        ("v0.1.0a1", "false true", True),
        ("v0.1.0b1", "false true", True),
        ("v0.1.0rc1", "false true", True),
        ("v0.1.0", "false false", True),
        ("v0.1.0a1", "true true", False),  # a draft
        ("v0.1.0", "true false", False),  # a draft
        ("v0.1.0a1", "false false", False),  # an alpha not marked as a pre-release
        ("v0.1.0", "false true", False),  # a plain version marked as a pre-release
    ],
)
def test_the_draft_and_pre_release_check_runs_for_real(
    tmp_path: Path, tag: str, view: str, passes: bool
) -> None:
    result = run_script(
        step_script(PYPI, "fetch", DRAFT_STEP),
        tmp_path,
        tools(tmp_path / "bin"),
        {"TAG": tag, "GH_STUB_VIEW": view, "LC_ALL": "C"},
    )
    assert (result.returncode == 0) is passes, result.stderr
    (call,) = gh_calls(tmp_path)
    assert call[:3] == ["release", "view", tag]


def test_every_downloaded_file_is_verified_against_release_yml_and_this_tag(
    tmp_path: Path,
) -> None:
    tag = "v0.1.0a1"
    make_dist(tmp_path, ("a.whl", "b.tar.gz"))
    result = run_script(
        step_script(PYPI, "fetch", VERIFY_STEP),
        tmp_path,
        tools(tmp_path / "bin"),
        {"TAG": tag},
    )
    assert result.returncode == 0, result.stderr
    calls = gh_calls(tmp_path)
    assert [call[2] for call in calls] == ["dist/a.whl", "dist/b.tar.gz"]
    for call in calls:
        assert call[:2] == ["attestation", "verify"]
        assert call[call.index("-R") + 1] == "BearingQuest/risk-register"
        assert call[call.index("--signer-workflow") + 1] == SIGNER
        assert call[call.index("--source-ref") + 1] == f"refs/tags/{tag}"


@pytest.mark.parametrize("failing", ["dist/a.whl", "dist/b.tar.gz"])
def test_one_failed_attestation_fails_the_step(tmp_path: Path, failing: str) -> None:
    make_dist(tmp_path, ("a.whl", "b.tar.gz"))
    result = run_script(
        step_script(PYPI, "fetch", VERIFY_STEP),
        tmp_path,
        tools(tmp_path / "bin"),
        {"TAG": "v0.1.0a1", "GH_FAIL_ON": failing},
    )
    assert result.returncode != 0


WHEEL = "bearing_register-0.1.0a1-py3-none-any.whl"
SDIST = "bearing_register-0.1.0a1.tar.gz"


@pytest.mark.parametrize(
    ("names", "passes"),
    [
        ((WHEEL, SDIST), True),
        ((WHEEL,), False),
        ((SDIST,), False),
        ((WHEEL, SDIST, "sbom.cdx.json"), False),
        ((WHEEL, "bearing_register-0.1.0a2.tar.gz"), False),
        (("bearing_register-0.1.0a2-py3-none-any.whl", SDIST), False),
        (("bearing_register-0.1.0a1-py3-none-macosx.whl", SDIST), False),
        (("bearing-register-0.1.0a1-py3-none-any.whl", SDIST), False),
        ((), False),
    ],
)
def test_the_file_names_check_runs_for_real(
    tmp_path: Path, names: tuple[str, ...], passes: bool
) -> None:
    make_dist(tmp_path, names)
    result = run_script(
        step_script(PYPI, "fetch", NAMES_STEP),
        tmp_path,
        tools(tmp_path / "bin"),
        {"TAG": "v0.1.0a1"},
    )
    assert (result.returncode == 0) is passes, result.stderr

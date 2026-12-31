"""R93, R103, R118: guards on .github/workflows/release.yml.

The structure is read from the parsed YAML; the three decisions the workflow makes in shell (the
tag check, the pre-release flag and the digest check) are tested by running the real step, with a
stub `gh`. Each guard was checked by breaking the matching line (tests/mutation/mutants/pr53.py).
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest
from _workflow_run import gh_calls, run_script, step_script, tools
from test_workflows import RELEASE, ROOT, load, on_block

from bearing_register.scaffold import VERSION_PATTERN

TAG_STEP = "Check the tag matches the package version"
DIGEST_STEP = "Record the sha256 of the four files"
CHECK_STEP = "Check the files are the ones build recorded"
DRAFT_STEP = "Create the draft release"
FILES = ("bearing_register-0.1.0a1-py3-none-any.whl", "bearing_register-0.1.0a1.tar.gz")
FOUR = (*FILES, "sbom.cdx.json", "release-notes.md")


def jobs() -> dict[str, Any]:
    return load(RELEASE)["jobs"]


def runs(job: str) -> str:
    return "\n".join(step["run"] for step in jobs()[job]["steps"] if "run" in step)


def heredoc(script: str) -> str:
    match = re.search(r"python3 - <<'EOF'\n(.*?)\nEOF", script, re.DOTALL)
    assert match
    return match.group(1)


def test_release_runs_only_on_a_pushed_v_tag_with_a_read_only_default_token() -> None:
    assert on_block(RELEASE) == {"push": {"tags": ["v*"]}}
    document = load(RELEASE)
    assert document["permissions"] == {"contents": "read"}
    assert document["concurrency"]["cancel-in-progress"] is False
    assert document["concurrency"]["group"] == "release-${{ github.ref }}"


def test_three_jobs_and_none_has_an_environment() -> None:
    assert set(jobs()) == {"build", "install-check", "release"}
    for name, job in jobs().items():
        assert "environment" not in job, name
        assert job["name"] == name


def test_build_and_install_check_hold_no_grant_beyond_the_read_only_default() -> None:
    for name in ("build", "install-check"):
        assert "permissions" not in jobs()[name], name  # inherit contents: read, nothing more
    text = RELEASE.read_text(encoding="utf-8")
    assert "id-token" not in text.split("  release:\n")[0]


def test_only_the_release_job_has_write_grants_each_with_a_comment() -> None:
    assert jobs()["release"]["permissions"] == {
        "contents": "write",
        "attestations": "write",
        "id-token": "write",
    }
    text = RELEASE.read_text(encoding="utf-8")
    for name in ("contents", "attestations", "id-token"):
        assert re.search(rf"^ {{6}}{name}: write # \S", text, re.MULTILINE), name


def test_jobs_run_in_the_order_build_install_check_release() -> None:
    assert jobs()["build"].get("needs") is None
    assert jobs()["install-check"]["needs"] == "build"
    assert set(jobs()["release"]["needs"]) == {"build", "install-check"}
    assert len(jobs()["release"]["needs"]) == 2


def test_build_never_installs_or_runs_what_it_built() -> None:
    script = runs("build")
    for banned in ("install-check", "pip install", "uv pip", "uv venv", "uv tool", "uvx"):
        assert banned not in script, banned
    assert "uv run" not in script
    assert not re.search(r"(?m)^\s*(?:\S*/)?brg\b", script)  # brg as a command, not in a message
    assert set(re.findall(r"\bmake (\S+)", script)) == {"sbom"}
    assert "uv build" in script


def test_install_check_installs_the_artifact_in_a_read_only_job_that_cannot_upload() -> None:
    steps = jobs()["install-check"]["steps"]
    uses = [step["uses"].split("@")[0] for step in steps if "uses" in step]
    assert "actions/upload-artifact" not in uses
    assert "actions/download-artifact" in uses
    download = next(s for s in steps if s.get("uses", "").startswith("actions/download-artifact@"))
    assert download["with"] == {"name": "release-files", "path": "release-files"}
    assert runs("install-check").splitlines()[-1] == "bash scripts/install-check.sh release-files"
    assert "uv build" not in runs("install-check")
    assert "${{" not in runs("install-check")


def test_build_uploads_the_four_files_for_one_day_and_release_downloads_that_artifact() -> None:
    upload = next(s for s in jobs()["build"]["steps"] if "upload-artifact" in s.get("uses", ""))
    assert upload["with"]["name"] == "release-files"
    assert upload["with"]["path"].split() == [
        "dist/*.whl",
        "dist/*.tar.gz",
        "dist/sbom.cdx.json",
        "dist/release-notes.md",
    ]
    assert upload["with"]["retention-days"] == 1
    assert upload["with"]["if-no-files-found"] == "error"
    download = jobs()["release"]["steps"][0]
    assert download["uses"].startswith("actions/download-artifact@")
    assert download["with"] == {"name": "release-files", "path": "release-files"}


def test_release_job_has_no_checkout_and_runs_no_build_tool() -> None:
    release = jobs()["release"]
    assert not any(
        step.get("uses", "").startswith("actions/checkout@") for step in release["steps"]
    )
    for tool in (r"\buv\b", r"\buvx\b", r"\bmake\b", r"\bpip\b", r"\bpython3?\b"):
        assert not re.search(tool, runs("release")), tool


def test_release_checks_the_files_then_attests_then_creates_the_draft() -> None:
    names = [
        step.get("name") or step.get("uses", "").split("@")[0]
        for step in jobs()["release"]["steps"]
    ]
    assert names.index(CHECK_STEP) < names.index("actions/attest-build-provenance")
    assert names.index("actions/attest-build-provenance") < names.index(DRAFT_STEP)
    attest = next(s for s in jobs()["release"]["steps"] if "attest" in s.get("uses", ""))
    assert attest["with"]["subject-path"].split() == [
        "release-files/*.whl",
        "release-files/*.tar.gz",
        "release-files/sbom.cdx.json",
    ]
    check = next(s for s in jobs()["release"]["steps"] if s.get("name") == CHECK_STEP)
    assert check["env"] == {"EXPECTED": "${{ needs.build.outputs.files-digest }}"}
    assert jobs()["build"]["outputs"] == {
        "files-digest": "${{ steps.digest.outputs.files-digest }}"
    }


def test_the_draft_is_never_made_latest_or_edited_and_no_expression_is_in_a_script() -> None:
    script = runs("release")
    assert "--draft" in script and "--verify-tag" in script
    assert "--latest" not in script and "gh release edit" not in script
    for job in jobs():
        assert "${{" not in runs(job), job
    step = next(s for s in jobs()["release"]["steps"] if s.get("name") == DRAFT_STEP)
    assert step["env"]["GH_REPO"] == "${{ github.repository }}"
    assert step["env"]["TAG"] == "${{ github.ref_name }}"


def test_the_tag_check_pattern_is_the_one_brg_init_accepts() -> None:
    script = heredoc(step_script(RELEASE, "build", TAG_STEP))
    assert f'r"{VERSION_PATTERN}"' in script


def write_pyproject(folder: Path, version: str) -> None:
    (folder / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n', encoding="utf-8")


@pytest.mark.parametrize(
    ("version", "tag", "passes"),
    [
        ("0.1.0a1", "v0.1.0a1", True),
        ("0.1.0", "v0.1.0", True),
        ("1.2.3rc10", "v1.2.3rc10", True),
        ("0.1.0a1", "v0.1.0", False),
        ("0.1.0", "v0.1.0a1", False),
        ("0.1.0a1", "0.1.0a1", False),
        ("0.1.0a1", "v0.1.0a1 ", False),
        ("0.1.0.dev1", "v0.1.0.dev1", False),
        ("0.1.0a", "v0.1.0a", False),
        ("0.1.0alpha1", "v0.1.0alpha1", False),
        ("0.1.0a1.post1", "v0.1.0a1.post1", False),
        ("0.1", "v0.1", False),
    ],
)
def test_the_tag_check_runs_for_real(tmp_path: Path, version: str, tag: str, passes: bool) -> None:
    write_pyproject(tmp_path, version)
    result = run_script(
        step_script(RELEASE, "build", TAG_STEP), tmp_path, tools(tmp_path / "bin"), {"TAG": tag}
    )
    assert (result.returncode == 0) is passes, result.stderr


def test_the_tag_check_agrees_with_the_real_pyproject_version() -> None:
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    assert re.fullmatch(VERSION_PATTERN, version)


def make_release_files(folder: Path, names: tuple[str, ...] = FOUR) -> None:
    folder.mkdir(exist_ok=True)
    for name in names:
        (folder / name).write_text(f"contents of {name}\n", encoding="utf-8")


def record_digest(cwd: Path, bin_dir: Path) -> str:
    """Run build's step on dist/ and return the output it wrote."""
    make_release_files(cwd / "dist")
    output = cwd / "output"
    result = run_script(
        step_script(RELEASE, "build", DIGEST_STEP),
        cwd,
        bin_dir,
        {"GITHUB_OUTPUT": str(output)},
    )
    assert result.returncode == 0, result.stderr
    line = output.read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"files-digest=[0-9a-f]{64}", line)
    return line.split("=", 1)[1]


def check_files(cwd: Path, bin_dir: Path, expected: str) -> int:
    return run_script(
        step_script(RELEASE, "release", CHECK_STEP), cwd, bin_dir, {"EXPECTED": expected}
    ).returncode


def test_the_digest_check_passes_on_the_files_build_recorded(tmp_path: Path) -> None:
    bin_dir = tools(tmp_path / "bin")
    expected = record_digest(tmp_path, bin_dir)
    make_release_files(tmp_path / "release-files")
    assert check_files(tmp_path, bin_dir, expected) == 0


@pytest.mark.parametrize("change", ["changed", "missing", "extra file", "extra folder", "hidden"])
def test_the_digest_check_fails_when_a_file_is_changed_missing_or_extra(
    tmp_path: Path, change: str
) -> None:
    bin_dir = tools(tmp_path / "bin")
    expected = record_digest(tmp_path, bin_dir)
    files = tmp_path / "release-files"
    make_release_files(files)
    if change == "changed":
        (files / FILES[0]).write_text("tampered\n", encoding="utf-8")
    elif change == "missing":
        (files / "sbom.cdx.json").unlink()
    elif change == "extra file":
        (files / "extra.txt").write_text("x\n", encoding="utf-8")
    elif change == "extra folder":
        (files / "folder").mkdir()
    else:
        (files / ".hidden").write_text("x\n", encoding="utf-8")
    assert check_files(tmp_path, bin_dir, expected) != 0


def test_the_digest_check_fails_when_build_recorded_nothing(tmp_path: Path) -> None:
    bin_dir = tools(tmp_path / "bin")
    record_digest(tmp_path, bin_dir)
    make_release_files(tmp_path / "release-files")
    assert check_files(tmp_path, bin_dir, "") != 0
    assert check_files(tmp_path, bin_dir, "0" * 64) != 0


@pytest.mark.parametrize(
    ("tag", "prerelease"),
    [
        ("v0.1.0a1", True),
        ("v0.1.0b2", True),
        ("v0.1.0rc3", True),
        ("v0.1.0", False),
        ("v10.20.30", False),
    ],
)
def test_the_draft_is_a_pre_release_exactly_when_the_version_has_an_a_b_or_rc_part(
    tmp_path: Path, tag: str, prerelease: bool
) -> None:
    make_release_files(tmp_path / "release-files")
    result = run_script(
        step_script(RELEASE, "release", DRAFT_STEP),
        tmp_path,
        tools(tmp_path / "bin"),
        {"TAG": tag, "GH_TOKEN": "x", "GH_REPO": "o/r"},
    )
    assert result.returncode == 0, result.stderr
    (call,) = gh_calls(tmp_path)
    assert call[:3] == ["release", "create", tag]
    assert ("--prerelease" in call) is prerelease
    for flag in ("--draft", "--verify-tag"):
        assert flag in call
    assert "--latest" not in call
    assert call[call.index("--notes-file") + 1] == "release-files/release-notes.md"
    assert call[-3:] == [
        f"release-files/{FILES[0]}",
        f"release-files/{FILES[1]}",
        "release-files/sbom.cdx.json",
    ]


def test_every_action_in_release_is_pinned_to_the_same_sha_as_elsewhere() -> None:
    text = RELEASE.read_text(encoding="utf-8")
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    for action in ("actions/checkout", "astral-sh/setup-uv"):
        pin = re.search(rf"{re.escape(action)}@([0-9a-f]{{40}}) # (v\S+)", text)
        assert pin and f"{action}@{pin[1]} # {pin[2]}" in ci, action

"""The mutants of PR 53 (alpha release): the version pattern, the tag check, the pre-release flag,
`--draft`, the workflow-level permission, the install-check job and what it installs, the PyPI
concurrency group, the two attestation flags, the draft check and the SBOM's `--no-dev`.
Run: make mutate MUTANTS=tests/mutation/mutants/pr53.py

Each `old` text is chosen from the files as they are in this PR; the harness refuses a text that
does not occur exactly once. The covering files are the tests of that file, so a mutant is caught as
early as `-x` allows.
"""

from mutation.model import Mutant

SCAFFOLD = "src/bearing_register/scaffold.py"
RELEASE = ".github/workflows/release.yml"
PYPI = ".github/workflows/pypi.yml"
INSTALL_CHECK = "scripts/install-check.sh"
MAKEFILE = "Makefile"

SCAFFOLD_TESTS = ("tests/test_scaffold.py", "tests/test_project_config.py")
RELEASE_TESTS = ("tests/test_release_workflow.py",)
PYPI_TESTS = ("tests/test_pypi_workflow.py",)

MUTANTS = [
    Mutant(
        "version pattern accepts non-ASCII digits",
        SCAFFOLD,
        'VERSION_PATTERN = r"[0-9]+\\.[0-9]+\\.[0-9]+(?:(?:a|b|rc)[0-9]+)?"',
        'VERSION_PATTERN = r"\\d+\\.\\d+\\.\\d+(?:(?:a|b|rc)\\d+)?"',
        SCAFFOLD_TESTS,
    ),
    Mutant(
        "release accepts a tag that is not v plus the version",
        RELEASE,
        'if tag != f"v{version}":',
        'if tag == f"v{version}":',
        RELEASE_TESTS,
    ),
    Mutant(
        "release does not mark an rc as a pre-release",
        RELEASE,
        "(a|b|rc)[0-9]+$ ]]; then",
        "(a|b)[0-9]+$ ]]; then",
        RELEASE_TESTS,
    ),
    Mutant(
        "release publishes instead of making a draft",
        RELEASE,
        '--draft --verify-tag --title "$TAG"',
        '--verify-tag --title "$TAG"',
        RELEASE_TESTS,
    ),
    Mutant(
        "release workflow token can write by default",
        RELEASE,
        "permissions:\n  contents: read\n\nconcurrency:",
        "permissions:\n  contents: write\n\nconcurrency:",
        RELEASE_TESTS,
    ),
    Mutant(
        "release does not wait for the install check",
        RELEASE,
        "    needs: [build, install-check]",
        "    needs: build",
        RELEASE_TESTS,
    ),
    Mutant(
        "install check installs the checkout, not the wheel",
        INSTALL_CHECK,
        'uv pip install --quiet --python "$python" "$wheel"',
        'uv pip install --quiet --python "$python" "$repo"',
        ("tests/test_install_check.py",),
    ),
    Mutant(
        "pypi concurrency group drops the event name",
        PYPI,
        "group: pypi-${{ github.event_name }}-${{ github.event.release.tag_name || inputs.tag }}",
        "group: pypi-${{ github.event.release.tag_name || inputs.tag }}",
        PYPI_TESTS,
    ),
    Mutant(
        "attestations are not tied to release.yml",
        PYPI,
        (
            "              --signer-workflow "
            "BearingQuest/risk-register/.github/workflows/release.yml \\\n"
        ),
        "",
        PYPI_TESTS,
    ),
    Mutant(
        "attestations are tied to the wrong ref",
        PYPI,
        '--source-ref "refs/tags/$TAG"',
        '--source-ref "refs/heads/main"',
        PYPI_TESTS,
    ),
    Mutant(
        "pypi accepts a draft release",
        PYPI,
        'if [[ "$draft" != "false" ]]; then',
        'if [[ "$draft" == "never" ]]; then',
        PYPI_TESTS,
    ),
    Mutant(
        "sbom includes the dev group",
        MAKEFILE,
        "--format cyclonedx1.5 --no-dev --preview-features",
        "--format cyclonedx1.5 --preview-features",
        ("tests/test_sbom.py",),
    ),
]

# Bearing Register

An open-source, GRC-as-code risk register. Each risk, issue, finding, control and acceptance is a YAML
file in a Git repository, and the `brg` command-line tool checks the rules. Part of the
[Bearing Quest](https://bearingquest.com) project family.

**This is an alpha. It is not ready for real use.** It does only what is listed under "What works",
and it will change without notice between alphas.

## What works

- `brg init` sets up an empty register and its GitHub workflow, CODEOWNERS and pull request template.
- `brg new` adds a risk, an issue or a finding.
- `brg edit <ID>` adds the fields a record's next status needs.
- `brg renumber <ID>` gives a record on your branch the next free ID and updates every reference to it.
- `brg lint` checks the register: schema, file names, links, text safety and rules.
- `brg explain [code]` shows a lint rule, why it exists and a passing and a failing example.
- `brg evidence hash <file>` prints a file's SHA-256.

## What is not built

Scoring and `brg estimate`, approvals and `brg verify-approvals`, `brg due` reminders, change
summaries, the website and the sample register. The generated workflow checks a register with
`brg lint` only. `brg` does not enforce approvals: the pull request review is the approval.

## Install

It needs [uv](https://docs.astral.sh/uv/) and Python 3.14, and runs on macOS and Linux.

```console
$ uv tool install bearing-register
$ brg --version
```

The workflow that `brg init` writes installs the same version of `brg` from PyPI, pinned exactly.

## Check a download

Every release is built once by a GitHub Actions workflow from a version tag, and its wheel, source
archive and SBOM carry build-provenance attestations. To check a wheel from the release page against
them, replace `v0.1.0a1` with the version you installed:

```console
$ gh release download v0.1.0a1 --repo BearingQuest/risk-register --pattern '*.whl'
$ gh attestation verify bearing_register-0.1.0a1-py3-none-any.whl \
    -R BearingQuest/risk-register \
    --signer-workflow BearingQuest/risk-register/.github/workflows/release.yml \
    --source-ref refs/tags/v0.1.0a1
```

PyPI shows the SHA-256 of each file on the "Download files" page. It should match the file on the
release.

## Links

- Source: https://github.com/BearingQuest/risk-register
- User manual: https://github.com/BearingQuest/risk-register/blob/main/docs/manual/README.md
- Changelog: https://github.com/BearingQuest/risk-register/blob/main/CHANGELOG.md
- Security policy: https://github.com/BearingQuest/risk-register/blob/main/.github/SECURITY.md
- Licence: Apache-2.0, https://github.com/BearingQuest/risk-register/blob/main/LICENSE

<p align="center">
  <a href="https://bearingquest.com">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/readme/bearing-quest-lockup-on-dark.svg">
      <img alt="Bearing Quest" src="docs/readme/bearing-quest-lockup-on-light.svg" width="220">
    </picture>
  </a>
</p>

<h1 align="center">Bearing Register</h1>

<p align="center">
  An open-source, GRC-as-code risk register.<br>
  Part of the <a href="https://bearingquest.com">Bearing Quest</a> project family.
</p>

<p align="center">
  <a href="https://github.com/BearingQuest/risk-register/actions/workflows/ci.yml"><img alt="CI status" src="https://github.com/BearingQuest/risk-register/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/BearingQuest/risk-register"><img alt="OpenSSF Scorecard" src="https://api.scorecard.dev/projects/github.com/BearingQuest/risk-register/badge"></a>
  <a href="https://pypi.org/project/bearing-register/"><img alt="PyPI version" src="https://img.shields.io/pypi/v/bearing-register"></a>
  <img alt="Status: alpha" src="https://img.shields.io/badge/status-alpha-7A4A00">
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-1B365D"></a>
  <img alt="Python 3.14 or newer" src="https://img.shields.io/badge/python-3.14+-1B365D">
</p>

Each risk, issue, finding, control and acceptance is a YAML file in a Git repository. Changes
arrive as pull requests, and the `brg` command-line tool checks them, on your computer and in
the GitHub workflow it sets up. There is no server to run: the register is your
repository.

> [!IMPORTANT]
> Alpha: not ready for real use. `brg` can set up a register, add, edit and renumber records,
> and check them. Scoring, approvals, reminders, reports, the website and the sample register
> are not built yet.

<p align="center">
  <img alt="Terminal demo with made-up data: brg new asks five questions and writes a risk as a YAML file, then brg lint checks the register and reports 0 errors and 0 warnings." src="docs/readme/demo.gif" width="800">
</p>

## Install

It needs [uv](https://docs.astral.sh/uv/) and Python 3.14, and runs on macOS and Linux.

```console
$ uv tool install bearing-register
$ brg --version
```

To check that a release came from this repository, see "Check a download" on the
[PyPI page](https://pypi.org/project/bearing-register/).

## Try it

This is a local try-out in a new folder.

```console
$ git init -b main my-register
$ cd my-register
$ brg init
$ git add -A && git commit -m "Set up the register"
$ git switch -c add-first-risk
$ brg new
$ brg lint
```

`brg init` and `brg new` ask questions. Choose "Start empty" in `brg init`, because the
sample register isn't available yet. In a real register, the setup files reach `main`
through a pull request, as the closing text of `brg init` says; the commit on `main`
here only stands in for that. New records belong on a branch that starts from `main`.

The [user manual](docs/manual/README.md) has a page for each role and a how-to for each task.

## How it works

```mermaid
flowchart LR
  subgraph local["Your computer"]
    brg["brg new, brg edit"] --> files["YAML records<br/>on a branch"]
    files --> check["brg lint"]
  end
  subgraph repo["Your GitHub repository"]
    pr["Pull request"] --> ci["Workflow:<br/>brg lint and gitleaks"]
    ci --> review{"A person reviews<br/>and merges"}
    review --> main["main:<br/>the register and its history"]
  end
  check -->|"you push"| pr
  pypi["PyPI"] -->|"one exact version of brg"| ci
```

- `brg` makes no network calls, and it never commits or pushes: you do.
- The workflow gets a read-only token and no secrets, and pins every action to a commit.
- `brg` does not enforce approvals. The pull request review is the approval, and
  [setting up a register](docs/manual/how-to/set-up-a-register.md) covers the GitHub settings that
  make the checks and the review required.

The approved requirements are in [docs/PRD.md](docs/PRD.md) and the design in
[docs/design.md](docs/design.md).

## Commands

| Command | What it does |
| --- | --- |
| `brg init` | Sets up an empty register and its GitHub workflow, CODEOWNERS and pull request template. |
| `brg new` | Adds a risk, an issue or a finding. |
| `brg edit <ID>` | Adds the fields a record's next status needs. |
| `brg renumber <ID>` | Gives a record on this branch the next free ID and updates every reference to it. |
| `brg lint` | Checks the register: schema, file names and rules. |
| `brg explain [code]` | Shows a lint rule, why it exists and a passing and a failing example. `--list` lists every rule. |
| `brg evidence hash <file>` | Prints a file's SHA-256 in lowercase hex, and nothing else. The file isn't stored. |

Run `brg <command> --help` for a command's options, or see the [command
reference](docs/manual/reference/commands.md). Which command to use when, and the rule that
`brg new`, `brg edit` and `brg renumber` never run on the default branch, are in the [user
manual](docs/manual/README.md). The fields of each record type are in
[docs/fields.md](docs/fields.md).

Exit codes: `0` the command finished; `1` `brg lint` found an error (also `brg init` when
you choose the sample register, which isn't available yet); `2` a usage error or a refusal,
with a plain message; `130` you ended the questions with Ctrl-C or Ctrl-D, and nothing was
saved.

## Configuration

Settings are read from environment variables with the `BRG_` prefix. An invalid value stops the command with an
error that names the setting, not its value.

| Variable | Default | Allowed values |
| --- | --- | --- |
| `BRG_LOG_LEVEL` | `CRITICAL` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |

Logs are JSON, one object per line, on stderr, each with a request ID. They
never include secrets or free text from users. brg shows no log lines unless the
variable is set to a lower level; `ERROR` adds one JSON line when a command fails.

## Development

From a clone of this repository:

```console
$ uv sync
$ uv run brg --version
```

### Checks

```console
$ make help    # list the targets
$ make check   # ruff lint, ruff format check, mypy (strict), pytest in parallel with an 85% coverage floor, then the walkthrough
$ make audit   # pip-audit every package locked in uv.lock, as CI does
$ make hooks   # use .githooks/pre-push, which runs gitleaks on the commits being pushed
$ make manual   # regenerate the manual's command and lint-rule pages from the code
$ make walkthrough   # play brg init, new, edit and renumber in a real terminal; PASS or FAIL per scenario
$ make mutate MUTANTS=tests/mutation/mutants/pr16.py   # run each mutant against its tests; CAUGHT or SURVIVED
$ make sbom   # write build/sbom.cdx.json, the runtime dependencies as CycloneDX
$ make install-check   # build, install the wheel in a clean environment and run brg from it
```

CI (`.github/workflows/ci.yml`) runs six jobs on every pull request and every
push to `main`: `check`, `gitleaks`, `semgrep`, `pip-audit`, `zizmor` and
`install-check`. `.github/rulesets/main.json` requires the first five.
`install-check` builds the wheel, installs only the wheel in a clean environment
and runs `brg` from it (`make install-check`); it isn't required. The ruleset
files are for the owner to apply; nothing in this repository applies them.

Six more workflows and a Dependabot config run alongside CI; none is a required
check. `release.yml` turns a `v*` tag into a draft GitHub release with the wheel,
the sdist and an SBOM, each with a build-provenance attestation; `pypi.yml` uploads
a published release's wheel and sdist to PyPI with Trusted Publishing, after the
maintainer approves; `autofix-notice.yml` comments on an open pull request when a push to its branch is
an auto-fix commit, `pip-audit-daily.yml` audits `uv.lock` every day, `scorecard.yml` runs OpenSSF
Scorecard on `main` and weekly, `claude-review.yml` leaves an automated review on each
non-draft pull request, and `dependabot.yml` proposes weekly updates for `uv` and
GitHub Actions with a 7-day cooldown.

Dependencies are exact-pinned and locked in `uv.lock`. `[tool.uv] exclude-newer =
"7 days"` makes `uv lock` ignore releases newer than seven days.

## License

Apache-2.0. See [LICENSE](LICENSE).

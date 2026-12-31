# Changelog

## Unreleased

- README: install from PyPI, a terminal demo and a diagram. Wording fixes on the PyPI page.

## 0.1.0a1

The first alpha. It is not ready for real use.

### What works

- `brg init` sets up an empty register: `bearing.yaml`, `roles.yaml`, `appetite.yaml`, a GitHub
  workflow, CODEOWNERS and a pull request template.
- `brg new` adds a risk, an issue or a finding, or asks the Not sure questions.
- `brg edit <ID>` adds the fields a record's next status needs.
- `brg renumber <ID>` gives a record on your branch the next free ID and updates every reference.
- `brg lint` checks the register: schema, lifecycle gates, links, text safety, duplicate IDs and
  the comparison with the default branch.
- `brg explain` shows each lint rule with a passing and a failing example.
- `brg evidence hash <file>` prints a file's SHA-256.
- `brg init` accepts an alpha, beta or release-candidate version, so the workflow it writes can pin
  this alpha.

### Known limits

- macOS and Linux only, and Python 3.14 or newer.
- The sample register is not available: choosing it in `brg init` writes nothing and exits 1.
- brg does not enforce approvals. Moving a risk to `accepted` is checked only for an active
  acceptance; the pull request review is the approval.
- The workflow `brg init` writes installs `brg` from PyPI at the version that wrote it, so it can
  only run once that version is on PyPI.
- Alphas may change file formats, messages and lint rules without notice.

### Not built

- Scoring, the FAIR engine and `brg estimate`.
- `brg verify-approvals`, tier authority, locked records and acceptance limits and expiry.
- `brg due` and its reminders, change summaries, the website and the sample register.

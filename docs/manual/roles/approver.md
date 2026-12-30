# Approver

You approve changes for a role: the owning role of a record, or the governance role for the High and Critical tiers. Approvers are roles in `roles.yaml`, and people are matched to roles by GitHub username.

## What works today

- `roles.yaml` lists who may approve what. `brg init` writes a starting version: Low and Medium start as the owning role, and High and Critical start as the governance role. The register maintainer reviews it before the first risk.
- The generated CODEOWNERS covers only the governed files: `bearing.yaml`, `roles.yaml`, `appetite.yaml` and the `.github/` folder. It names only the governance role. Nobody is asked automatically to review a record file today, so someone has to ask you.
- Bearing does not enforce approvals. Your review of the proposed change is the approval. When a risk is moved to `accepted`, `brg edit` prints a note that says so. See [Move a record forward](../how-to/move-a-record-forward.md#accepted).
- Before you approve, you can ask the register maintainer for a lint run. It shows errors and warnings on the records. See [Check the register](../how-to/check-the-register.md).

## Worth reading

1. [Move a record forward](../how-to/move-a-record-forward.md), for what each status needs.
2. [Check the register](../how-to/check-the-register.md), to read a lint finding.
3. [Lint rules](../reference/lint-rules.md), when a finding names a rule.

## Planned

Checking approvals with `brg verify-approvals`, tier authority, the block on approving your own change, locked records and expiring acceptances are in the [PRD](../../PRD.md#4-scope-by-version). None of them is built.

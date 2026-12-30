# Auditor

You read the register and its history. The register is a Git repository of YAML files, so every change to a record, and who made it, is in its history.

## What works today

- Read the record files and the [field reference](../../fields.md) that explains them.
- Read the history of the repository for who changed what, and when. A change normally reaches the register as a proposed change, and its review is on the Git host.
- Run `brg lint` for the register's checks, and `brg explain` to see why a rule exists. See [Check the register](../how-to/check-the-register.md).
- Check that an evidence file is the one that was recorded: `brg evidence hash` prints the file's hash for you to compare with the one in the record. See [Record evidence](../how-to/record-evidence.md). The hash proves only that a file matches the one hashed.

## Worth reading

1. [Check the register](../how-to/check-the-register.md).
2. [Record evidence](../how-to/record-evidence.md), for what the hash does and does not show.
3. [Lint rules](../reference/lint-rules.md), for what is checked.

## Planned

The read-only website, `brg history`, `brg snapshot`, `brg audit-export` and report packs are in the [PRD](../../PRD.md#4-scope-by-version). None of them is built.

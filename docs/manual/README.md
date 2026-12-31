# Bearing Register user manual

Bearing Register is an open-source, GRC-as-code risk register. Each risk, issue, finding, control and acceptance is a YAML file in a Git repository, and the `brg` command-line tool checks the register's rules. brg is an alpha and is not ready for real use: this manual describes what `brg` does today, and nothing that is only planned.

The approved requirements are in [docs/PRD.md](../PRD.md). Install and try it out from a clone with the steps in the [README](../../README.md#try-it).

## How to read the examples

- The company in the examples is Lantern Bay Software. It is fictional. Links in examples use example.com.
- What `brg` prints is shown as text, in blocks marked `text`, exactly as it prints it. It can be copied and searched. File names, IDs, roles, counts and amounts are the example register's, and yours will differ.
- In a `text` block, what you type follows ` » `. A line that is only text in angle brackets, such as `<the other roles in the list>`, stands for lines the manual leaves out.
- A line that starts with `$` is a command you run. If you run `brg` from a clone of this repository, put `uv run` in front of it.

## Pick your role

- [Register maintainer](roles/register-maintainer.md): sets up the register, adds and edits records, runs lint.
- [Risk owner](roles/risk-owner.md): owns risks and reviews proposed changes to them.
- [Approver](roles/approver.md): approves what the register's roles ask them to.
- [Auditor](roles/auditor.md): reads the register and its history.

## How-to

- [Set up a register](how-to/set-up-a-register.md): use it once, in a new Git repository.
- [Add a record](how-to/add-a-record.md): use it for each new risk, issue or finding.
- [Move a record forward](how-to/move-a-record-forward.md): use it when a record reaches its next status.
- [Check the register](how-to/check-the-register.md): use it before you commit, and when CI fails.
- [Fix an ID clash](how-to/fix-an-id-clash.md): use it when two branches took the same record ID.
- [Record evidence](how-to/record-evidence.md): use it when an assessment rests on a file.

## Reference

- [Commands](reference/commands.md): every command, argument and option. Generated.
- [Lint rules](reference/lint-rules.md): every rule, why it exists and how to fix it. Generated.
- [Field reference](../fields.md): every field of every record and config file. Generated.

## Planned

Scoring, approvals, reminders, reports, the website and the sample register are not built yet. They are listed by version in [section 4 of the PRD](../PRD.md#4-scope-by-version).

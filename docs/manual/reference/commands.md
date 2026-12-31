# Command reference

This page is generated from the `brg` command line by `make manual`. Don't edit it by hand.
Run `brg <command> --help` to see the same text in a terminal. For what each command asks and
prints, see the [how-to pages](../README.md#how-to). The exit codes are in the
[README](../../../README.md#commands).

## Before any command

Bearing Register: an open-source, GRC-as-code risk register.

| Option | Value | Default | Description |
| --- | --- | --- | --- |
| `--version` | no value | off | Print the package version and exit. |

## brg init

Usage: `brg init [OPTIONS]`

Set up an empty register and its GitHub workflow, CODEOWNERS and pull request template.

| Option | Value | Default | Description |
| --- | --- | --- | --- |
| `--root` | path | none | The folder to set up. Default: the current folder (never searched for). |
| `--default-branch` | text | none | The default branch's name. Default: the remote's HEAD; brg asks if there is none. |

## brg new

Usage: `brg new [OPTIONS]`

Add a risk, an issue or a finding. Refuses on the default branch: create a branch first.

| Option | Value | Default | Description |
| --- | --- | --- | --- |
| `--root` | path | none | The register folder. Default: the current folder (never searched for). |
| `--default-branch` | text | none | The default branch's name, which brg never writes to. Default: the remote's HEAD, then the default_branch in bearing.yaml. |

## brg edit

Usage: `brg edit [OPTIONS] RECORD_ID`

Add the fields a record's next status needs. Refuses on the default branch.

| Argument | Required | Description |
| --- | --- | --- |
| `RECORD_ID` | yes | The record's ID, for example R-0042. |

| Option | Value | Default | Description |
| --- | --- | --- | --- |
| `--root` | path | none | The register folder. Default: the current folder (never searched for). |
| `--default-branch` | text | none | The default branch's name, which brg never writes to. Default: the remote's HEAD, then the default_branch in bearing.yaml. |

## brg renumber

Usage: `brg renumber [OPTIONS] RECORD_ID`

Give a record on this branch the next free ID and update every reference to it.

| Argument | Required | Description |
| --- | --- | --- |
| `RECORD_ID` | yes | The record's ID, for example R-0042. |

| Option | Value | Default | Description |
| --- | --- | --- | --- |
| `--root` | path | none | The register folder. Default: the current folder (never searched for). |
| `--default-branch` | text | none | The default branch's name, which brg never writes to. Default: the remote's HEAD, then the default_branch in bearing.yaml. |

## brg lint

Usage: `brg lint [OPTIONS]`

Check the register: schema, file names and rules. Exit 1 if any error is found.

| Option | Value | Default | Description |
| --- | --- | --- | --- |
| `--root` | path | none | The register folder. Default: the current folder (never searched for). |
| `--default-branch` | text | none | The default branch to compare with. Default: the remote's HEAD, then the default_branch in bearing.yaml. |
| `--require-baseline` | no value | off | Fail, not warn, when the default branch can't be read. |

## brg explain

Usage: `brg explain [OPTIONS] [CODE]`

Show a lint rule, why it exists and a passing and a failing example.

| Argument | Required | Description |
| --- | --- | --- |
| `CODE` | no | A rule code, such as BRG-E108 or e108. |

| Option | Value | Default | Description |
| --- | --- | --- | --- |
| `--list` | no value | off | List every rule. |

## brg evidence

Usage: `brg evidence COMMAND`

Work with evidence files.

Subcommands:

- `brg evidence hash`

## brg evidence hash

Usage: `brg evidence hash FILE`

Print a file's SHA-256 in lowercase hex, and nothing else. The file isn't stored.

A symlink you name is followed.

The hash proves only that a file matches the one hashed.

Record in the evidence entry who collected the file and where the hashed copy is kept.

| Argument | Required | Description |
| --- | --- | --- |
| `FILE` | yes | The evidence file to hash. |

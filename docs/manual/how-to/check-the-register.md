# Check the register

## When you need it

Before you commit a change to the register, and when a check fails in CI. `brg lint` reads every record and config file and reports what is wrong. `brg explain` tells you what a rule means.

## Steps

1. Run lint in the register's folder.

   ```console
   $ brg lint --require-baseline
   ```

   `--require-baseline` makes lint fail, and not only warn, when it can't read the default branch to compare with. Use it before you open a pull request, as the generated workflow does. Without it a missing default branch is a warning.

2. Read each finding. It names the rule, the file and line, and one sentence about what is wrong, and then a fix line.

   ```text
   <error BRG-E111 issues/I-0001-backups-failed-for-three-nights.yaml:9>: The reference at <`risks[0]`> names a record that isn't in the register.
     Fix: Correct the ID, or add the record it names.
   <1 error, 0 warnings in 2 records checked>
   ```

   The last line counts the errors, the warnings and the records checked. A finding names a field and never a value from your file.

3. Look up a rule you don't know.

   ```console
   $ brg explain BRG-E111
   ```

   The code can be written in any case and without the `BRG-`, so `e111` works. The output has the rule's title, why it exists, the fix, a passing example and a failing example.

   ```console
   $ brg explain --list
   ```

   lists every rule with its severity and title. The same text, without the examples, is in the [lint rules](../reference/lint-rules.md).

## Errors and warnings

An error means the register breaks a rule, and `brg lint` exits with 1. A warning is worth a look, and the exit code stays 0. A rule's code says which it is: `BRG-E` is an error and `BRG-W` is a warning. For example:

```text
<warning BRG-W120 risks/R-0002-attacker-signs-in-with-a-stolen-password.yaml:4>: This new record's title is close to the title of the record in <risks/R-0001-attacker-signs-in-with-a-stolen-password.yaml>.
  Fix: Check whether the two describe one risk. If they do, update the existing record instead of adding this one; if they do not, change the title to say what sets this one apart.
```

When lint finds nothing it prints only the totals line, and exits with 0.

```text
<0 errors, 0 warnings in 2 records checked>
```

## Options

- `--root <folder>`: the register's folder. The default is the current folder, and brg never searches upward.
- `--default-branch <name>`: the branch to compare with. The default is the remote's HEAD, then `default_branch` in `bearing.yaml`. The setting in `bearing.yaml` comes last because a pull request can edit it.
- `--require-baseline`: described above.

All options are in the [commands reference](../reference/commands.md#brg-lint).

## What can go wrong

```text
brg lint: no bearing.yaml here; run brg init or pass --root
```

An unknown code in `brg explain` prints:

```text
No rule <BRG-E999>.
Did you mean <BRG-E109, BRG-E410, BRG-E405>?
Run `brg explain --list` to see every rule.
```

- **No `bearing.yaml`.** Run lint in the register's folder, or pass `--root`.
- **The default branch can't be read**, for example in a shallow clone or a folder with no remote. Without `--require-baseline`, lint warns (BRG-W301) and skips the checks that compare with it. With the flag it fails (BRG-E301).
- **An unknown code** in `brg explain`. It suggests close codes and exits with 2.
- **A reserved code.** Some codes are held back for a later version. `brg explain` says so.

The exit codes are listed in the [README](../../../README.md#commands).

## Where next

[Fix an ID clash](fix-an-id-clash.md) if lint shows BRG-E105 or BRG-E106. [Record evidence](record-evidence.md) for evidence links.

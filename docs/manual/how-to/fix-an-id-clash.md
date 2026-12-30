# Fix an ID clash

## When you need it

When lint reports that two records have one ID. This happens when two branches each take the next free ID, for example R-0001, and one is merged first.

- **BRG-E106**: your branch adds an ID that the default branch already holds.
- **BRG-E105**: two files in the working tree carry one ID.

`brg renumber` gives your record the next free ID, moves its file, and updates every reference to it.

## What it does and does not do

- It never changes a record that is already on the default branch. A merged ID never changes, so it refuses to renumber one.
- It rewrites every field that holds the record's ID, in every file, for example an issue's `risks` list.
- It never changes free text. If the old ID appears in a title or a description, it lists the place and leaves it for you.
- If two files on your branch hold the ID and neither is on the default branch, it asks which one to renumber, and then rewrites no reference, because a reference could mean either. It lists each reference instead.
- It rewrites the files it touches in brg's standard layout, and asks first if one is not in it.

## Before you start

You need a branch that is not the default branch, as for [Add a record](add-a-record.md#before-you-start). Files that will change must not contain a YAML comment, because brg would drop it. Remove the comment first.

## Steps

1. Run `brg renumber` with the ID that clashes.

   ```console
   $ brg renumber R-0001
   ```

2. If two new files hold the ID, choose which record to give a new ID.

   ```text
   More than one file holds that ID. Which record do you want to give a new ID?
     1. <risks/R-0001-attacker-signs-in-with-a-stolen-password.yaml>
     2. <risks/R-0001-reused-passwords.yaml>
   Enter a number: » 1
   ```

3. If a file brg will rewrite is not in its standard layout, it lists the files and asks. The answer is no unless you type `y`.

   ```text
   These files are not in brg's standard layout. brg will rewrite them in that layout, with the same content:
     <risks/R-0001-attacker-signs-in-with-a-stolen-password.yaml>
   Go on? (y/n): » y
   ```

4. Run lint, then commit the change on your branch.

   ```console
   $ brg lint --require-baseline
   ```

## What you should see

```text
Renumbered <R-0001> to <R-0002>
  <risks/R-0001-attacker-signs-in-with-a-stolen-password.yaml> -> <risks/R-0002-attacker-signs-in-with-a-stolen-password.yaml>
  updated <issues/I-0001-backups-failed-for-three-nights.yaml>: <risks[]>
Next: run brg lint --require-baseline, then commit it on this branch and open a pull request.
```

When it left references or mentions alone, it lists them:

```text
Not changed, because two files held <R-0001> and a reference could mean either (check each by hand):
Not changed, because they are in free text (check them by hand):
```

## What can go wrong

Each refusal prints one line, changes nothing, and exits with 2.

```text
brg <renumber>: you are on the default branch; create a branch first, then run brg <renumber> again
brg renumber: that record is already on the default branch, and a merged ID never changes; nothing was written
brg renumber: there is no record with that ID in this register
brg renumber: that record's file has an error brg lint reports besides its ID clash; fix it first, then run brg renumber
brg renumber: brg could not read the default branch, so it can't tell which records are merged; nothing was written. Pass --default-branch, or run brg lint to see what is wrong
brg renumber: these record files do not load, so brg can't see their references; nothing was written. Run brg lint to see what is wrong with them:
brg renumber: these files have a comment, and brg would drop it when it rewrote them; nothing was written. Move the comments out of them, then run brg renumber again:
brg renumber: the default branch holds that ID, but none of the files here is the one it holds, so brg can't tell which to renumber; run brg lint to see them
brg renumber: a record file changed while brg was working; nothing was written. Run brg renumber again
```

If you press Ctrl-C or Ctrl-D, nothing is changed and the exit code is 130. If the command is stopped part way and not by Ctrl-C, see the next section.

The exit codes are listed in the [README](../../../README.md#commands).

## If a run was stopped part way

Ctrl-C, an error and a failed write all put everything back. A run that is killed, for example by the operating system or a lost connection, can't. If that happens between making the new file and removing the old one, the same record is in two files under two IDs: the old ID and the new one.

**Don't run `brg renumber` again.** It would make a second copy under the next ID. Mend it by hand:

1. Look at the files. The old file has the old ID in its name, and the new file has the new ID.

   ```console
   $ git status --short
   ```

   Lint may show only a warning that two titles are close (BRG-W120), and, if the old ID was a clash, BRG-E106 on the old file. The fix line of BRG-E106 tells you to run `brg renumber`; in this state, don't.

2. Search the record files for the old ID. Every hit is a reference or a mention that may not have been rewritten.

   ```console
   $ grep -rn "R-0001" risks issues findings controls acceptances
   ```

3. For each hit, decide which record it means. If it means the record you renumbered, change it to the new ID. If the ID now belongs to a different record on the default branch, leave a hit that means that record as it is.

4. Delete the old file, the one named with the old ID that you were renumbering.

5. Run lint and commit.

   ```console
   $ brg lint --require-baseline
   ```

Step 3 matters because lint can't tell which record a leftover reference meant. If the old ID is free, a reference that was not rewritten becomes BRG-E111 once the old file is gone, and lint finds it. If the default branch holds that ID for another record, and your branch has that record's file (after you merge the default branch in, for example), lint finds nothing: the reference is valid, and it points at the other record.

## Where next

[Check the register](check-the-register.md).

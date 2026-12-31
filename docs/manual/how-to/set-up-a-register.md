# Set up a register

## When you need it

Once, for a new register. For Lantern Bay Software, say, you start with an empty Git repository and end with the configuration files, the folders for records, a GitHub workflow, a CODEOWNERS file and a pull request template.

## Before you start

- Python 3.14 and `brg` installed. The install steps are near the top of the [README](../../../README.md), and `brg --version` should print a version. brg is an alpha: it is not ready for real use.
- A Git repository, and you are in its top folder. `brg init` refuses anywhere else. A local try-out from a clone is in the [README](../../../README.md#try-it).
- At least one commit on the default branch. If the repository has no commits, first commit something small, such as a README, on the default branch and push it. Without that there is no default branch for the setup files to be merged into.
- An empty folder is not required, but a folder that already holds `bearing.yaml`, `roles.yaml` or `appetite.yaml`, or the generated workflow, CODEOWNERS or pull request template, is refused.

## Steps

1. Run the command.

   ```console
   $ brg init
   ```

2. Choose to start empty. The sample register is not available yet: choosing it prints a message, writes nothing and exits with 1.

3. Choose the roles that own risks. The first question lists nine roles from the Lantern Bay sample and "Add your own". Choose one, then choose more, and choose Done when the list is complete.

4. Give the GitHub usernames for each role you chose, separated by commas.

5. If you chose more than one role, choose the governance role. It approves changes to roles, appetite and mode, and the High and Critical tiers.

6. Give the three loss amounts, in dollars, where Medium, High and Critical start. They must be above 0 and rise.

7. Give the default branch's name, if brg can't find it from the remote.

This is a shortened run for two roles:

```text
Start an empty register, or copy the sample?
  1. Start empty
  2. Copy the Lantern Bay sample
Enter a number: » 1
Which role owns risks in this register?
  1. Security
  <the other roles in the list>
  10. Add your own
Enter a number: » 1
Which other role owns risks? Choose Done when the list is complete.
  1. IT Operations
  <the other roles in the list>
Enter a number: » 4
Which other role owns risks? Choose Done when the list is complete.
  <the remaining roles in the list>
  9. Done
Enter a number: » 9
GitHub usernames of the security role, separated by commas: » alice-dev, bob
GitHub usernames of the finance role, separated by commas: » carol
Which role is the governance role? It approves changes to roles, appetite and mode, and the High and Critical tiers.
  1. security
  2. finance
Enter a number: » 1
Where does Medium start? Loss in dollars, such as 100000: » 100000
Where does High start? Above that, such as 1000000: » 1000000
Where does Critical start? Above that, such as 5000000: » 5000000
What is the default branch called?: » main
```

## What you should see

`brg init` writes the files and says what is left to do. Nothing is committed or pushed.

```text
Wrote:
  bearing.yaml
  roles.yaml
  appetite.yaml
  .github/workflows/bearing.yml
  .github/CODEOWNERS
  .github/pull_request_template.md
  risks/, issues/, findings/, controls/ and acceptances/ (empty)

Before the first risk:
  1. Review the approvers in roles.yaml. Low and Medium start as the owning role; High and Critical start as the governance role.
  2. Make the `lint` and `gitleaks` checks required on your Git host.
  3. In the ruleset for "main", turn on "Require branches to be up to date before merging" (a second pull request is then re-checked after the first merges).
  4. In the same ruleset, turn on "Require review from Code Owners". Until then .github/CODEOWNERS only requests reviews.

The new files must reach the default branch through a pull request. brg did not commit or push.
The workflow in .github/workflows/bearing.yml installs brg 0.1.0a1 from PyPI. It can only run once that version is on PyPI.
```

Do items 1, 3 and 4 on that list now. Commit the new files on a branch and open a pull request, as the last lines say, and let the checks run on it once. GitHub lists a check as one you can require only after it has run once, so do item 2 after that first run. Until then the checks run but don't block a merge. The `lint` job installs `brg` from PyPI at the version that wrote the workflow, so it can only run once that version is on PyPI. The generated CODEOWNERS covers only `bearing.yaml`, `roles.yaml`, `appetite.yaml` and `.github/`, and names only the governance role; it does not ask anyone to review a record file.

## What can go wrong

Each refusal prints one line and writes nothing, and the exit code is 2.

```text
brg init: brg init runs at the top of a git working tree: run `git init` first, or change to the repository's top folder
brg init: bearing.yaml: already exists; brg init changed nothing
brg init: too many answers brg could not use; nothing was written
```

- **Not the top of a working tree.** Run `git init`, or change to the repository's top folder.
- **A target already exists.** The line names the path. Move or remove that file, or use another folder.
- **Three answers brg can't use** to one question. Start again.
- **You press Ctrl-C or Ctrl-D.** Nothing is written, and the exit code is 130.
- **You choose the sample.** It prints `The sample register is not available yet. Nothing was written.` and the exit code is 1.

The exit codes are listed in the [README](../../../README.md#commands).

## Where next

[Add a record](add-a-record.md).

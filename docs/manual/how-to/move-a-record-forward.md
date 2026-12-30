# Move a record forward

## When you need it

When a record reaches its next status, for example a risk that is identified and has now been assessed. `brg edit` shows the statuses the record may move to, asks only for the fields that status needs and the record lacks, and writes the change.

## The statuses

Each type of record has its own statuses. A risk moves one step forward, or back to active from accepted or monitored. From any of its five working statuses it can go to closed or superseded. Nothing moves out of closed or superseded, and skipping a step is refused.

```mermaid
flowchart LR
    identified --> assessing
    assessing --> active
    active --> accepted
    active --> monitored
    accepted --> active
    monitored --> active
    any["identified, assessing, active, accepted or monitored"] --> closed
    any --> superseded
```

In words: a risk moves one step forward: identified, assessing, active, then accepted or monitored. From accepted or monitored it can go back to active. From any of those five it can go to closed or superseded, and nothing moves out of closed or superseded. Skipping a step is refused. Whether `accepted` is offered also depends on an acceptance record, below.

| Record | Statuses and moves |
| --- | --- |
| Risk | The diagram above. |
| Issue | open, then closed or superseded. |
| Finding | open, then closed or superseded. |
| Control | planned, then active, then closed or superseded. |
| Acceptance | active, then closed or superseded. |

The moves are judged against the default branch: the statuses offered are the ones allowed from the status the record had where your branch started.

## Before you start

You need a branch that is not the default branch, as for [Add a record](add-a-record.md#before-you-start). The record must have loaded without errors in its own file, and its file must not contain a YAML comment, because `brg edit` would drop it when it rewrites the file.

## Steps

1. Run `brg edit` with the record's ID.

   ```console
   $ brg edit R-0001
   ```

2. If the file is not in brg's standard layout, it asks first. The answer is no unless you type `y`.

   ```text
   This file is not in brg's standard layout. brg will rewrite it in that layout, with the same content. Go on? (y/n): » y
   ```

3. Choose the status. The list shows only the moves allowed.

   ```text
   <R-0001> is <identified>. Move it to
     1. assessing
     2. closed
     3. superseded
   Enter a number: » 1
   ```

4. Answer what that status needs. Each question is asked only if the record lacks the field.

5. Run `brg lint --require-baseline`, then commit and open a pull request.

### What each status needs

- **assessing** needs a category.

  ```text
  Category
    <1. Governance and strategy (governance-and-strategy)>
    <the other categories>
  Enter a number: » 3
  ```

- **active** needs the current controls, a response and the reason for it.

  ```text
  Current controls: what is in place today that keeps this risk where it is?: » Password policy and a lockout after five tries.
  Response
    1. Accept: live with it as it is
    2. Avoid: stop doing what causes it
    3. Mitigate: reduce it with planned actions
    4. Transfer: pass it on, for example to an insurer
    5. Share: split it with a partner
  Enter a number: » 1
  Rationale: the reason for this response, in a sentence: » The exposure is small and a fix costs more than it saves.
  ```

- **active with Mitigate** also asks for the target likelihood and impact once the treatment is done, then each treatment action: what will be done, its owning role, and its milestones with due dates.

  ```text
  Action <1>: what will be done: » Roll out a password manager
  Action <1>: milestone <1>: what is done by then: » Pick the product
  Action <1>: milestone <1>: due date (<YYYY-MM-DD>): » 2027-03-31
  Add another milestone for this action? (y/n): » n
  Add another treatment action? (y/n): » n
  ```

- **active with Transfer** asks for the transfer details, such as the insurer or the contract.
- **closed** asks for nothing.
- **superseded** asks which record replaces it.

### Accepted

`accepted` is offered only when an active acceptance record names the risk. Without one, `brg edit` says so before the menu.

```text
accepted is not offered: an active acceptance record that names this risk is needed first.
```

When a risk is moved to `accepted`, brg does not enforce approvals. Your pull request review is the approval, and `brg edit` prints a note to say so.

```text
Note: brg does not enforce approvals. The pull request review is the approval for this move.
```

## What you should see

`brg edit` reads the file again, refuses if its bytes changed while it asked, and writes once. It writes the new status and the fields it asked for, and never the computed values.

```text
Updated <risks/R-0001-attacker-signs-in-with-a-stolen-password.yaml>
  status <identified to assessing · added category>
Next: commit it on this branch and open a pull request. brg lint checks it there.
```

## What can go wrong

Each refusal prints one line, writes nothing, and exits with 2.

```text
brg edit: that record is closed or superseded, and brg does not change it
brg edit: there is no record with that ID in this register
brg <edit>: you are on the default branch; create a branch first, then run brg <edit> again
```

- **The ID isn't one.** A record ID looks like R-0042: a prefix, a dash and at least four digits.
- **The record is closed or superseded.** brg does not change it.
- **The file has a comment.** Move the comment out first.
- **The file has an error of its own**, or did not load. Run `brg lint`, fix it, and try again.
- **The file changed while brg was asking.** Nothing was written. Run `brg edit` again.
- **You press Ctrl-C or Ctrl-D.** Nothing is written, and the exit code is 130.

The exit codes are listed in the [README](../../../README.md#commands).

## Where next

[Check the register](check-the-register.md).

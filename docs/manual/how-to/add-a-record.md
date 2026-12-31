# Add a record

## When you need it

For each new risk, issue or finding. A risk is something that could go wrong, an issue is something that has already gone wrong, and a finding is a problem an audit, test or review found. If you are not sure which, `brg new` asks a few yes or no questions.

## Before you start

You need a branch that is not the default branch. `brg new`, `brg edit` and `brg renumber` refuse to run on the default branch, and on a detached HEAD, so they never write there. A record reaches the register through a pull request from your branch.

```mermaid
flowchart LR
    main["Default branch"] --> branch["Make a branch"]
    branch --> change["brg new, brg edit or brg renumber"]
    change --> lint["brg lint --require-baseline"]
    lint --> pr["Commit and open a pull request"]
    pr --> review["Review and CI checks"]
    review --> merge["Merge: the record is in the register"]
```

In words: start from the default branch and make a branch. Use `brg new`, `brg edit` or `brg renumber` on it. Run `brg lint --require-baseline`, commit, and open a pull request. Review and the CI checks run on the pull request, and merging puts the record in the register. brg never commits, pushes or merges.

## Steps

1. Make a branch.

   ```console
   $ git switch -c add-first-risk
   ```

2. Run `brg new` and choose what you are adding.

   ```console
   $ brg new
   ```

   ```text
   What are you adding?
     1. Risk: something that could go wrong
     2. Issue: something that has already gone wrong
     3. Finding: a problem an audit, test or review found
     4. Not sure: answer a few yes/no questions instead
   Enter a number: » 1
   ```

3. Answer the questions for what you chose. Each is described below.

4. Run `brg lint --require-baseline`, then commit and open a pull request. See [Check the register](check-the-register.md).

### A risk: five answers

A title, what could happen in one sentence ("Because [cause], [event], so [consequence]"), the owning role from `roles.yaml`, the likelihood in the next 12 months, and the impact if it happens. The likelihood and impact are chosen from a list of bands. The impact bands come from the three loss amounts you gave in `brg init`; the example below uses 100,000, 1,000,000 and 5,000,000.

```text
1/5 Title: what could go wrong, in a few words: » Attacker signs in with a stolen password
2/5 What could happen? One sentence: Because [cause], [event], so [consequence].: » Because staff reuse passwords, an attacker could sign in to the admin console, so customer data could be exposed.
3/5 Owning role, from roles.yaml
  1. security
  2. finance
Enter a number: » 1
4/5 Likelihood in the next 12 months
  1. Very low: under 0.05 loss events a year
  2. Low: 0.05 to under 0.2 loss events a year
  3. Moderate: 0.2 to under 0.5 loss events a year
  4. High: 0.5 to under 0.9 loss events a year
  5. Very high: 0.9 or more loss events a year
Enter a number: » 3
5/5 Impact if it happens
  1. Very low: under $10,000 a loss
  2. Low: $10,000 to under $100,000 a loss
  3. Moderate: $100,000 to under $1,000,000 a loss
  4. High: $1,000,000 to under $5,000,000 a loss
  5. Very high: $5,000,000 or more a loss
Enter a number: » 4
```

If the title begins like a gap ("No second factor on admin accounts"), `brg new` asks whether to keep it as a risk or switch to a finding, because a risk says what could go wrong.

### An issue: four answers

A title, what happened (a few sentences), when it happened (a date as YYYY-MM-DD, or Enter for today), and the owning role. Then two optional questions, a fix-by date and an incident or ticket link, each skipped with Enter. Then the root-cause questions and the risk it belongs to, both below.

```text
Fix-by date, optional (YYYY-MM-DD, Enter to skip):
Incident or ticket link, optional (https, Enter to skip):
```

### A finding: five answers

A title, what was found, who or what found it (an external audit, an internal review, a scanner and so on, six choices), when it was found, and the owning role. A scanner finding also asks for the scanner's own finding ID. Then the same two optional questions as an issue (a fix-by date and a ticket link), the root-cause questions and the risk it belongs to.

### The root-cause questions

For an issue and a finding, `brg new` asks what caused it, up to five times. After each answer it asks whether someone can act on that cause directly. A yes ends the chain. You may also answer `?` to stop and finish the chain in the file later.

```text
Step 1 of up to 5: What caused this?: » The restore test was never scheduled
Can someone act on this directly? (y/n): » y
```

### The risk it belongs to

An issue or a finding is linked to a risk: choose one of the three closest active risks, name another by ID, or say that no risk applies and give a reason in one sentence. `brg new` never changes the risk's file.

```text
Which risk does this belong to?
  1. R-0001 · Attacker signs in with a stolen password · likelihood moderate, impact high
  2. Another risk, by ID
  3. No risk applies
Enter a number: » 1
```

### Not sure

Choose "Not sure" to answer up to three yes or no questions, in this order. The first yes decides what you are adding: a finding for the first question, an issue for the second and a risk for the third. Then you answer that kind's questions. Three no answers write nothing and exit with 0.

```text
Did an audit, test, scan or review find this? (y/n): » n
Has it already happened? (y/n): » n
Could it happen in the next year? (y/n): » n
No entry is needed. Nothing was written.
```

## What you should see

`brg new` writes one file, once, after the last answer. It prints the path, the status and the next step.

```text
Created risks/R-0001-attacker-signs-in-with-a-stolen-password.yaml
  status identified · horizon 12 months · tier unquantified
Next: commit it on this branch and open a pull request. brg lint checks it there.
```

If you ended a root-cause chain with `?`, the last line says the chain is marked for follow-up instead.

## What can go wrong

Each refusal prints one line and writes nothing, and the exit code is 2.

```text
brg new: you are on the default branch; create a branch first, then run brg new again
brg new: no bearing.yaml here; run brg init or pass --root
```

- **On the default branch.** Make a branch first.
- **No `bearing.yaml`.** Run it in the register's folder, or pass `--root`. A new register starts with [Set up a register](set-up-a-register.md).
- **A link brg won't accept**, in the ticket link or in free text: use https, no user name or password, and no link shortener. It asks again, and three unusable answers stop the command.
- **A character or phrase lint would flag** in any answer. brg refuses it and asks again, without printing it.
- **You press Ctrl-C or Ctrl-D.** Nothing is written, and the exit code is 130.

The exit codes are listed in the [README](../../../README.md#commands).

## Where next

[Check the register](check-the-register.md), then [Move a record forward](move-a-record-forward.md) when the record reaches its next status.

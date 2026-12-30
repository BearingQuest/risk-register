# Record evidence

## When you need it

When a risk's assessment rests on a file, such as a scan report, a policy or an exported screenshot, and you want the record to show which file you looked at.

## What the hash does and does not show

`brg evidence hash` prints a file's SHA-256 and stores nothing. The hash proves only that a file matches the one hashed. It does not show who made the file, that its contents are true, or that it is the latest version.

So the evidence entry should also record who collected it and where the hashed copy is kept. The entry has fields for both: `collected_by` is a role, never a person's name, and the link and the description say where the copy lives. This is requirement R69 in the [PRD](../../PRD.md).

## Steps

1. Get the file you will cite and keep a copy where the link will point to it.

2. Print its hash.

   ```console
   $ brg evidence hash password-audit-2026-12-01.pdf
   3a405aa960b626fbe48ce25427191a0225079327f6394e539e9aa38f38820949
   ```

   The line is the hash in lowercase hexadecimal, and nothing else. If you name a symlink, brg follows it.

3. Add an `evidence` entry to the risk by hand. `brg new` and `brg edit` don't ask for evidence. Put it in the risk's file under `evidence:`.

   ```yaml
   evidence:
     - url: "https://example.com/scans/2026-12-01-password-audit.pdf"
       collected_on: 2026-12-01
       collected_by: security
       description: "Password audit report for the admin console, kept in the audit folder."
       sha256: "3a405aa960b626fbe48ce25427191a0225079327f6394e539e9aa38f38820949"
   ```

   The fields are in the [field reference](../../fields.md). `url` and `collected_on` are required, and the others are optional.

4. Check the record.

   ```console
   $ brg lint
   ```

## What you should see

Lint finds nothing, and prints only the totals line. To check a file later, run `brg evidence hash` on it and compare the line with `sha256` in the record.

## What can go wrong

`brg evidence hash` refuses with one line and exit code 2.

```text
<brg evidence hash>: that file doesn't exist
<brg evidence hash>: that path can't be read
<brg evidence hash>: that path isn't a regular file
<brg evidence hash>: that file can't be opened
<brg evidence hash>: that file changed while it was being opened
<brg evidence hash>: that file can't be read
```

- **The link isn't https**, or points at a bare IP address, a link shortener or a link with a user name: lint reports an error (BRG-E400 to BRG-E404).
- **The link's host is not on the allow-list** in `evidence_domains` in `bearing.yaml`: lint reports BRG-E405 or the warning BRG-W405, depending on the setting. The list is read from the default branch, so a change takes effect after it merges.
- **`collected_by` is not a role**, for example a person's name: lint reports BRG-E100 at that field.

Each rule is explained in the [lint rules](../reference/lint-rules.md).

## Where next

[Check the register](check-the-register.md).

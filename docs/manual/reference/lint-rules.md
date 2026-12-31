# Lint rule reference

This page is generated from the rule registry by `make manual`. Don't edit it by hand. A finding
from `brg lint` names the rule's code; use the code here to see why the rule exists and how to
fix it. `brg explain <code>` shows the same text with a passing and a failing example. How to
read a finding is in [check the register](../how-to/check-the-register.md).

## Errors

### BRG-E001

File isn't readable UTF-8 YAML

- Severity: error
- Area: setup
- Why: The file can't be read as one UTF-8 YAML document, so none of it was checked.
- Fix: Save the file as UTF-8 text holding one YAML block of field names and values.

Example: `brg explain BRG-E001`

### BRG-E002

YAML feature not allowed

- Severity: error
- Area: setup
- Why: The file uses a YAML feature the format doesn't allow, such as an anchor, a tag, a merge key or a repeated key, because it hides what a value is.
- Fix: Write each value out in full, once.

Example: `brg explain BRG-E002`

### BRG-E003

Ambiguous unquoted value

- Severity: error
- Area: setup
- Why: An unquoted value at this field would be read by YAML as something other than text.
- Fix: Put the value in quotes.

Example: `brg explain BRG-E003`

### BRG-E004

Symlink, non-regular file or file over the size limit

- Severity: error
- Area: setup
- Why: A file or folder in the register is a link, is not a plain file or folder or is over the size limit, so it was not opened.
- Fix: Replace it with a regular file under 256 KiB, or a real folder, inside the register folder.

Example: `brg explain BRG-E004`

### BRG-E005

Config file invalid

- Severity: error
- Area: setup
- Why: A value at this field doesn't fit the config file format.
- Fix: Change the value to one the field reference allows (docs/fields.md).

Example: `brg explain BRG-E005`

### BRG-E006

Owning role not in roles.yaml

- Severity: error
- Area: setup
- Why: The owning role at this field isn't defined in roles.yaml.
- Detail: The check is skipped when roles.yaml is absent, and when it is invalid (BRG-E005 reports that).
- Fix: Use a role defined in roles.yaml, or add the role there.

Example: `brg explain BRG-E006`

### BRG-E100

Field fails the schema

- Severity: error
- Area: setup
- Why: A value at this field doesn't fit what the field allows.
- Why (missing): A required field is missing, at this field.
- Fix: Give the field a value the field reference allows (docs/fields.md).

Example: `brg explain BRG-E100`

### BRG-E102

Unknown field

- Severity: error
- Area: setup
- Why: The record uses a field name its format doesn't define, at the line shown.
- Fix: Remove the field, or fix its spelling; field names are fixed.

Example: `brg explain BRG-E102`

### BRG-E103

File name or folder doesn't match the record ID

- Severity: error
- Area: setup
- Why: The file name is malformed, or its ID prefix doesn't match the folder it is in.
- Fix: Rename or move the file to look like risks/R-0042-short-title.yaml.

Example: `brg explain BRG-E103`

### BRG-E104

File name's ID differs from the ID inside

- Severity: error
- Area: setup
- Why: The ID in the file name differs from the ID in the file, at this field.
- Fix: Rename the file, or change the id, so the two agree.

Example: `brg explain BRG-E104`

### BRG-E105

Two record files hold one ID

- Severity: error
- Area: setup
- Why: Two files in this register carry one record ID, so a reference to it could mean either.
- Detail: The ID is the one in the file name. This rule looks at the files in the working tree only; a clash with a record that is on the default branch is BRG-E106. `brg renumber` never changes a file that is on the default branch, and asks which one to change when both are new on this branch. It leaves the references to the ID as they are in that case, because they could mean either record, and lists them.
- Fix: Run `brg renumber` on one of the records to give it a new ID.

Example: `brg explain BRG-E105`

### BRG-E106

This branch adds an ID the default branch already holds

- Severity: error
- Area: setup
- Why: Another record on the default branch already has this record's ID, so merging would give two records one ID.
- Detail: An ID counts as added by this branch when it is in the working tree and on the default branch's tip but not at the merge-base. `brg renumber` gives this branch's record the next free ID, moves its file and updates every reference to it. Two open pull requests that add the same new ID are not compared with each other here, because lint reads no host API: the generated workflow keeps branches up to date and lints every push to the default branch (R101), so the later pull request fails on this rule. If an earlier `brg renumber` was killed partway, the record is already in a second file under its new ID, so don't run it again. Follow the recovery steps at https://github.com/BearingQuest/risk-register/blob/main/docs/manual/how-to/fix-an-id-clash.md#if-a-run-was-stopped-part-way
- Fix: Run `brg renumber` on this record to give it the next free ID.

Example: `brg explain BRG-E106`

### BRG-E108

Hand-entered computed value

- Severity: error
- Area: setup
- Why: A `computed` block was typed by hand, but brg writes it.
- Fix: Remove the `computed` block; brg writes it.

Example: `brg explain BRG-E108`

### BRG-E109

A binary file is tracked outside the allow-list

- Severity: error
- Area: setup
- Why: This file is binary, and binary files are allowed only at the paths `binary_allow` lists.
- Detail: A file is binary when a NUL byte is among its first 8,000 bytes, the test git itself uses; only that much of a file is read. The files checked are the ones HEAD tracks, in the whole repository, not only the register's folder. A binary file that is not committed is not seen: the check is made on the committed files, as CI sees them. `binary_allow` is a list of path patterns from the repository root (`docs/**` allows everything under `docs/`); left out, no binary file is allowed. The list is read from bearing.yaml on the default branch, not from the branch being linted, so a change to `binary_allow` takes effect only after it merges: adding a binary file takes two pull requests, the allow-list first and then the file. Only when the default branch has no bearing.yaml yet, as on a first commit, is the branch's own copy used. If the default branch's bearing.yaml is there but can't be loaded, or the comparison with the default branch was skipped, the check does not run and BRG-W301 (or BRG-E301) says so. Nothing is checked when no folder is a git repository, or the repository has no commits yet.
- Fix: Remove the file from the repository, or add its path to `binary_allow` in bearing.yaml in a pull request that merges first.

Example: `brg explain BRG-E109`

### BRG-E111

Reference to a record that doesn't exist

- Severity: error
- Area: setup
- Why: The reference at this field names a record that isn't in the register.
- Detail: A record whose file failed to load counts as present, so a broken file gives its own error and not one of these.
- Fix: Correct the ID, or add the record it names.

Example: `brg explain BRG-E111`

### BRG-E112

Category clash in bearing.yaml

- Severity: error
- Area: setup
- Why: The categories in bearing.yaml add a shipped category, repeat one or rename one that isn't shipped.
- Fix: Add only new category ids, once each, and rename only shipped ones.

Example: `brg explain BRG-E112`

### BRG-E200

Field the record's status requires is missing

- Severity: error
- Area: lifecycle
- Why: The record requires this field, and it is missing.
- Why (condition): Another field's value requires this field, and it is missing.
- Detail: Each status asks for the fields of the steps before it: a risk needs a category from `assessing`, and a current control baseline and a response from `active`. `closed` and `superseded` can follow any status and ask for nothing earlier; `superseded` needs `superseded_by`. An issue or finding needs `risks` or `no_risk_reason` at every status. `docs/fields.md` shows when each field is required. Where a status asks for the field, setting the status back to the step the record has reached also clears the finding.
- Fix: Add the field named.
- Fix (condition): Add the field named, or change the field that requires it.

Example: `brg explain BRG-E200`

### BRG-E201

Status needs an earlier step

- Severity: error
- Area: lifecycle
- Why: The risk is accepted, but no active acceptance record names it.
- Why (self): The record is superseded by itself, at this field.
- Detail: Only an acceptance at status `active` counts: a `closed` or `superseded` one does not. The check is skipped while an acceptance file failed to load, because its status can't be seen and the loader reports that file.
- Fix: Add an active acceptance that names the risk, or set the risk's status back to `active`.
- Fix (self): Name the record that replaces this one in `superseded_by`.

Example: `brg explain BRG-E201`

### BRG-E202

Status moved in a way the lifecycle does not allow

- Severity: error
- Area: lifecycle
- Why: The status moved from its value on the default branch by a step the lifecycle forbids.
- Detail: The status in the working tree is compared with the status the record had at the merge-base with the default branch. A record goes one step forward (risks: identified, assessing, active, then accepted or monitored; controls: planned, then active), or to `closed` or `superseded` from any status, and a risk that is `accepted` or `monitored` may go back to `active`. Nothing leaves `closed` or `superseded`, not even to the other one; moving between `accepted` and `monitored` is not a step. A record that is new on this branch may start at any status. The check is skipped for a record whose file on either side failed to load, and when the comparison with the default branch was skipped.
- Fix: Set the status back to the one on the default branch and take the record through the steps in order, or set it to `closed` or `superseded`; a record that is `closed` or `superseded` stays that way.

Example: `brg explain BRG-E202`

### BRG-E301

The default branch can't be read, and a comparison is required

- Severity: error
- Area: change
- Why: The default branch could not be read and `--require-baseline` was given, so the checks that compare with it (BRG-E106, BRG-E310, BRG-W120, BRG-E202 and BRG-E109) did not run, and nor did the evidence-host checks (BRG-E405 and BRG-W405) unless the folder has no git history.
- Detail: The default branch is named by `--default-branch`, else by the remote's HEAD, else by `default_branch` in bearing.yaml; bearing.yaml comes last because a pull request can edit it. The comparison is skipped when no folder is a git repository, when no source names a branch, when the branch is not in this copy (a shallow checkout, or a remote that lacks it) or when it shares no history with this branch. A repository with no commits yet has nothing to compare and passes. The settings that loosen a check (`evidence_domains`, `title_similarity` and `binary_allow`) are read from bearing.yaml on the default branch, so BRG-E405 and BRG-W405 wait for the comparison too; only a folder that is not in a git repository runs them on its own bearing.yaml. Nothing is fetched: fetch the default branch and its history first, for example with a full checkout in CI.
- Fix: Make the default branch's full history available, or name it with `--default-branch`, then run lint again.

Example: `brg explain BRG-E301`

### BRG-E310

A record file that is on the default branch was removed

- Severity: error
- Area: change
- Why: This record is on the default branch but has no file here, and records are never deleted.
- Detail: Records are matched by the ID in the file name, so renaming a file to change its slug passes, and so does a record that this branch created and then removed. A record whose file fails to load still counts as present. The finding names the file as it is on the default branch.
- Fix: Set the status to closed or superseded instead of deleting the file.

Example: `brg explain BRG-E310`

### BRG-E400

Link isn't https

- Severity: error
- Area: content
- Why: The link at this field isn't an https link.
- Detail: A link that runs code (javascript:), embeds data (data:), reads a local file (file:) or isn't encrypted (http:) is refused, and so is a link with no scheme. Links written inside free text are checked too: a link there is a run that starts with a scheme and ://, and it ends at a space, or before a full stop, comma or closing bracket that closes nothing in it. A link with no // and a bare host are not found. A passing link is not a verified or safe destination.
- Fix: Use a full link that starts with https://.

Example: `brg explain BRG-E400`

### BRG-E401

Link points at a bare IP address

- Severity: error
- Area: content
- Why: The link at this field points at an IP address instead of a name.
- Detail: Every form is caught: 127.0.0.1, an IPv6 address in brackets, and the integer, octal and hex forms a browser also accepts (2130706433, 0177.0.0.1, 0x7f000001). Links written inside free text are checked too: a link there is a run that starts with a scheme and ://, and it ends at a space, or before a full stop, comma or closing bracket that closes nothing in it. A link with no // and a bare host are not found. A passing link is not a verified or safe destination.
- Fix: Link to a host name, not an IP address.

Example: `brg explain BRG-E401`

### BRG-E402

Link uses a shortener

- Severity: error
- Area: content
- Why: The link at this field goes through a link shortener.
- Detail: A shortened link hides where it leads. The host and any subdomain of a host on the shipped list match. Links written inside free text are checked too: a link there is a run that starts with a scheme and ://, and it ends at a space, or before a full stop, comma or closing bracket that closes nothing in it. A link with no // and a bare host are not found. A passing link is not a verified or safe destination.
- Fix: Replace it with the full link to the destination.

Example: `brg explain BRG-E402`

### BRG-E403

Link holds a user name or password

- Severity: error
- Area: content
- Why: The link at this field holds user-info before the host.
- Detail: In https://a@b.example the host is b.example, which is a common way to make a link look like another site, and a password in a link ends up in every copy of the register. Links written inside free text are checked too: a link there is a run that starts with a scheme and ://, and it ends at a space, or before a full stop, comma or closing bracket that closes nothing in it. A link with no // and a bare host are not found. A passing link is not a verified or safe destination.
- Fix: Remove everything up to and including the @ sign.

Example: `brg explain BRG-E403`

### BRG-E404

Link's host can't be read or isn't canonical

- Severity: error
- Area: content
- Why: The host of the link at this field can't be read or isn't written in its canonical form.
- Detail: Refused: no host, an uppercase letter, a trailing dot, percent-encoding, a backslash, a port outside 1 to 65535, a bad bracket, a host that doesn't convert to ASCII, and the characters ß, ς and the zero-width joiners, which the conversion would change without a word. Links written inside free text are checked too: a link there is a run that starts with a scheme and ://, and it ends at a space, or before a full stop, comma or closing bracket that closes nothing in it. A link with no // and a bare host are not found. A passing link is not a verified or safe destination.
- Fix: Write the host in lowercase, as plain text, with no trailing dot.

Example: `brg explain BRG-E404`

### BRG-E405

Evidence link outside the allowed hosts

- Severity: error
- Area: content
- Why: The evidence link at this field points at a host that evidence_domains doesn't allow.
- Detail: Only evidence[].url is checked, and only when bearing.yaml sets evidence_domains. A host matches an entry exactly, so list every host: example.org doesn't cover docs.example.org, because a shared parent such as github.io would otherwise admit every tenant's pages. The port is ignored. The list is read from bearing.yaml on the default branch, not from the branch being linted, so a change to `evidence_domains` takes effect only after it merges: adding an allowed host takes two pull requests, the list first and then the link. Only a default branch with no bearing.yaml, or a folder with no git history, uses the branch's own copy. If the default branch's bearing.yaml can't be loaded, or the comparison with it was skipped, the check does not run and BRG-W301 (or BRG-E301) says so. It applies when evidence_domains.action is fail. A passing link is not a verified or safe destination.
- Fix: Link to an allowed host, or add the host to evidence_domains.allow in bearing.yaml in a pull request that merges first.

Example: `brg explain BRG-E405`

### BRG-E410

Hidden or direction-changing character

- Severity: error
- Area: content
- Why: A hidden or direction-changing character is at this field.
- Detail: Refused: zero-width and other format characters, the bidirectional controls (U+202A to U+202E and U+2066 to U+2069), private-use and unassigned characters, the line and paragraph separators (U+0085, U+2028, U+2029), the Hangul fillers, the braille blank, the supplementary variation selectors (U+E0100 to U+E01EF), and control characters other than tab, line feed and carriage return. They can make text read differently from what it says, or hide instructions from a reader. Every value and every key of every file is read, and every record file name; a file name with such a character is also a malformed name. An emoji joined with a zero-width joiner, such as a family emoji, is refused too: write the emoji without the joiner. Not refused: U+034F, U+FE00 to U+FE0F and spaces such as U+00A0, which can't be told from ordinary text.
- Fix: Delete the character, or retype the text.

Example: `brg explain BRG-E410`

## Warnings

### BRG-W120

A new record's title is close to another record's title

- Severity: warning
- Area: setup
- Why: This new record's title is close to the title of the record in another file.
- Detail: A record is new when its ID is not at the merge-base with the default branch. Its title is compared with the title of every other record in the working tree, new or not, and of every record on the default branch's tip, in any record type that has a title: two new records on one branch are compared with each other, so a similar pair gets a finding each. The titles are normalised (Unicode NFKC, case-folded, spaces collapsed) and compared with Python's `difflib`; the finding is at or above `title_similarity` in bearing.yaml on the default branch (not the branch being linted, so a change takes effect after it merges), 0.85 when it is left out there, and names the closest record by its file path; a default branch with no bearing.yaml yet uses the branch's own. The check is a hint: two titles can differ and still describe one risk, and two similar titles can describe two. It is skipped when the comparison with the default branch was skipped.
- Fix: Check whether the two describe one risk. If they do, update the existing record instead of adding this one; if they do not, change the title to say what sets this one apart.

Example: `brg explain BRG-W120`

### BRG-W301

The comparison with the default branch was skipped

- Severity: warning
- Area: change
- Why: The default branch could not be read, so the checks that compare with it (BRG-E106, BRG-E310, BRG-W120, BRG-E202 and BRG-E109) did not run, and nor did the evidence-host checks (BRG-E405 and BRG-W405) unless the folder has no git history.
- Detail: The default branch is named by `--default-branch`, else by the remote's HEAD, else by `default_branch` in bearing.yaml; bearing.yaml comes last because a pull request can edit it. The comparison is skipped when no folder is a git repository, when no source names a branch, when the branch is not in this copy (a shallow checkout, or a remote that lacks it) or when it shares no history with this branch. A repository with no commits yet has nothing to compare and passes. The settings that loosen a check (`evidence_domains`, `title_similarity` and `binary_allow`) are read from bearing.yaml on the default branch, so BRG-E405 and BRG-W405 wait for the comparison too; only a folder that is not in a git repository runs them on its own bearing.yaml. Nothing is fetched: fetch the default branch and its history first, for example with a full checkout in CI. Under `--require-baseline` the same problem is BRG-E301.
- Fix: Make the default branch's full history available, or name it with `--default-branch`, then run lint again.

Example: `brg explain BRG-W301`

### BRG-W405

Evidence link outside the allowed hosts

- Severity: warning
- Area: content
- Why: The evidence link at this field points at a host that evidence_domains doesn't allow.
- Detail: Only evidence[].url is checked, and only when bearing.yaml sets evidence_domains. A host matches an entry exactly, so list every host: example.org doesn't cover docs.example.org, because a shared parent such as github.io would otherwise admit every tenant's pages. The port is ignored. The list is read from bearing.yaml on the default branch, not from the branch being linted, so a change to `evidence_domains` takes effect only after it merges: adding an allowed host takes two pull requests, the list first and then the link. Only a default branch with no bearing.yaml, or a folder with no git history, uses the branch's own copy. If the default branch's bearing.yaml can't be loaded, or the comparison with it was skipped, the check does not run and BRG-W301 (or BRG-E301) says so. It applies when evidence_domains.action is warn. A passing link is not a verified or safe destination.
- Fix: Link to an allowed host, or add the host to evidence_domains.allow in bearing.yaml in a pull request that merges first.

Example: `brg explain BRG-W405`

### BRG-W406

Link's host mixes scripts

- Severity: warning
- Area: content
- Why: The host of the link at this field mixes letters from more than one script.
- Detail: A host that swaps a Latin letter for a lookalike from another script can pass for another site. The check is rough: it compares the first word of each letter's Unicode name within one label, so it can miss a lookalike and can flag an honest mix, such as Japanese. Links written inside free text are checked too: a link there is a run that starts with a scheme and ://, and it ends at a space, or before a full stop, comma or closing bracket that closes nothing in it. A link with no // and a bare host are not found. A passing link is not a verified or safe destination.
- Fix: Check the host is the one you mean, and link to a host written in one script.

Example: `brg explain BRG-W406`

### BRG-W407

Link's host is written in punycode

- Severity: warning
- Area: content
- Why: The host of the link at this field is an internationalized name, which shows as punycode.
- Detail: The host is converted to ASCII first, so a Unicode host and its xn-- form are the same. A host that also mixes scripts gets BRG-W406 instead, since that says more. Links written inside free text are checked too: a link there is a run that starts with a scheme and ://, and it ends at a space, or before a full stop, comma or closing bracket that closes nothing in it. A link with no // and a bare host are not found. A passing link is not a verified or safe destination.
- Fix: Check the host is the one you mean; use an ASCII host where one exists.

Example: `brg explain BRG-W407`

### BRG-W411

Text reads like an instruction to an AI tool

- Severity: warning
- Area: content
- Why: The text at this field reads like an instruction to an AI tool.
- Detail: Read: the free-text fields of records (titles, descriptions, rationales and lists of text), not IDs, roles, dates, numbers or links. The phrases are a short list shipped with the tool, matched whole-word, ignoring case and spacing. The list is short and a text that passes is not safe to paste into an AI tool.
- Fix: Reword the text so it describes the risk and gives no instruction.

Example: `brg explain BRG-W411`

### BRG-W420

Text looks like personal data

- Severity: warning
- Area: content
- Why: The text at this field looks like an email address, a phone number or an ID number.
- Detail: Read: the same free-text fields as BRG-W411. Found: an email address; a phone number with a plus and a country code, or in the North American form with separators; a US social security number with hyphens; a UK National Insurance number. The patterns are cautious and miss things, such as a number written without separators or an ID from another country. Git history keeps what was committed: taking the text out of the file doesn't remove it from earlier commits, or from clones and forks.
- Fix: Remove the personal data, or refer to the person by role.

Example: `brg explain BRG-W420`

# M1 PR 3b: settled field list (reference for the 3b plan check)

This is the settled field list for PR 3b (`feat/m1-record-schemas`), as approved on 4 Dec 2026
with the review changes folded in. The 3b session reads it from here; the 3b plan check happens
after PR 3a (`feat/m1-schema-foundations`) merges. Nothing in this file is built by 3a. It is
copied from the approved PR 3 plan, where ★ marks what changed in the 4 Dec review.
`docs/PRD.md` and `docs/decisions.md` win where they differ; `docs/plans/m1.md` shows the
earlier record format (its `risk:` on issues and findings becomes `risks:` below).

## PR 3b: feat/m1-record-schemas

Requirements: R7, R13 (marking only). Contents: `schema/{risk,issue,finding,control,acceptance,
fieldref}.py`, `register.py`, `docs/fields.md` and `make fields`, 10 fixtures, `ComputedBlock`,
`computed:` rejected unless the validation context has `allow_computed`, R33 override as a human
field, `register.py` (never raises for a bad file, never echoes values, line numbers from walking
the loader's `Node` tree because the loader has no path-to-line index, BRG-E103 for bad file names
**[proposal]**), fixtures check for "Lantern" and "Perplexity". Mutations in 3b: (1) `extra="forbid"`
removed, (3) `computed` writable. The decisions rows for field names, status sets, `computed:` and
the R33 override, and the 3b mutation results land there, with the change from the plan's sample
(`risk:` becomes `risks:` on issues and findings) stated. Required fields everywhere are the five
creation answers plus what brg fills; bounds are Text 4,000, Title 200, lists 100.

Built in 3a and reused by 3b: `schema/common.py` (`RecordModel`, `PlainStr`, `plain_tree`, the
annotated types `Text`, `Title`, `Bool`, `int_parser`, `IsoDate`, `LevelField`, `TierField`,
`enum_parser`, `RecordIdField`, the `*Ref` aliases and `AnyRef`, `Sha256`, `HttpsUrl`, `Role`,
`CsfId`, `Tag`, `Items`), `schema/taxonomy.py` (`CategoryId`), `core/frameworks.py`, and
`registerfs.open_register`. The strict-mode spike found that strict models take nested dicts and
tuples but refuse lists, so `register.py` must pass tuples (`plain_tree` does).

### Revised field list (what changed is marked ★)

- **Risk.** Required: `id`, `type`, `status`, `title`, `what_could_happen`, `owner`, `likelihood`,
  `impact`, `horizon_months`, `created`. ★ `type` accepts `threat` only; `opportunity` fails with
  "opportunity risks aren't supported yet" (field kept so no migration is needed later).
  `likelihood` and `impact` are the current residual levels. Optional: `category`, `objective`,
  `scope`, `assumptions`, `confidence` (low|medium|high), ★ `current_control_baseline` (text, gate:
  at active), ★ `fair` (the current residual's inputs), ★ `assessment` { `inherent`,
  `target_residual`, each { `likelihood`, `impact`, `control_baseline`, `fair` } }
  (`assessment.current_residual` is dropped), `response` { `kind`, `rationale`, `contingency`,
  `trigger`, `secondary_risks`, `transfer` }, `treatment` { `actions` [ { `description`, `owner`,
  `milestones` [ { `description`, `due_on`, ★ `completed_on` (optional) } ] } ] }, `parent`,
  `related`, `triggers`, `evidence` [ { `url`, `collected_on`; `collected_by`, `description`,
  `sha256` } ], `precedents`, `dpia`, `soa`, `affected_assets`, `vendor_dependency`,
  `non_financial_impact` { `affects`, `description`, `raised_tier`, `reason` }, `csf_refs`, `tags`,
  `ai_system`, `aiia` { `status`, `url` }, `lifecycle_stage`, ★ `last_reviewed_on` (IsoDate)
  **[proposal]**, `superseded_by`, `computed` (read-only).
  `fair` = { `frequency_per_year`, `magnitude_usd`, each { `minimum`, `most_likely`, `maximum` } as
  non-negative decimal text } **[proposal: shape; M2 owns the rules]**.
- **computed** (`ComputedBlock`): `tier`, `tier_basis`, ★ `loss` keyed `inherent`, `current`,
  `target` (each `p10`, `p50`, `p90`, `mean`), `engine_version`, `seed`.
- **Issue.** `id`, `status` (open|closed|superseded), `title`, `what_happened`, `occurred_on`,
  `owner`, `created`. Optional: ★ `risks` (list of risk Refs, at least one when present),
  `no_risk_reason`, `root_cause` { `causes`, `status` }, `fix_by`, `ticket_url`, `superseded_by`.
- **Finding.** `id`, `status`, `title`, `what_was_found`, `found_by`, `found_on`, `owner`,
  `created`. Optional: `scanner_finding_id`, ★ `risks` (as on Issue), `no_risk_reason`,
  `root_cause`, `fix_by`, `ticket_url`, `superseded_by`.
- **Control.** `id`, `status` (planned|active|closed|superseded), `title`, `what_it_does`, `owner`,
  `created`. Optional: `risks`, `csf_refs`, `superseded_by`. Unchanged.
- **Acceptance.** `id`, `status` (active|closed|superseded), `risk` (single), `rationale`,
  `decided_on`, `expires_on`, `created`. Optional: ★ `deviation_type` (enum:
  `risk_adjustment`, `operational_requirement`, `false_positive`), `supersedes`, `superseded_by`.

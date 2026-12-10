"""The finding record: a problem an audit, test, scan or review found (R7).

Shares its status set and root cause with issues. `scanner_finding_id` is optional here; that it
is needed when `found_by` is `scanner` is a later lint rule.
"""

from enum import StrEnum
from typing import Annotated

from bearing_register.schema.common import (
    FindingId,
    FindingRef,
    HttpsUrl,
    IsoDate,
    NonEmptyItems,
    RecordModel,
    RiskRef,
    Role,
    Text,
    Title,
    TypeInfo,
    choices,
    enum_parser,
    optional,
    required,
)
from bearing_register.schema.issue import IssueStatusField, RootCause


class FoundBy(StrEnum):
    EXTERNAL_AUDIT = "external_audit"
    INTERNAL_AUDIT = "internal_audit"
    PENETRATION_TEST = "penetration_test"
    SCANNER = "scanner"
    ACCESS_REVIEW = "access_review"
    OTHER = "other"


FoundByField = Annotated[FoundBy, enum_parser(FoundBy), TypeInfo("choice", choices(FoundBy))]


class Finding(RecordModel):
    id: FindingId = required("The record ID, F- plus a zero-padded number.")
    status: IssueStatusField = required("Open until closed or superseded.")
    title: Title = required("A short name for the finding.")
    what_was_found: Text = required("What the audit, test, scan or review found.")
    found_by: FoundByField = required("Where the finding came from.")
    found_on: IsoDate = required("The original detection date.")
    owner: Role = required("The role that owns the finding.")
    created: IsoDate = required("The date the record was created.")

    scanner_finding_id: Title | None = optional(
        "The scanner's own ID for the finding.",
        gate="when found_by is scanner",
        proposal_type=True,
    )
    risks: NonEmptyItems[RiskRef] | None = optional(
        "Risks this finding relates to; at least one when present.",
        gate="risks or no_risk_reason (R25)",
    )
    no_risk_reason: Text | None = optional(
        "Why no risk record applies.", gate="risks or no_risk_reason (R25)", proposal_type=True
    )
    root_cause: RootCause | None = optional("The root cause and how far the search got.")
    fix_by: IsoDate | None = optional("The date a fix is due.", proposal_type=True)
    ticket_url: HttpsUrl | None = optional(
        "Link to the ticket tracking the fix.", proposal_type=True
    )
    superseded_by: FindingRef | None = optional(
        "The finding that replaces this one.", gate="at superseded"
    )

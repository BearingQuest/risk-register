"""The issue record: something that has already gone wrong (R7).

Only the creation answers and what `brg` fills are required. A link to a risk or a reason
that none applies (R25) is a later lint rule, so `risks` and `no_risk_reason` are both optional.
"""

from enum import StrEnum
from typing import Annotated

from bearing_register.schema.common import (
    HttpsUrl,
    IsoDate,
    IssueId,
    IssueRef,
    Items,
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


class IssueStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    SUPERSEDED = "superseded"


class RootCauseStatus(StrEnum):
    ACTIONABLE = "actionable"
    STEP_LIMIT = "step_limit"
    FOLLOW_UP = "follow_up"


IssueStatusField = Annotated[
    IssueStatus, enum_parser(IssueStatus), TypeInfo("choice", choices(IssueStatus))
]
RootCauseStatusField = Annotated[
    RootCauseStatus, enum_parser(RootCauseStatus), TypeInfo("choice", choices(RootCauseStatus))
]


class RootCause(RecordModel):
    """Shared by issues and findings."""

    causes: Items[Text] | None = optional("The causes found.", proposal_type=True)
    status: RootCauseStatusField | None = optional("How far the root-cause search got.")


class Issue(RecordModel):
    id: IssueId = required("The record ID, I- plus a zero-padded number.")
    status: IssueStatusField = required("Open until closed or superseded.")
    title: Title = required("A short name for the issue.")
    what_happened: Text = required("What went wrong.")
    occurred_on: IsoDate = required("The date it happened.")
    owner: Role = required("The role that owns the issue.")
    created: IsoDate = required("The date the record was created.")

    risks: NonEmptyItems[RiskRef] | None = optional(
        "Risks this issue relates to; at least one when present.",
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
    superseded_by: IssueRef | None = optional(
        "The issue that replaces this one.", gate="at superseded"
    )

"""The acceptance record: a dated, approved decision to tolerate a risk (R7).

Expiry limits by tier (R54, R55) and the renewal rule (R56) are later lint rules.
"""

from enum import StrEnum
from typing import Annotated

from bearing_register.schema.common import (
    AcceptanceId,
    AcceptanceRef,
    IsoDate,
    RecordModel,
    RiskRef,
    Text,
    TypeInfo,
    choices,
    enum_parser,
    optional,
    required,
)


class AcceptanceStatus(StrEnum):
    ACTIVE = "active"
    CLOSED = "closed"
    SUPERSEDED = "superseded"


class DeviationType(StrEnum):
    RISK_ADJUSTMENT = "risk_adjustment"
    OPERATIONAL_REQUIREMENT = "operational_requirement"
    FALSE_POSITIVE = "false_positive"


AcceptanceStatusField = Annotated[
    AcceptanceStatus,
    enum_parser(AcceptanceStatus),
    TypeInfo("choice", choices(AcceptanceStatus)),
]
DeviationTypeField = Annotated[
    DeviationType, enum_parser(DeviationType), TypeInfo("choice", choices(DeviationType))
]


class Acceptance(RecordModel):
    id: AcceptanceId = required("The record ID, A- plus a zero-padded number.")
    status: AcceptanceStatusField = required("Active until closed or superseded.")
    risk: RiskRef = required("The one risk this acceptance covers.")
    rationale: Text = required("Why the risk is tolerated.")
    decided_on: IsoDate = required("The date the decision was made.")
    expires_on: IsoDate = required("The date the acceptance ends.")
    created: IsoDate = required("The date the record was created.")

    deviation_type: DeviationTypeField | None = optional("The kind of deviation, for POA&M export.")
    supersedes: AcceptanceRef | None = optional("The acceptance this one replaces.")
    superseded_by: AcceptanceRef | None = optional(
        "The acceptance that replaces this one.", gate="at superseded"
    )

"""The control record: a safeguard that reduces a risk (R7)."""

from enum import StrEnum
from typing import Annotated

from bearing_register.schema.common import (
    ControlId,
    ControlRef,
    CsfId,
    IsoDate,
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


class ControlStatus(StrEnum):
    PLANNED = "planned"
    ACTIVE = "active"
    CLOSED = "closed"
    SUPERSEDED = "superseded"


ControlStatusField = Annotated[
    ControlStatus, enum_parser(ControlStatus), TypeInfo("choice", choices(ControlStatus))
]


class Control(RecordModel):
    id: ControlId = required("The record ID, C- plus a zero-padded number.")
    status: ControlStatusField = required("Planned, then active, then closed or superseded.")
    title: Title = required("A short name for the control.")
    what_it_does: Text = required("What the control does.")
    owner: Role = required("The role that owns the control.")
    created: IsoDate = required("The date the record was created.")

    risks: NonEmptyItems[RiskRef] | None = optional(
        "Risks this control reduces; at least one when present."
    )
    csf_refs: Items[CsfId] | None = optional("NIST CSF 2.0 categories.")
    superseded_by: ControlRef | None = optional(
        "The control that replaces this one.", gate="at superseded"
    )

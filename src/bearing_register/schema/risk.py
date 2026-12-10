"""The risk record (R7, R13 marking only).

Field names are fixed here for good (docs/plans/m1-pr3b-fields.md). Only the five creation
answers and what `brg` fills are required; every other field is optional, and the rules that
need two fields together (status gates, link rules) belong to later lint PRs. The `computed`
block is written by `brg` alone: a hand-written one is refused unless the validation context
carries `allow_computed`, which nothing sets in M1.
"""

from enum import StrEnum
from typing import Annotated

from pydantic import BeforeValidator, ValidationInfo, field_validator, model_validator
from pydantic_core import PydanticCustomError

from bearing_register.schema.common import (
    Bool,
    CsfId,
    DecimalText,
    HttpsUrl,
    IsoDate,
    Items,
    LevelField,
    RecordModel,
    RiskId,
    RiskRef,
    Role,
    Sha256,
    Tag,
    Text,
    TierField,
    Title,
    TypeInfo,
    choices,
    enum_parser,
    int_parser,
    optional,
    require_text,
    required,
)
from bearing_register.schema.taxonomy import CategoryId

ALLOW_COMPUTED = "allow_computed"


class RiskType(StrEnum):
    THREAT = "threat"
    OPPORTUNITY = "opportunity"


class RiskStatus(StrEnum):
    IDENTIFIED = "identified"
    ASSESSING = "assessing"
    ACTIVE = "active"
    ACCEPTED = "accepted"
    MONITORED = "monitored"
    CLOSED = "closed"
    SUPERSEDED = "superseded"


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ResponseKind(StrEnum):
    ACCEPT = "accept"
    AVOID = "avoid"
    MITIGATE = "mitigate"
    TRANSFER = "transfer"
    SHARE = "share"


def _threat_only(value: object) -> RiskType:
    """`opportunity` is a known word that isn't supported yet; anything else is a bad choice."""
    text = require_text(value)
    if text == RiskType.OPPORTUNITY:
        raise PydanticCustomError("not_supported", "opportunity risks aren't supported yet")
    if text != RiskType.THREAT:
        raise PydanticCustomError(
            "bad_choice", "use one of: {choices}", {"choices": RiskType.THREAT.value}
        )
    return RiskType.THREAT


RiskTypeField = Annotated[
    RiskType, BeforeValidator(_threat_only), TypeInfo("choice", "threat (opportunity later)")
]
RiskStatusField = Annotated[
    RiskStatus, enum_parser(RiskStatus), TypeInfo("choice", choices(RiskStatus))
]
ConfidenceField = Annotated[
    Confidence, enum_parser(Confidence), TypeInfo("choice", choices(Confidence))
]
ResponseKindField = Annotated[
    ResponseKind, enum_parser(ResponseKind), TypeInfo("choice", choices(ResponseKind))
]
HorizonMonths = Annotated[int, int_parser(1, 120), TypeInfo("whole number", "1 to 120 months")]
Seed = Annotated[int, int_parser(0, 2**63 - 1), TypeInfo("whole number", "0 to 2^63 - 1")]


class FairRange(RecordModel):
    """Three-point estimate: non-negative decimals, M2 owns the rules between them."""

    minimum: DecimalText | None = optional("Lowest plausible value.", proposal_type=True)
    most_likely: DecimalText | None = optional("Most likely value.", proposal_type=True)
    maximum: DecimalText | None = optional("Highest plausible value.", proposal_type=True)


class Fair(RecordModel):
    """The inputs to the loss model (FAIR). Shape is a proposal; M2 owns the rules."""

    frequency_per_year: FairRange | None = optional(
        "How often the event could happen per year.", proposal_type=True
    )
    magnitude_usd: FairRange | None = optional(
        "How much one event could cost, in US dollars.", proposal_type=True
    )


class AssessmentPoint(RecordModel):
    """One assessed position: inherent, or target residual."""

    likelihood: LevelField | None = optional("Likelihood level at this position.")
    impact: LevelField | None = optional("Impact level at this position.")
    control_baseline: Text | None = optional("The controls assumed at this position.")
    fair: Fair | None = optional("Loss-model inputs at this position.", proposal_type=True)


class TargetResidual(AssessmentPoint):
    """The assessed position a planned treatment aims for: its levels are what the gate asks for."""

    likelihood: LevelField | None = optional(
        "Likelihood level at this position.", gate="when a treatment is planned"
    )
    impact: LevelField | None = optional(
        "Impact level at this position.", gate="when a treatment is planned"
    )


class Assessment(RecordModel):
    """The current residual lives on the risk itself (`likelihood`, `impact`, `fair`)."""

    inherent: AssessmentPoint | None = optional("The risk with no controls in place.")
    target_residual: TargetResidual | None = optional(
        "The level a planned treatment aims for.", gate="when a treatment is planned"
    )


class Response(RecordModel):
    kind: ResponseKindField | None = optional(
        "How the organisation responds to the risk.", gate="at active"
    )
    rationale: Text | None = optional("Why this response was chosen.", gate="at active")
    contingency: Text | None = optional(
        "What happens if the risk occurs.", gate="when the response calls for it"
    )
    trigger: Text | None = optional(
        "What sets the contingency off.", gate="when a contingency is set", proposal_type=True
    )
    secondary_risks: Items[RiskRef] | None = optional(
        "Risks the response itself creates.", gate="when the response calls for it"
    )
    transfer: Text | None = optional(
        "Transfer details such as insurer or contract.",
        gate="when the response is transfer",
        proposal_type=True,
    )


class Milestone(RecordModel):
    description: Text = required("What is done by this milestone.")
    due_on: IsoDate = required("The date it is due.")
    completed_on: IsoDate | None = optional("The date it was completed.")


class TreatmentAction(RecordModel):
    description: Text = required("What the action does.", proposal_type=True)
    owner: Role | None = optional(
        "The role that owns the action.", gate="when the response is mitigate", proposal_type=True
    )
    milestones: Items[Milestone] | None = optional(
        "Dated steps toward the action.", gate="when the response is mitigate"
    )


class Treatment(RecordModel):
    actions: Items[TreatmentAction] | None = optional(
        "The planned treatment actions.", gate="when the response is mitigate"
    )


class Evidence(RecordModel):
    url: HttpsUrl = required("Where the evidence lives.")
    collected_on: IsoDate = required("The date it was collected.")
    collected_by: Role | None = optional(
        "The role that collected it, never a person's name (R71).", proposal_type=True
    )
    description: Text | None = optional("What the evidence shows.")
    sha256: Sha256 | None = optional("SHA-256 of the evidence file, in lowercase hex.")


class NonFinancialImpact(RecordModel):
    """The R33 override is these human fields (`raised_tier`, `reason`), never `computed`."""

    affects: Text | None = optional(
        "Who or what is affected (individuals, groups, society, environment).",
        proposal_type=True,
    )
    description: Text | None = optional("Free-text description of the impact.")
    raised_tier: TierField | None = optional("A tier raised above the computed one (never lower).")
    reason: Text | None = optional("Why the tier is raised.")


class AiImpactAssessment(RecordModel):
    status: Text | None = optional("Status of the AI impact assessment.", proposal_type=True)
    url: HttpsUrl | None = optional("Link to the AI impact assessment.")


class LossFigures(RecordModel):
    p10: DecimalText | None = optional("10th percentile of annual loss.", proposal_type=True)
    p50: DecimalText | None = optional("Median annual loss.", proposal_type=True)
    p90: DecimalText | None = optional("90th percentile of annual loss.", proposal_type=True)
    mean: DecimalText | None = optional("Expected annual loss.", proposal_type=True)


class Loss(RecordModel):
    inherent: LossFigures | None = optional("Loss figures at the inherent position.")
    current: LossFigures | None = optional("Loss figures at the current residual position.")
    target: LossFigures | None = optional("Loss figures at the target residual position.")


def _require_computed_allowed(info: ValidationInfo) -> None:
    context = info.context
    if not (isinstance(context, dict) and context.get(ALLOW_COMPUTED) is True):
        raise PydanticCustomError("computed", "computed values are written by brg, not by hand")


class ComputedBlock(RecordModel):
    """Written by `brg` alone (R13). Refused unless the context carries `allow_computed`."""

    tier: TierField | None = optional("Computed risk tier.", proposal_type=True)
    tier_basis: Text | None = optional("What the tier was computed from.", proposal_type=True)
    loss: Loss | None = optional("Computed annual loss figures.", proposal_type=True)
    engine_version: Title | None = optional("Version of the scoring engine.", proposal_type=True)
    seed: Seed | None = optional("Random seed of the simulation run.", proposal_type=True)

    @model_validator(mode="before")
    @classmethod
    def _gate(cls, value: object, info: ValidationInfo) -> object:
        _require_computed_allowed(info)
        return value


class Risk(RecordModel):
    id: RiskId = required("The record ID, R- plus a zero-padded number.")
    type: RiskTypeField = required("Threat or opportunity; only threat is supported.")
    status: RiskStatusField = required("Where the risk is in its lifecycle.")
    title: Title = required("A short name for the risk.")
    what_could_happen: Text = required("Because [cause], [event], so [consequence].")
    owner: Role = required("The role that owns the risk.")
    likelihood: LevelField = required("Current residual likelihood level.")
    impact: LevelField = required("Current residual impact level.")
    horizon_months: HorizonMonths = required(
        "How many months ahead the risk is assessed.", proposal_type=True
    )
    created: IsoDate = required("The date the record was created.")

    category: CategoryId | None = optional(
        "A category from the shipped taxonomy.", gate="at assessing"
    )
    objective: Text | None = optional("The objective the risk threatens.")
    scope: Text | None = optional("What the risk covers.")
    assumptions: Text | None = optional("What the assessment assumes.")
    confidence: ConfidenceField | None = optional("How sure the assessor is.")
    current_control_baseline: Text | None = optional(
        "The controls assumed for the current residual level.", gate="at active"
    )
    fair: Fair | None = optional(
        "Loss-model inputs for the current residual level.", proposal_type=True
    )
    assessment: Assessment | None = optional("Inherent and target residual assessments.")
    response: Response | None = optional("The chosen response.", gate="at active")
    treatment: Treatment | None = optional("Planned treatment actions.")
    parent: RiskRef | None = optional("The parent risk.")
    related: Items[RiskRef] | None = optional("Related risks.", proposal_type=True)
    triggers: Items[Text] | None = optional(
        "Events that should prompt a review.", proposal_type=True
    )
    evidence: Items[Evidence] | None = optional("Evidence for the assessment.")
    precedents: Items[Text] | None = optional("Earlier events like this one.", proposal_type=True)
    dpia: HttpsUrl | None = optional(
        "Link to the data protection impact assessment.", proposal_type=True
    )
    soa: HttpsUrl | None = optional("Link to the statement of applicability.", proposal_type=True)
    affected_assets: Items[Title] | None = optional("Assets the risk touches.", proposal_type=True)
    vendor_dependency: Bool | None = optional("True if the risk depends on a vendor.")
    non_financial_impact: NonFinancialImpact | None = optional(
        "Impact on individuals, groups, society or the environment."
    )
    csf_refs: Items[CsfId] | None = optional("NIST CSF 2.0 categories.")
    tags: Items[Tag] | None = optional("ATT&CK or OWASP Top 10 tags.")
    ai_system: Title | None = optional("The AI system involved.", proposal_type=True)
    aiia: AiImpactAssessment | None = optional("The AI impact assessment.")
    lifecycle_stage: Text | None = optional("The AI system's lifecycle stage.", proposal_type=True)
    last_reviewed_on: IsoDate | None = optional(
        "The date the risk was last reviewed.", proposal_type=True, proposal_name=True
    )
    superseded_by: RiskRef | None = optional(
        "The risk that replaces this one.", gate="at superseded"
    )
    computed: ComputedBlock | None = optional("Written by brg; a hand-written value is refused.")

    @field_validator("computed", mode="before")
    @classmethod
    def _computed_is_not_hand_written(cls, value: object, info: ValidationInfo) -> object:
        _require_computed_allowed(info)
        return value

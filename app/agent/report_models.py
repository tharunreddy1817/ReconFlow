from enum import Enum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)

from app.schemas.reconciliation import (
    ExceptionType,
    ReconciliationStatus,
    ReviewStatus,
)


NonEmptyText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=2000,
    ),
]

RecordID = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
    ),
]


class ReportModel(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )


class ResolutionAction(str, Enum):

    REQUEST_CORRECTED_INVOICE = (
        "REQUEST_CORRECTED_INVOICE"
    )

    VERIFY_DELIVERY = "VERIFY_DELIVERY"

    VERIFY_AGREED_PRICE = "VERIFY_AGREED_PRICE"

    REQUEST_GOODS_RECEIPT = "REQUEST_GOODS_RECEIPT"

    REVIEW_DUPLICATE = "REVIEW_DUPLICATE"

    MANUAL_PRODUCT_MATCH = "MANUAL_PRODUCT_MATCH"

    HOLD_PAYMENT = "HOLD_PAYMENT"

    REQUEST_ADDITIONAL_EVIDENCE = (
        "REQUEST_ADDITIONAL_EVIDENCE"
    )

    ESCALATE_FOR_REVIEW = "ESCALATE_FOR_REVIEW"


class EvidenceReference(ReportModel):

    call_id: RecordID

    description: NonEmptyText


class InvestigationFinding(ReportModel):

    exception_index: int = Field(ge=0)

    exception_type: ExceptionType

    explanation: NonEmptyText

    evidence: list[EvidenceReference] = Field(
        min_length=1,
        max_length=20,
    )

    possible_causes: list[NonEmptyText] = Field(
        default_factory=list,
        max_length=10,
    )


class ResolutionRecommendation(ReportModel):

    exception_index: int = Field(ge=0)

    action: ResolutionAction

    rationale: NonEmptyText

    evidence: list[EvidenceReference] = Field(
        min_length=1,
        max_length=20,
    )

    requires_human_approval: Literal[True] = True


class InvestigationDraft(ReportModel):

    summary: NonEmptyText

    findings: list[InvestigationFinding] = Field(
        default_factory=list,
        max_length=100,
    )

    recommendations: list[
        ResolutionRecommendation
    ] = Field(
        default_factory=list,
        max_length=100,
    )

    uncertainties: list[NonEmptyText] = Field(
        default_factory=list,
        max_length=20,
    )


class InvestigationReport(ReportModel):

    invoice_id: RecordID

    reconciliation_result_id: RecordID

    reconciliation_status: ReconciliationStatus

    invoice_total_cents: int = Field(ge=0)

    total_disputed_amount_cents: int | None = Field(
        ge=0,
    )

    draft: InvestigationDraft

    review_status: ReviewStatus = (
        ReviewStatus.PENDING
    )

    requires_human_approval: Literal[True] = True
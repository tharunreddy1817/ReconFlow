from enum import Enum
from datetime import datetime, timezone
from pydantic import BaseModel, Field
from app.matching.models import MatchCandidate

class ExceptionType(str, Enum):
    QUANTITY_MISMATCH = "QUANTITY_MISMATCH"
    PRICE_MISMATCH = "PRICE_MISMATCH"
    MISSING_RECEIPT = "MISSING_RECEIPT"
    DUPLICATE_INVOICE = "DUPLICATE_INVOICE"
    UNMATCHED_PRODUCT = "UNMATCHED_PRODUCT"


class ReconciliationStatus(str, Enum):
    MATCHED = "MATCHED"
    EXCEPTION = "EXCEPTION"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class MatchingStatus(str, Enum):
    MATCHED = "MATCHED"
    UNMATCHED = "UNMATCHED"
    AMBIGUOUS = "AMBIGUOUS"


class ReviewStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"

class DocumentEvidence(BaseModel):
    po_id: str | None = None
    invoice_ids: list[str] = Field(default_factory=list)
    receipt_ids: list[str] = Field(default_factory=list)

    po_item_ids: list[str] = Field(default_factory=list)
    invoice_item_ids: list[str] = Field(default_factory=list)
    receipt_item_ids: list[str] = Field(default_factory=list)

class ReconciliationException(BaseModel):
    exception_type: ExceptionType
    message: str = Field(min_length=1)

    product_id: str | None = None
    invoice_item_id: str | None = None

    expected_value: int | str | None = None
    actual_value: int | str | None = None
    difference: int | None = None

    financial_difference_cents: int | None = None
    disputed_amount_cents: int | None = Field(
        default=None, ge=0
    )

    evidence: DocumentEvidence = Field(
        default_factory=DocumentEvidence
    )

    recommended_action: str | None = None

class MatchedLineItem(BaseModel):
    invoice_item_id: str = Field(min_length=1)
    po_item_id: str | None = None
    product_id: str | None = None

    matching_status: MatchingStatus
    matching_method: str | None = None

    matching_confidence: float | None = Field(
        default=None,
        ge=0,
        le=1,
    )

    matching_reason: str | None = None

    matching_candidates: list[MatchCandidate] = Field(
        default_factory=list
    )

    original_product_id: str | None = None

    quantity_ordered: int | None = Field(
        default=None, ge=0
    )
    quantity_received: int | None = Field(
        default=None, ge=0
    )
    quantity_previously_billed: int | None = Field(
        default=None, ge=0
    )
    quantity_billed: int = Field(gt=0)

    supported_quantity: int | None = Field(
        default=None, ge=0
    )
    unsupported_quantity: int | None = Field(
        default=None, ge=0
    )

    po_unit_price_cents: int | None = Field(
        default=None, ge=0
    )
    invoice_unit_price_cents: int = Field(ge=0)

    evidence: DocumentEvidence = Field(
        default_factory=DocumentEvidence
    )

class ReconciliationResult(BaseModel):
    invoice_id: str = Field(min_length=1)
    po_id: str = Field(min_length=1)
    supplier_id: str = Field(min_length=1)

    status: ReconciliationStatus

    matched_items: list[MatchedLineItem] = Field(
        default_factory=list
    )

    exceptions: list[ReconciliationException] = Field(
        default_factory=list
    )

    validation_issues: list[str] = Field(
        default_factory=list
    )

    invoice_total_cents: int = Field(ge=0)

    total_disputed_amount_cents: int | None = Field(
        default=None, ge=0
    )

    evidence: DocumentEvidence = Field(
        default_factory=DocumentEvidence
    )

    review_status: ReviewStatus = ReviewStatus.PENDING

    reconciled_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


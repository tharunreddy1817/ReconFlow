from datetime import date

from pydantic import BaseModel, Field, model_validator

from app.schemas.reconciliation import (
    ExceptionType,
    ReconciliationStatus,
)


class InvoiceSummary(BaseModel):

    invoice_id: str
    invoice_number: str
    po_id: str
    supplier_id: str
    invoice_date: date
    currency: str

    total_amount_cents: int = Field(ge=0)

    reconciliation_status: ReconciliationStatus | None = None


class ReconciliationSummary(BaseModel):

    total_invoices: int = Field(ge=0)

    reconciled_invoices: int = Field(ge=0)

    unreconciled_invoices: int = Field(ge=0)

    matched_invoices: int = Field(ge=0)

    exception_invoices: int = Field(ge=0)

    review_required_invoices: int = Field(ge=0)

    total_invoice_amount_cents: int = Field(ge=0)

    known_disputed_amount_cents: int = Field(ge=0)

    unknown_disputed_amount_invoices: int = Field(ge=0)

    total_exceptions: int = Field(ge=0)

    exception_counts: dict[ExceptionType, int] = Field(
        default_factory=dict
    )

    @model_validator(mode="after")
    def validate_summary(self):

        if (
            self.reconciled_invoices
            + self.unreconciled_invoices
            != self.total_invoices
        ):

            raise ValueError(
                "Invoice counts are inconsistent"
            )

        if (
            self.matched_invoices
            + self.exception_invoices
            + self.review_required_invoices
            != self.reconciled_invoices
        ):

            raise ValueError(
                "Reconciliation status counts are inconsistent"
            )

        if (
            self.unknown_disputed_amount_invoices
            > self.reconciled_invoices
        ):

            raise ValueError(
                "Unknown disputed amount count is invalid"
            )

        if any(
            count < 0
            for count in self.exception_counts.values()
        ):

            raise ValueError(
                "Exception counts cannot be negative"
            )

        if (
            sum(self.exception_counts.values())
            != self.total_exceptions
        ):

            raise ValueError(
                "Exception counts are inconsistent"
            )

        return self
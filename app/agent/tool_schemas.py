from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)

from app.schemas.reconciliation import ExceptionType


RecordID = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
    ),
]


class ToolArguments(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )


class InvoiceArguments(ToolArguments):

    invoice_id: RecordID


class PurchaseOrderArguments(ToolArguments):

    po_id: RecordID


class PreviousInvoicesArguments(InvoiceArguments):

    limit: int = Field(
        default=20,
        ge=1,
        le=100,
    )


class SupplierHistoryArguments(ToolArguments):

    supplier_id: RecordID

    limit: int = Field(
        default=20,
        ge=1,
        le=100,
    )


class PolicyArguments(ToolArguments):

    exception_type: ExceptionType | None = None
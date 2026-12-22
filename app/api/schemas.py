from typing import Annotated, Generic, TypeVar

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    field_validator,
)

T = TypeVar("T")


class HealthResponse(BaseModel):
    status: str
    service: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    field: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)



InvoiceID = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
    ),
]


class BatchReconciliationRequest(BaseModel):

    invoice_ids: list[InvoiceID] | None = Field(
        default=None,
        min_length=1,
        max_length=500,
    )

    @field_validator("invoice_ids")
    @classmethod
    def validate_invoice_ids(
        cls,
        invoice_ids: list[str] | None,
    ) -> list[str] | None:

        if invoice_ids is None:
            return None

        if len(invoice_ids) != len(set(invoice_ids)):

            raise ValueError(
                "Duplicate invoice IDs are not allowed"
            )

        return invoice_ids



class BatchReconciliationResponse(BaseModel, Generic[T]):
    total: int = Field(ge=0)
    succeeded: int = Field(ge=0)
    failed: int = Field(ge=0)

    results: list[T] = Field(default_factory=list)
    errors: list[ErrorDetail] = Field(default_factory=list)

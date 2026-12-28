
import pytest

from pydantic import ValidationError

from app.api.schemas import (
    HealthResponse,
    ErrorDetail,
    ErrorResponse,
    PaginatedResponse,
    BatchReconciliationRequest,
    BatchReconciliationResponse,
)

from app.schemas.dashboard import ReconciliationSummary

from app.schemas.reconciliation import ExceptionType

def test_health_response():
    response = HealthResponse(
        status="healthy",
        service="ReconFlow",
    )

    assert response.model_dump() == {
        "status": "healthy",
        "service": "ReconFlow",
    }


def test_error_response():
    response = ErrorResponse(
        error=ErrorDetail(
            code="INVOICE_NOT_FOUND",
            message="Invoice does not exist.",
        )
    )

    assert response.error.code == "INVOICE_NOT_FOUND"
    assert response.error.field is None


def test_paginated_response():
    response = PaginatedResponse[str](
        items=["INV-001", "INV-002"],
        total=10,
        limit=2,
        offset=0,
    )

    assert len(response.items) == 2
    assert response.total == 10


@pytest.mark.parametrize(
    "field,value",
    [
        ("total", -1),
        ("limit", 0),
        ("limit", 101),
        ("offset", -1),
    ],
)
def test_invalid_pagination(field, value):
    data = {
        "items": [],
        "total": 0,
        "limit": 10,
        "offset": 0,
    }

    data[field] = value

    with pytest.raises(ValidationError):
        PaginatedResponse[str](**data)


def test_batch_request_all_invoices():
    request = BatchReconciliationRequest()

    assert request.invoice_ids is None


def test_batch_request_selected_invoices():
    request = BatchReconciliationRequest(
        invoice_ids=["INV-001", "INV-002"]
    )

    assert request.invoice_ids is not None
    assert len(request.invoice_ids) == 2


def test_batch_request_empty_invoice_list():
    with pytest.raises(ValidationError):
        BatchReconciliationRequest(invoice_ids=[])


def test_batch_response():
    response = BatchReconciliationResponse[str](
        total=2,
        succeeded=1,
        failed=1,
        results=["INV-001"],
        errors=[
            ErrorDetail(
                code="INVOICE_NOT_FOUND",
                message="INV-002 does not exist.",
            )
        ],
    )

    assert response.total == 2
    assert response.succeeded == 1
    assert response.failed == 1
    assert len(response.errors) == 1

def test_batch_request_explicit_null():

    request = BatchReconciliationRequest(
        invoice_ids=None
    )

    assert request.invoice_ids is None

def test_batch_request_normalized_duplicate_ids():

    with pytest.raises(
        ValidationError,
        match="Duplicate invoice IDs",
    ):

        BatchReconciliationRequest(
            invoice_ids=[
                "INV-00001",
                " INV-00001 ",
            ]
        )

def test_batch_request_maximum_size():

    invoice_ids = [
        f"INV-{i:05d}"
        for i in range(500)
    ]

    request = BatchReconciliationRequest(
        invoice_ids=invoice_ids
    )

    assert request.invoice_ids is not None
    assert len(request.invoice_ids) == 500

def test_batch_request_exceeds_maximum_size():

    invoice_ids = [
        f"INV-{i:05d}"
        for i in range(501)
    ]

    with pytest.raises(ValidationError):

        BatchReconciliationRequest(
            invoice_ids=invoice_ids
        )

@pytest.mark.parametrize(
    "overrides, expected_error",
    [
        (
            {"total_invoices": 1},
            "Invoice counts are inconsistent",
        ),
        (
            {"matched_invoices": 1},
            "Reconciliation status counts are inconsistent",
        ),
        (
            {"unknown_disputed_amount_invoices": 1},
            "Unknown disputed amount count is invalid",
        ),
        (
            {
                "exception_counts": {
                    ExceptionType.PRICE_MISMATCH: -1
                }
            },
            "Exception counts cannot be negative",
        ),
        (
            {"total_exceptions": 1},
            "Exception counts are inconsistent",
        ),
    ],
)
def test_invalid_reconciliation_summary(
    overrides,
    expected_error,
):

    data = {
        "total_invoices": 0,
        "reconciled_invoices": 0,
        "unreconciled_invoices": 0,
        "matched_invoices": 0,
        "exception_invoices": 0,
        "review_required_invoices": 0,
        "total_invoice_amount_cents": 0,
        "known_disputed_amount_cents": 0,
        "unknown_disputed_amount_invoices": 0,
        "total_exceptions": 0,
        "exception_counts": {},
    }

    data.update(overrides)

    with pytest.raises(
        ValidationError,
        match=expected_error,
    ):

        ReconciliationSummary.model_validate(data)

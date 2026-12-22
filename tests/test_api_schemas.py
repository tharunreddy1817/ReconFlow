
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

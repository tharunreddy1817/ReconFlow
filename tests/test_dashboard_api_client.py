from unittest.mock import Mock

import pytest
import requests

from dashboard.api_client import ReconFlowAPIClient
from dashboard.config import DashboardConfig

from dashboard.exceptions import (
    DashboardAPIError,
    APIConnectionError,
    APITimeoutError,
    APIValidationError,
    APINotFoundError,
    APIConflictError,
    APIServerError,
    APIResponseError,
)


@pytest.fixture
def session():

    return Mock(spec=requests.Session)


@pytest.fixture
def client(session):

    return ReconFlowAPIClient(
        config=DashboardConfig(),
        session=session,
    )


def make_response(
    status_code=200,
    payload=None,
):

    response = Mock(spec=requests.Response)

    response.status_code = status_code
    response.json.return_value = payload

    return response

def test_get_health(client, session):

    payload = {
        "status": "healthy",
        "service": "ReconFlow",
    }

    session.request.return_value = make_response(
        200,
        payload,
    )

    assert client.get_health() == payload

    session.request.assert_called_once_with(
        method="GET",
        url="http://127.0.0.1:8000/health",
        timeout=(5.0, 30.0),
        allow_redirects=False,
    )

@pytest.mark.parametrize(
    "status_code,expected_exception",
    [
        (301, DashboardAPIError),
        (400, APIValidationError),
        (404, APINotFoundError),
        (409, APIConflictError),
        (413, APIValidationError),
        (415, APIValidationError),
        (422, APIValidationError),
        (429, DashboardAPIError),
        (500, APIServerError),
        (503, APIServerError),
    ],
)
def test_http_error_mapping(
    client,
    session,
    status_code,
    expected_exception,
):

    session.request.return_value = make_response(
        status_code,
        {
            "error": {
                "code": "TEST_ERROR",
                "message": "Test message",
                "field": "invoice_id",
            }
        },
    )

    with pytest.raises(expected_exception) as exc:

        client.get_health()

    assert exc.value.status_code == status_code
    assert exc.value.code == "TEST_ERROR"
    assert exc.value.field == "invoice_id"

@pytest.mark.parametrize(
    "network_error,expected_exception",
    [
        (
            requests.exceptions.Timeout,
            APITimeoutError,
        ),
        (
            requests.exceptions.ConnectionError,
            APIConnectionError,
        ),
        (
            requests.exceptions.RequestException,
            DashboardAPIError,
        ),
    ],
)
def test_network_failures(
    client,
    session,
    network_error,
    expected_exception,
):

    session.request.side_effect = network_error()

    with pytest.raises(expected_exception):

        client.get_health()

def test_invalid_json(client, session):

    response = make_response(200)

    response.json.side_effect = ValueError(
        "Invalid JSON"
    )

    session.request.return_value = response

    with pytest.raises(APIResponseError):

        client.get_health()


@pytest.mark.parametrize(
    "payload",
    [
        None,
        "invalid",
        123,
        True,
        [],
    ],
)
def test_invalid_object_response(
    client,
    session,
    payload,
):

    session.request.return_value = make_response(
        200,
        payload,
    )

    with pytest.raises(APIResponseError):

        client.get_health()

def test_list_ingestions(client, session):

    session.request.return_value = make_response(
        200,
        {
            "items": [],
            "total": 0,
            "limit": 20,
            "offset": 10,
        },
    )

    client.list_ingestions(
        status="INGESTED",
        limit=20,
        offset=10,
    )

    kwargs = session.request.call_args.kwargs

    assert kwargs["params"] == {
        "status": "INGESTED",
        "limit": 20,
        "offset": 10,
    }


@pytest.mark.parametrize(
    "limit,offset",
    [
        (0, 0),
        (101, 0),
        (10, -1),
    ],
)
def test_invalid_pagination(
    client,
    session,
    limit,
    offset,
):

    with pytest.raises(ValueError):

        client.list_ingestions(
            limit=limit,
            offset=offset,
        )

    session.request.assert_not_called()

def test_upload_document(client, session):

    session.request.return_value = make_response(
        201,
        {"status": "INGESTED"},
    )

    client.upload_document(
        "invoice.pdf",
        b"%PDF-test",
        "application/pdf",
    )

    kwargs = session.request.call_args.kwargs

    assert kwargs["method"] == "POST"

    assert kwargs["url"].endswith(
        "/api/v1/documents/upload"
    )

    assert kwargs["files"] == {
        "file": (
            "invoice.pdf",
            b"%PDF-test",
            "application/pdf",
        )
    }

    assert kwargs["timeout"] == (5.0, 180.0)

def test_reconcile_invoice(client, session):

    session.request.return_value = make_response(
        200,
        {"invoice_id": "INV-001"},
    )

    client.reconcile_invoice("INV-001")

    kwargs = session.request.call_args.kwargs

    assert kwargs["method"] == "POST"

    assert kwargs["url"].endswith(
        "/api/v1/reconciliation/INV-001"
    )

    assert kwargs["timeout"] == (5.0, 180.0)


@pytest.mark.parametrize(
    "invoice_ids",
    [
        None,
        ["INV-001", "INV-002"],
    ],
)
def test_reconcile_batch(
    client,
    session,
    invoice_ids,
):

    session.request.return_value = make_response(
        200,
        {"status": "COMPLETED"},
    )

    client.reconcile_batch(invoice_ids)

    kwargs = session.request.call_args.kwargs

    assert kwargs["json"] == {
        "invoice_ids": invoice_ids,
    }

    assert kwargs["url"].endswith(
        "/api/v1/reconciliation/batch"
    )

def test_investigate_invoice(client, session):

    session.request.return_value = make_response(
        201,
        {"status": "COMPLETED"},
    )

    client.investigate_invoice(
        "INV-001",
        question="Explain the price mismatch.",
    )

    kwargs = session.request.call_args.kwargs

    assert kwargs["json"] == {
        "invoice_id": "INV-001",
        "question": "Explain the price mismatch.",
    }

    assert kwargs["timeout"] == (5.0, 240.0)

@pytest.mark.parametrize(
    "decision",
    ["APPROVED", "REJECTED"],
)
def test_submit_review(
    client,
    session,
    decision,
):

    session.request.return_value = make_response(
        201,
        {"decision": decision},
    )

    client.submit_review(
        "INVESTIGATION-001",
        reviewer_id="reviewer-001",
        decision=decision,
        comment="Evidence reviewed.",
    )

    kwargs = session.request.call_args.kwargs

    assert kwargs["json"] == {
        "reviewer_id": "reviewer-001",
        "decision": decision,
        "comment": "Evidence reviewed.",
    }

    assert kwargs["url"].endswith(
        "/api/v1/investigations/"
        "INVESTIGATION-001/reviews"
    )


def test_invalid_review_decision(
    client,
    session,
):

    with pytest.raises(ValueError):

        client.submit_review(
            "INVESTIGATION-001",
            reviewer_id="reviewer-001",
            decision="PENDING",
        )

    session.request.assert_not_called()


def test_list_reviews(client, session):

    session.request.return_value = make_response(
        200,
        [],
    )

    assert client.list_reviews(
        "INVESTIGATION-001"
    ) == []

@pytest.mark.parametrize(
    "record_id",
    [
        "",
        " ",
        ".",
        "..",
        "../health",
        "test/path",
        "test\\path",
    ],
)
def test_invalid_record_ids(
    client,
    session,
    record_id,
):

    with pytest.raises(ValueError):

        client.get_invoice(record_id)

    session.request.assert_not_called()


def test_server_error_message_sanitized(
    client,
    session,
):

    session.request.return_value = make_response(
        500,
        {
            "error": {
                "message": "Internal database details"
            }
        },
    )

    with pytest.raises(APIServerError) as exc:

        client.get_health()

    assert str(exc.value) == (
        "An internal backend error occurred."
    )


def test_post_timeout_not_retried(
    client,
    session,
):

    session.request.side_effect = (
        requests.exceptions.Timeout()
    )

    with pytest.raises(APITimeoutError):

        client.reconcile_invoice("INV-001")

    assert session.request.call_count == 1


def test_injected_session_not_closed(
    client,
    session,
):

    client.close()

    session.close.assert_not_called()

@pytest.mark.parametrize(
    "status_code,status,expected_exception",
    [
        (409, "CONFLICT", APIConflictError),
        (500, "FAILED", APIServerError),
    ],
)
def test_preserve_ingestion_error_record(
    client,
    session,
    status_code,
    status,
    expected_exception,
):

    session.request.return_value = make_response(
        status_code,
        {
            "record": {
                "ingestion_id": "ING-001",
                "file_name": "invoice.pdf",
                "status": status,
                "error_message": "Internal details",
            },
            "extraction_result": None,
        },
    )

    with pytest.raises(expected_exception) as exc:

        client.upload_document(
            "invoice.pdf",
            b"%PDF-test",
            "application/pdf",
        )

    record = exc.value.ingestion_record

    assert record is not None

    assert record["ingestion_id"] == "ING-001"

    assert record["status"] == status

    assert record["error_message"] != "Internal details"

def test_list_invoices(client, session):

    session.request.return_value = make_response(
        200,
        {
            "items": [],
            "total": 330,
            "limit": 10,
            "offset": 20,
        },
    )

    result = client.list_invoices(
        limit=10,
        offset=20,
    )

    assert result["total"] == 330

    kwargs = session.request.call_args.kwargs

    assert kwargs["method"] == "GET"

    assert kwargs["url"].endswith(
        "/api/v1/invoices"
    )

    assert kwargs["params"] == {
        "limit": 10,
        "offset": 20,
    }


def test_list_reconciliation_results(
    client,
    session,
):

    session.request.return_value = make_response(
        200,
        {
            "items": [],
            "total": 180,
            "limit": 10,
            "offset": 0,
        },
    )

    result = client.list_reconciliation_results(
        status="EXCEPTION",
        limit=10,
    )

    assert result["total"] == 180

    kwargs = session.request.call_args.kwargs

    assert kwargs["method"] == "GET"

    assert kwargs["url"].endswith(
        "/api/v1/reconciliation/results"
    )

    assert kwargs["params"] == {
        "status": "EXCEPTION",
        "limit": 10,
        "offset": 0,
    }


def test_list_reconciliation_runs(
    client,
    session,
):

    session.request.return_value = make_response(
        200,
        {
            "items": [],
            "total": 5,
            "limit": 5,
            "offset": 0,
        },
    )

    result = client.list_reconciliation_runs(
        limit=5,
    )

    assert result["total"] == 5

    kwargs = session.request.call_args.kwargs

    assert kwargs["method"] == "GET"

    assert kwargs["url"].endswith(
        "/api/v1/reconciliation/runs"
    )

    assert kwargs["params"] == {
        "limit": 5,
        "offset": 0,
    }


def test_get_reconciliation_summary(
    client,
    session,
):

    payload = {
        "total_invoices": 330,
        "matched_invoices": 120,
    }

    session.request.return_value = make_response(
        200,
        payload,
    )

    result = client.get_reconciliation_summary()

    assert result == payload

    kwargs = session.request.call_args.kwargs

    assert kwargs["method"] == "GET"

    assert kwargs["url"].endswith(
        "/api/v1/reconciliation/summary"
    )
from unittest.mock import Mock

import json
import pytest

from fastapi.testclient import TestClient

from app.main import create_app

from app.api.dependencies import (
    get_investigation_service,
)

from app.api.investigation_schemas import (
    InvestigationResponse,
)

from app.agent.investigation_models import (
    InvestigationOutcome,
    InvestigationStatus,
)

from app.schemas.reconciliation import ReviewStatus

from app.database.investigation_repository import (
    StaleInvestigationError,
)

from test_investigation_service import (
    db_path,
    snapshot,
    outcome,
    service,
)


BASE_URL = "/api/v1/investigations"


@pytest.fixture
def client(db_path, service):

    app = create_app(
        db_path=db_path
    )

    app.dependency_overrides[
        get_investigation_service
    ] = lambda: service

    with TestClient(
        app,
        raise_server_exceptions=False,
    ) as test_client:

        yield test_client


@pytest.fixture
def invoice_id(snapshot):

    return snapshot.result.invoice_id


def create_investigation(
    client,
    invoice_id,
):

    response = client.post(
        BASE_URL,
        json={
            "invoice_id": invoice_id,
            "question": "Investigate discrepancies",
        },
    )

    assert response.status_code == 201, (
        response.text
    )

    return response.json()


@pytest.fixture
def created(client, invoice_id):

    return create_investigation(
        client,
        invoice_id,
    )


def review_url(investigation_id):

    return (
        f"{BASE_URL}/{investigation_id}/reviews"
    )


def submit_review(
    client,
    investigation_id,
    decision="APPROVED",
):

    return client.post(
        review_url(investigation_id),
        json={
            "reviewer_id": "reviewer-001",
            "decision": decision,
            "comment": "Review completed",
        },
    )


# ------------------------------------------
# Investigation creation
# ------------------------------------------

def test_create_investigation(
    client,
    created,
    invoice_id,
):

    assert created["investigation_id"]

    assert created["invoice_id"] == invoice_id

    assert created["status"] == "COMPLETED"

    assert created["review_status"] == "PENDING"

    assert created["report"] is not None


def test_response_schema(created):

    response = InvestigationResponse.model_validate_json(
        json.dumps(created)
    )

    assert (
        response.status
        == InvestigationStatus.COMPLETED
    )


def test_create_missing_invoice(client):

    response = client.post(
        BASE_URL,
        json={
            "invoice_id": "missing-invoice",
        },
    )

    assert response.status_code == 404

    assert (
        response.json()["error"]["code"]
        == "NOT_FOUND"
    )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"invoice_id": ""},
        {"invoice_id": "x" * 129},
        {
            "invoice_id": "INV-001",
            "question": "x" * 2001,
        },
        {
            "invoice_id": "INV-001",
            "review_status": "APPROVED",
        },
    ],
)
def test_invalid_investigation_request(
    client,
    payload,
):

    response = client.post(
        BASE_URL,
        json=payload,
    )

    assert response.status_code == 422

    assert (
        response.json()["error"]["code"]
        == "VALIDATION_ERROR"
    )


@pytest.mark.parametrize(
    "status",
    [
        InvestigationStatus.EVIDENCE_UNAVAILABLE,
        InvestigationStatus.EXECUTION_FAILED,
        InvestigationStatus.LIMIT_REACHED,
        InvestigationStatus.INVALID_RESPONSE,
        InvestigationStatus.VALIDATION_FAILED,
        InvestigationStatus.INTERNAL_ERROR,
    ],
)
def test_failed_investigation_created(
    client,
    service,
    invoice_id,
    status,
):

    service._investigator.investigate.return_value = (
        InvestigationOutcome(
            invoice_id=invoice_id,

            status=status,

            error_message=(
                "Sensitive internal provider error"
            ),
        )
    )

    data = create_investigation(
        client,
        invoice_id,
    )

    assert data["status"] == status.value

    assert data["report"] is None

    assert data["review_status"] is None

    assert data["error_message"]

    assert (
        "Sensitive internal provider error"
        not in str(data)
    )


# ------------------------------------------
# Retrieval
# ------------------------------------------

def test_get_investigation(
    client,
    created,
):

    response = client.get(
        f"{BASE_URL}/{created['investigation_id']}"
    )

    assert response.status_code == 200

    assert response.json() == created


def test_get_missing_investigation(client):

    response = client.get(
        f"{BASE_URL}/missing-investigation"
    )

    assert response.status_code == 404


def test_empty_investigation_list(client):

    response = client.get(BASE_URL)

    assert response.status_code == 200

    assert response.json()["total"] == 0

    assert response.json()["items"] == []


def test_list_investigations(
    client,
    created,
):

    response = client.get(BASE_URL)

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 1

    assert data["items"] == [created]


def test_filter_by_status(
    client,
    created,
):

    response = client.get(
        BASE_URL,
        params={"status": "COMPLETED"},
    )

    assert response.status_code == 200

    assert response.json()["total"] == 1

    response = client.get(
        BASE_URL,
        params={"status": "EXECUTION_FAILED"},
    )

    assert response.status_code == 200

    assert response.json()["total"] == 0


def test_filter_by_review_status(
    client,
    created,
):

    response = client.get(
        BASE_URL,
        params={"review_status": "PENDING"},
    )

    assert response.status_code == 200

    assert response.json()["total"] == 1

    response = client.get(
        BASE_URL,
        params={"review_status": "APPROVED"},
    )

    assert response.status_code == 200

    assert response.json()["total"] == 0


def test_combined_filters(
    client,
    created,
):

    response = client.get(
        BASE_URL,
        params={
            "status": "COMPLETED",
            "review_status": "PENDING",
        },
    )

    assert response.status_code == 200

    assert response.json()["total"] == 1


def test_list_pagination(
    client,
    invoice_id,
):

    first = create_investigation(
        client,
        invoice_id,
    )

    second = create_investigation(
        client,
        invoice_id,
    )

    assert (
        first["investigation_id"]
        != second["investigation_id"]
    )

    response = client.get(
        BASE_URL,
        params={
            "limit": 1,
            "offset": 1,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 2

    assert data["limit"] == 1

    assert data["offset"] == 1

    assert data["items"] == [first]


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"limit": "invalid"},
        {"status": "UNKNOWN"},
        {"review_status": "UNKNOWN"},
    ],
)
def test_invalid_list_parameters(
    client,
    params,
):

    response = client.get(
        BASE_URL,
        params=params,
    )

    assert response.status_code == 422


# ------------------------------------------
# Invoice investigation history
# ------------------------------------------

def test_invoice_history(
    client,
    invoice_id,
    created,
):

    response = client.get(
        f"/api/v1/invoices/{invoice_id}/investigations"
    )

    assert response.status_code == 200

    assert response.json()["total"] == 1

    assert response.json()["items"] == [created]


def test_empty_invoice_history(
    client,
    invoice_id,
):

    response = client.get(
        f"/api/v1/invoices/{invoice_id}/investigations"
    )

    assert response.status_code == 200

    assert response.json()["total"] == 0


def test_missing_invoice_history(client):

    response = client.get(
        "/api/v1/invoices/missing/investigations"
    )

    assert response.status_code == 404


def test_invoice_history_pagination(
    client,
    invoice_id,
):

    first = create_investigation(
        client,
        invoice_id,
    )

    create_investigation(
        client,
        invoice_id,
    )

    response = client.get(
        f"/api/v1/invoices/{invoice_id}/investigations",
        params={
            "limit": 1,
            "offset": 1,
        },
    )

    assert response.status_code == 200

    assert response.json()["total"] == 2

    assert response.json()["items"] == [first]


# ------------------------------------------
# Human review
# ------------------------------------------

@pytest.mark.parametrize(
    "decision",
    [
        "APPROVED",
        "REJECTED",
    ],
)
def test_submit_review(
    client,
    created,
    decision,
):

    investigation_id = created["investigation_id"]

    response = submit_review(
        client,
        investigation_id,
        decision,
    )

    assert response.status_code == 201

    assert response.json()["decision"] == decision

    retrieved = client.get(
        f"{BASE_URL}/{investigation_id}"
    ).json()

    assert retrieved["review_status"] == decision

    assert retrieved["report"] == created["report"]


def test_repeated_review(
    client,
    created,
):

    investigation_id = created["investigation_id"]

    assert submit_review(
        client,
        investigation_id,
    ).status_code == 201

    response = submit_review(
        client,
        investigation_id,
    )

    assert response.status_code == 409

    assert (
        response.json()["error"]["code"]
        == "CONFLICT"
    )


def test_review_missing_investigation(client):

    response = submit_review(
        client,
        "missing-investigation",
    )

    assert response.status_code == 404


def test_failed_investigation_review(
    client,
    service,
    invoice_id,
):

    service._investigator.investigate.return_value = (
        InvestigationOutcome(
            invoice_id=invoice_id,

            status=InvestigationStatus.EXECUTION_FAILED,

            error_message="Execution failed",
        )
    )

    created = create_investigation(
        client,
        invoice_id,
    )

    response = submit_review(
        client,
        created["investigation_id"],
    )

    assert response.status_code == 409


def test_stale_investigation_review(
    client,
    service,
    created,
    monkeypatch,
):

    monkeypatch.setattr(
        service,
        "review_investigation",
        Mock(
            side_effect=StaleInvestigationError(
                "Internal reconciliation details"
            )
        ),
    )

    response = submit_review(
        client,
        created["investigation_id"],
    )

    assert response.status_code == 409

    assert (
        "Internal reconciliation details"
        not in response.text
    )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {
            "reviewer_id": "",
            "decision": "APPROVED",
        },
        {
            "reviewer_id": "reviewer-001",
            "decision": "PENDING",
        },
        {
            "reviewer_id": "reviewer-001",
            "decision": "PAY_INVOICE",
        },
        {
            "reviewer_id": "reviewer-001",
            "decision": "APPROVED",
            "comment": "x" * 2001,
        },
    ],
)
def test_invalid_review_request(
    client,
    created,
    payload,
):

    response = client.post(
        review_url(
            created["investigation_id"]
        ),
        json=payload,
    )

    assert response.status_code == 422


# ------------------------------------------
# Review history
# ------------------------------------------

def test_empty_review_history(
    client,
    created,
):

    response = client.get(
        review_url(
            created["investigation_id"]
        )
    )

    assert response.status_code == 200

    assert response.json() == []


def test_review_history(
    client,
    created,
):

    investigation_id = created["investigation_id"]

    review = submit_review(
        client,
        investigation_id,
    )

    assert review.status_code == 201

    response = client.get(
        review_url(investigation_id)
    )

    assert response.status_code == 200

    assert response.json() == [review.json()]


def test_missing_review_history(client):

    response = client.get(
        review_url("missing-investigation")
    )

    assert response.status_code == 404


# ------------------------------------------
# Security and error handling
# ------------------------------------------

def test_execution_trace_not_exposed(created):

    forbidden_fields = {
        "execution",
        "execution_json",
        "final_response",
        "steps",
        "tool_calls",
        "tool_results",
        "arguments",
        "system_prompt",
    }

    def check(value):

        if isinstance(value, dict):

            assert not (
                forbidden_fields & value.keys()
            )

            for child in value.values():

                check(child)

        elif isinstance(value, list):

            for child in value:

                check(child)

    check(created)


def test_execution_statistics_exposed(created):

    summary = created["execution_summary"]

    assert summary is not None

    assert summary["total_tool_calls"] == 1

    assert summary["total_tokens"] == (
        summary["total_input_tokens"]
        + summary["total_output_tokens"]
    )


def test_internal_error_sanitized(
    client,
    service,
    invoice_id,
    monkeypatch,
):

    monkeypatch.setattr(
        service,
        "investigate_invoice",
        Mock(
            side_effect=RuntimeError(
                "Sensitive database connection details"
            )
        ),
    )

    response = client.post(
        BASE_URL,
        json={"invoice_id": invoice_id},
    )

    assert response.status_code == 500

    assert (
        response.json()["error"]["code"]
        == "INTERNAL_SERVER_ERROR"
    )

    assert (
        "Sensitive database connection details"
        not in response.text
    )


def test_review_does_not_approve_payment(
    client,
    created,
    invoice_id,
):

    reconciliation_url = (
        f"/api/v1/reconciliation/{invoice_id}"
    )

    before = client.get(reconciliation_url)

    assert before.status_code == 200

    review = submit_review(
        client,
        created["investigation_id"],
    )

    assert review.status_code == 201

    after = client.get(reconciliation_url)

    assert after.status_code == 200

    assert after.json() == before.json()
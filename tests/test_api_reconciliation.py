
import pytest

from fastapi.testclient import TestClient

from app.main import create_app

from app.schemas.reconciliation_persistence import (
    StoredReconciliationResult,
    ReconciliationRun,
)

from test_api_records import api_client


BASE_URL = "/api/v1/reconciliation"
INVOICE_ID = "INV-001"
INVOICE_URL = f"{BASE_URL}/{INVOICE_ID}"
HISTORY_URL = f"{INVOICE_URL}/history"


def execute_reconciliation(client):

    response = client.post(INVOICE_URL)

    assert response.status_code == 200

    return response.json()


# ------------------------------------------
# Individual reconciliation
# ------------------------------------------

def test_reconcile_single_invoice(api_client):

    data = execute_reconciliation(api_client)

    assert data["result_id"]
    assert data["run_id"]

    result = data["result"]

    assert result["invoice_id"] == INVOICE_ID
    assert result["po_id"] == "PO-001"
    assert result["supplier_id"] == "SUP-001"
    assert result["status"] == "MATCHED"
    assert result["exceptions"] == []
    assert result["invoice_total_cents"] == 50000


def test_reconciliation_response_schema(api_client):

    data = execute_reconciliation(api_client)

    stored = StoredReconciliationResult.model_validate(
        data
    )

    assert stored.result.invoice_id == INVOICE_ID


def test_reconciliation_matched_items(api_client):

    data = execute_reconciliation(api_client)

    items = data["result"]["matched_items"]

    assert len(items) == 1

    item = items[0]

    assert item["matching_status"] == "MATCHED"
    assert item["product_id"] == "PROD-001"
    assert item["quantity_billed"] == 10


def test_reconciliation_missing_invoice(api_client):

    response = api_client.post(
        f"{BASE_URL}/NONEXISTENT"
    )

    assert response.status_code == 404


# ------------------------------------------
# Latest result retrieval
# ------------------------------------------

def test_latest_result_before_reconciliation(api_client):

    response = api_client.get(INVOICE_URL)

    assert response.status_code == 404


def test_latest_result_after_reconciliation(api_client):

    created = execute_reconciliation(api_client)

    response = api_client.get(INVOICE_URL)

    assert response.status_code == 200
    assert response.json() == created


def test_latest_result_missing_invoice(api_client):

    response = api_client.get(
        f"{BASE_URL}/NONEXISTENT"
    )

    assert response.status_code == 404


def test_latest_result_after_multiple_runs(api_client):

    first = execute_reconciliation(api_client)

    second = execute_reconciliation(api_client)

    assert first["result_id"] != second["result_id"]
    assert first["run_id"] != second["run_id"]

    response = api_client.get(INVOICE_URL)

    assert response.status_code == 200

    assert (
        response.json()["result_id"]
        == second["result_id"]
    )


# ------------------------------------------
# Reconciliation history
# ------------------------------------------

def test_empty_reconciliation_history(api_client):

    response = api_client.get(HISTORY_URL)

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 0
    assert data["items"] == []


def test_reconciliation_history(api_client):

    first = execute_reconciliation(api_client)

    second = execute_reconciliation(api_client)

    response = api_client.get(HISTORY_URL)

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 2
    assert len(data["items"]) == 2

    assert (
        data["items"][0]["result_id"]
        == second["result_id"]
    )

    assert (
        data["items"][1]["result_id"]
        == first["result_id"]
    )


def test_reconciliation_history_pagination(api_client):

    first = execute_reconciliation(api_client)

    execute_reconciliation(api_client)

    response = api_client.get(
        HISTORY_URL,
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
    assert len(data["items"]) == 1

    assert (
        data["items"][0]["result_id"]
        == first["result_id"]
    )


def test_history_offset_beyond_total(api_client):

    execute_reconciliation(api_client)

    response = api_client.get(
        HISTORY_URL,
        params={"offset": 100},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 1
    assert data["items"] == []


def test_history_missing_invoice(api_client):

    response = api_client.get(
        f"{BASE_URL}/NONEXISTENT/history"
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"limit": "invalid"},
    ],
)
def test_invalid_history_parameters(
    api_client,
    params,
):

    response = api_client.get(
        HISTORY_URL,
        params=params,
    )

    assert response.status_code == 422


# ------------------------------------------
# Batch reconciliation
# ------------------------------------------

def test_batch_reconcile_all(api_client):

    response = api_client.post(
        f"{BASE_URL}/batch",
        json={},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["run_type"] == "BATCH"
    assert data["status"] == "COMPLETED"
    assert data["total_invoices"] == 1
    assert data["successful_invoices"] == 1
    assert data["failed_invoices"] == 0

    run = ReconciliationRun.model_validate(data)

    assert run.run_id


def test_batch_reconcile_without_body(api_client):

    response = api_client.post(
        f"{BASE_URL}/batch"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "COMPLETED"


def test_batch_selected_invoices(api_client):

    response = api_client.post(
        f"{BASE_URL}/batch",
        json={
            "invoice_ids": [INVOICE_ID]
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["run_type"] == "BATCH"
    assert data["total_invoices"] == 1
    assert data["successful_invoices"] == 1
    assert data["failed_invoices"] == 0


def test_batch_partial_failure(api_client):

    response = api_client.post(
        f"{BASE_URL}/batch",
        json={
            "invoice_ids": [
                INVOICE_ID,
                "NONEXISTENT",
            ]
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "PARTIAL"
    assert data["total_invoices"] == 2
    assert data["successful_invoices"] == 1
    assert data["failed_invoices"] == 1
    assert data["error_message"]


def test_batch_complete_failure(api_client):

    response = api_client.post(
        f"{BASE_URL}/batch",
        json={
            "invoice_ids": [
                "NONEXISTENT-1",
                "NONEXISTENT-2",
            ]
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "FAILED"
    assert data["total_invoices"] == 2
    assert data["successful_invoices"] == 0
    assert data["failed_invoices"] == 2


@pytest.mark.parametrize(
    "payload",
    [
        {"invoice_ids": []},
        {"invoice_ids": [""]},
        {"invoice_ids": ["   "]},
        {"invoice_ids": [INVOICE_ID, INVOICE_ID]},
        {"invoice_ids": "INV-001"},
        {"invoice_ids": [
            f"INV-{i}" for i in range(501)
        ]},
    ],
)
def test_invalid_batch_requests(
    api_client,
    payload,
):

    response = api_client.post(
        f"{BASE_URL}/batch",
        json=payload,
    )

    assert response.status_code == 422


def test_batch_empty_database(tmp_path):

    app = create_app(
        db_path=tmp_path / "empty.db"
    )

    with TestClient(app) as client:

        response = client.post(
            f"{BASE_URL}/batch",
            json={},
        )

        assert response.status_code == 200

        data = response.json()

        assert data["status"] == "COMPLETED"
        assert data["total_invoices"] == 0
        assert data["successful_invoices"] == 0
        assert data["failed_invoices"] == 0


# ------------------------------------------
# Persistence
# ------------------------------------------

def test_batch_result_persistence(api_client):

    response = api_client.post(
        f"{BASE_URL}/batch",
        json={
            "invoice_ids": [INVOICE_ID]
        },
    )

    assert response.status_code == 200

    run_id = response.json()["run_id"]

    latest = api_client.get(INVOICE_URL)

    assert latest.status_code == 200
    assert latest.json()["run_id"] == run_id


def test_get_requests_do_not_create_runs(api_client):

    execute_reconciliation(api_client)

    for _ in range(3):

        assert (
            api_client.get(INVOICE_URL).status_code
            == 200
        )

        assert (
            api_client.get(HISTORY_URL).status_code
            == 200
        )

    history = api_client.get(HISTORY_URL).json()

    assert history["total"] == 1


# ------------------------------------------
# OpenAPI
# ------------------------------------------

def test_reconciliation_openapi(api_client):

    response = api_client.get("/openapi.json")

    assert response.status_code == 200

    paths = response.json()["paths"]

    assert "post" in paths[
        f"{BASE_URL}/batch"
    ]

    assert "post" in paths[
        f"{BASE_URL}/{{invoice_id}}"
    ]

    assert "get" in paths[
        f"{BASE_URL}/{{invoice_id}}"
    ]

    assert "get" in paths[
        f"{BASE_URL}/{{invoice_id}}/history"
    ]

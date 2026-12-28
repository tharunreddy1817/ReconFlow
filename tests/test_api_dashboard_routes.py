import pytest

from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas.reconciliation import ExceptionType

import sqlite3

from unittest.mock import Mock

from app.api.routes import records

from app.api.routes import reconciliation
from app.api.routes import ingestions
from app.services.ingestion_service import IngestionService

from app.services.reconciliation_service import (
    ReconciliationService,
)

@pytest.fixture
def empty_api_client(tmp_path):

    app = create_app(
        db_path=tmp_path / "dashboard_api.db"
    )

    with TestClient(
        app,
        raise_server_exceptions=False,
    ) as client:

        yield client


@pytest.mark.parametrize(
    "endpoint",
    [
        "/api/v1/invoices",
        "/api/v1/reconciliation/results",
        "/api/v1/reconciliation/runs",
    ],
)
def test_empty_dashboard_listing(
    empty_api_client,
    endpoint,
):

    response = empty_api_client.get(endpoint)

    assert response.status_code == 200

    data = response.json()

    assert data["items"] == []
    assert data["total"] == 0
    assert data["limit"] == 50
    assert data["offset"] == 0

@pytest.mark.parametrize(
    "endpoint",
    [
        "/api/v1/invoices",
        "/api/v1/reconciliation/results",
        "/api/v1/reconciliation/runs",
    ],
)
@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": -1},
        {"limit": 101},
        {"limit": "invalid"},
        {"offset": -1},
        {"offset": "invalid"},
    ],
)
def test_dashboard_invalid_pagination(
    empty_api_client,
    endpoint,
    params,
):

    response = empty_api_client.get(
        endpoint,
        params=params,
    )

    assert response.status_code == 422

    assert response.json()["error"]["code"] == (
        "VALIDATION_ERROR"
    )

@pytest.mark.parametrize(
    "endpoint",
    [
        "/api/v1/invoices",
        "/api/v1/reconciliation/results",
        "/api/v1/reconciliation/runs",
    ],
)
@pytest.mark.parametrize("limit", [1, 100])
def test_dashboard_valid_pagination(
    empty_api_client,
    endpoint,
    limit,
):

    response = empty_api_client.get(
        endpoint,
        params={
            "limit": limit,
            "offset": 1000,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["items"] == []
    assert data["total"] == 0
    assert data["limit"] == limit
    assert data["offset"] == 1000

def test_invalid_reconciliation_status(
    empty_api_client,
):

    response = empty_api_client.get(
        "/api/v1/reconciliation/results",
        params={"status": "INVALID_STATUS"},
    )

    assert response.status_code == 422

    assert response.json()["error"]["code"] == (
        "VALIDATION_ERROR"
    )

def test_empty_reconciliation_summary(
    empty_api_client,
):

    response = empty_api_client.get(
        "/api/v1/reconciliation/summary"
    )

    assert response.status_code == 200

    assert response.json() == {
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
        "exception_counts": {
            exception_type.value: 0
            for exception_type in ExceptionType
        },
    }

def test_invoice_listing_database_failure_recovery(
    empty_api_client,
    monkeypatch,
):

    original_function = records.list_invoice_summaries

    failing_function = Mock(
        side_effect=sqlite3.OperationalError(
            "Private database diagnostic"
        )
    )

    with monkeypatch.context() as patch:

        patch.setattr(
            records,
            "list_invoice_summaries",
            failing_function,
        )

        response = empty_api_client.get(
            "/api/v1/invoices"
        )

        assert response.status_code == 500

        assert "Private database diagnostic" not in (
            response.text
        )

        failing_function.assert_called_once()

    assert (
        records.list_invoice_summaries
        is original_function
    )

    response = empty_api_client.get(
        "/api/v1/invoices"
    )

    assert response.status_code == 200

    assert response.json()["items"] == []
    assert response.json()["total"] == 0

def test_invoice_listing_rolls_back_on_failure(
    empty_api_client,
    monkeypatch,
):

    observed_connections = []

    def fail_listing(conn, **kwargs):

        assert conn.in_transaction

        observed_connections.append(conn)

        raise sqlite3.OperationalError(
            "Simulated query failure"
        )

    with monkeypatch.context() as patch:

        patch.setattr(
            records,
            "list_invoice_summaries",
            fail_listing,
        )

        response = empty_api_client.get(
            "/api/v1/invoices"
        )

        assert response.status_code == 500

    assert len(observed_connections) == 1

    conn = observed_connections[0]

    with pytest.raises(
        sqlite3.ProgrammingError,
        match="closed database",
    ):

        conn.execute("SELECT 1")

    response = empty_api_client.get(
        "/api/v1/invoices"
    )

    assert response.status_code == 200

def test_invoice_listing_explicit_rollback(
    monkeypatch,
):

    conn = Mock()

    monkeypatch.setattr(
        records,
        "count_invoices",
        Mock(return_value=0),
    )

    monkeypatch.setattr(
        records,
        "list_invoice_summaries",
        Mock(
            side_effect=sqlite3.OperationalError(
                "Simulated query failure"
            )
        ),
    )

    with pytest.raises(sqlite3.OperationalError):

        records.retrieve_invoices(
            conn=conn,
            limit=50,
            offset=0,
        )

    conn.execute.assert_called_once_with("BEGIN")

    conn.rollback.assert_called_once_with()

@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
    ],
)
def test_invalid_pagination_skips_repository(
    empty_api_client,
    monkeypatch,
    params,
):

    repository_function = Mock()

    monkeypatch.setattr(
        records,
        "list_invoice_summaries",
        repository_function,
    )

    response = empty_api_client.get(
        "/api/v1/invoices",
        params=params,
    )

    assert response.status_code == 422

    repository_function.assert_not_called()

@pytest.mark.parametrize(
    "route_module, repository_function, endpoint",
    [
        (
            reconciliation,
            "list_latest_reconciliation_results",
            "/api/v1/reconciliation/results",
        ),
        (
            reconciliation,
            "list_reconciliation_runs",
            "/api/v1/reconciliation/runs",
        ),
        (
            reconciliation,
            "get_reconciliation_summary",
            "/api/v1/reconciliation/summary",
        ),
        (
            ingestions,
            "list_ingestions",
            "/api/v1/ingestions",
        ),
    ],
)
def test_dashboard_database_failure_recovery(
    empty_api_client,
    monkeypatch,
    route_module,
    repository_function,
    endpoint,
):

    observed_connections = []

    def fail_query(conn, *args, **kwargs):

        assert conn.in_transaction

        observed_connections.append(conn)

        raise sqlite3.OperationalError(
            "Private database diagnostic"
        )

    with monkeypatch.context() as patch:

        patch.setattr(
            route_module,
            repository_function,
            fail_query,
        )

        response = empty_api_client.get(endpoint)

        assert response.status_code == 500

        assert response.json()["error"]["code"] == (
            "INTERNAL_SERVER_ERROR"
        )

        assert "Private database diagnostic" not in (
            response.text
        )

    assert len(observed_connections) == 1

    with pytest.raises(
        sqlite3.ProgrammingError,
        match="closed database",
    ):

        observed_connections[0].execute("SELECT 1")

    recovered = empty_api_client.get(endpoint)

    assert recovered.status_code == 200

def test_upload_service_failure_cleanup(
    empty_api_client,
    monkeypatch,
):

    uploaded_paths = []

    def fail_ingestion(self, file_path):

        assert file_path.exists()

        uploaded_paths.append(file_path)

        raise RuntimeError(
            "Private ingestion service diagnostic"
        )

    monkeypatch.setattr(
        IngestionService,
        "ingest_and_persist",
        fail_ingestion,
    )

    response = empty_api_client.post(
        "/api/v1/documents/upload",
        files={
            "file": (
                "invoice.pdf",
                b"%PDF-1.7\nTest document",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 500

    assert response.json()["error"]["code"] == (
        "INTERNAL_SERVER_ERROR"
    )

    assert "Private ingestion service diagnostic" not in (
        response.text
    )

    assert len(uploaded_paths) == 1

    assert not uploaded_paths[0].exists()

    assert not uploaded_paths[0].parent.exists()

    response = empty_api_client.get(
        "/api/v1/ingestions"
    )

    assert response.status_code == 200

    assert response.json()["total"] == 0

def test_batch_reconciliation_failure_recovery(
    empty_api_client,
    monkeypatch,
):

    failing_service = Mock(
        side_effect=sqlite3.OperationalError(
            "Private reconciliation diagnostic"
        )
    )

    with monkeypatch.context() as patch:

        patch.setattr(
            ReconciliationService,
            "reconcile_all_and_persist",
            failing_service,
        )

        response = empty_api_client.post(
            "/api/v1/reconciliation/batch",
            json={
                "invoice_ids": ["INV-TEST"]
            },
        )

        assert response.status_code == 500

        assert response.json()["error"]["code"] == (
            "INTERNAL_SERVER_ERROR"
        )

        assert "Private reconciliation diagnostic" not in (
            response.text
        )

        failing_service.assert_called_once_with(
            invoice_ids=["INV-TEST"]
        )

    for endpoint in [
        "/api/v1/reconciliation/runs",
        "/api/v1/reconciliation/results",
    ]:

        response = empty_api_client.get(endpoint)

        assert response.status_code == 200

        assert response.json()["total"] == 0

        assert response.json()["items"] == []

@pytest.mark.parametrize(
    "payload",
    [
        {"invoice_ids": []},
        {"invoice_ids": [""]},
        {"invoice_ids": ["   "]},
        {"invoice_ids": ["INV-TEST", "INV-TEST"]},
        {
            "invoice_ids": [
                f"INV-{i}"
                for i in range(501)
            ]
        },
    ],
)
def test_invalid_batch_skips_reconciliation(
    empty_api_client,
    monkeypatch,
    payload,
):

    service_method = Mock()

    monkeypatch.setattr(
        ReconciliationService,
        "reconcile_all_and_persist",
        service_method,
    )

    response = empty_api_client.post(
        "/api/v1/reconciliation/batch",
        json=payload,
    )

    assert response.status_code == 422

    assert response.json()["error"]["code"] == (
        "VALIDATION_ERROR"
    )

    service_method.assert_not_called()

def test_reconciliation_run_error_sanitization(
    empty_api_client,
    monkeypatch,
):

    private_run = Mock()

    private_run.failed_invoices = 2

    private_run.error_message = (
        "Private database diagnostic"
    )

    conn = Mock()

    monkeypatch.setattr(
        reconciliation,
        "count_reconciliation_runs",
        Mock(return_value=1),
    )

    monkeypatch.setattr(
        reconciliation,
        "list_reconciliation_runs",
        Mock(return_value=[private_run]),
    )

    # Stop before response model validation so that
    # the sanitization behavior can be isolated.
    from unittest.mock import MagicMock

    response_model = MagicMock()

    monkeypatch.setattr(
        reconciliation,
        "PaginatedResponse",
        response_model,
    )

    result = reconciliation.retrieve_reconciliation_runs(
        conn=conn,
        limit=50,
        offset=0,
    )

    private_run.model_copy.assert_called_once_with(
        update={
            "error_message": (
                "2 invoice(s) could not be reconciled."
            )
        }
    )

    assert private_run.error_message == (
        "Private database diagnostic"
    )

    conn.rollback.assert_called_once_with()

    response_model.__getitem__.return_value.assert_called_once_with(
        items=[private_run.model_copy.return_value],
        total=1,
        limit=50,
        offset=0,
    )
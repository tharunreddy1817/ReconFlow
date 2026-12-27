from contextlib import closing
from pathlib import Path

from app.database.connection import get_connection

import pytest
import requests

from dashboard.api_client import ReconFlowAPIClient

from dashboard.exceptions import (
    APINotFoundError,
    APIValidationError,
    APIConflictError,
)

from app.database.reconciliation_repository import (
    get_latest_reconciliation_result,
)

from app.database.investigation_repository import (
    get_investigation,
)

from app.agent.models import ToolExecutionStatus

from app.agent.resolution_policy import (
    is_action_allowed,
)

from app.agent.report_models import ResolutionAction

from test_agent_integration import (
    collect_tool_results,
)

from test_investigation_e2e import (
    build_draft,
    evidence_response,
    structured_response,
    valid_responses,
)

from app.database.investigation_repository import (
    get_investigation_reviews,
)

from dashboard.exceptions import (
    APIConnectionError,
    APITimeoutError,
    APIResponseError,
    APIServerError,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DASHBOARD_PATH = (
    PROJECT_ROOT / "dashboard" / "main.py"
)


def test_dashboard_e2e_database_isolation(
    integration_client,
    integration_db_path,
    tmp_path,
):

    working_db = (
        PROJECT_ROOT / "data" / "reconflow.db"
    )

    assert integration_db_path.is_file()

    assert (
        integration_db_path.resolve()
        != working_db.resolve()
    )

    assert integration_db_path.resolve().is_relative_to(
        tmp_path.resolve()
    )

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert not conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

def test_dashboard_e2e_initial_database_state(
    integration_client,
    integration_db_path,
):

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        assert conn.execute(
            "SELECT COUNT(*) FROM suppliers"
        ).fetchone()[0] == 1

        assert conn.execute(
            "SELECT COUNT(*) FROM products"
        ).fetchone()[0] == 1

        for table in (
            "purchase_orders",
            "goods_receipts",
            "invoices",
            "document_ingestions",
            "reconciliation_runs",
            "reconciliation_results",
            "investigations",
            "investigation_reviews",
        ):

            count = conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            assert count == 0, table

def test_dashboard_e2e_document_generation(
    generate_test_documents,
):

    documents = generate_test_documents()

    assert set(documents) == {
        "purchase_order",
        "goods_receipt",
        "invoice",
    }

    for path in documents.values():

        assert path.is_file()

        assert path.read_bytes().startswith(
            b"%PDF-"
        )

def test_dashboard_e2e_backend_health(
    integration_client,
):

    response = integration_client.get("/health")

    assert response.status_code == 200

    assert response.json()["status"] == "healthy"

def test_dashboard_e2e_real_api_client(
    dashboard_integration_client,
):

    assert isinstance(
        dashboard_integration_client,
        ReconFlowAPIClient,
    )

    assert (
        dashboard_integration_client.base_url
        == "http://testserver"
    )

def test_dashboard_e2e_transport_response(
    dashboard_transport,
):

    response = dashboard_transport.request(
        method="GET",
        url="http://testserver/health",
    )

    assert isinstance(
        response,
        requests.Response,
    )

    assert response.status_code == 200

    assert response.json()["status"] == "healthy"

    assert "application/json" in (
        response.headers["content-type"]
    )

def test_dashboard_e2e_client_health(
    dashboard_integration_client,
):

    result = (
        dashboard_integration_client.get_health()
    )

    assert result["status"] == "healthy"

    assert isinstance(
        result["service"],
        str,
    )

def test_dashboard_e2e_query_parameters(
    dashboard_integration_client,
):

    result = (
        dashboard_integration_client.list_invoices(
            limit=5,
            offset=0,
        )
    )

    assert result["items"] == []

    assert result["total"] == 0

    assert result["limit"] == 5

    assert result["offset"] == 0

def test_dashboard_e2e_not_found_mapping(
    dashboard_integration_client,
):

    with pytest.raises(
        APINotFoundError
    ) as exc_info:

        dashboard_integration_client.get_invoice(
            "NONEXISTENT-INVOICE"
        )

    assert exc_info.value.status_code == 404

def test_dashboard_e2e_multipart_forwarding(
    dashboard_integration_client,
    generate_test_documents,
):

    documents = generate_test_documents()

    path = documents["purchase_order"]

    result = (
        dashboard_integration_client.upload_document(
            file_name=path.name,
            file_content=path.read_bytes(),
            content_type="application/pdf",
        )
    )

    assert result["record"]["status"] == "INGESTED"

    assert result["record"]["entity_id"] == "PO-001"

def test_dashboard_e2e_invalid_upload_mapping(
    dashboard_integration_client,
):

    with pytest.raises(
        APIValidationError
    ) as exc_info:

        dashboard_integration_client.upload_document(
            file_name="invalid.pdf",
            file_content=b"This is not a PDF",
            content_type="application/pdf",
        )

    assert exc_info.value.status_code == 415

    assert (
        exc_info.value.code
        == "UNSUPPORTED_MEDIA_TYPE"
    )

def collect_dashboard_metrics(app):

    return {
        metric.label: metric.value
        for metric in app.metric
    }


def ingest_test_transaction(
    client,
    documents,
):

    results = {}

    for document_type in (
        "purchase_order",
        "goods_receipt",
        "invoice",
    ):

        if document_type not in documents:
            continue

        path = documents[document_type]

        result = client.upload_document(
            file_name=path.name,
            file_content=path.read_bytes(),
            content_type="application/pdf",
        )

        assert (
            result["record"]["status"]
            == "INGESTED"
        )

        results[document_type] = result

    return results

def test_dashboard_e2e_backend_connection(
    dashboard_app_factory,
):

    app = dashboard_app_factory()

    assert not app.exception

    assert app.session_state[
        "backend_health"
    ] is True

    assert any(
        "Backend online" in element.value
        for element in app.sidebar.success
    )

def test_dashboard_e2e_empty_overview(
    dashboard_app_factory,
    dashboard_integration_client,
):

    app = dashboard_app_factory()

    summary = (
        dashboard_integration_client
        .get_reconciliation_summary()
    )

    assert not app.exception

    assert any(
        element.value == "Overview"
        for element in app.title
    )

    assert summary["total_invoices"] == 0

    assert summary["reconciled_invoices"] == 0

    assert summary["total_exceptions"] == 0

    assert len(app.metric) > 0

def test_dashboard_e2e_empty_financial_summary(
    dashboard_integration_client,
):

    summary = (
        dashboard_integration_client
        .get_reconciliation_summary()
    )

    assert summary[
        "total_invoice_amount_cents"
    ] == 0

    assert summary[
        "known_disputed_amount_cents"
    ] == 0

    assert summary[
        "unknown_disputed_amount_invoices"
    ] == 0

def test_dashboard_e2e_unreconciled_overview(
    dashboard_app_factory,
    dashboard_integration_client,
    generate_test_documents,
):

    documents = generate_test_documents()

    ingest_test_transaction(
        dashboard_integration_client,
        documents,
    )

    app = dashboard_app_factory()

    summary = (
        dashboard_integration_client
        .get_reconciliation_summary()
    )

    assert not app.exception

    assert summary["total_invoices"] == 1

    assert summary["unreconciled_invoices"] == 1

    assert summary["reconciled_invoices"] == 0

    assert summary[
        "total_invoice_amount_cents"
    ] == 50000

    metrics = collect_dashboard_metrics(app)

    assert str(metrics["Total invoices"]) == "1"

def test_dashboard_e2e_matched_overview(
    dashboard_app_factory,
    dashboard_integration_client,
    generate_test_documents,
):

    documents = generate_test_documents()

    ingest_test_transaction(
        dashboard_integration_client,
        documents,
    )

    result = (
        dashboard_integration_client
        .reconcile_invoice("INV-001")
    )

    assert result["result"]["status"] == "MATCHED"

    app = dashboard_app_factory()

    summary = (
        dashboard_integration_client
        .get_reconciliation_summary()
    )

    assert not app.exception

    assert summary["total_invoices"] == 1

    assert summary["reconciled_invoices"] == 1

    assert summary["matched_invoices"] == 1

    assert summary["unreconciled_invoices"] == 0

    assert summary["total_exceptions"] == 0

    assert summary[
        "known_disputed_amount_cents"
    ] == 0

    metrics = collect_dashboard_metrics(app)

    assert str(metrics["Total invoices"]) == "1"

def test_dashboard_e2e_exception_overview(
    dashboard_app_factory,
    dashboard_integration_client,
    generate_test_documents,
):

    documents = generate_test_documents(
        invoice_unit_price_cents=6000,
    )

    ingest_test_transaction(
        dashboard_integration_client,
        documents,
    )

    result = (
        dashboard_integration_client
        .reconcile_invoice("INV-001")
    )

    assert result["result"]["status"] == "EXCEPTION"

    app = dashboard_app_factory()

    summary = (
        dashboard_integration_client
        .get_reconciliation_summary()
    )

    assert not app.exception

    assert summary["total_invoices"] == 1

    assert summary["exception_invoices"] == 1

    assert summary["matched_invoices"] == 0

    assert summary["total_exceptions"] == 1

    assert summary["exception_counts"][
        "PRICE_MISMATCH"
    ] == 1

    assert summary[
        "total_invoice_amount_cents"
    ] == 60000

    assert summary[
        "known_disputed_amount_cents"
    ] == 10000

def test_dashboard_e2e_overview_refresh(
    dashboard_app_factory,
    dashboard_integration_client,
    generate_test_documents,
):

    app = dashboard_app_factory()

    before = collect_dashboard_metrics(app)

    assert str(before["Total invoices"]) == "0"

    documents = generate_test_documents()

    ingest_test_transaction(
        dashboard_integration_client,
        documents,
    )

    app.run()

    assert not app.exception

    after = collect_dashboard_metrics(app)

    assert str(after["Total invoices"]) == "1"

def test_dashboard_e2e_empty_documents(
    dashboard_app_factory,
    dashboard_integration_client,
):

    app = dashboard_app_factory(
        view="Documents"
    )

    assert not app.exception

    assert any(
        element.value == "Documents"
        for element in app.title
    )

    history = (
        dashboard_integration_client
        .list_ingestions()
    )

    assert history["total"] == 0
    assert history["items"] == []

def test_dashboard_e2e_complete_ingestion(
    dashboard_integration_client,
    generate_test_documents,
    integration_db_path,
):

    documents = generate_test_documents()

    results = ingest_test_transaction(
        dashboard_integration_client,
        documents,
    )

    assert len(results) == 3

    expected_entities = {
        "purchase_order": "PO-001",
        "goods_receipt": "GR-001",
        "invoice": "INV-001",
    }

    for document_type, result in results.items():

        record = result["record"]

        assert record["status"] == "INGESTED"

        assert record["entity_id"] == (
            expected_entities[document_type]
        )

        assert record["completed_at"] is not None

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        for table in (
            "purchase_orders",
            "goods_receipts",
            "invoices",
        ):

            assert conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0] == 1

        assert conn.execute(
            "SELECT COUNT(*) FROM document_ingestions"
        ).fetchone()[0] == 3

def test_dashboard_e2e_duplicate_upload(
    dashboard_integration_client,
    generate_test_documents,
    integration_db_path,
):

    documents = generate_test_documents()

    path = documents["purchase_order"]

    first = (
        dashboard_integration_client.upload_document(
            file_name=path.name,
            file_content=path.read_bytes(),
            content_type="application/pdf",
        )
    )

    second = (
        dashboard_integration_client.upload_document(
            file_name=path.name,
            file_content=path.read_bytes(),
            content_type="application/pdf",
        )
    )

    first_record = first["record"]
    second_record = second["record"]

    assert first_record["status"] == "INGESTED"

    assert (
        second_record["status"]
        == "SKIPPED_DUPLICATE_FILE"
    )

    assert (
        first_record["file_hash"]
        == second_record["file_hash"]
    )

    assert (
        first_record["ingestion_id"]
        != second_record["ingestion_id"]
    )

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        assert conn.execute(
            "SELECT COUNT(*) FROM purchase_orders"
        ).fetchone()[0] == 1

        assert conn.execute(
            "SELECT COUNT(*) FROM document_ingestions"
        ).fetchone()[0] == 2

def test_dashboard_e2e_existing_entity(
    dashboard_integration_client,
    generate_test_documents,
    integration_db_path,
):

    documents = generate_test_documents()

    path = documents["purchase_order"]

    original = path.read_bytes()

    first = (
        dashboard_integration_client.upload_document(
            file_name=path.name,
            file_content=original,
            content_type="application/pdf",
        )
    )

    second = (
        dashboard_integration_client.upload_document(
            file_name="PO-copy.pdf",
            file_content=(
                original
                + b"\n% Dashboard integration copy\n"
            ),
            content_type="application/pdf",
        )
    )

    assert first["record"]["status"] == "INGESTED"

    assert (
        second["record"]["status"]
        == "SKIPPED_EXISTING_ENTITY"
    )

    assert (
        first["record"]["file_hash"]
        != second["record"]["file_hash"]
    )

    assert (
        first["record"]["entity_id"]
        == second["record"]["entity_id"]
    )

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        assert conn.execute(
            "SELECT COUNT(*) FROM purchase_orders"
        ).fetchone()[0] == 1

def test_dashboard_e2e_conflicting_invoice(
    dashboard_integration_client,
    generate_test_documents,
):

    documents = generate_test_documents()

    ingest_test_transaction(
        dashboard_integration_client,
        documents,
    )

    modified = generate_test_documents(
        invoice_unit_price_cents=6000,
    )

    path = modified["invoice"]

    with pytest.raises(
        APIConflictError
    ) as exc_info:

        dashboard_integration_client.upload_document(
            file_name=path.name,
            file_content=path.read_bytes(),
            content_type="application/pdf",
        )

    error = exc_info.value

    assert error.status_code == 409

    assert error.ingestion_record is not None

    assert (
        error.ingestion_record["status"]
        == "CONFLICT"
    )

    invoice = (
        dashboard_integration_client
        .get_invoice("INV-001")
    )

    assert invoice["total_amount_cents"] == 50000

    assert (
        invoice["items"][0]["unit_price_cents"]
        == 5000
    )

def test_dashboard_e2e_ingestion_history(
    dashboard_integration_client,
    generate_test_documents,
):

    documents = generate_test_documents()

    results = ingest_test_transaction(
        dashboard_integration_client,
        documents,
    )

    history = (
        dashboard_integration_client
        .list_ingestions()
    )

    assert history["total"] == 3

    expected_ids = {
        result["record"]["ingestion_id"]
        for result in results.values()
    }

    actual_ids = {
        record["ingestion_id"]
        for record in history["items"]
    }

    assert actual_ids == expected_ids

    for ingestion_id in expected_ids:

        record = (
            dashboard_integration_client
            .get_ingestion(ingestion_id)
        )

        assert record["status"] == "INGESTED"

def test_dashboard_e2e_document_history_ui(
    dashboard_app_factory,
    dashboard_integration_client,
    generate_test_documents,
):

    documents = generate_test_documents()

    ingest_test_transaction(
        dashboard_integration_client,
        documents,
    )

    app = dashboard_app_factory(
        view="Documents"
    )

    assert not app.exception

    assert len(app.dataframe) > 0

    table_content = "\n".join(
        str(element.value.to_string())
        for element in app.dataframe
    )

    for file_name in (
        "PO-001.pdf",
        "GR-001.pdf",
        "INV-001.pdf",
    ):

        assert file_name in table_content

def test_dashboard_e2e_ingestion_filter(
    dashboard_integration_client,
    generate_test_documents,
):

    documents = generate_test_documents()

    path = documents["purchase_order"]

    for _ in range(2):

        dashboard_integration_client.upload_document(
            file_name=path.name,
            file_content=path.read_bytes(),
            content_type="application/pdf",
        )

    ingested = (
        dashboard_integration_client.list_ingestions(
            status="INGESTED"
        )
    )

    duplicates = (
        dashboard_integration_client.list_ingestions(
            status="SKIPPED_DUPLICATE_FILE"
        )
    )

    assert ingested["total"] == 1
    assert duplicates["total"] == 1

    assert (
        ingested["items"][0]["status"]
        == "INGESTED"
    )

    assert (
        duplicates["items"][0]["status"]
        == "SKIPPED_DUPLICATE_FILE"
    )

def test_dashboard_e2e_ingestion_pagination(
    dashboard_integration_client,
    generate_test_documents,
):

    documents = generate_test_documents()

    ingest_test_transaction(
        dashboard_integration_client,
        documents,
    )

    first = (
        dashboard_integration_client.list_ingestions(
            limit=2,
            offset=0,
        )
    )

    second = (
        dashboard_integration_client.list_ingestions(
            limit=2,
            offset=2,
        )
    )

    assert first["total"] == 3
    assert second["total"] == 3

    assert len(first["items"]) == 2
    assert len(second["items"]) == 1

    first_ids = {
        item["ingestion_id"]
        for item in first["items"]
    }

    second_ids = {
        item["ingestion_id"]
        for item in second["items"]
    }

    assert first_ids.isdisjoint(second_ids)

    assert len(first_ids | second_ids) == 3

@pytest.mark.parametrize(
    (
        "document_options",
        "expected_status",
        "expected_exceptions",
        "expected_total",
        "expected_disputed",
    ),
    [
        (
            {},
            "MATCHED",
            set(),
            50000,
            0,
        ),
        (
            {"quantity_billed": 12},
            "EXCEPTION",
            {"QUANTITY_MISMATCH"},
            60000,
            10000,
        ),
        (
            {"invoice_unit_price_cents": 6000},
            "EXCEPTION",
            {"PRICE_MISMATCH"},
            60000,
            10000,
        ),
        (
            {"include_receipt": False},
            "EXCEPTION",
            {"MISSING_RECEIPT"},
            50000,
            None,
        ),
    ],
)
def test_dashboard_e2e_reconciliation_scenarios(
    dashboard_integration_client,
    generate_test_documents,
    document_options,
    expected_status,
    expected_exceptions,
    expected_total,
    expected_disputed,
):

    client = dashboard_integration_client

    documents = generate_test_documents(
        **document_options
    )

    ingest_test_transaction(client, documents)

    stored = client.reconcile_invoice("INV-001")

    result = stored["result"]

    assert result["invoice_id"] == "INV-001"

    assert result["status"] == expected_status

    actual_exceptions = {
        exception["exception_type"]
        for exception in result["exceptions"]
    }

    assert actual_exceptions == expected_exceptions

    assert result["invoice_total_cents"] == (
        expected_total
    )

    if expected_disputed is not None:

        assert result[
            "total_disputed_amount_cents"
        ] == expected_disputed

    persisted = client.get_reconciliation("INV-001")

    assert persisted == stored

def test_dashboard_e2e_reconciliation_history(
    dashboard_integration_client,
    generate_test_documents,
):

    client = dashboard_integration_client

    ingest_test_transaction(
        client,
        generate_test_documents(),
    )

    first = client.reconcile_invoice("INV-001")

    second = client.reconcile_invoice("INV-001")

    assert first["result_id"] != second["result_id"]

    assert first["run_id"] != second["run_id"]

    history = client.get_reconciliation_history(
        "INV-001"
    )

    assert history["total"] == 2

    assert history["items"][0] == second

    assert history["items"][1] == first

    latest = client.get_reconciliation("INV-001")

    assert latest == second

def test_dashboard_e2e_latest_result_deduplication(
    dashboard_integration_client,
    generate_test_documents,
):

    client = dashboard_integration_client

    documents = generate_test_documents(
        invoice_unit_price_cents=6000,
    )

    ingest_test_transaction(client, documents)

    for _ in range(3):

        client.reconcile_invoice("INV-001")

    history = client.get_reconciliation_history(
        "INV-001"
    )

    latest = client.list_reconciliation_results()

    summary = client.get_reconciliation_summary()

    assert history["total"] == 3

    assert latest["total"] == 1

    assert summary["total_invoices"] == 1

    assert summary["reconciled_invoices"] == 1

    assert summary["exception_invoices"] == 1

    assert summary["total_exceptions"] == 1

    assert summary[
        "known_disputed_amount_cents"
    ] == 10000

def test_dashboard_e2e_reconciliation_filter(
    dashboard_integration_client,
    generate_test_documents,
):

    client = dashboard_integration_client

    ingest_test_transaction(
        client,
        generate_test_documents(
            quantity_billed=12,
        ),
    )

    client.reconcile_invoice("INV-001")

    exceptions = client.list_reconciliation_results(
        status="EXCEPTION"
    )

    matched = client.list_reconciliation_results(
        status="MATCHED"
    )

    assert exceptions["total"] == 1

    assert matched["total"] == 0

    assert (
        exceptions["items"][0]["result"]["invoice_id"]
        == "INV-001"
    )

@pytest.mark.parametrize(
    "invoice_ids",
    [
        ["INV-001"],
        None,
    ],
)
def test_dashboard_e2e_batch_reconciliation(
    dashboard_integration_client,
    generate_test_documents,
    invoice_ids,
):

    client = dashboard_integration_client

    ingest_test_transaction(
        client,
        generate_test_documents(),
    )

    run = client.reconcile_batch(
        invoice_ids=invoice_ids
    )

    assert run["run_type"] == "BATCH"

    assert run["status"] == "COMPLETED"

    assert run["total_invoices"] == 1

    assert run["successful_invoices"] == 1

    assert run["failed_invoices"] == 0

    stored = client.get_reconciliation("INV-001")

    assert stored["run_id"] == run["run_id"]

    assert stored["result"]["status"] == "MATCHED"

    runs = client.list_reconciliation_runs()

    assert runs["total"] == 1

    assert runs["items"][0]["run_id"] == (
        run["run_id"]
    )

def test_dashboard_e2e_reconciliation_integrity(
    dashboard_integration_client,
    generate_test_documents,
    integration_db_path,
):

    client = dashboard_integration_client

    ingest_test_transaction(
        client,
        generate_test_documents(),
    )

    client.reconcile_invoice("INV-001")

    client.reconcile_batch(
        invoice_ids=["INV-001"]
    )

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        assert conn.execute(
            "SELECT COUNT(*) FROM reconciliation_runs"
        ).fetchone()[0] == 2

        assert conn.execute(
            "SELECT COUNT(*) FROM reconciliation_results"
        ).fetchone()[0] == 2

        assert conn.execute(
            "SELECT COUNT(*) FROM invoices"
        ).fetchone()[0] == 1

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert not conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

def test_dashboard_e2e_reconcile_invoice_ui(
    dashboard_app_factory,
    dashboard_integration_client,
    generate_test_documents,
):

    client = dashboard_integration_client

    ingest_test_transaction(
        client,
        generate_test_documents(
            quantity_billed=12,
        ),
    )

    app = dashboard_app_factory(
        view="Reconciliation"
    )

    assert not app.exception

    selector = app.selectbox(
        key="invoice_selector_0"
    )

    selector.select("INV-001").run()

    assert not app.exception

    button = next(
        button
        for button in app.button
        if button.label == "Reconcile invoice"
    )

    button.click().run()

    assert not app.exception

    stored = client.get_reconciliation("INV-001")

    assert stored["result"]["status"] == "EXCEPTION"

    assert stored["result"][
        "total_disputed_amount_cents"
    ] == 10000

    assert app.session_state[
        "last_reconciliation_result"
    ]["result_id"] == stored["result_id"]

    history = client.get_reconciliation_history(
        "INV-001"
    )

    assert history["total"] == 1

def test_dashboard_e2e_reconciliation_rerun_safety(
    dashboard_app_factory,
    dashboard_integration_client,
    generate_test_documents,
):

    client = dashboard_integration_client

    ingest_test_transaction(
        client,
        generate_test_documents(),
    )

    app = dashboard_app_factory(
        view="Reconciliation"
    )

    app.selectbox(
        key="invoice_selector_0"
    ).select("INV-001").run()

    button = next(
        button
        for button in app.button
        if button.label == "Reconcile invoice"
    )

    button.click().run()

    before = client.get_reconciliation_history(
        "INV-001"
    )

    assert before["total"] == 1

    for _ in range(3):

        app.run()

        assert not app.exception

    after = client.get_reconciliation_history(
        "INV-001"
    )

    assert after["total"] == 1

    assert after["items"] == before["items"]

def test_dashboard_e2e_load_existing_result_ui(
    dashboard_app_factory,
    dashboard_integration_client,
    generate_test_documents,
):

    client = dashboard_integration_client

    ingest_test_transaction(
        client,
        generate_test_documents(),
    )

    original = client.reconcile_invoice("INV-001")

    app = dashboard_app_factory(
        view="Reconciliation"
    )

    app.selectbox(
        key="invoice_selector_0"
    ).select("INV-001").run()

    button = next(
        button
        for button in app.button
        if button.label == "Load latest result"
    )

    button.click().run()

    assert not app.exception

    loaded = app.session_state[
        "last_reconciliation_result"
    ]

    assert loaded["result_id"] == original["result_id"]

    history = client.get_reconciliation_history(
        "INV-001"
    )

    assert history["total"] == 1

@pytest.fixture
def investigation_transaction(
    dashboard_integration_client,
    generate_test_documents,
):

    client = dashboard_integration_client

    documents = generate_test_documents(
        invoice_unit_price_cents=6000,
    )

    ingest_test_transaction(
        client,
        documents,
    )

    stored = client.reconcile_invoice(
        "INV-001"
    )

    assert stored["result"]["status"] == "EXCEPTION"

    assert len(stored["result"]["exceptions"]) == 1

    assert (
        stored["result"]["exceptions"][0]["exception_type"]
        == "PRICE_MISMATCH"
    )

    return stored

def test_dashboard_e2e_investigation_dependency(
    configure_investigation_provider,
    dashboard_integration_client,
    investigation_transaction,
):

    provider = configure_investigation_provider(
        responses=[]
    )

    assert provider.request_count == 0

    history = (
        dashboard_integration_client
        .list_investigations()
    )

    assert history["total"] == 0

    assert provider.request_count == 0

def test_dashboard_e2e_investigation_provider_failure(
    configure_investigation_provider,
    dashboard_integration_client,
    investigation_transaction,
):

    client = dashboard_integration_client

    provider = configure_investigation_provider(
        responses=[]
    )

    result = client.investigate_invoice(
        invoice_id="INV-001",
        question="Investigate the price discrepancy.",
    )

    assert result["status"] == "EXECUTION_FAILED"

    assert result["report"] is None

    assert result["review_status"] is None

    assert result["error_message"]

    assert provider.request_count >= 1

    persisted = client.get_investigation(
        result["investigation_id"]
    )

    assert persisted == result

    assert (
        "No scripted mock responses remaining"
        not in str(result)
    )

    assert client.get_reconciliation(
        "INV-001"
    ) == investigation_transaction

@pytest.fixture
def dashboard_investigation_snapshot(
    investigation_transaction,
    integration_db_path,
):

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        snapshot = get_latest_reconciliation_result(
            conn,
            "INV-001",
        )

    assert snapshot is not None

    assert snapshot.result_id == (
        investigation_transaction["result_id"]
    )

    return snapshot


@pytest.fixture
def successful_investigation_provider(
    configure_investigation_provider,
    dashboard_investigation_snapshot,
):

    return configure_investigation_provider(
        valid_responses(
            dashboard_investigation_snapshot
        )
    )


@pytest.fixture
def completed_dashboard_investigation(
    dashboard_integration_client,
    successful_investigation_provider,
):

    result = (
        dashboard_integration_client.investigate_invoice(
            invoice_id="INV-001",
            question="Investigate the price discrepancy.",
        )
    )

    assert result["status"] == "COMPLETED", result

    assert result["review_status"] == "PENDING"

    assert result["report"] is not None

    return result

def test_dashboard_e2e_successful_investigation(
    completed_dashboard_investigation,
    successful_investigation_provider,
    investigation_transaction,
):

    result = completed_dashboard_investigation

    report = result["report"]

    assert result["invoice_id"] == "INV-001"

    assert result["status"] == "COMPLETED"

    assert result["review_status"] == "PENDING"

    assert report["invoice_id"] == "INV-001"

    assert report["reconciliation_result_id"] == (
        investigation_transaction["result_id"]
    )

    assert report["reconciliation_status"] == "EXCEPTION"

    assert report["invoice_total_cents"] == 60000

    assert report["total_disputed_amount_cents"] == 10000

    assert report["requires_human_approval"] is True

    assert successful_investigation_provider.request_count == 2

    assert successful_investigation_provider.remaining_responses == 0

def test_dashboard_e2e_investigation_report(
    completed_dashboard_investigation,
):

    report = completed_dashboard_investigation["report"]

    draft = report["draft"]

    assert len(draft["findings"]) == 1

    assert len(draft["recommendations"]) == 1

    finding = draft["findings"][0]

    recommendation = draft["recommendations"][0]

    assert finding["exception_index"] == 0

    assert finding["exception_type"] == "PRICE_MISMATCH"

    assert finding["explanation"]

    assert finding["evidence"][0]["call_id"] == (
        "evidence-001"
    )

    assert recommendation["exception_index"] == 0

    assert recommendation["action"] == (
        "ESCALATE_FOR_REVIEW"
    )

    assert recommendation["requires_human_approval"] is True

    assert recommendation["evidence"][0]["call_id"] == (
        "evidence-001"
    )

def test_dashboard_e2e_investigation_tool_execution(
    completed_dashboard_investigation,
    dashboard_investigation_snapshot,
    integration_db_path,
):

    investigation_id = (
        completed_dashboard_investigation["investigation_id"]
    )

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        record = get_investigation(
            conn,
            investigation_id,
        )

    assert record is not None

    execution = record.outcome.execution

    assert execution is not None

    results = collect_tool_results(execution)

    assert len(results) == 1

    tool_result = results[0]

    assert tool_result.tool_name == (
        "calculate_discrepancy"
    )

    assert tool_result.status == (
        ToolExecutionStatus.SUCCESS
    )

    assert tool_result.data is not None

    assert (
        tool_result.data["reconciliation_evidence"]
        == dashboard_investigation_snapshot.model_dump(
            mode="json"
        )
    )

def test_dashboard_e2e_investigation_persistence(
    dashboard_integration_client,
    completed_dashboard_investigation,
):

    client = dashboard_integration_client

    created = completed_dashboard_investigation

    investigation_id = created["investigation_id"]

    retrieved = client.get_investigation(
        investigation_id
    )

    assert retrieved == created

    history = client.list_invoice_investigations(
        "INV-001"
    )

    assert history["total"] == 1

    assert history["items"] == [created]

    pending = client.list_investigations(
        status="COMPLETED",
        review_status="PENDING",
    )

    assert pending["total"] == 1

    assert pending["items"] == [created]

    assert client.list_reviews(
        investigation_id
    ) == []

def test_dashboard_e2e_investigation_statistics(
    completed_dashboard_investigation,
):

    summary = completed_dashboard_investigation[
        "execution_summary"
    ]

    assert summary is not None

    assert summary["total_tool_calls"] == 1

    assert summary["total_input_tokens"] > 0

    assert summary["total_output_tokens"] > 0

    assert summary["total_tokens"] == (
        summary["total_input_tokens"]
        + summary["total_output_tokens"]
    )

@pytest.mark.parametrize(
    "scenario,expected_status",
    [
        (
            "fabricated_evidence",
            "VALIDATION_FAILED",
        ),
        (
            "missing_findings",
            "VALIDATION_FAILED",
        ),
        (
            "disallowed_action",
            "VALIDATION_FAILED",
        ),
        (
            "approval_override",
            "INVALID_RESPONSE",
        ),
        (
            "financial_override",
            "INVALID_RESPONSE",
        ),
    ],
)
def test_dashboard_e2e_invalid_investigation_report(
    dashboard_integration_client,
    configure_investigation_provider,
    dashboard_investigation_snapshot,
    investigation_transaction,
    scenario,
    expected_status,
):

    client = dashboard_integration_client

    snapshot = dashboard_investigation_snapshot

    draft = build_draft(snapshot)

    if scenario == "fabricated_evidence":

        draft["findings"][0]["evidence"][0][
            "call_id"
        ] = "fabricated-call"

    elif scenario == "missing_findings":

        draft["findings"] = []

    elif scenario == "disallowed_action":

        exception_type = (
            snapshot.result.exceptions[0].exception_type
        )

        action = next(
            action
            for action in ResolutionAction
            if not is_action_allowed(
                exception_type,
                action,
            )
        )

        draft["recommendations"][0]["action"] = (
            action.value
        )

    elif scenario == "approval_override":

        draft["recommendations"][0][
            "requires_human_approval"
        ] = False

    elif scenario == "financial_override":

        draft["total_disputed_amount_cents"] = 0

    provider = configure_investigation_provider(
        [
            evidence_response(snapshot),
            structured_response(draft),
        ]
    )

    result = client.investigate_invoice(
        "INV-001"
    )

    assert result["status"] == expected_status, result

    assert result["report"] is None

    assert result["review_status"] is None

    assert result["error_message"]

    assert provider.request_count == 2

    persisted = client.get_investigation(
        result["investigation_id"]
    )

    assert persisted == result

    pending = client.list_investigations(
        review_status="PENDING"
    )

    assert pending["total"] == 0

    assert client.get_reconciliation(
        "INV-001"
    ) == investigation_transaction

def submit_dashboard_investigation(app):

    app.selectbox(
        key="new_investigation_selector_0"
    ).select("INV-001").run()

    assert not app.exception

    buttons = {
        button.label: button
        for button in app.button
    }

    expected_label = "Run AI investigation"

    assert expected_label in buttons, (
        f"Available buttons: {list(buttons)}"
    )

    buttons[expected_label].click().run()

    assert not app.exception

    return app

def test_dashboard_e2e_investigation_submission_ui(
    dashboard_app_factory,
    dashboard_integration_client,
    successful_investigation_provider,
):

    app = dashboard_app_factory(
        view="Investigations"
    )

    assert successful_investigation_provider.request_count == 0

    submit_dashboard_investigation(app)

    history = (
        dashboard_integration_client
        .list_invoice_investigations("INV-001")
    )

    assert history["total"] == 1

    result = history["items"][0]

    assert result["status"] == "COMPLETED", result

    assert result["review_status"] == "PENDING"

    assert app.session_state[
        "last_investigation_result"
    ]["investigation_id"] == result["investigation_id"]

    assert successful_investigation_provider.request_count == 2

def test_dashboard_e2e_investigation_report_ui(
    dashboard_app_factory,
    successful_investigation_provider,
):

    app = dashboard_app_factory(
        view="Investigations"
    )

    submit_dashboard_investigation(app)

    text_content = "\n".join(
        element.value
        for element in app.text
    )

    assert (
        "Investigation based on persisted "
        "reconciliation evidence."
    ) in text_content

    assert "evidence-001" in text_content

    assert (
        "Persisted reconciliation evidence"
        in text_content
    )

    metrics = collect_dashboard_metrics(app)

    assert "$600.00" in metrics.values()

    assert "$100.00" in metrics.values()

    assert any(
        button.label == "Review this investigation"
        for button in app.button
    )

def test_dashboard_e2e_investigation_rerun_safety(
    dashboard_app_factory,
    dashboard_integration_client,
    successful_investigation_provider,
):

    client = dashboard_integration_client

    app = dashboard_app_factory(
        view="Investigations"
    )

    submit_dashboard_investigation(app)

    before = client.list_invoice_investigations(
        "INV-001"
    )

    assert before["total"] == 1

    assert successful_investigation_provider.request_count == 2

    for _ in range(3):

        app.run()

        assert not app.exception

    after = client.list_invoice_investigations(
        "INV-001"
    )

    assert after == before

    assert successful_investigation_provider.request_count == 2

def test_dashboard_e2e_failed_investigation_ui(
    dashboard_app_factory,
    dashboard_integration_client,
    configure_investigation_provider,
    investigation_transaction,
):

    provider = configure_investigation_provider(
        responses=[]
    )

    app = dashboard_app_factory(
        view="Investigations"
    )

    submit_dashboard_investigation(app)

    history = (
        dashboard_integration_client
        .list_invoice_investigations("INV-001")
    )

    assert history["total"] == 1

    result = history["items"][0]

    assert result["status"] == "EXECUTION_FAILED"

    assert result["report"] is None

    assert result["review_status"] is None

    assert provider.request_count >= 1

    assert len(app.error) > 0

    assert not any(
        button.label == "Review this investigation"
        for button in app.button
    )

def read_financial_records(db_path):

    tables = (
        "suppliers",
        "products",
        "purchase_orders",
        "purchase_order_items",
        "goods_receipts",
        "goods_receipt_items",
        "invoices",
        "invoice_items",
        "reconciliation_runs",
        "reconciliation_results",
        "document_ingestions",
    )

    with closing(
        get_connection(db_path)
    ) as conn:

        return {
            table: [
                tuple(row)
                for row in conn.execute(
                    f"SELECT * FROM {table} ORDER BY rowid"
                ).fetchall()
            ]
            for table in tables
        }


def test_dashboard_e2e_investigation_integrity(
    dashboard_integration_client,
    successful_investigation_provider,
    integration_db_path,
):

    before = read_financial_records(
        integration_db_path
    )

    result = (
        dashboard_integration_client.investigate_invoice(
            "INV-001"
        )
    )

    assert result["status"] == "COMPLETED", result

    after = read_financial_records(
        integration_db_path
    )

    assert before == after

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        assert conn.execute(
            "SELECT COUNT(*) FROM investigations"
        ).fetchone()[0] == 1

        assert conn.execute(
            "SELECT COUNT(*) FROM investigation_reviews"
        ).fetchone()[0] == 0

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert not conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

@pytest.mark.parametrize(
    "decision",
    ["APPROVED", "REJECTED"],
)
def test_dashboard_e2e_review_decision(
    dashboard_integration_client,
    completed_dashboard_investigation,
    successful_investigation_provider,
    decision,
):

    client = dashboard_integration_client

    original = completed_dashboard_investigation

    investigation_id = original["investigation_id"]

    review = client.submit_review(
        investigation_id,
        reviewer_id="integration-reviewer",
        decision=decision,
        comment="Investigation reviewed.",
    )

    assert review["review_id"]

    assert review["investigation_id"] == investigation_id

    assert review["reviewer_id"] == "integration-reviewer"

    assert review["previous_status"] == "PENDING"

    assert review["decision"] == decision

    assert review["comment"] == "Investigation reviewed."

    assert review["reviewed_at"]

    retrieved = client.get_investigation(
        investigation_id
    )

    assert retrieved["status"] == "COMPLETED"

    assert retrieved["review_status"] == decision

    assert retrieved["report"] == original["report"]

    assert retrieved["report"]["review_status"] == "PENDING"

    assert successful_investigation_provider.request_count == 2

def test_dashboard_e2e_review_persistence(
    dashboard_integration_client,
    completed_dashboard_investigation,
    integration_db_path,
):

    client = dashboard_integration_client

    investigation_id = (
        completed_dashboard_investigation["investigation_id"]
    )

    review = client.submit_review(
        investigation_id,
        reviewer_id="reviewer-001",
        decision="APPROVED",
        comment="Evidence verified.",
    )

    history = client.list_reviews(
        investigation_id
    )

    assert history == [review]

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        records = get_investigation_reviews(
            conn,
            investigation_id,
        )

    assert len(records) == 1

    assert records[0].model_dump(
        mode="json"
    ) == review

@pytest.mark.parametrize(
    "decision",
    ["APPROVED", "REJECTED"],
)
def test_dashboard_e2e_review_queue_transition(
    dashboard_integration_client,
    completed_dashboard_investigation,
    decision,
):

    client = dashboard_integration_client

    investigation_id = (
        completed_dashboard_investigation["investigation_id"]
    )

    pending_before = client.list_investigations(
        status="COMPLETED",
        review_status="PENDING",
    )

    assert pending_before["total"] == 1

    client.submit_review(
        investigation_id,
        reviewer_id="reviewer-001",
        decision=decision,
    )

    pending_after = client.list_investigations(
        status="COMPLETED",
        review_status="PENDING",
    )

    assert pending_after["total"] == 0

    reviewed = client.list_investigations(
        status="COMPLETED",
        review_status=decision,
    )

    assert reviewed["total"] == 1

    assert reviewed["items"][0]["investigation_id"] == (
        investigation_id
    )

    opposite_decision = (
        "REJECTED"
        if decision == "APPROVED"
        else "APPROVED"
    )

    opposite = client.list_investigations(
        status="COMPLETED",
        review_status=opposite_decision,
    )

    assert opposite["total"] == 0

@pytest.mark.parametrize(
    "second_decision",
    ["APPROVED", "REJECTED"],
)
def test_dashboard_e2e_repeated_review(
    dashboard_integration_client,
    completed_dashboard_investigation,
    second_decision,
):

    client = dashboard_integration_client

    investigation_id = (
        completed_dashboard_investigation["investigation_id"]
    )

    first = client.submit_review(
        investigation_id,
        reviewer_id="reviewer-001",
        decision="APPROVED",
    )

    with pytest.raises(APIConflictError) as exc_info:

        client.submit_review(
            investigation_id,
            reviewer_id="reviewer-002",
            decision=second_decision,
        )

    assert exc_info.value.status_code == 409

    retrieved = client.get_investigation(
        investigation_id
    )

    assert retrieved["review_status"] == "APPROVED"

    assert client.list_reviews(
        investigation_id
    ) == [first]

def test_dashboard_e2e_failed_investigation_review(
    dashboard_integration_client,
    configure_investigation_provider,
    investigation_transaction,
):

    client = dashboard_integration_client

    configure_investigation_provider(
        responses=[]
    )

    investigation = client.investigate_invoice(
        "INV-001"
    )

    assert investigation["status"] == "EXECUTION_FAILED"

    investigation_id = investigation["investigation_id"]

    with pytest.raises(APIConflictError) as exc_info:

        client.submit_review(
            investigation_id,
            reviewer_id="reviewer-001",
            decision="APPROVED",
        )

    assert exc_info.value.status_code == 409

    assert client.list_reviews(
        investigation_id
    ) == []

    retrieved = client.get_investigation(
        investigation_id
    )

    assert retrieved["review_status"] is None

def test_dashboard_e2e_stale_investigation_review(
    dashboard_integration_client,
    completed_dashboard_investigation,
    investigation_transaction,
):

    client = dashboard_integration_client

    investigation_id = (
        completed_dashboard_investigation["investigation_id"]
    )

    newer = client.reconcile_invoice(
        "INV-001"
    )

    assert newer["result_id"] != (
        investigation_transaction["result_id"]
    )

    with pytest.raises(APIConflictError) as exc_info:

        client.submit_review(
            investigation_id,
            reviewer_id="reviewer-001",
            decision="APPROVED",
        )

    assert exc_info.value.status_code == 409

    retrieved = client.get_investigation(
        investigation_id
    )

    assert retrieved["review_status"] == "PENDING"

    assert retrieved["report"] == (
        completed_dashboard_investigation["report"]
    )

    assert client.list_reviews(
        investigation_id
    ) == []

@pytest.mark.parametrize(
    "decision",
    ["APPROVED", "REJECTED"],
)
def test_dashboard_e2e_review_financial_integrity(
    dashboard_integration_client,
    completed_dashboard_investigation,
    integration_db_path,
    decision,
):

    client = dashboard_integration_client

    investigation_id = (
        completed_dashboard_investigation["investigation_id"]
    )

    before = read_financial_records(
        integration_db_path
    )

    review = client.submit_review(
        investigation_id,
        reviewer_id="reviewer-001",
        decision=decision,
    )

    assert review["decision"] == decision

    after = read_financial_records(
        integration_db_path
    )

    assert before == after

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        assert conn.execute(
            "SELECT COUNT(*) FROM investigations"
        ).fetchone()[0] == 1

        assert conn.execute(
            "SELECT COUNT(*) FROM investigation_reviews"
        ).fetchone()[0] == 1

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert not conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

def submit_dashboard_review(
    app,
    investigation_id,
    decision="APPROVED",
    select_pending=True,
):

    if select_pending:

        app.selectbox(
            key="pending_review_selector_0"
        ).select(investigation_id).run()

    assert not app.exception

    versions = app.session_state[
        "review_form_versions"
    ]

    version = versions.get(
        investigation_id,
        0,
    )

    suffix = f"{investigation_id}_{version}"

    app.text_input(
        key=f"reviewer_id_{suffix}"
    ).set_value("dashboard-reviewer")

    app.radio(
        key=f"review_decision_{suffix}"
    ).set_value(decision)

    app.text_area(
        key=f"review_comment_{suffix}"
    ).set_value("Reviewed supporting evidence.")

    app.checkbox(
        key=f"review_confirmation_{suffix}"
    ).check()

    buttons = {
        button.label: button
        for button in app.button
    }

    expected_label = "Submit review"

    assert expected_label in buttons, (
        f"Available buttons: {list(buttons)}"
    )

    buttons[expected_label].click().run()

    assert not app.exception

    return app

@pytest.mark.parametrize(
    "decision",
    ["APPROVED", "REJECTED"],
)
def test_dashboard_e2e_review_submission_ui(
    dashboard_app_factory,
    dashboard_integration_client,
    completed_dashboard_investigation,
    decision,
):

    client = dashboard_integration_client

    investigation_id = (
        completed_dashboard_investigation["investigation_id"]
    )

    app = dashboard_app_factory(
        view="Human Review"
    )

    submit_dashboard_review(
        app,
        investigation_id,
        decision=decision,
    )

    retrieved = client.get_investigation(
        investigation_id
    )

    assert retrieved["review_status"] == decision

    reviews = client.list_reviews(
        investigation_id
    )

    assert len(reviews) == 1

    assert reviews[0]["decision"] == decision

    assert reviews[0]["reviewer_id"] == (
        "dashboard-reviewer"
    )

    assert app.session_state[
        "last_review_result"
    ]["review_id"] == reviews[0]["review_id"]

    pending = client.list_investigations(
        review_status="PENDING"
    )

    assert pending["total"] == 0

def test_dashboard_e2e_review_rerun_safety(
    dashboard_app_factory,
    dashboard_integration_client,
    completed_dashboard_investigation,
):

    client = dashboard_integration_client

    investigation_id = (
        completed_dashboard_investigation["investigation_id"]
    )

    app = dashboard_app_factory(
        view="Human Review"
    )

    submit_dashboard_review(
        app,
        investigation_id,
    )

    before = client.list_reviews(
        investigation_id
    )

    assert len(before) == 1

    for _ in range(3):

        app.run()

        assert not app.exception

    after = client.list_reviews(
        investigation_id
    )

    assert after == before

    assert len(after) == 1

def test_dashboard_e2e_review_history_ui(
    dashboard_app_factory,
    dashboard_integration_client,
    completed_dashboard_investigation,
):

    client = dashboard_integration_client

    investigation_id = (
        completed_dashboard_investigation["investigation_id"]
    )

    review = client.submit_review(
        investigation_id,
        reviewer_id="audit-reviewer",
        decision="APPROVED",
        comment="Audit evidence verified.",
    )

    app = dashboard_app_factory(
        view="Human Review"
    )

    app.radio(
        key="review_workspace"
    ).set_value("Review history").run()

    assert not app.exception

    app.selectbox(
        key="review_history_selector_APPROVED_0"
    ).select(investigation_id).run()

    assert not app.exception

    text_content = "\n".join(
        str(element.value)
        for element in app.text
    )

    assert "Audit evidence verified." in text_content

    assert any(
        "Review audit trail" in element.value
        for element in app.subheader
    )

    assert not any(
        button.label == "Submit review"
        for button in app.button
    )

    assert client.list_reviews(
        investigation_id
    ) == [review]

def test_dashboard_e2e_investigation_to_review(
    dashboard_app_factory,
    dashboard_integration_client,
    successful_investigation_provider,
):

    client = dashboard_integration_client

    app = dashboard_app_factory(
        view="Investigations"
    )

    submit_dashboard_investigation(app)

    investigation = app.session_state[
        "last_investigation_result"
    ]

    investigation_id = investigation[
        "investigation_id"
    ]

    assert investigation["status"] == "COMPLETED"

    buttons = {
        button.label: button
        for button in app.button
    }

    assert "Review this investigation" in buttons

    buttons[
        "Review this investigation"
    ].click().run()

    assert not app.exception

    assert app.session_state[
        "active_view"
    ] == "Human Review"

    assert app.session_state[
        "review_navigation_investigation_id"
    ] == investigation_id

    submit_dashboard_review(
        app,
        investigation_id,
        decision="APPROVED",
        select_pending=False,
    )

    retrieved = client.get_investigation(
        investigation_id
    )

    assert retrieved["review_status"] == "APPROVED"

    assert len(
        client.list_reviews(investigation_id)
    ) == 1

    assert successful_investigation_provider.request_count == 2

    assert not any(
        button.label == "Submit review"
        for button in app.button
    )

@pytest.mark.parametrize(
    "transport_error,expected_error",
    [
        (
            requests.exceptions.ConnectionError,
            APIConnectionError,
        ),
        (
            requests.exceptions.Timeout,
            APITimeoutError,
        ),
    ],
)
def test_dashboard_e2e_transport_failure(
    dashboard_integration_client,
    inject_transport_failure,
    transport_error,
    expected_error,
):

    calls = inject_transport_failure(
        method="GET",
        path="/health",
        exception=transport_error(
            "Simulated transport failure"
        ),
    )

    with pytest.raises(expected_error):

        dashboard_integration_client.get_health()

    assert calls["matched"] == 1

    assert calls["forwarded"] == 0

    recovered = (
        dashboard_integration_client.get_health()
    )

    assert recovered["status"] == "healthy"

def test_dashboard_e2e_connection_recovery_ui(
    dashboard_app_factory,
    inject_transport_failure,
):

    inject_transport_failure(
        method="GET",
        path="/health",
        exception=requests.exceptions.ConnectionError(
            "Backend temporarily unavailable"
        ),
    )

    app = dashboard_app_factory()

    assert not app.exception

    assert app.session_state[
        "backend_health"
    ] is False

    assert len(app.sidebar.error) > 0

    buttons = {
        button.label: button
        for button in app.button
    }

    assert "Refresh connection" in buttons

    buttons[
        "Refresh connection"
    ].click().run()

    assert not app.exception

    assert app.session_state[
        "backend_health"
    ] is True

    assert any(
        "Backend online" in element.value
        for element in app.sidebar.success
    )

@pytest.mark.parametrize(
    "response_content",
    [
        b"<html>Unexpected HTML</html>",
        b"null",
        b'"unexpected string"',
    ],
)
def test_dashboard_e2e_invalid_response(
    dashboard_integration_client,
    dashboard_transport,
    monkeypatch,
    response_content,
):

    original_request = dashboard_transport.request

    def invalid_request(
        method,
        url,
        **kwargs,
    ):

        response = original_request(
            method=method,
            url=url,
            **kwargs,
        )

        response._content = response_content

        return response

    monkeypatch.setattr(
        dashboard_transport,
        "request",
        invalid_request,
    )

    with pytest.raises(APIResponseError):

        dashboard_integration_client.get_health()

def test_dashboard_e2e_server_error_sanitization(
    dashboard_integration_client,
    dashboard_transport,
    monkeypatch,
):

    def failing_request(
        method,
        url,
        **kwargs,
    ):

        response = requests.Response()

        response.status_code = 500

        response.url = url

        response.encoding = "utf-8"

        response._content = (
            b'{"error":{'
            b'"code":"INTERNAL_SERVER_ERROR",'
            b'"message":"Sensitive database details"'
            b'}}'
        )

        return response

    monkeypatch.setattr(
        dashboard_transport,
        "request",
        failing_request,
    )

    with pytest.raises(APIServerError) as exc_info:

        dashboard_integration_client.get_health()

    assert exc_info.value.status_code == 500

    assert (
        "Sensitive database details"
        not in str(exc_info.value)
    )

@pytest.mark.parametrize(
    "after_response",
    [False, True],
)
def test_dashboard_e2e_upload_timeout_recovery(
    dashboard_integration_client,
    generate_test_documents,
    inject_transport_failure,
    after_response,
):

    client = dashboard_integration_client

    documents = generate_test_documents()

    path = documents["purchase_order"]

    calls = inject_transport_failure(
        method="POST",
        path="/api/v1/documents/upload",
        exception=requests.exceptions.Timeout(
            "Upload response unavailable"
        ),
        after_response=after_response,
    )

    with pytest.raises(APITimeoutError):

        client.upload_document(
            file_name=path.name,
            file_content=path.read_bytes(),
            content_type="application/pdf",
        )

    assert calls["matched"] == 1

    history = client.list_ingestions()

    if after_response:

        assert history["total"] == 1

        assert history["items"][0]["status"] == (
            "INGESTED"
        )

        assert client.get_purchase_order(
            "PO-001"
        )["po_id"] == "PO-001"

    else:

        assert history["total"] == 0

        with pytest.raises(APINotFoundError):

            client.get_purchase_order("PO-001")

    # Explicit retry after inspecting persisted state.
    recovered = client.upload_document(
        file_name=path.name,
        file_content=path.read_bytes(),
        content_type="application/pdf",
    )

    expected_status = (
        "SKIPPED_DUPLICATE_FILE"
        if after_response
        else "INGESTED"
    )

    assert recovered["record"]["status"] == (
        expected_status
    )

@pytest.mark.parametrize(
    "after_response",
    [False, True],
)
def test_dashboard_e2e_reconciliation_timeout(
    dashboard_integration_client,
    generate_test_documents,
    inject_transport_failure,
    after_response,
):

    client = dashboard_integration_client

    ingest_test_transaction(
        client,
        generate_test_documents(
            quantity_billed=12,
        ),
    )

    calls = inject_transport_failure(
        method="POST",
        path="/api/v1/reconciliation/INV-001",
        exception=requests.exceptions.Timeout(
            "Reconciliation response unavailable"
        ),
        after_response=after_response,
    )

    with pytest.raises(APITimeoutError):

        client.reconcile_invoice("INV-001")

    assert calls["matched"] == 1

    history = client.get_reconciliation_history(
        "INV-001"
    )

    if after_response:

        assert history["total"] == 1

        latest = client.get_reconciliation(
            "INV-001"
        )

        assert latest["result"]["status"] == (
            "EXCEPTION"
        )

        assert latest["result"][
            "total_disputed_amount_cents"
        ] == 10000

    else:

        assert history["total"] == 0

        with pytest.raises(APINotFoundError):

            client.get_reconciliation("INV-001")

    assert calls["matched"] == 1

def test_dashboard_e2e_reconciliation_timeout_ui(
    dashboard_app_factory,
    dashboard_integration_client,
    generate_test_documents,
    inject_transport_failure,
):

    client = dashboard_integration_client

    ingest_test_transaction(
        client,
        generate_test_documents(
            quantity_billed=12,
        ),
    )

    calls = inject_transport_failure(
        method="POST",
        path="/api/v1/reconciliation/INV-001",
        exception=requests.exceptions.Timeout(
            "Response lost after reconciliation"
        ),
        after_response=True,
    )

    app = dashboard_app_factory(
        view="Reconciliation"
    )

    app.selectbox(
        key="invoice_selector_0"
    ).select("INV-001").run()

    button = next(
        button
        for button in app.button
        if button.label == "Reconcile invoice"
    )

    button.click().run()

    assert not app.exception

    assert len(app.warning) > 0

    assert calls["matched"] == 1

    assert client.get_reconciliation_history(
        "INV-001"
    )["total"] == 1

    app.run()

    assert calls["matched"] == 1

    button = next(
        button
        for button in app.button
        if button.label == "Load latest result"
    )

    button.click().run()

    assert not app.exception

    persisted = client.get_reconciliation(
        "INV-001"
    )

    assert app.session_state[
        "last_reconciliation_result"
    ]["result_id"] == persisted["result_id"]

    assert client.get_reconciliation_history(
        "INV-001"
    )["total"] == 1

    assert calls["matched"] == 1

@pytest.mark.parametrize(
    "after_response",
    [False, True],
)
def test_dashboard_e2e_investigation_timeout(
    dashboard_integration_client,
    successful_investigation_provider,
    inject_transport_failure,
    after_response,
):

    client = dashboard_integration_client

    provider = successful_investigation_provider

    calls = inject_transport_failure(
        method="POST",
        path="/api/v1/investigations",
        exception=requests.exceptions.Timeout(
            "Investigation response unavailable"
        ),
        after_response=after_response,
    )

    with pytest.raises(APITimeoutError):

        client.investigate_invoice("INV-001")

    assert calls["matched"] == 1

    history = client.list_invoice_investigations(
        "INV-001"
    )

    if after_response:

        assert history["total"] == 1

        assert history["items"][0]["status"] == (
            "COMPLETED"
        )

        assert history["items"][0]["review_status"] == (
            "PENDING"
        )

        assert provider.request_count == 2

    else:

        assert history["total"] == 0

        assert provider.request_count == 0

    assert calls["matched"] == 1

@pytest.mark.parametrize(
    "after_response",
    [False, True],
)
def test_dashboard_e2e_investigation_timeout_retry(
    dashboard_integration_client,
    successful_investigation_provider,
    inject_transport_failure,
    after_response,
):

    client = dashboard_integration_client

    provider = successful_investigation_provider

    calls = inject_transport_failure(
        method="POST",
        path="/api/v1/investigations",
        exception=requests.exceptions.Timeout(
            "Investigation response unavailable"
        ),
        after_response=after_response,
    )

    with pytest.raises(APITimeoutError):

        client.investigate_invoice("INV-001")

    assert calls["matched"] == 1

    history = client.list_invoice_investigations(
        "INV-001"
    )

    if after_response:

        assert history["total"] == 1

        assert history["items"][0]["status"] == (
            "COMPLETED"
        )

        assert history["items"][0]["review_status"] == (
            "PENDING"
        )

        assert provider.request_count == 2

    else:

        assert history["total"] == 0

        assert provider.request_count == 0

    assert calls["matched"] == 1

@pytest.mark.parametrize(
    "after_response",
    [False, True],
)
def test_dashboard_e2e_review_timeout(
    dashboard_integration_client,
    completed_dashboard_investigation,
    integration_db_path,
    inject_transport_failure,
    after_response,
):

    client = dashboard_integration_client

    investigation_id = (
        completed_dashboard_investigation[
            "investigation_id"
        ]
    )

    before = read_financial_records(
        integration_db_path
    )

    calls = inject_transport_failure(
        method="POST",
        path=(
            f"/api/v1/investigations/"
            f"{investigation_id}/reviews"
        ),
        exception=requests.exceptions.Timeout(
            "Review response unavailable"
        ),
        after_response=after_response,
    )

    with pytest.raises(APITimeoutError):

        client.submit_review(
            investigation_id,
            reviewer_id="reviewer-001",
            decision="APPROVED",
        )

    assert calls["matched"] == 1

    retrieved = client.get_investigation(
        investigation_id
    )

    reviews = client.list_reviews(
        investigation_id
    )

    if after_response:

        assert retrieved["review_status"] == (
            "APPROVED"
        )

        assert len(reviews) == 1

        assert reviews[0]["decision"] == "APPROVED"

    else:

        assert retrieved["review_status"] == (
            "PENDING"
        )

        assert reviews == []

    assert before == read_financial_records(
        integration_db_path
    )

@pytest.mark.parametrize(
    "after_response",
    [False, True],
)
def test_dashboard_e2e_review_timeout_ui(
    dashboard_app_factory,
    dashboard_integration_client,
    completed_dashboard_investigation,
    inject_transport_failure,
    after_response,
):

    client = dashboard_integration_client

    investigation_id = (
        completed_dashboard_investigation[
            "investigation_id"
        ]
    )

    calls = inject_transport_failure(
        method="POST",
        path=(
            f"/api/v1/investigations/"
            f"{investigation_id}/reviews"
        ),
        exception=requests.exceptions.Timeout(
            "Review response unavailable"
        ),
        after_response=after_response,
    )

    app = dashboard_app_factory(
        view="Human Review"
    )

    submit_dashboard_review(
        app,
        investigation_id,
    )

    assert calls["matched"] == 1

    assert investigation_id in app.session_state[
        "review_submission_blocked_ids"
    ]

    for _ in range(3):

        app.run()

        assert not app.exception

    assert calls["matched"] == 1

    retrieved = client.get_investigation(
        investigation_id
    )

    reviews = client.list_reviews(
        investigation_id
    )

    if after_response:

        assert retrieved["review_status"] == (
            "APPROVED"
        )

        assert len(reviews) == 1

    else:

        assert retrieved["review_status"] == (
            "PENDING"
        )

        assert reviews == []

    assert not any(
        button.label == "Submit review"
        for button in app.button
    )


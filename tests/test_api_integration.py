
from contextlib import closing
from pathlib import Path
import hashlib

import pytest

from fastapi.testclient import TestClient

from app.main import create_app

from app.database.connection import get_connection

from app.database.repository import (
    insert_supplier,
    insert_product,
    get_purchase_order,
    get_goods_receipt,
    get_invoice,
)

from app.schemas.supplier import Supplier
from app.schemas.product import Product

from app.schemas.ingestion import (
    IngestionResult,
)

from app.schemas.reconciliation_persistence import (
    StoredReconciliationResult,
)

from copy import deepcopy

from scripts import generate_documents

from app.schemas.ingestion import IngestionStatus

from app.schemas.reconciliation import (
    ReconciliationStatus,
    ExceptionType,
)

from app.database.reconciliation_repository import (
    get_reconciliation_run,
    get_reconciliation_result,
)

BASE_URL = "/api/v1"

UPLOAD_URL = f"{BASE_URL}/documents/upload"

INGESTIONS_URL = f"{BASE_URL}/ingestions"

RECONCILIATION_URL = (
    f"{BASE_URL}/reconciliation"
)


@pytest.fixture
def integration_db_path(tmp_path):

    return tmp_path / "integration.db"


@pytest.fixture
def integration_client(integration_db_path):

    app = create_app(
        db_path=integration_db_path
    )

    with TestClient(app) as client:

        with closing(
            get_connection(integration_db_path)
        ) as conn:

            with conn:

                supplier = Supplier(
                    supplier_id="SUP-001",
                    supplier_name="Test Supplier",
                    email="supplier@example.com",
                    address="Test Address",
                )

                product = Product(
                    product_id="PRD-001",
                    sku="SKU-001",
                    product_name="Industrial Bearing",
                    category="Industrial",
                    unit_price_cents=5000,
                    unit_of_measure="EA",
                )

                insert_supplier(
                    conn,
                    supplier,
                )

                insert_product(
                    conn,
                    product,
                )

        yield client


def upload_pdf(
    client: TestClient,
    file_path: Path,
    expected_status: int = 201,
) -> IngestionResult:

    with file_path.open("rb") as file:

        response = client.post(
            UPLOAD_URL,
            files={
                "file": (
                    file_path.name,
                    file,
                    "application/pdf",
                )
            },
        )

    assert response.status_code == expected_status, (
        response.text
    )

    return IngestionResult.model_validate(
        response.json()
    )


def reconcile_invoice(
    client: TestClient,
    invoice_id: str,
) -> StoredReconciliationResult:

    response = client.post(
        f"{RECONCILIATION_URL}/{invoice_id}"
    )

    assert response.status_code == 200, (
        response.text
    )

    return StoredReconciliationResult.model_validate(
        response.json()
    )


def calculate_file_hash(
    file_path: Path,
) -> str:

    return hashlib.sha256(
        file_path.read_bytes()
    ).hexdigest()


def count_rows(
    db_path: Path,
    table_name: str,
) -> int:

    allowed_tables = {
        "suppliers",
        "products",
        "purchase_orders",
        "goods_receipts",
        "invoices",
        "document_ingestions",
        "reconciliation_runs",
        "reconciliation_results",
    }

    if table_name not in allowed_tables:

        raise ValueError(
            f"Unsupported table: {table_name}"
        )

    with closing(
        get_connection(db_path)
    ) as conn:

        row = conn.execute(
            f"SELECT COUNT(*) FROM {table_name}"
        ).fetchone()

        return int(row[0])


def test_integration_master_data(
    integration_client,
    integration_db_path,
):

    assert count_rows(
        integration_db_path,
        "suppliers",
    ) == 1

    assert count_rows(
        integration_db_path,
        "products",
    ) == 1


def test_integration_initial_database_state(
    integration_client,
    integration_db_path,
):

    tables = [
        "purchase_orders",
        "goods_receipts",
        "invoices",
        "document_ingestions",
        "reconciliation_runs",
        "reconciliation_results",
    ]

    for table in tables:

        assert count_rows(
            integration_db_path,
            table,
        ) == 0


@pytest.fixture
def transaction_data():

    supplier = {
        "supplier_id": "SUP-001",
        "supplier_name": "Test Supplier",
    }

    purchase_order = {
        "po_id": "PO-001",
        "supplier_id": "SUP-001",
        "order_date": "2026-12-01",
        "currency": "USD",
        "total_amount_cents": 50000,
        "items": [
            {
                "po_item_id": "POI-001",
                "product_id": "PRD-001",
                "description": "Industrial Bearing",
                "quantity_ordered": 10,
                "unit_price_cents": 5000,
                "unit_of_measure": "EA",
                "line_total_cents": 50000,
            }
        ],
    }

    goods_receipt = {
        "receipt_id": "GR-001",
        "po_id": "PO-001",
        "receipt_date": "2026-12-05",
        "items": [
            {
                "receipt_item_id": "GRI-001",
                "product_id": "PRD-001",
                "description": "Industrial Bearing",
                "quantity_received": 10,
                "unit_of_measure": "EA",
            }
        ],
    }

    invoice = {
        "invoice_id": "INV-001",
        "invoice_number": "SUP-INV-001",
        "po_id": "PO-001",
        "supplier_id": "SUP-001",
        "invoice_date": "2026-12-06",
        "currency": "USD",
        "total_amount_cents": 50000,
        "items": [
            {
                "invoice_item_id": "INVI-001",
                "product_id": "PRD-001",
                "description": "Industrial Bearing",
                "quantity_billed": 10,
                "unit_price_cents": 5000,
                "unit_of_measure": "EA",
                "line_total_cents": 50000,
            }
        ],
    }

    return {
        "supplier": supplier,
        "purchase_order": purchase_order,
        "goods_receipt": goods_receipt,
        "invoice": invoice,
    }


@pytest.fixture
def generate_test_documents(
    tmp_path,
    monkeypatch,
    transaction_data,
):

    output_dir = tmp_path / "documents"

    monkeypatch.setattr(
        generate_documents,
        "OUTPUT_DIR",
        output_dir,
    )

    def generate(
        quantity_billed: int = 10,
        invoice_unit_price_cents: int = 5000,
        quantity_received: int = 10,
        include_receipt: bool = True,
    ):

        data = deepcopy(transaction_data)

        invoice = data["invoice"]

        invoice_item = invoice["items"][0]

        invoice_item["quantity_billed"] = (
            quantity_billed
        )

        invoice_item["unit_price_cents"] = (
            invoice_unit_price_cents
        )

        line_total = (
            quantity_billed
            * invoice_unit_price_cents
        )

        invoice_item["line_total_cents"] = (
            line_total
        )

        invoice["total_amount_cents"] = (
            line_total
        )

        receipt = data["goods_receipt"]

        receipt["items"][0][
            "quantity_received"
        ] = quantity_received

        generate_documents.generate_purchase_order_pdf(
            data["purchase_order"],
            data["supplier"],
        )

        generate_documents.generate_invoice_pdf(
            invoice,
            data["supplier"],
        )

        paths = {
            "purchase_order": (
                output_dir / "PO-001.pdf"
            ),
            "invoice": (
                output_dir / "INV-001.pdf"
            ),
        }

        if include_receipt:

            generate_documents.generate_goods_receipt_pdf(
                receipt
            )

            paths["goods_receipt"] = (
                output_dir / "GR-001.pdf"
            )

        return paths

    return generate


def upload_transaction(
    client: TestClient,
    documents: dict[str, Path],
) -> dict[str, IngestionResult]:

    results = {}

    upload_order = [
        "purchase_order",
        "goods_receipt",
        "invoice",
    ]

    for document_type in upload_order:

        if document_type not in documents:
            continue

        result = upload_pdf(
            client,
            documents[document_type],
        )

        assert (
            result.record.status
            == IngestionStatus.INGESTED
        ), result.record.error_message

        results[document_type] = result

    return results


def test_generate_real_pdf_documents(
    generate_test_documents,
):

    documents = generate_test_documents()

    assert len(documents) == 3

    for path in documents.values():

        assert path.exists()
        assert path.stat().st_size > 0

        assert path.read_bytes().startswith(
            b"%PDF-"
        )


def test_ingest_purchase_order_pdf(
    integration_client,
    integration_db_path,
    generate_test_documents,
):

    documents = generate_test_documents()

    result = upload_pdf(
        integration_client,
        documents["purchase_order"],
    )

    assert (
        result.record.status
        == IngestionStatus.INGESTED
    )

    assert (
        result.record.document_type
        == "PURCHASE_ORDER"
    )

    assert result.record.entity_id == "PO-001"

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        po = get_purchase_order(
            conn,
            "PO-001",
        )

        assert po is not None
        assert po.supplier_id == "SUP-001"
        assert po.total_amount_cents == 50000
        assert len(po.items) == 1
        assert po.items[0].quantity_ordered == 10
        assert po.items[0].product_id == "PRD-001"


def test_ingest_goods_receipt_pdf(
    integration_client,
    integration_db_path,
    generate_test_documents,
):

    documents = generate_test_documents()

    upload_pdf(
        integration_client,
        documents["purchase_order"],
    )

    result = upload_pdf(
        integration_client,
        documents["goods_receipt"],
    )

    assert (
        result.record.status
        == IngestionStatus.INGESTED
    )

    assert (
        result.record.document_type
        == "GOODS_RECEIPT"
    )

    assert result.record.entity_id == "GR-001"

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        receipt = get_goods_receipt(
            conn,
            "GR-001",
        )

        assert receipt is not None
        assert receipt.po_id == "PO-001"
        assert len(receipt.items) == 1

        assert (
            receipt.items[0].quantity_received
            == 10
        )


def test_ingest_invoice_pdf(
    integration_client,
    integration_db_path,
    generate_test_documents,
):

    documents = generate_test_documents()

    upload_pdf(
        integration_client,
        documents["purchase_order"],
    )

    result = upload_pdf(
        integration_client,
        documents["invoice"],
    )

    assert (
        result.record.status
        == IngestionStatus.INGESTED
    )

    assert result.record.document_type == "INVOICE"
    assert result.record.entity_id == "INV-001"

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        invoice = get_invoice(
            conn,
            "INV-001",
        )

        assert invoice is not None

        assert invoice.po_id == "PO-001"
        assert invoice.supplier_id == "SUP-001"

        assert (
            invoice.invoice_number
            == "SUP-INV-001"
        )

        assert invoice.total_amount_cents == 50000
        assert len(invoice.items) == 1

        assert (
            invoice.items[0].quantity_billed
            == 10
        )


def test_ingest_complete_transaction(
    integration_client,
    integration_db_path,
    generate_test_documents,
):

    documents = generate_test_documents()

    results = upload_transaction(
        integration_client,
        documents,
    )

    assert len(results) == 3

    for table in [
        "purchase_orders",
        "goods_receipts",
        "invoices",
    ]:

        assert count_rows(
            integration_db_path,
            table,
        ) == 1

    assert count_rows(
        integration_db_path,
        "document_ingestions",
    ) == 3

    for document_type, result in results.items():

        assert (
            result.record.file_hash
            == calculate_file_hash(
                documents[document_type]
            )
        )

        assert (
            result.record.file_size_bytes
            == documents[
                document_type
            ].stat().st_size
        )

        assert result.record.completed_at is not None


def test_end_to_end_matched_invoice(
    integration_client,
    integration_db_path,
    generate_test_documents,
):

    documents = generate_test_documents()

    upload_transaction(
        integration_client,
        documents,
    )

    stored = reconcile_invoice(
        integration_client,
        "INV-001",
    )

    result = stored.result

    assert (
        result.status
        == ReconciliationStatus.MATCHED
    )

    assert result.invoice_id == "INV-001"
    assert result.po_id == "PO-001"
    assert result.supplier_id == "SUP-001"

    assert result.exceptions == []
    assert result.invoice_total_cents == 50000
    assert result.total_disputed_amount_cents == 0

    assert len(result.matched_items) == 1

    item = result.matched_items[0]

    assert item.product_id == "PRD-001"
    assert item.quantity_ordered == 10
    assert item.quantity_received == 10
    assert item.quantity_billed == 10

    assert count_rows(
        integration_db_path,
        "reconciliation_runs",
    ) == 1

    assert count_rows(
        integration_db_path,
        "reconciliation_results",
    ) == 1


def test_end_to_end_quantity_mismatch(
    integration_client,
    generate_test_documents,
):

    documents = generate_test_documents(
        quantity_billed=12,
    )

    upload_transaction(
        integration_client,
        documents,
    )

    result = reconcile_invoice(
        integration_client,
        "INV-001",
    ).result

    assert (
        result.status
        == ReconciliationStatus.EXCEPTION
    )

    exception_types = {
        exception.exception_type
        for exception in result.exceptions
    }

    assert (
        ExceptionType.QUANTITY_MISMATCH
        in exception_types
    )

    assert result.invoice_total_cents == 60000

    assert (
        result.total_disputed_amount_cents
        == 10000
    )

    item = result.matched_items[0]

    assert item.quantity_billed == 12
    assert item.supported_quantity == 10
    assert item.unsupported_quantity == 2


def test_end_to_end_price_mismatch(
    integration_client,
    generate_test_documents,
):

    documents = generate_test_documents(
        invoice_unit_price_cents=6000,
    )

    upload_transaction(
        integration_client,
        documents,
    )

    result = reconcile_invoice(
        integration_client,
        "INV-001",
    ).result

    assert (
        result.status
        == ReconciliationStatus.EXCEPTION
    )

    exception_types = {
        exception.exception_type
        for exception in result.exceptions
    }

    assert (
        ExceptionType.PRICE_MISMATCH
        in exception_types
    )

    assert result.invoice_total_cents == 60000

    assert (
        result.total_disputed_amount_cents
        == 10000
    )

    item = result.matched_items[0]

    assert item.po_unit_price_cents == 5000

    assert (
        item.invoice_unit_price_cents
        == 6000
    )


def test_end_to_end_missing_receipt(
    integration_client,
    integration_db_path,
    generate_test_documents,
):

    documents = generate_test_documents(
        include_receipt=False,
    )

    results = upload_transaction(
        integration_client,
        documents,
    )

    assert len(results) == 2

    assert count_rows(
        integration_db_path,
        "goods_receipts",
    ) == 0

    result = reconcile_invoice(
        integration_client,
        "INV-001",
    ).result

    assert (
        result.status
        == ReconciliationStatus.EXCEPTION
    )

    exception_types = {
        exception.exception_type
        for exception in result.exceptions
    }

    assert (
        ExceptionType.MISSING_RECEIPT
        in exception_types
    )

    assert result.invoice_total_cents == 50000

    assert result.evidence.receipt_ids == []


def test_end_to_end_combined_mismatch(
    integration_client,
    generate_test_documents,
):

    documents = generate_test_documents(
        quantity_billed=12,
        invoice_unit_price_cents=6000,
    )

    upload_transaction(
        integration_client,
        documents,
    )

    result = reconcile_invoice(
        integration_client,
        "INV-001",
    ).result

    assert (
        result.status
        == ReconciliationStatus.EXCEPTION
    )

    exception_types = {
        exception.exception_type
        for exception in result.exceptions
    }

    assert {
        ExceptionType.QUANTITY_MISMATCH,
        ExceptionType.PRICE_MISMATCH,
    }.issubset(exception_types)

    assert result.invoice_total_cents == 72000

    assert (
        result.total_disputed_amount_cents
        is not None
    )

    assert (
        result.total_disputed_amount_cents
        > 0
    )


def test_end_to_end_duplicate_file(
    integration_client,
    integration_db_path,
    generate_test_documents,
):

    documents = generate_test_documents()

    path = documents["purchase_order"]

    first = upload_pdf(
        integration_client,
        path,
    )

    second = upload_pdf(
        integration_client,
        path,
        expected_status=200,
    )

    assert (
        second.record.status
        == IngestionStatus.SKIPPED_DUPLICATE_FILE
    )

    assert (
        first.record.file_hash
        == second.record.file_hash
    )

    assert (
        first.record.ingestion_id
        != second.record.ingestion_id
    )

    assert count_rows(
        integration_db_path,
        "purchase_orders",
    ) == 1

    assert count_rows(
        integration_db_path,
        "document_ingestions",
    ) == 2


def test_end_to_end_existing_entity(
    integration_client,
    integration_db_path,
    generate_test_documents,
):

    documents = generate_test_documents()

    original = documents["purchase_order"]

    first = upload_pdf(
        integration_client,
        original,
    )

    modified = original.parent / "copy.pdf"

    modified.write_bytes(
        original.read_bytes()
        + b"\n% Integration test copy\n"
    )

    second = upload_pdf(
        integration_client,
        modified,
        expected_status=200,
    )

    assert (
        second.record.status
        == IngestionStatus.SKIPPED_EXISTING_ENTITY
    )

    assert (
        first.record.file_hash
        != second.record.file_hash
    )

    assert (
        first.record.entity_id
        == second.record.entity_id
    )

    assert count_rows(
        integration_db_path,
        "purchase_orders",
    ) == 1


def test_end_to_end_conflicting_invoice(
    integration_client,
    integration_db_path,
    generate_test_documents,
):

    documents = generate_test_documents()

    upload_transaction(
        integration_client,
        documents,
    )

    modified_documents = generate_test_documents(
        invoice_unit_price_cents=6000,
    )

    result = upload_pdf(
        integration_client,
        modified_documents["invoice"],
        expected_status=409,
    )

    assert (
        result.record.status
        == IngestionStatus.CONFLICT
    )

    assert result.record.entity_id == "INV-001"

    assert result.record.error_message

    assert count_rows(
        integration_db_path,
        "invoices",
    ) == 1

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        invoice = get_invoice(
            conn,
            "INV-001",
        )

        assert invoice is not None

        assert (
            invoice.total_amount_cents
            == 50000
        )

        assert (
            invoice.items[0].unit_price_cents
            == 5000
        )


def test_end_to_end_invalid_document(
    integration_client,
    integration_db_path,
):

    response = integration_client.post(
        UPLOAD_URL,
        files={
            "file": (
                "invalid.pdf",
                b"This is not a PDF",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 415

    assert (
        response.json()["error"]["code"]
        == "UNSUPPORTED_MEDIA_TYPE"
    )

    assert count_rows(
        integration_db_path,
        "document_ingestions",
    ) == 0

    assert count_rows(
        integration_db_path,
        "invoices",
    ) == 0


def test_end_to_end_ingestion_audit_history(
    integration_client,
    generate_test_documents,
):

    documents = generate_test_documents()

    results = upload_transaction(
        integration_client,
        documents,
    )

    response = integration_client.get(
        INGESTIONS_URL
    )

    assert response.status_code == 200

    history = response.json()

    assert history["total"] == 3
    assert len(history["items"]) == 3

    expected_ids = {
        result.record.ingestion_id
        for result in results.values()
    }

    actual_ids = {
        record["ingestion_id"]
        for record in history["items"]
    }

    assert actual_ids == expected_ids

    for ingestion_id in expected_ids:

        response = integration_client.get(
            f"{INGESTIONS_URL}/{ingestion_id}"
        )

        assert response.status_code == 200

        assert (
            response.json()["status"]
            == "INGESTED"
        )


def test_end_to_end_reconciliation_history(
    integration_client,
    integration_db_path,
    generate_test_documents,
):

    documents = generate_test_documents()

    upload_transaction(
        integration_client,
        documents,
    )

    first = reconcile_invoice(
        integration_client,
        "INV-001",
    )

    second = reconcile_invoice(
        integration_client,
        "INV-001",
    )

    assert first.result_id != second.result_id
    assert first.run_id != second.run_id

    response = integration_client.get(
        f"{RECONCILIATION_URL}/INV-001/history"
    )

    assert response.status_code == 200

    history = response.json()

    assert history["total"] == 2

    assert (
        history["items"][0]["result_id"]
        == second.result_id
    )

    assert (
        history["items"][1]["result_id"]
        == first.result_id
    )

    response = integration_client.get(
        f"{RECONCILIATION_URL}/INV-001"
    )

    assert response.status_code == 200

    assert (
        response.json()["result_id"]
        == second.result_id
    )

    with closing(
        get_connection(integration_db_path)
    ) as conn:

        for stored in [first, second]:

            run = get_reconciliation_run(
                conn,
                stored.run_id,
            )

            assert run is not None
            assert run.status.value == "COMPLETED"

            persisted = get_reconciliation_result(
                conn,
                stored.result_id,
            )

            assert persisted == stored


def test_end_to_end_application_restart(
    integration_client,
    integration_db_path,
    generate_test_documents,
):

    documents = generate_test_documents()

    upload_transaction(
        integration_client,
        documents,
    )

    stored = reconcile_invoice(
        integration_client,
        "INV-001",
    )

    restarted_app = create_app(
        db_path=integration_db_path
    )

    with TestClient(restarted_app) as client:

        invoice_response = client.get(
            f"{BASE_URL}/invoices/INV-001"
        )

        assert invoice_response.status_code == 200

        assert (
            invoice_response.json()[
                "total_amount_cents"
            ]
            == 50000
        )

        result_response = client.get(
            f"{RECONCILIATION_URL}/INV-001"
        )

        assert result_response.status_code == 200

        assert (
            result_response.json()["result_id"]
            == stored.result_id
        )

        history_response = client.get(
            INGESTIONS_URL
        )

        assert history_response.status_code == 200

        assert (
            history_response.json()["total"]
            == 3
        )


def test_end_to_end_database_isolation(
    integration_client,
    integration_db_path,
    generate_test_documents,
    tmp_path,
):

    documents = generate_test_documents()

    upload_transaction(
        integration_client,
        documents,
    )

    reconcile_invoice(
        integration_client,
        "INV-001",
    )

    isolated_db_path = (
        tmp_path / "isolated.db"
    )

    isolated_app = create_app(
        db_path=isolated_db_path
    )

    with TestClient(isolated_app) as client:

        response = client.get(
            f"{BASE_URL}/invoices/INV-001"
        )

        assert response.status_code == 404

        response = client.get(
            INGESTIONS_URL
        )

        assert response.status_code == 200
        assert response.json()["total"] == 0

    assert count_rows(
        integration_db_path,
        "invoices",
    ) == 1

    assert count_rows(
        isolated_db_path,
        "invoices",
    ) == 0

    assert count_rows(
        isolated_db_path,
        "reconciliation_results",
    ) == 0


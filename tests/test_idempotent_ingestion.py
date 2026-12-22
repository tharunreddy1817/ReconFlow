import hashlib
import sqlite3

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from threading import Barrier

import pytest

from app.database.connection import (
    get_connection,
    initialize_database,
)

from app.database.repository import (
    get_purchase_order,
    get_goods_receipt,
    get_invoice,
    insert_purchase_order,
)

from app.schemas.purchase_order import PurchaseOrder
from app.schemas.goods_receipt import GoodsReceipt
from app.schemas.invoice import Invoice

from app.schemas.ingestion import IngestionStatus

from app.schemas.information_extraction import (
    InformationExtractionResult,
    ExtractionStatus,
    ExtractionStage,
)

from app.services import IngestionService

import app.services.ingestion_service as ingestion_module


@pytest.fixture
def db_path(tmp_path):

    path = tmp_path / "test.db"

    initialize_database(path)

    with closing(get_connection(path)) as conn:

        with conn:

            conn.execute(
                """
                INSERT INTO suppliers (
                    supplier_id,
                    supplier_name
                )
                VALUES (?, ?)
                """,
                ("SUP-TEST", "Test Supplier"),
            )

            conn.execute(
                """
                INSERT INTO products (
                    product_id,
                    sku,
                    product_name,
                    unit_price_cents
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    "PRD-TEST",
                    "SKU-TEST",
                    "Test Product",
                    1000,
                ),
            )

    return path


@pytest.fixture
def service(db_path):

    return IngestionService(
        db_path=db_path
    )


@pytest.fixture
def purchase_order():

    return PurchaseOrder.model_validate({
        "po_id": "PO-TEST",
        "supplier_id": "SUP-TEST",
        "order_date": date(2026, 6, 1),
        "currency": "USD",
        "total_amount_cents": 10000,
        "items": [
            {
                "po_item_id": "PO-TEST-ITEM-01",
                "product_id": "PRD-TEST",
                "description": "Test Product",
                "quantity_ordered": 10,
                "unit_price_cents": 1000,
                "unit_of_measure": "EA",
                "line_total_cents": 10000,
            }
        ],
    })


@pytest.fixture
def goods_receipt():

    return GoodsReceipt.model_validate({
        "receipt_id": "GR-TEST",
        "po_id": "PO-TEST",
        "receipt_date": date(2026, 6, 2),
        "items": [
            {
                "receipt_item_id": "GR-TEST-ITEM-01",
                "product_id": "PRD-TEST",
                "description": "Test Product",
                "quantity_received": 10,
                "unit_of_measure": "EA",
            }
        ],
    })


@pytest.fixture
def invoice():

    return Invoice.model_validate({
        "invoice_id": "INV-TEST",
        "invoice_number": "SUP-INV-001",
        "po_id": "PO-TEST",
        "supplier_id": "SUP-TEST",
        "invoice_date": date(2026, 6, 3),
        "currency": "USD",
        "total_amount_cents": 10000,
        "items": [
            {
                "invoice_item_id": "INV-TEST-ITEM-01",
                "product_id": "PRD-TEST",
                "description": "Test Product",
                "quantity_billed": 10,
                "unit_price_cents": 1000,
                "unit_of_measure": "EA",
                "line_total_cents": 10000,
            }
        ],
    })


@pytest.fixture
def source_file(tmp_path):

    path = tmp_path / "document.pdf"

    path.write_bytes(
        b"synthetic document contents"
    )

    return path


def seed_purchase_order(db_path, purchase_order):

    with closing(get_connection(db_path)) as conn:

        with conn:

            insert_purchase_order(
                conn,
                purchase_order,
            )


def extraction_success(path, document):

    document_type, _ = (
        IngestionService._get_entity_identity(
            document
        )
    )

    return InformationExtractionResult(
        file_name=path.name,
        file_path=str(path),
        document_type=document_type,
        status=ExtractionStatus.SUCCESS,
        stage=ExtractionStage.COMPLETED,
        extraction_method="native",
        page_count=1,
        processing_time_seconds=0.01,
        document=document,
    )


def mock_extraction(monkeypatch, document):

    monkeypatch.setattr(
        ingestion_module,
        "process_document",
        lambda path: extraction_success(
            path,
            document,
        ),
    )


def count_rows(db_path, table):

    with closing(get_connection(db_path)) as conn:

        return conn.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchone()[0]

def test_snapshot_fingerprint(
    service,
    source_file,
    tmp_path,
):

    snapshot = tmp_path / "snapshot.pdf"

    fingerprint, size = (
        service._snapshot_and_fingerprint(
            source_file,
            snapshot,
        )
    )

    contents = source_file.read_bytes()

    assert snapshot.read_bytes() == contents

    assert fingerprint == (
        hashlib.sha256(contents).hexdigest()
    )

    assert size == len(contents)


def test_insert_purchase_order(
    service,
    db_path,
    purchase_order,
    source_file,
    monkeypatch,
):

    mock_extraction(
        monkeypatch,
        purchase_order,
    )

    result = service.ingest_and_persist(
        source_file
    )

    assert result.record.status == (
        IngestionStatus.INGESTED
    )

    assert result.success
    assert result.inserted

    with closing(get_connection(db_path)) as conn:

        assert get_purchase_order(
            conn,
            purchase_order.po_id,
        ) == purchase_order

    assert count_rows(
        db_path,
        "document_ingestions",
    ) == 1


def test_insert_goods_receipt(
    service,
    db_path,
    purchase_order,
    goods_receipt,
    source_file,
    monkeypatch,
):

    seed_purchase_order(
        db_path,
        purchase_order,
    )

    mock_extraction(
        monkeypatch,
        goods_receipt,
    )

    result = service.ingest_and_persist(
        source_file
    )

    assert result.inserted

    with closing(get_connection(db_path)) as conn:

        assert get_goods_receipt(
            conn,
            goods_receipt.receipt_id,
        ) == goods_receipt


def test_insert_invoice(
    service,
    db_path,
    purchase_order,
    invoice,
    source_file,
    monkeypatch,
):

    seed_purchase_order(
        db_path,
        purchase_order,
    )

    mock_extraction(
        monkeypatch,
        invoice,
    )

    result = service.ingest_and_persist(
        source_file
    )

    assert result.inserted

    with closing(get_connection(db_path)) as conn:

        assert get_invoice(
            conn,
            invoice.invoice_id,
        ) == invoice

def test_identical_file_skips_extraction(
    service,
    db_path,
    purchase_order,
    source_file,
    monkeypatch,
):

    mock_extraction(
        monkeypatch,
        purchase_order,
    )

    first = service.ingest_and_persist(
        source_file
    )

    assert first.inserted

    def unexpected_extraction(path):

        pytest.fail(
            "Duplicate file should bypass extraction"
        )

    monkeypatch.setattr(
        ingestion_module,
        "process_document",
        unexpected_extraction,
    )

    second = service.ingest_and_persist(
        source_file
    )

    assert second.record.status == (
        IngestionStatus.SKIPPED_DUPLICATE_FILE
    )

    assert second.extraction_result is None

    assert count_rows(
        db_path,
        "purchase_orders",
    ) == 1

    assert count_rows(
        db_path,
        "document_ingestions",
    ) == 2


def test_renamed_file_is_duplicate(
    service,
    purchase_order,
    source_file,
    tmp_path,
    monkeypatch,
):

    mock_extraction(
        monkeypatch,
        purchase_order,
    )

    first = service.ingest_and_persist(
        source_file
    )

    renamed = tmp_path / "renamed.pdf"

    renamed.write_bytes(
        source_file.read_bytes()
    )

    second = service.ingest_and_persist(
        renamed
    )

    assert second.record.status == (
        IngestionStatus.SKIPPED_DUPLICATE_FILE
    )

    assert first.record.file_hash == (
        second.record.file_hash
    )


def test_different_file_same_entity(
    service,
    db_path,
    purchase_order,
    source_file,
    monkeypatch,
):

    mock_extraction(
        monkeypatch,
        purchase_order,
    )

    first = service.ingest_and_persist(
        source_file
    )

    source_file.write_bytes(
        b"regenerated document"
    )

    second = service.ingest_and_persist(
        source_file
    )

    assert second.record.status == (
        IngestionStatus.SKIPPED_EXISTING_ENTITY
    )

    assert first.record.file_hash != (
        second.record.file_hash
    )

    assert count_rows(
        db_path,
        "purchase_orders",
    ) == 1


def test_genuine_duplicate_invoice_preserved(
    service,
    db_path,
    purchase_order,
    invoice,
    source_file,
    monkeypatch,
):

    seed_purchase_order(
        db_path,
        purchase_order,
    )

    mock_extraction(
        monkeypatch,
        invoice,
    )

    first = service.ingest_and_persist(
        source_file
    )

    data = invoice.model_dump()

    data["invoice_id"] = "INV-SECOND"

    data["items"][0]["invoice_item_id"] = (
        "INV-SECOND-ITEM-01"
    )

    duplicate_invoice = Invoice.model_validate(
        data
    )

    mock_extraction(
        monkeypatch,
        duplicate_invoice,
    )

    source_file.write_bytes(
        b"second supplier invoice"
    )

    second = service.ingest_and_persist(
        source_file
    )

    assert first.inserted
    assert second.inserted

    assert count_rows(
        db_path,
        "invoices",
    ) == 2

    with closing(get_connection(db_path)) as conn:

        count = conn.execute(
            """
            SELECT COUNT(*)
            FROM invoices
            WHERE supplier_id = ?
            AND invoice_number = ?
            """,
            (
                invoice.supplier_id,
                invoice.invoice_number,
            ),
        ).fetchone()[0]

    assert count == 2

@pytest.mark.parametrize(
    "fixture_name,id_field",
    [
        ("purchase_order", "po_item_id"),
        ("goods_receipt", "receipt_item_id"),
        ("invoice", "invoice_item_id"),
    ],
)
def test_generated_item_ids_ignored(
    service,
    request,
    fixture_name,
    id_field,
):

    document = request.getfixturevalue(
        fixture_name
    )

    data = document.model_dump()

    data["items"][0][id_field] = (
        "GENERATED-EXT-001"
    )

    modified = type(document).model_validate(
        data
    )

    assert service._documents_equal(
        document,
        modified,
    )

    assert getattr(
        document.items[0],
        id_field,
    ) != getattr(
        modified.items[0],
        id_field,
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("product_id", "PRD-OTHER"),
        ("description", "Different Product"),
        ("quantity_received", 9),
        ("unit_of_measure", "BOX"),
    ],
)
def test_business_field_conflicts(
    service,
    goods_receipt,
    field,
    value,
):

    data = goods_receipt.model_dump()

    data["items"][0][field] = value

    modified = GoodsReceipt.model_validate(
        data
    )

    assert not service._documents_equal(
        goods_receipt,
        modified,
    )


def test_price_conflict(
    service,
    invoice,
):

    data = invoice.model_dump()

    data["items"][0]["unit_price_cents"] = 1200

    data["items"][0]["line_total_cents"] = 12000

    data["total_amount_cents"] = 12000

    modified = Invoice.model_validate(data)

    assert not service._documents_equal(
        invoice,
        modified,
    )


def test_item_order_independence(
    service,
    goods_receipt,
):

    data = goods_receipt.model_dump()

    second = data["items"][0].copy()

    second["receipt_item_id"] = "SECOND"
    second["quantity_received"] = 5

    data["items"].append(second)

    original = GoodsReceipt.model_validate(
        data
    )

    data["items"].reverse()

    reordered = GoodsReceipt.model_validate(
        data
    )

    assert service._documents_equal(
        original,
        reordered,
    )


def test_extra_identical_item_not_ignored(
    service,
    goods_receipt,
):

    data = goods_receipt.model_dump()

    extra = data["items"][0].copy()

    extra["receipt_item_id"] = "EXTRA"

    data["items"].append(extra)

    modified = GoodsReceipt.model_validate(
        data
    )

    assert not service._documents_equal(
        goods_receipt,
        modified,
    )


def test_conflicting_entity_not_overwritten(
    service,
    db_path,
    purchase_order,
    source_file,
    monkeypatch,
):

    mock_extraction(
        monkeypatch,
        purchase_order,
    )

    first = service.ingest_and_persist(
        source_file
    )

    assert first.inserted

    data = purchase_order.model_dump()

    data["items"][0]["quantity_ordered"] = 20

    data["items"][0]["line_total_cents"] = 20000

    data["total_amount_cents"] = 20000

    modified = PurchaseOrder.model_validate(
        data
    )

    mock_extraction(
        monkeypatch,
        modified,
    )

    source_file.write_bytes(
        b"conflicting purchase order"
    )

    result = service.ingest_and_persist(
        source_file
    )

    assert result.record.status == (
        IngestionStatus.CONFLICT
    )

    assert not result.success

    with closing(get_connection(db_path)) as conn:

        stored = get_purchase_order(
            conn,
            purchase_order.po_id,
        )

    assert stored == purchase_order

    assert count_rows(
        db_path,
        "purchase_orders",
    ) == 1

def test_missing_file_recorded(
    service,
    tmp_path,
):

    result = service.ingest_and_persist(
        tmp_path / "missing.pdf"
    )

    assert result.record.status == (
        IngestionStatus.FAILED
    )

    assert result.record.file_hash is None

    assert result.record.error_message

    assert service.get_ingestion(
        result.record.ingestion_id
    ) == result.record


def test_extraction_failure_recorded(
    service,
    source_file,
    monkeypatch,
):

    def failed_extraction(path):

        return InformationExtractionResult(
            file_name=path.name,
            file_path=str(path),
            status=ExtractionStatus.FAILED,
            stage=ExtractionStage.HEADER_EXTRACTION,
            error="Required header missing",
            processing_time_seconds=0,
        )

    monkeypatch.setattr(
        ingestion_module,
        "process_document",
        failed_extraction,
    )

    result = service.ingest_and_persist(
        source_file
    )

    assert result.record.status == (
        IngestionStatus.FAILED
    )

    assert result.record.error_message == (
        "Required header missing"
    )

    assert result.record.extraction_stage == (
        "HEADER_EXTRACTION"
    )

    assert result.record.file_hash is not None


def test_retry_after_missing_dependency(
    service,
    db_path,
    purchase_order,
    invoice,
    source_file,
    monkeypatch,
):

    mock_extraction(
        monkeypatch,
        invoice,
    )

    # Purchase order does not exist yet.
    first = service.ingest_and_persist(
        source_file
    )

    assert first.record.status == (
        IngestionStatus.FAILED
    )

    assert count_rows(
        db_path,
        "invoices",
    ) == 0

    # Resolve the missing dependency.
    seed_purchase_order(
        db_path,
        purchase_order,
    )

    second = service.ingest_and_persist(
        source_file
    )

    assert second.inserted

    assert first.record.file_hash == (
        second.record.file_hash
    )

    assert count_rows(
        db_path,
        "invoices",
    ) == 1


def test_partial_business_insert_rolled_back(
    service,
    db_path,
    purchase_order,
    source_file,
    monkeypatch,
):

    data = purchase_order.model_dump()

    # Header is valid, but the line references
    # a product that does not exist.
    data["items"][0]["product_id"] = (
        "MISSING-PRODUCT"
    )

    invalid_order = PurchaseOrder.model_validate(
        data
    )

    mock_extraction(
        monkeypatch,
        invalid_order,
    )

    result = service.ingest_and_persist(
        source_file
    )

    assert result.record.status == (
        IngestionStatus.FAILED
    )

    assert count_rows(
        db_path,
        "purchase_orders",
    ) == 0

    assert count_rows(
        db_path,
        "purchase_order_items",
    ) == 0

    assert count_rows(
        db_path,
        "document_ingestions",
    ) == 1


def test_audit_failure_rolls_back_business_data(
    service,
    db_path,
    purchase_order,
    source_file,
    monkeypatch,
):

    mock_extraction(
        monkeypatch,
        purchase_order,
    )

    original_update = (
        ingestion_module.update_ingestion_record
    )

    def simulated_failure(conn, record):

        if record.status == IngestionStatus.INGESTED:

            raise sqlite3.IntegrityError(
                "Simulated audit persistence failure"
            )

        return original_update(
            conn,
            record,
        )

    monkeypatch.setattr(
        ingestion_module,
        "update_ingestion_record",
        simulated_failure,
    )

    result = service.ingest_and_persist(
        source_file
    )

    assert result.record.status == (
        IngestionStatus.FAILED
    )

    assert count_rows(
        db_path,
        "purchase_orders",
    ) == 0

    assert count_rows(
        db_path,
        "purchase_order_items",
    ) == 0

    assert count_rows(
        db_path,
        "document_ingestions",
    ) == 1

    assert service.get_ingestion(
        result.record.ingestion_id
    ) == result.record

def test_concurrent_identical_uploads(
    service,
    db_path,
    purchase_order,
    source_file,
    monkeypatch,
):

    barrier = Barrier(2)

    def concurrent_extraction(path):

        # Both uploads must reach extraction
        # before either proceeds to persistence.
        barrier.wait(timeout=10)

        return extraction_success(
            path,
            purchase_order,
        )

    monkeypatch.setattr(
        ingestion_module,
        "process_document",
        concurrent_extraction,
    )

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:

        first_future = executor.submit(
            service.ingest_and_persist,
            source_file,
        )

        second_future = executor.submit(
            service.ingest_and_persist,
            source_file,
        )

        first = first_future.result(
            timeout=20
        )

        second = second_future.result(
            timeout=20
        )

    statuses = sorted([
        first.record.status.value,
        second.record.status.value,
    ])

    assert statuses == sorted([
        IngestionStatus.INGESTED.value,
        IngestionStatus.SKIPPED_DUPLICATE_FILE.value,
    ])

    assert count_rows(
        db_path,
        "purchase_orders",
    ) == 1

    assert count_rows(
        db_path,
        "purchase_order_items",
    ) == 1

    assert count_rows(
        db_path,
        "document_ingestions",
    ) == 2

    with closing(get_connection(db_path)) as conn:

        assert not conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"


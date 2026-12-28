import sqlite3

from unittest.mock import Mock

import pytest

from app.database.connection import (
    get_connection,
    initialize_database,
)

from app.services.ingestion_service import (
    IngestionService,
)

from app.schemas.information_extraction import (
    ExtractionStatus,
    ExtractionStage,
    InformationExtractionResult,
)

from app.schemas.purchase_order import PurchaseOrder
from app.schemas.goods_receipt import GoodsReceipt
from app.schemas.invoice import Invoice

from contextlib import closing

from app.schemas.ingestion import IngestionStatus

@pytest.fixture
def db_path(tmp_path):

    path = tmp_path / "test_ingestion.db"

    initialize_database(path)

    return path


@pytest.fixture
def service(db_path):

    return IngestionService(
        db_path=db_path
    )


def make_extraction_result(
    document=None,
    status=ExtractionStatus.SUCCESS,
):

    return InformationExtractionResult(
        file_name="test.pdf",
        file_path="test.pdf",
        status=status,
        stage=(
            ExtractionStage.COMPLETED
            if status == ExtractionStatus.SUCCESS
            else ExtractionStage.CLASSIFICATION
        ),
        processing_time_seconds=0.1,
        document=document,
        error=(
            "Extraction failed"
            if status == ExtractionStatus.FAILED
            else None
        ),
    )


def test_custom_database_path(
    service,
    db_path,
):

    assert service.db_path == db_path


def test_failed_extraction(
    service,
    monkeypatch,
):

    result = make_extraction_result(
        status=ExtractionStatus.FAILED
    )

    monkeypatch.setattr(
        "app.services.ingestion_service.process_document",
        Mock(return_value=result),
    )

    connection_mock = Mock()

    monkeypatch.setattr(
        "app.services.ingestion_service.get_connection",
        connection_mock,
    )

    actual = service.ingest_document(
        "test.pdf"
    )

    assert actual.status == ExtractionStatus.FAILED

    connection_mock.assert_not_called()


def test_success_without_document(
    service,
    monkeypatch,
):

    result = make_extraction_result()

    monkeypatch.setattr(
        "app.services.ingestion_service.process_document",
        Mock(return_value=result),
    )

    with pytest.raises(
        ValueError,
        match="Successful extraction returned no document",
    ):

        service.ingest_document("test.pdf")


@pytest.mark.parametrize(
    "document_class, repository_function",
    [
        (
            PurchaseOrder,
            "insert_purchase_order",
        ),
        (
            GoodsReceipt,
            "insert_goods_receipt",
        ),
        (
            Invoice,
            "insert_invoice",
        ),
    ],
)
def test_document_routing(
    service,
    monkeypatch,
    document_class,
    repository_function,
):

    document = document_class.model_construct()

    result = make_extraction_result(
        document=document
    )

    monkeypatch.setattr(
        "app.services.ingestion_service.process_document",
        Mock(return_value=result),
    )

    insert_mock = Mock()

    monkeypatch.setattr(
        f"app.services.ingestion_service.{repository_function}",
        insert_mock,
    )

    actual = service.ingest_document(
        "test.pdf"
    )

    assert actual.status == ExtractionStatus.SUCCESS

    insert_mock.assert_called_once()

    args = insert_mock.call_args.args

    assert isinstance(
        args[0],
        sqlite3.Connection,
    )

    assert args[1] is document


@pytest.mark.parametrize(
    "should_fail",
    [False, True],
)
def test_ingestion_transaction(
    service,
    db_path,
    monkeypatch,
    should_fail,
):

    document = Invoice.model_construct()

    result = make_extraction_result(
        document=document
    )

    monkeypatch.setattr(
        "app.services.ingestion_service.process_document",
        Mock(return_value=result),
    )

    def fake_insert(conn, invoice):

        conn.execute(
            """
            INSERT INTO suppliers (
                supplier_id,
                supplier_name
            )
            VALUES (?, ?)
            """,
            (
                "SUP-TEST",
                "Test Supplier",
            ),
        )

        if should_fail:

            raise sqlite3.IntegrityError(
                "Simulated insertion failure"
            )

    monkeypatch.setattr(
        "app.services.ingestion_service.insert_invoice",
        fake_insert,
    )

    if should_fail:

        with pytest.raises(sqlite3.IntegrityError):

            service.ingest_document("test.pdf")

    else:

        service.ingest_document("test.pdf")

    conn = get_connection(db_path)

    try:

        count = conn.execute(
            """
            SELECT COUNT(*)
            FROM suppliers
            WHERE supplier_id = ?
            """,
            ("SUP-TEST",),
        ).fetchone()[0]

    finally:

        conn.close()

    assert count == (
        0 if should_fail else 1
    )

@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("Unexpected extraction failure"),
        sqlite3.OperationalError("Simulated database failure"),
    ],
)
def test_unexpected_ingestion_failure(
    service,
    db_path,
    tmp_path,
    monkeypatch,
    error,
):

    path = tmp_path / "invoice.pdf"
    path.write_bytes(b"Test invoice content")

    monkeypatch.setattr(
        "app.services.ingestion_service.process_document",
        Mock(side_effect=error),
    )

    result = service.ingest_and_persist(path)

    assert result.record.status == IngestionStatus.FAILED
    assert result.record.completed_at is not None
    assert str(error) in result.record.error_message

    stored = service.get_ingestion(
        result.record.ingestion_id
    )

    assert stored == result.record

    with closing(get_connection(db_path)) as conn:

        assert conn.execute(
            "SELECT COUNT(*) FROM invoices"
        ).fetchone()[0] == 0

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM document_ingestions
            WHERE status = 'PROCESSING'
            """
        ).fetchone()[0] == 0

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

def test_persistent_ingestion_without_document(
    service,
    tmp_path,
    monkeypatch,
):

    path = tmp_path / "invoice.pdf"
    path.write_bytes(b"Test invoice content")

    extraction = make_extraction_result()

    monkeypatch.setattr(
        "app.services.ingestion_service.process_document",
        Mock(return_value=extraction),
    )

    result = service.ingest_and_persist(path)

    assert result.record.status == IngestionStatus.FAILED

    assert result.record.completed_at is not None

    assert (
        "Successful extraction returned no document"
        in result.record.error_message
    )

    assert service.get_ingestion(
        result.record.ingestion_id
    ) == result.record

def test_snapshot_cleanup_after_failure(
    service,
    tmp_path,
    monkeypatch,
):

    path = tmp_path / "invoice.pdf"
    original_content = b"Original invoice content"

    path.write_bytes(original_content)

    snapshots = []

    def fail_extraction(snapshot_path):

        snapshots.append(snapshot_path)

        assert snapshot_path.exists()
        assert snapshot_path != path
        assert snapshot_path.read_bytes() == original_content

        raise RuntimeError("Simulated extraction failure")

    monkeypatch.setattr(
        "app.services.ingestion_service.process_document",
        fail_extraction,
    )

    result = service.ingest_and_persist(path)

    assert result.record.status == IngestionStatus.FAILED

    assert len(snapshots) == 1
    assert not snapshots[0].exists()
    assert not snapshots[0].parent.exists()

    assert path.exists()
    assert path.read_bytes() == original_content

def test_unsupported_document_identity(service):

    with pytest.raises(
        TypeError,
        match="Unsupported document type",
    ):
        service._get_entity_identity(object())


def test_unsupported_document_insertion(
    service,
    db_path,
):

    with closing(get_connection(db_path)) as conn:

        with pytest.raises(
            TypeError,
            match="Unsupported document type",
        ):
            service._insert_entity(conn, object())


def test_unsupported_entity_lookup(
    service,
    db_path,
):

    with closing(get_connection(db_path)) as conn:

        with pytest.raises(
            ValueError,
            match="Unsupported document type",
        ):
            service._get_existing_entity(
                conn,
                "UNKNOWN",
                "UNKNOWN-001",
            )

def test_different_document_types_not_equal(service):

    first = PurchaseOrder.model_construct()
    second = Invoice.model_construct()

    assert service._documents_equal(
        first,
        second,
    ) is False

from types import SimpleNamespace


@pytest.mark.parametrize(
    "document_type, entity_id",
    [
        (None, "INV-001"),
        ("INVOICE", None),
    ],
)
def test_duplicate_with_missing_metadata(
    service,
    db_path,
    monkeypatch,
    document_type,
    entity_id,
):

    previous = SimpleNamespace(
        document_type=document_type,
        entity_id=entity_id,
    )

    monkeypatch.setattr(
        "app.services.ingestion_service.get_successful_ingestion_by_hash",
        Mock(return_value=previous),
    )

    lookup = Mock()

    monkeypatch.setattr(
        service,
        "_get_existing_entity",
        lookup,
    )

    with closing(get_connection(db_path)) as conn:

        result = service._find_existing_file(
            conn,
            "a" * 64,
        )

    assert result is None

    lookup.assert_not_called()

def test_duplicate_with_missing_entity(
    service,
    db_path,
    monkeypatch,
):

    previous = SimpleNamespace(
        document_type="INVOICE",
        entity_id="INV-MISSING",
    )

    monkeypatch.setattr(
        "app.services.ingestion_service.get_successful_ingestion_by_hash",
        Mock(return_value=previous),
    )

    with closing(get_connection(db_path)) as conn:

        result = service._find_existing_file(
            conn,
            "a" * 64,
        )

    assert result is None

def test_empty_ingestion_history(service):

    assert service.list_ingestions() == []

    assert service.get_file_history(
        "a" * 64
    ) == []

    assert service.get_entity_history(
        "INVOICE",
        "INV-001",
    ) == []

def test_failed_ingestion_history(
    service,
    tmp_path,
    monkeypatch,
):

    path = tmp_path / "invoice.pdf"
    path.write_bytes(b"Test invoice content")

    extraction = make_extraction_result(
        status=ExtractionStatus.FAILED,
    )

    monkeypatch.setattr(
        "app.services.ingestion_service.process_document",
        Mock(return_value=extraction),
    )

    first = service.ingest_and_persist(path)
    second = service.ingest_and_persist(path)

    assert first.record.status == IngestionStatus.FAILED
    assert second.record.status == IngestionStatus.FAILED

    assert (
        first.record.ingestion_id
        != second.record.ingestion_id
    )

    records = service.list_ingestions(
        status=IngestionStatus.FAILED,
    )

    assert len(records) == 2

    history = service.get_file_history(
        first.record.file_hash,
    )

    assert len(history) == 2

    assert {
        record.ingestion_id
        for record in history
    } == {
        first.record.ingestion_id,
        second.record.ingestion_id,
    }

    page_one = service.get_file_history(
        first.record.file_hash,
        limit=1,
        offset=0,
    )

    page_two = service.get_file_history(
        first.record.file_hash,
        limit=1,
        offset=1,
    )

    assert len(page_one) == 1
    assert len(page_two) == 1

    assert (
        page_one[0].ingestion_id
        != page_two[0].ingestion_id
    )

    assert service.list_ingestions(
        status=IngestionStatus.INGESTED,
    ) == []

import hashlib


def test_original_document_metadata_preserved(
    service,
    tmp_path,
    monkeypatch,
):

    path = tmp_path / "original_invoice.pdf"
    content = b"Original invoice content"

    path.write_bytes(content)

    def extract_snapshot(snapshot_path):

        assert snapshot_path != path

        return InformationExtractionResult(
            file_name=snapshot_path.name,
            file_path=str(snapshot_path),
            status=ExtractionStatus.FAILED,
            stage=ExtractionStage.CLASSIFICATION,
            processing_time_seconds=0.1,
            extraction_method="native",
            confidence=0.95,
            error="Classification failed",
        )

    monkeypatch.setattr(
        "app.services.ingestion_service.process_document",
        extract_snapshot,
    )

    result = service.ingest_and_persist(path)

    record = result.record
    extraction = result.extraction_result

    assert record.status == IngestionStatus.FAILED

    assert record.file_name == path.name
    assert record.file_size_bytes == len(content)

    assert record.file_hash == (
        hashlib.sha256(content).hexdigest()
    )

    assert record.extraction_method == "native"

    assert record.extraction_confidence == pytest.approx(
        0.95
    )

    assert record.extraction_stage == (
        ExtractionStage.CLASSIFICATION.value
    )

    assert extraction.file_name == path.name
    assert extraction.file_path == str(path)

    assert service.get_ingestion(
        record.ingestion_id
    ) == record

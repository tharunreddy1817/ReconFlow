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
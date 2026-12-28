from pathlib import Path
from types import SimpleNamespace

import pytest

from app.schemas.invoice import Invoice
from app.schemas.purchase_order import PurchaseOrder
from app.schemas.goods_receipt import GoodsReceipt

from app.schemas.information_extraction import (
    ExtractionStatus,
    ExtractionStage
)

from app.information_extraction.pipeline import (
    process_document,
    process_documents
)

@pytest.mark.parametrize(
    "filename, expected_type, expected_model",
    [
        (
            "PO-00001.pdf",
            "PURCHASE_ORDER",
            PurchaseOrder
        ),
        (
            "GR-00001.pdf",
            "GOODS_RECEIPT",
            GoodsReceipt
        ),
        (
            "INV-00001.pdf",
            "INVOICE",
            Invoice
        )
    ]
)
def test_native_document_pipeline(
    filename,
    expected_type,
    expected_model,
    native_test_documents,
):

    result = process_document(
        native_test_documents / filename
    )

    assert result.status == ExtractionStatus.SUCCESS

    assert result.stage == ExtractionStage.COMPLETED

    assert result.document_type == expected_type

    assert isinstance(
        result.document,
        expected_model
    )

    assert result.document is not None

    assert len(result.document.items) == 2

    assert result.extraction_method == "native"

    assert result.error is None


def test_missing_file(tmp_path):

    result = process_document(
        tmp_path / "missing.pdf"
    )

    assert result.status == ExtractionStatus.FAILED

    assert result.stage == (
        ExtractionStage.DOCUMENT_PROCESSING
    )

    assert result.document is None

    assert result.error is not None


def test_unsupported_file(tmp_path):

    path = tmp_path / "document.txt"

    path.write_text("Unsupported document")

    result = process_document(path)

    assert result.status == ExtractionStatus.FAILED

    assert result.stage == (
        ExtractionStage.DOCUMENT_PROCESSING
    )


def test_empty_file(tmp_path):

    path = tmp_path / "empty.pdf"

    path.touch()

    result = process_document(path)

    assert result.status == ExtractionStatus.FAILED


def test_processing_metadata(native_test_documents):

    result = process_document(
        native_test_documents / "INV-00001.pdf"
    )

    assert result.status == ExtractionStatus.SUCCESS

    assert result.file_name == "INV-00001.pdf"

    assert result.page_count is not None
    assert result.page_count >= 1

    assert result.processing_time_seconds >= 0


def test_batch_processing(native_test_documents):

    paths: list[str | Path] = [
        native_test_documents / "PO-00001.pdf",
        native_test_documents / "GR-00001.pdf",
        native_test_documents / "INV-00001.pdf"
    ]

    results = process_documents(paths)

    assert len(results) == 3

    assert all(
        result.status == ExtractionStatus.SUCCESS
        for result in results
    )


def test_batch_failure_isolation(tmp_path, native_test_documents):

    paths: list[str | Path] = [
        native_test_documents / "PO-00001.pdf",
        tmp_path / "missing.pdf",
        native_test_documents / "INV-00001.pdf"
    ]

    results = process_documents(paths)

    assert len(results) == 3

    assert results[0].status == ExtractionStatus.SUCCESS

    assert results[1].status == ExtractionStatus.FAILED

    assert results[2].status == ExtractionStatus.SUCCESS


def test_result_serialization(native_test_documents):

    result = process_document(
        native_test_documents / "INV-00001.pdf"
    )

    data = result.model_dump(mode="json")

    assert data["status"] == "SUCCESS"

    assert data["document"]["invoice_id"] == "INV-00001"


@pytest.mark.parametrize(
    "text, expected_stage",
    [
        (
            "Unrelated document",
            ExtractionStage.CLASSIFICATION
        ),
        (
            "SUPPLIER INVOICE\nInvoice ID: INV-001",
            ExtractionStage.HEADER_EXTRACTION
        ),
        (
            """
SUPPLIER INVOICE
Invoice ID: INV-001
Invoice Number: BILL-001
Purchase Order ID: PO-001
Supplier ID: SUP-001
Invoice Date: 2026-06-18
Currency: USD
Total Amount: USD 100.00
""",
            ExtractionStage.LINE_ITEM_EXTRACTION
        )
    ]
)
def test_pipeline_failure_stages(
    monkeypatch,
    text,
    expected_stage
):

    def mock_extract_document(path):

        return SimpleNamespace(
            full_text=text,
            extraction_method="native",
            confidence=None,
            page_count=1
        )

    monkeypatch.setattr(
        "app.information_extraction.pipeline.extract_document",
        mock_extract_document
    )

    result = process_document("mock.pdf")

    assert result.status == ExtractionStatus.FAILED

    assert result.stage == expected_stage

    assert result.document is None


def test_conversion_failure(monkeypatch, native_test_documents):

    def mock_convert_document(*args, **kwargs):

        raise ValueError("Invalid transaction")

    monkeypatch.setattr(
        "app.information_extraction.pipeline.convert_document",
        mock_convert_document
    )

    result = process_document(
        native_test_documents / "INV-00001.pdf"
    )

    assert result.status == ExtractionStatus.FAILED

    assert result.stage == ExtractionStage.CONVERSION

@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("OCR initialization failed"),
        RuntimeError("OCR inference failed"),
        ValueError("Inconsistent OCR response"),
    ],
)
def test_pipeline_ocr_failure_propagation(
    tmp_path,
    monkeypatch,
    error,
):

    path = tmp_path / "scanned.png"

    def fail_extraction(*args, **kwargs):
        raise error

    monkeypatch.setattr(
        "app.information_extraction.pipeline.extract_document",
        fail_extraction,
    )

    result = process_document(path)

    assert result.status == ExtractionStatus.FAILED

    assert result.stage == ExtractionStage.DOCUMENT_PROCESSING

    assert result.document is None
    assert result.document_type is None
    assert result.extraction_method is None
    assert result.confidence is None
    assert result.page_count is None

    error_message = result.error
    assert error_message is not None
    assert type(error).__name__ in error_message
    assert str(error) in error_message

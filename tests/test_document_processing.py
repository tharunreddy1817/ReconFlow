import pytest
import pymupdf
import numpy as np

from PIL import Image

from app.schemas.extraction import TextRegion

from app.document_processing.pdf_extractor import (
    extract_native_pdf
)

from app.document_processing.ocr_extractor import (
    extract_ocr_page,
    extract_ocr_image,
    extract_ocr_pdf,
    validate_image
)

from app.document_processing.extractor import (
    extract_document,
    validate_document,
    determine_extraction_method,
    calculate_document_confidence
)

from app.schemas.extraction import PageExtraction

def create_test_pdf(path, texts):

    with pymupdf.open() as document:

        for text in texts:

            page = document.new_page()

            if text:
                page.insert_text((50, 50), text)

        document.save(path)


def test_native_pdf_extraction(tmp_path):

    path = tmp_path / "invoice.pdf"

    text = (
        "Supplier Invoice INV-001 "
        "Purchase Order PO-001 Total USD 500"
    )

    create_test_pdf(path, [text])

    result = extract_native_pdf(path)

    assert result.page_count == 1
    assert "INV-001" in result.full_text
    assert result.extraction_method == "native"
    assert result.needs_ocr is False


def test_empty_page_needs_ocr(tmp_path):

    path = tmp_path / "empty_page.pdf"

    create_test_pdf(path, [""])

    result = extract_native_pdf(path)

    assert result.full_text == ""
    assert result.needs_ocr is True
    assert result.extraction_method == "none"


def test_multiple_pages(tmp_path):

    path = tmp_path / "multipage.pdf"

    create_test_pdf(path, [
        "Purchase Order PO-001 Supplier Information",
        "Product Details Quantity and Unit Price"
    ])

    result = extract_native_pdf(path)

    assert result.page_count == 2
    assert len(result.pages) == 2
    assert result.pages[0].page_number == 1
    assert result.pages[1].page_number == 2
    assert "Purchase Order" in result.full_text
    assert "Product Details" in result.full_text


def test_mixed_pdf(tmp_path):

    path = tmp_path / "mixed.pdf"

    create_test_pdf(path, [
        "Supplier Invoice with Product Information",
        ""
    ])

    result = extract_native_pdf(path)

    assert result.needs_ocr is True
    assert result.pages[0].needs_ocr is False
    assert result.pages[1].needs_ocr is True


def test_missing_file(tmp_path):

    with pytest.raises(FileNotFoundError):

        extract_native_pdf(
            tmp_path / "missing.pdf"
        )


def test_unsupported_format(tmp_path):

    path = tmp_path / "document.txt"

    path.write_text("Sample text")

    with pytest.raises(ValueError):

        extract_native_pdf(path)


def test_corrupted_pdf(tmp_path):

    path = tmp_path / "corrupted.pdf"

    path.write_bytes(b"This is not a valid PDF")

    with pytest.raises(ValueError):

        extract_native_pdf(path)


def test_empty_file(tmp_path):

    path = tmp_path / "empty.pdf"

    path.touch()

    with pytest.raises(ValueError):

        extract_native_pdf(path)

@pytest.fixture
def mock_ocr(monkeypatch):

    def fake_extract(image):

        return [
            TextRegion(
                text="SUPPLIER INVOICE",
                confidence=0.99,
                bounding_box=[
                    [0, 0],
                    [100, 0],
                    [100, 20],
                    [0, 20]
                ]
            ),
            TextRegion(
                text="Invoice ID: INV-001",
                confidence=0.95,
                bounding_box=[
                    [0, 30],
                    [100, 30],
                    [100, 50],
                    [0, 50]
                ]
            )
        ]

    monkeypatch.setattr(
        "app.document_processing.ocr_extractor.extract_text_regions",
        fake_extract
    )


def test_ocr_page(mock_ocr):

    image = np.zeros(
        (100, 100, 3),
        dtype=np.uint8
    )

    result = extract_ocr_page(image, 1)

    assert result.extraction_method == "ocr"
    assert "INV-001" in result.text
    assert len(result.text_regions) == 2
    assert result.confidence == pytest.approx(0.97)


def test_ocr_image(tmp_path, mock_ocr):

    path = tmp_path / "invoice.png"

    Image.new(
        "RGB",
        (200, 200),
        "white"
    ).save(path)

    result = extract_ocr_image(path)

    assert result.page_count == 1
    assert result.extraction_method == "ocr"
    assert "INV-001" in result.full_text


def test_ocr_pdf(tmp_path, mock_ocr):

    path = tmp_path / "scanned.pdf"

    create_test_pdf(path, ["", ""])

    result = extract_ocr_pdf(path)

    assert result.page_count == 2
    assert result.extraction_method == "ocr"
    assert len(result.pages) == 2


def test_ocr_empty_result(monkeypatch):

    monkeypatch.setattr(
        "app.document_processing.ocr_extractor.extract_text_regions",
        lambda image: []
    )

    image = np.zeros(
        (100, 100, 3),
        dtype=np.uint8
    )

    result = extract_ocr_page(image, 1)

    assert result.text == ""
    assert result.confidence is None
    assert result.extraction_method == "none"


def test_missing_image(tmp_path):

    with pytest.raises(FileNotFoundError):

        validate_image(
            tmp_path / "missing.png"
        )


def test_invalid_image_format(tmp_path):

    path = tmp_path / "invoice.txt"

    path.write_text("Invalid image")

    with pytest.raises(ValueError):

        validate_image(path)


def test_corrupted_image(tmp_path):

    path = tmp_path / "invoice.png"

    path.write_bytes(b"Invalid image data")

    with pytest.raises(ValueError):

        extract_ocr_image(path)

def test_auto_native_pdf(tmp_path, monkeypatch):

    path = tmp_path / "native.pdf"

    create_test_pdf(
        path,
        ["This is a native invoice with sufficient text."]
    )

    def unexpected_ocr(*args, **kwargs):
        pytest.fail("OCR should not be called")

    monkeypatch.setattr(
        "app.document_processing.extractor.extract_ocr_page",
        unexpected_ocr
    )

    result = extract_document(path)

    assert result.extraction_method == "native"
    assert result.confidence is None
    assert result.needs_ocr is False
    assert result.page_count == 1

def test_auto_scanned_pdf(tmp_path, mock_ocr):

    path = tmp_path / "scanned.pdf"

    create_test_pdf(path, [""])

    result = extract_document(path)

    assert result.extraction_method == "ocr"
    assert "INV-001" in result.full_text
    assert result.confidence == pytest.approx(0.97)
    assert result.needs_ocr is False

def test_auto_image(tmp_path, mock_ocr):

    path = tmp_path / "invoice.png"

    Image.new(
        "RGB",
        (100, 100),
        "white"
    ).save(path)

    result = extract_document(path)

    assert result.extraction_method == "ocr"
    assert result.page_count == 1
    assert "INV-001" in result.full_text

def test_auto_mixed_pdf(tmp_path, mock_ocr):

    path = tmp_path / "mixed.pdf"

    create_test_pdf(
        path,
        [
            "This is a native invoice with sufficient text.",
            ""
        ]
    )

    result = extract_document(path)

    assert result.extraction_method == "mixed"
    assert result.page_count == 2

    assert result.pages[0].extraction_method == "native"
    assert result.pages[1].extraction_method == "ocr"

    assert result.confidence == pytest.approx(0.97)

def test_auto_ocr_fallback(tmp_path, monkeypatch):

    path = tmp_path / "fallback.pdf"

    create_test_pdf(path, ["Short text"])

    monkeypatch.setattr(
        "app.document_processing.ocr_extractor.extract_text_regions",
        lambda image: []
    )

    result = extract_document(path)

    assert result.full_text == "Short text"
    assert result.extraction_method == "native"
    assert result.confidence is None

def test_auto_empty_extraction(tmp_path, monkeypatch):

    path = tmp_path / "blank.pdf"

    create_test_pdf(path, [""])

    monkeypatch.setattr(
        "app.document_processing.ocr_extractor.extract_text_regions",
        lambda image: []
    )

    result = extract_document(path)

    assert result.full_text == ""
    assert result.extraction_method == "none"
    assert result.confidence is None

def test_auto_unsupported_format(tmp_path):

    path = tmp_path / "document.txt"

    path.write_text("Invalid document format")

    with pytest.raises(ValueError):
        extract_document(path)

def test_auto_missing_document(tmp_path):

    path = tmp_path / "missing.pdf"

    with pytest.raises(FileNotFoundError):
        extract_document(path)

def test_auto_empty_document(tmp_path):

    path = tmp_path / "empty.pdf"

    path.touch()

    with pytest.raises(ValueError):
        extract_document(path)




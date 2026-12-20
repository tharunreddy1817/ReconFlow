from datetime import date

import pytest

from pydantic import ValidationError

from app.schemas.purchase_order import PurchaseOrder
from app.schemas.goods_receipt import GoodsReceipt
from app.schemas.invoice import Invoice

from app.information_extraction.classifier import (
    DocumentType
)

from app.information_extraction.converter import (
    convert_document,
    generate_item_id
)


@pytest.fixture
def po_header():

    return {
        "po_id": "PO-00001",
        "supplier_id": "SUP-013",
        "order_date": date(2026, 6, 4),
        "currency": "USD",
        "total_amount_cents": 48828
    }


@pytest.fixture
def po_items():

    return [{
        "product_id": "PRD-079",
        "description": "Vertex Network Adapter",
        "quantity_ordered": 26,
        "unit_of_measure": "EA",
        "unit_price_cents": 1878,
        "line_total_cents": 48828
    }]


@pytest.fixture
def receipt_header():

    return {
        "receipt_id": "GR-00001",
        "po_id": "PO-00001",
        "receipt_date": date(2026, 6, 18)
    }


@pytest.fixture
def receipt_items():

    return [{
        "product_id": "PRD-079",
        "description": "Vertex Network Adapter",
        "quantity_received": 26,
        "unit_of_measure": "EA"
    }]


@pytest.fixture
def invoice_header():

    return {
        "invoice_id": "INV-00001",
        "invoice_number": "BILL-00001",
        "po_id": "PO-00001",
        "supplier_id": "SUP-013",
        "invoice_date": date(2026, 6, 18),
        "currency": "USD",
        "total_amount_cents": 48828
    }


@pytest.fixture
def invoice_items():

    return [{
        "product_id": "PRD-079",
        "description": "Vertex NIC",
        "quantity_billed": 26,
        "unit_of_measure": "EA",
        "unit_price_cents": 1878,
        "line_total_cents": 48828
    }]


def test_generate_item_id():

    assert generate_item_id(
        "INV-00001", 1
    ) == "INV-00001-EXT-001"


def test_convert_purchase_order(po_header, po_items):

    result = convert_document(
        DocumentType.PURCHASE_ORDER,
        po_header,
        po_items
    )

    assert isinstance(result, PurchaseOrder)
    assert result.po_id == "PO-00001"
    assert len(result.items) == 1

    assert result.items[0].po_item_id == (
        "PO-00001-EXT-001"
    )


def test_convert_goods_receipt(
    receipt_header,
    receipt_items
):

    result = convert_document(
        DocumentType.GOODS_RECEIPT,
        receipt_header,
        receipt_items
    )

    assert isinstance(result, GoodsReceipt)

    assert result.items[0].receipt_item_id == (
        "GR-00001-EXT-001"
    )


def test_convert_invoice(
    invoice_header,
    invoice_items
):

    result = convert_document(
        DocumentType.INVOICE,
        invoice_header,
        invoice_items
    )

    assert isinstance(result, Invoice)

    assert result.items[0].invoice_item_id == (
        "INV-00001-EXT-001"
    )


def test_missing_invoice_product_id(
    invoice_header,
    invoice_items
):

    invoice_items[0]["product_id"] = None

    result = convert_document(
        DocumentType.INVOICE,
        invoice_header,
        invoice_items
    )

    assert result.items[0].product_id is None


def test_missing_po_product_id(po_header, po_items):

    po_items[0]["product_id"] = None

    with pytest.raises(ValidationError):

        convert_document(
            DocumentType.PURCHASE_ORDER,
            po_header,
            po_items
        )


def test_invalid_quantity(
    invoice_header,
    invoice_items
):

    invoice_items[0]["quantity_billed"] = -5

    with pytest.raises(ValidationError):

        convert_document(
            DocumentType.INVOICE,
            invoice_header,
            invoice_items
        )


def test_empty_items(invoice_header):

    with pytest.raises(ValidationError):

        convert_document(
            DocumentType.INVOICE,
            invoice_header,
            []
        )


def test_invalid_currency(
    invoice_header,
    invoice_items
):

    invoice_header["currency"] = "EUR"

    with pytest.raises(ValidationError):

        convert_document(
            DocumentType.INVOICE,
            invoice_header,
            invoice_items
        )


def test_unique_item_ids(
    invoice_header,
    invoice_items
):

    invoice_items.append(invoice_items[0].copy())

    result = convert_document(
        DocumentType.INVOICE,
        invoice_header,
        invoice_items
    )

    assert isinstance(result, Invoice)
    assert result.items[0].invoice_item_id != (
        result.items[1].invoice_item_id
    )


def test_deterministic_item_ids(
    invoice_header,
    invoice_items
):

    first = convert_document(
        DocumentType.INVOICE,
        invoice_header,
        invoice_items
    )

    second = convert_document(
        DocumentType.INVOICE,
        invoice_header,
        invoice_items
    )

    assert first == second


def test_original_dictionary_unchanged(
    invoice_header,
    invoice_items
):

    convert_document(
        DocumentType.INVOICE,
        invoice_header,
        invoice_items
    )

    assert "invoice_item_id" not in invoice_items[0]
    assert "items" not in invoice_header


def test_preserve_financial_discrepancy(
    invoice_header,
    invoice_items
):

    invoice_items[0]["line_total_cents"] = 50000

    result = convert_document(
        DocumentType.INVOICE,
        invoice_header,
        invoice_items
    )

    assert isinstance(result, Invoice)
    assert result.items[0].line_total_cents == 50000


def test_unknown_document_type():

    with pytest.raises(ValueError):

        convert_document(
            DocumentType.UNKNOWN,
            {},
            []
        )
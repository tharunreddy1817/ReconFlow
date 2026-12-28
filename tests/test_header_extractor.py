from datetime import date

import pytest

from app.information_extraction.classifier import (
    DocumentType
)

from app.information_extraction.header_extractor import (
    extract_field,
    extract_header,
    parse_money_to_cents
)


def test_purchase_order_header():

    text = """
    PURCHASE ORDER
    Purchase Order ID: PO-001
    Supplier ID: SUP-001
    Supplier: ABC Supplies
    Order Date: 2026-12-19
    Currency: USD
    Total Amount: USD 1,250.50
    """

    result = extract_header(
        text,
        DocumentType.PURCHASE_ORDER
    )

    assert result == {
        "po_id": "PO-001",
        "supplier_id": "SUP-001",
        "order_date": date(2026, 12, 19),
        "currency": "USD",
        "total_amount_cents": 125050
    }


def test_goods_receipt_header():

    text = """
    GOODS RECEIPT NOTE
    Receipt ID: GR-001
    Purchase Order ID: PO-001
    Receipt Date: 2026-12-19
    """

    result = extract_header(
        text,
        DocumentType.GOODS_RECEIPT
    )

    assert result == {
        "receipt_id": "GR-001",
        "po_id": "PO-001",
        "receipt_date": date(2026, 12, 19)
    }


def test_invoice_header():

    text = """
    SUPPLIER INVOICE
    Invoice ID: INV-001
    Invoice Number: 10001
    Purchase Order ID: PO-001
    Supplier ID: SUP-001
    Supplier: ABC Supplies
    Invoice Date: 2026-12-19
    Currency: USD
    Total Amount: USD 2,450.75
    """

    result = extract_header(
        text,
        DocumentType.INVOICE
    )

    assert result == {
        "invoice_id": "INV-001",
        "invoice_number": "10001",
        "po_id": "PO-001",
        "supplier_id": "SUP-001",
        "invoice_date": date(2026, 12, 19),
        "currency": "USD",
        "total_amount_cents": 245075
    }


@pytest.mark.parametrize(
    "value, expected",
    [
        ("USD 1,250.50", 125050),
        ("$99.99", 9999),
        ("100.00", 10000),
        ("0.00", 0),
        ("0.01", 1),
        ("USD 100,000.25", 10000025)
    ]
)
def test_money_conversion(value, expected):

    assert parse_money_to_cents(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "invalid",
        "12.345",
        "-100.00",
        "EUR 100.00"
    ]
)
def test_invalid_money(value):

    with pytest.raises(ValueError):
        parse_money_to_cents(value)


def test_missing_fields():

    text = """
    SUPPLIER INVOICE
    Invoice ID: INV-001
    """

    with pytest.raises(
        ValueError,
        match="Missing required header fields"
    ):
        extract_header(
            text,
            DocumentType.INVOICE
        )


def test_unknown_document():

    with pytest.raises(ValueError):
        extract_header(
            "Unknown document",
            DocumentType.UNKNOWN
        )


def test_conflicting_fields():

    text = """
    Invoice ID: INV-001
    Invoice ID: INV-002
    """

    with pytest.raises(
        ValueError,
        match="Conflicting values"
    ):
        extract_field(text, "Invoice ID")


def test_invalid_date():

    text = """
    Receipt ID: GR-001
    Purchase Order ID: PO-001
    Receipt Date: 2026-15-19
    """

    with pytest.raises(ValueError):
        extract_header(
            text,
            DocumentType.GOODS_RECEIPT
        )

@pytest.mark.parametrize(
    "currency",
    ["EUR", "GBP", "INR", "CAD"],
)
def test_unsupported_currency(currency):

    text = f"""
    PURCHASE ORDER
    Purchase Order ID: PO-001
    Supplier ID: SUP-001
    Order Date: 2026-12-19
    Currency: {currency}
    Total Amount: 100.00
    """

    with pytest.raises(
        ValueError,
        match="Unsupported currency",
    ):
        extract_header(
            text,
            DocumentType.PURCHASE_ORDER,
        )

def test_currency_normalization():

    text = """
    PURCHASE ORDER
    Purchase Order ID: PO-001
    Supplier ID: SUP-001
    Order Date: 2026-12-19
    Currency: usd
    Total Amount: 100.00
    """

    result = extract_header(
        text,
        DocumentType.PURCHASE_ORDER,
    )

    assert result["currency"] == "USD"

def test_identical_repeated_header_fields():

    text = """
    Invoice ID: INV-001
    Invoice ID: INV-001
    Invoice ID: INV-001
    """

    assert extract_field(
        text,
        "Invoice ID",
    ) == "INV-001"

@pytest.mark.parametrize(
    "text",
    [
        "",
        "Invoice ID:",
        "Invoice ID:   ",
        "Supplier ID: SUP-001",
    ],
)
def test_missing_or_blank_field(text):

    assert extract_field(
        text,
        "Invoice ID",
    ) is None

from decimal import InvalidOperation


def test_money_decimal_conversion_failure(monkeypatch):

    def fail_decimal(*args, **kwargs):

        raise InvalidOperation("Decimal conversion failed")

    monkeypatch.setattr(
        "app.information_extraction.header_extractor.Decimal",
        fail_decimal,
    )

    with pytest.raises(
        ValueError,
        match="Invalid monetary value",
    ) as exc_info:

        parse_money_to_cents("100.00")

    assert isinstance(
        exc_info.value.__cause__,
        InvalidOperation,
    )

@pytest.mark.parametrize(
    "value",
    [
        "1,00.00",
        "12,34.56",
        "100",
        "100.0",
        "100.000",
        "NaN",
        "Infinity",
        "1e3",
        "$-100.00",
    ],
)
def test_malformed_monetary_values(value):

    with pytest.raises(
        ValueError,
        match="Invalid monetary value",
    ):
        parse_money_to_cents(value)

@pytest.mark.parametrize(
    "value,valid",
    [
        ("2024-02-29", True),
        ("2026-02-29", False),
        ("2026-04-31", False),
    ],
)
def test_header_date_boundaries(value, valid):

    text = f"""
    GOODS RECEIPT NOTE
    Receipt ID: GR-001
    Purchase Order ID: PO-001
    Receipt Date: {value}
    """

    if valid:

        result = extract_header(
            text,
            DocumentType.GOODS_RECEIPT,
        )

        assert result["receipt_date"] == date.fromisoformat(value)

    else:

        with pytest.raises(ValueError):

            extract_header(
                text,
                DocumentType.GOODS_RECEIPT,
            )

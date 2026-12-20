import pytest

from app.information_extraction.classifier import (
    DocumentType
)

from app.information_extraction.line_item_extractor import (
    extract_line_items,
    parse_line_item
)


def test_purchase_order_item():

    row = "PRD-079 Vertex Network Adapter 26 EA 18.78 488.28"

    result = parse_line_item(
        row,
        DocumentType.PURCHASE_ORDER
    )

    assert result == {
        "product_id": "PRD-079",
        "description": "Vertex Network Adapter",
        "quantity_ordered": 26,
        "unit_of_measure": "EA",
        "unit_price_cents": 1878,
        "line_total_cents": 48828
    }


def test_invoice_item():

    row = "PRD-073 Atlas Stapler 36 EA 37.98 1,367.28"

    result = parse_line_item(
        row,
        DocumentType.INVOICE
    )

    assert result == {
        "product_id": "PRD-073",
        "description": "Atlas Stapler",
        "quantity_billed": 36,
        "unit_of_measure": "EA",
        "unit_price_cents": 3798,
        "line_total_cents": 136728
    }


def test_goods_receipt_item():

    row = "PRD-079 Vertex Network Adapter 26 EA"

    result = parse_line_item(
        row,
        DocumentType.GOODS_RECEIPT
    )

    assert result == {
        "product_id": "PRD-079",
        "description": "Vertex Network Adapter",
        "quantity_received": 26,
        "unit_of_measure": "EA"
    }


def test_missing_invoice_product_id():

    result = parse_line_item(
        "Vertex NIC 26 EA 18.78 488.28",
        DocumentType.INVOICE
    )

    assert result["product_id"] is None
    assert result["description"] == "Vertex NIC"


def test_missing_receipt_product_id():

    result = parse_line_item(
        "Vertex NIC 26 EA",
        DocumentType.GOODS_RECEIPT
    )

    assert result["product_id"] is None


def test_missing_po_product_id():

    with pytest.raises(ValueError):

        parse_line_item(
            "Vertex NIC 26 EA 18.78 488.28",
            DocumentType.PURCHASE_ORDER
        )


def test_zero_received_quantity():

    result = parse_line_item(
        "PRD-079 Vertex NIC 0 EA",
        DocumentType.GOODS_RECEIPT
    )

    assert result["quantity_received"] == 0


def test_zero_invoice_quantity():

    with pytest.raises(ValueError):

        parse_line_item(
            "PRD-079 Vertex NIC 0 EA 18.78 0.00",
            DocumentType.INVOICE
        )


def test_preserve_incorrect_line_total():

    result = parse_line_item(
        "PRD-079 Vertex NIC 10 EA 20.00 250.00",
        DocumentType.INVOICE
    )

    assert result["line_total_cents"] == 25000


def test_invalid_row():

    with pytest.raises(ValueError):

        parse_line_item(
            "Invalid product row",
            DocumentType.INVOICE
        )


def test_multiple_invoice_items():

    text = """
    SUPPLIER INVOICE

    Invoice ID: INV-00001

    Product ID Description Qty UOM Unit Price Amount
    PRD-079 Vertex NIC 26 EA 18.78 488.28
    PRD-073 Atlas Stapler 36 EA 37.98 1,367.28

    Total Amount: USD 1,855.56
    """

    items = extract_line_items(
        text,
        DocumentType.INVOICE
    )

    assert len(items) == 2
    assert items[0]["product_id"] == "PRD-079"
    assert items[1]["line_total_cents"] == 136728


def test_missing_table_header():

    with pytest.raises(
        ValueError,
        match="table header not found"
    ):

        extract_line_items(
            "SUPPLIER INVOICE",
            DocumentType.INVOICE
        )


def test_empty_table():

    text = """
    Product ID Description Qty UOM Unit Price Amount
    Total Amount: USD 0.00
    """

    with pytest.raises(
        ValueError,
        match="No line-item rows found"
    ):

        extract_line_items(
            text,
            DocumentType.INVOICE
        )


def test_repeated_table_header():

    text = """
    Product ID Description Qty UOM Unit Price Amount
    PRD-079 Vertex NIC 26 EA 18.78 488.28

    Product ID Description Qty UOM Unit Price Amount
    PRD-073 Atlas Stapler 36 EA 37.98 1,367.28

    Total Amount: USD 1,855.56
    """

    items = extract_line_items(
        text,
        DocumentType.INVOICE
    )

    assert len(items) == 2


def test_unknown_document_type():

    with pytest.raises(ValueError):

        extract_line_items(
            "Unknown document",
            DocumentType.UNKNOWN
        )

def test_wrapped_native_description():

    text = """
Product ID Description Qty UOM Unit Price Amount
    PRD-003    VERTEX CONFERENCE    23    EA    775.12    17,827.76
               TABLE

Total Amount: USD 17,827.76
"""

    items = extract_line_items(
        text,
        DocumentType.INVOICE
    )

    assert len(items) == 1

    assert items[0]["description"] == (
        "VERTEX CONFERENCE TABLE"
    )

    assert items[0]["line_total_cents"] == 1782776


def test_ocr_purchase_order():

    text = """
PURCHASE ORDER
Description
Qty
Product ID
UOM
Unit Price
Amount
PRD-030
Vertex Cabinet
1
EA
250.32
250.32
PRD-047
Nova Router
46
EA
61.13
2,811.98
Total Amount: USD 3,062.30
"""

    items = extract_line_items(
        text,
        DocumentType.PURCHASE_ORDER
    )

    assert len(items) == 2
    assert items[0]["product_id"] == "PRD-030"
    assert items[1]["quantity_ordered"] == 46
    assert items[1]["line_total_cents"] == 281198


def test_ocr_goods_receipt():

    text = """
GOODS RECEIPT NOTE
Product ID
Description
Quantity Received
UOM
PRD-085
Atlas Bookshelf
9
EA
PRD-084
Nova Stapler
33
EA
"""

    items = extract_line_items(
        text,
        DocumentType.GOODS_RECEIPT
    )

    assert len(items) == 2
    assert items[0]["quantity_received"] == 9
    assert items[1]["description"] == "Nova Stapler"


def test_ocr_invoice_missing_product_id():

    text = """
SUPPLIER INVOICE
Product ID
Description
Qty
UOM
Unit Price
Amount
Vertex Cabinet
1
EA
250.32
250.32
Total Amount: USD 250.32
"""

    items = extract_line_items(
        text,
        DocumentType.INVOICE
    )

    assert len(items) == 1
    assert items[0]["product_id"] is None


def test_ocr_wrapped_description():

    text = """
Product ID
Description
Qty
UOM
Unit Price
Amount
PRD-003
VERTEX CONFERENCE
TABLE
23
EA
775.12
17,827.76
Total Amount: USD 17,827.76
"""

    items = extract_line_items(
        text,
        DocumentType.INVOICE
    )

    assert len(items) == 1

    assert items[0]["description"] == (
        "VERTEX CONFERENCE TABLE"
    )


def test_incomplete_ocr_row():

    text = """
Product ID
Description
Qty
UOM
Unit Price
Amount
PRD-030
Vertex Cabinet
1
EA
250.32
"""

    with pytest.raises(ValueError):

        extract_line_items(
            text,
            DocumentType.INVOICE
        )
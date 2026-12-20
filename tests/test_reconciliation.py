import pytest

from datetime import date
from pathlib import Path

from app.database.connection import get_connection

from app.database.repository import (
    insert_supplier,
    insert_product,
    insert_purchase_order,
    insert_goods_receipt,
    insert_invoice
)

from app.schemas.supplier import Supplier
from app.schemas.product import Product

from app.schemas.purchase_order import (
    PurchaseOrder,
    PurchaseOrderItem
)

from app.schemas.goods_receipt import (
    GoodsReceipt,
    GoodsReceiptItem
)

from app.schemas.invoice import (
    Invoice,
    InvoiceItem
)

from app.schemas.reconciliation import (
    ExceptionType,
    MatchingStatus,
    ReconciliationStatus,
    ReviewStatus
)

from app.reconciliation.matcher import (
    build_po_index,
    find_exact_match,
    match_invoice_items
)

from app.reconciliation.rules import (
    check_quantity_mismatch,
    check_price_mismatch
)

from app.reconciliation.calculations import (
    calculate_line_disputed_amount
)

from app.reconciliation.engine import (
    reconcile_invoice,
    reconcile_all_invoices
)

@pytest.fixture
def conn():

    connection = get_connection(Path(":memory:"))

    schema_path = (
        Path(__file__).resolve().parents[1]
        / "app"
        / "database"
        / "schema.sql"
    )

    connection.executescript(
        schema_path.read_text(encoding="utf-8")
    )

    yield connection

    connection.close()

@pytest.fixture
def transaction(conn):

    supplier = Supplier(
        supplier_id="SUP-TEST",
        supplier_name="Test Supplier"
    )

    product = Product(
        product_id="PROD-TEST",
        sku="SKU-TEST",
        product_name="Test Product",
        unit_price_cents=2500
    )

    po = PurchaseOrder(
        po_id="PO-TEST",
        supplier_id=supplier.supplier_id,
        order_date=date(2026, 1, 1),
        total_amount_cents=250000,
        items=[
            PurchaseOrderItem(
                po_item_id="PO-ITEM-TEST",
                product_id=product.product_id,
                description="Test Product",
                quantity_ordered=100,
                unit_price_cents=2500,
                line_total_cents=250000
            )
        ]
    )

    receipt = GoodsReceipt(
        receipt_id="GRN-TEST",
        po_id=po.po_id,
        receipt_date=date(2026, 1, 2),
        items=[
            GoodsReceiptItem(
                receipt_item_id="GRN-ITEM-TEST",
                product_id=product.product_id,
                description="Test Product",
                quantity_received=100
            )
        ]
    )

    invoice = Invoice(
        invoice_id="INV-TEST",
        invoice_number="BILL-TEST",
        po_id=po.po_id,
        supplier_id=supplier.supplier_id,
        invoice_date=date(2026, 1, 3),
        total_amount_cents=250000,
        items=[
            InvoiceItem(
                invoice_item_id="INV-ITEM-TEST",
                product_id=product.product_id,
                description="Test Product",
                quantity_billed=100,
                unit_price_cents=2500,
                line_total_cents=250000
            )
        ]
    )

    insert_supplier(conn, supplier)
    insert_product(conn, product)
    insert_purchase_order(conn, po)

    return {
        "supplier": supplier,
        "product": product,
        "po": po,
        "receipt": receipt,
        "invoice": invoice
    }

def make_invoice(
    invoice,
    quantity=100,
    price=2500,
    **updates
):

    item = invoice.items[0].model_copy(
        update={
            "quantity_billed": quantity,
            "unit_price_cents": price,
            "line_total_cents": quantity * price
        }
    )

    return invoice.model_copy(
        update={
            "items": [item],
            "total_amount_cents": quantity * price,
            **updates
        }
    )


def make_receipt(receipt, quantity):

    item = receipt.items[0].model_copy(
        update={
            "quantity_received": quantity
        }
    )

    return receipt.model_copy(
        update={"items": [item]}
    )


def exception_types(result):

    return {
        exception.exception_type
        for exception in result.exceptions
    }


def save_and_reconcile(conn, invoice, receipt=None):

    if receipt is not None:
        insert_goods_receipt(conn, receipt)

    insert_invoice(conn, invoice)

    conn.commit()

    return reconcile_invoice(
        conn,
        invoice.invoice_id
    )

def test_valid_transaction(conn, transaction):

    result = save_and_reconcile(
        conn,
        transaction["invoice"],
        transaction["receipt"]
    )

    assert result.status == ReconciliationStatus.MATCHED
    assert not result.exceptions
    assert not result.validation_issues
    assert result.total_disputed_amount_cents == 0
    assert result.review_status == ReviewStatus.PENDING

def test_quantity_mismatch(conn, transaction):

    receipt = make_receipt(
        transaction["receipt"], 80
    )

    result = save_and_reconcile(
        conn,
        transaction["invoice"],
        receipt
    )

    assert exception_types(result) == {
        ExceptionType.QUANTITY_MISMATCH
    }

    assert result.matched_items[0].supported_quantity == 80
    assert result.matched_items[0].unsupported_quantity == 20

    assert result.total_disputed_amount_cents == 50000

def test_price_mismatch(conn, transaction):

    invoice = make_invoice(
        transaction["invoice"],
        price=3000
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"]
    )

    assert exception_types(result) == {
        ExceptionType.PRICE_MISMATCH
    }

    assert result.total_disputed_amount_cents == 50000

def test_missing_receipt(conn, transaction):

    result = save_and_reconcile(
        conn,
        transaction["invoice"]
    )

    assert exception_types(result) == {
        ExceptionType.MISSING_RECEIPT
    }

    assert result.total_disputed_amount_cents == 250000

def test_duplicate_invoice(conn, transaction):

    original = transaction["invoice"]

    duplicate_item = original.items[0].model_copy(
        update={
            "invoice_item_id": "INV-ITEM-DUP"
        }
    )

    duplicate = original.model_copy(
        update={
            "invoice_id": "INV-TEST-DUP",
            "invoice_date": date(2026, 1, 4),
            "items": [duplicate_item]
        }
    )

    insert_goods_receipt(
        conn, transaction["receipt"]
    )

    insert_invoice(conn, original)
    insert_invoice(conn, duplicate)

    conn.commit()

    first = reconcile_invoice(
        conn, original.invoice_id
    )

    second = reconcile_invoice(
        conn, duplicate.invoice_id
    )

    assert ExceptionType.DUPLICATE_INVOICE in exception_types(first)

    assert ExceptionType.DUPLICATE_INVOICE in exception_types(second)

    assert first.total_disputed_amount_cents == 250000

    assert second.status == ReconciliationStatus.REVIEW_REQUIRED

    assert second.total_disputed_amount_cents is None

def test_unmatched_product(conn, transaction):

    other_product = Product(
        product_id="PROD-OTHER",
        sku="SKU-OTHER",
        product_name="Unauthorized Product",
        unit_price_cents=2500
    )

    insert_product(conn, other_product)

    invoice = transaction["invoice"]

    item = invoice.items[0].model_copy(
        update={
            "product_id": other_product.product_id
        }
    )

    invoice = invoice.model_copy(
        update={"items": [item]}
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"]
    )

    assert exception_types(result) == {
        ExceptionType.UNMATCHED_PRODUCT
    }

    assert result.total_disputed_amount_cents == 250000

def test_partial_delivery(conn, transaction):

    receipt = make_receipt(
        transaction["receipt"], 60
    )

    invoice = make_invoice(
        transaction["invoice"], quantity=60
    )

    result = save_and_reconcile(
        conn, invoice, receipt
    )

    assert result.status == ReconciliationStatus.MATCHED
    assert result.total_disputed_amount_cents == 0

def test_combined_mismatch(conn, transaction):

    receipt = make_receipt(
        transaction["receipt"], 80
    )

    invoice = make_invoice(
        transaction["invoice"], price=3000
    )

    result = save_and_reconcile(
        conn, invoice, receipt
    )

    assert exception_types(result) == {
        ExceptionType.QUANTITY_MISMATCH,
        ExceptionType.PRICE_MISMATCH
    }

    assert result.total_disputed_amount_cents == 100000

def test_underbilling(conn, transaction):

    invoice = make_invoice(
        transaction["invoice"], price=2000
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"]
    )

    assert exception_types(result) == {
        ExceptionType.PRICE_MISMATCH
    }

    assert result.exceptions[0].financial_difference_cents == -50000

    assert result.total_disputed_amount_cents == 0

def test_missing_product_id(conn, transaction):

    invoice = transaction["invoice"]

    item = invoice.items[0].model_copy(
        update={"product_id": None}
    )

    invoice = invoice.model_copy(
        update={"items": [item]}
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"]
    )

    assert ExceptionType.UNMATCHED_PRODUCT in exception_types(result)

    assert result.matched_items[0].matching_status == MatchingStatus.UNMATCHED

def test_invalid_invoice_total(conn, transaction):

    invoice = transaction["invoice"].model_copy(
        update={"total_amount_cents": 999999}
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"]
    )

    assert result.status == ReconciliationStatus.REVIEW_REQUIRED

    assert result.validation_issues

    assert result.total_disputed_amount_cents is None

def test_unit_mismatch(conn, transaction):

    invoice = transaction["invoice"]

    item = invoice.items[0].model_copy(
        update={"unit_of_measure": "BOX"}
    )

    invoice = invoice.model_copy(
        update={"items": [item]}
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"]
    )

    assert result.status == ReconciliationStatus.REVIEW_REQUIRED

    assert result.total_disputed_amount_cents is None

def test_invoice_not_found(conn):

    with pytest.raises(
        ValueError,
        match="Invoice not found"
    ):

        reconcile_invoice(
            conn, "NONEXISTENT-INVOICE"
        )

def test_ambiguous_product_match(transaction):

    po = transaction["po"]

    second_item = po.items[0].model_copy(
        update={
            "po_item_id": "PO-ITEM-SECOND"
        }
    )

    po = po.model_copy(
        update={
            "items": [
                po.items[0],
                second_item
            ]
        }
    )

    index = build_po_index(po)

    status, item = find_exact_match(
        transaction["product"].product_id,
        index
    )

    assert status == MatchingStatus.AMBIGUOUS
    assert item is None

def test_multiple_receipts(conn, transaction):

    first = make_receipt(
        transaction["receipt"], 60
    )

    second = make_receipt(
        transaction["receipt"], 40
    )

    second_item = second.items[0].model_copy(
        update={
            "receipt_item_id": "GRN-ITEM-SECOND"
        }
    )

    second = second.model_copy(
        update={
            "receipt_id": "GRN-SECOND",
            "items": [second_item]
        }
    )

    insert_goods_receipt(conn, first)
    insert_goods_receipt(conn, second)

    result = save_and_reconcile(
        conn,
        transaction["invoice"]
    )

    assert result.status == ReconciliationStatus.MATCHED

    assert result.matched_items[0].quantity_received == 100

def test_cumulative_overbilling(conn, transaction):

    first = make_invoice(
        transaction["invoice"], quantity=60
    )

    second = make_invoice(
        transaction["invoice"], quantity=50
    )

    second_item = second.items[0].model_copy(
        update={
            "invoice_item_id": "INV-ITEM-SECOND"
        }
    )

    second = second.model_copy(
        update={
            "invoice_id": "INV-SECOND",
            "invoice_number": "BILL-SECOND",
            "invoice_date": date(2026, 1, 4),
            "items": [second_item]
        }
    )

    insert_goods_receipt(
        conn, transaction["receipt"]
    )

    insert_invoice(conn, first)
    insert_invoice(conn, second)

    conn.commit()

    result = reconcile_invoice(
        conn, second.invoice_id
    )

    assert exception_types(result) == {
        ExceptionType.QUANTITY_MISMATCH
    }

    assert result.matched_items[0].quantity_previously_billed == 60

    assert result.matched_items[0].unsupported_quantity == 10

    assert result.total_disputed_amount_cents == 25000

def test_future_receipt(conn, transaction):

    receipt = transaction["receipt"].model_copy(
        update={
            "receipt_date": date(2026, 1, 10)
        }
    )

    result = save_and_reconcile(
        conn,
        transaction["invoice"],
        receipt
    )

    assert ExceptionType.MISSING_RECEIPT in exception_types(result)

def test_repeated_product_lines(conn, transaction):

    invoice = make_invoice(
        transaction["invoice"], quantity=60
    )

    second_item = invoice.items[0].model_copy(
        update={
            "invoice_item_id": "INV-ITEM-SECOND"
        }
    )

    invoice = invoice.model_copy(
        update={
            "items": [
                invoice.items[0],
                second_item
            ],
            "total_amount_cents": 300000
        }
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"]
    )

    assert ExceptionType.QUANTITY_MISMATCH in exception_types(result)

    unsupported = sum(
        item.unsupported_quantity or 0
        for item in result.matched_items
    )

    assert unsupported == 20

    assert result.total_disputed_amount_cents == 50000

@pytest.mark.parametrize(
    "received,previous,billed,expected",
    [
        (100, 0, 100, 0),
        (80, 0, 100, 20),
        (60, 0, 60, 0),
        (100, 60, 50, 10),
        (120, 0, 110, 10)
    ]
)
def test_quantity_calculation(
    transaction,
    received,
    previous,
    billed,
    expected
):

    invoice = make_invoice(
        transaction["invoice"],
        quantity=billed
    )

    item = match_invoice_items(
        invoice.items,
        transaction["po"]
    )[0]

    exception = check_quantity_mismatch(
        item,
        received,
        previous
    )

    assert item.unsupported_quantity == expected

    assert item.supported_quantity is not None
    assert item.unsupported_quantity is not None
    assert (
        item.supported_quantity
        + item.unsupported_quantity
        == billed
    )

    assert (exception is not None) == (expected > 0)

@pytest.mark.parametrize(
    "price,expected_difference",
    [
        (2500, 0),
        (3000, 50000),
        (2000, -50000)
    ]
)
def test_price_calculation(
    transaction,
    price,
    expected_difference
):

    invoice = make_invoice(
        transaction["invoice"],
        price=price
    )

    item = match_invoice_items(
        invoice.items,
        transaction["po"]
    )[0]

    exception = check_price_mismatch(item)

    if expected_difference == 0:

        assert exception is None

    else:

        assert exception is not None

        assert (
            exception.financial_difference_cents
            == expected_difference
        )

@pytest.mark.parametrize(
    "received,price,expected",
    [
        (100, 2500, 0),
        (80, 2500, 50000),
        (100, 3000, 50000),
        (80, 3000, 100000)
    ]
)
def test_financial_calculation(
    transaction,
    received,
    price,
    expected
):

    invoice = make_invoice(
        transaction["invoice"],
        price=price
    )

    item = match_invoice_items(
        invoice.items,
        transaction["po"]
    )[0]

    check_quantity_mismatch(
        item,
        received,
        0
    )

    assert calculate_line_disputed_amount(item) == expected

@pytest.mark.parametrize(
    "product_id",
    [None, "UNKNOWN-PRODUCT"]
)
def test_exact_matching_failure(
    transaction,
    product_id
):

    index = build_po_index(
        transaction["po"]
    )

    status, item = find_exact_match(
        product_id,
        index
    )

    assert status == MatchingStatus.UNMATCHED
    assert item is None


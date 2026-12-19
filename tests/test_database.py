import sqlite3
import pytest
from datetime import date
from pathlib import Path

from app.database.connection import (
    get_connection,
    SCHEMA_PATH
)

from app.database.repository import (
    insert_supplier,
    insert_product,
    insert_purchase_order,
    insert_goods_receipt,
    insert_invoice,
    get_supplier,
    get_product,
    get_purchase_order,
    get_goods_receipts_by_po,
    get_invoices_by_po,
    get_all_po_ids,
    get_transaction_bundle,
    get_purchase_order_summary,
    get_orders_without_receipts,
    get_duplicate_invoice_numbers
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
from app.schemas.invoice import Invoice, InvoiceItem

@pytest.fixture
def conn():
    connection = get_connection(Path(":memory:"))

    connection.executescript(
        SCHEMA_PATH.read_text(encoding="utf-8")
    )

    yield connection

    connection.close()

@pytest.fixture
def sample_supplier():
    return Supplier(
        supplier_id="SUP-001",
        supplier_name="Test Supplier"
    )


@pytest.fixture
def sample_product():
    return Product(
        product_id="PROD-001",
        sku="SKU-001",
        product_name="Laptop",
        unit_price_cents=50000
    )


@pytest.fixture
def sample_po():
    return PurchaseOrder(
        po_id="PO-001",
        supplier_id="SUP-001",
        order_date=date(2026, 12, 1),
        total_amount_cents=500000,
        items=[
            PurchaseOrderItem(
                po_item_id="POI-001",
                product_id="PROD-001",
                description="Laptop",
                quantity_ordered=10,
                unit_price_cents=50000,
                line_total_cents=500000
            )
        ]
    )


@pytest.fixture
def sample_receipt():
    return GoodsReceipt(
        receipt_id="GR-001",
        po_id="PO-001",
        receipt_date=date(2026, 12, 5),
        items=[
            GoodsReceiptItem(
                receipt_item_id="GRI-001",
                product_id="PROD-001",
                description="Laptop",
                quantity_received=10
            )
        ]
    )


@pytest.fixture
def sample_invoice():
    return Invoice(
        invoice_id="INV-001",
        invoice_number="BILL-001",
        po_id="PO-001",
        supplier_id="SUP-001",
        invoice_date=date(2026, 12, 6),
        total_amount_cents=500000,
        items=[
            InvoiceItem(
                invoice_item_id="INVI-001",
                product_id="PROD-001",
                description="Laptop",
                quantity_billed=10,
                unit_price_cents=50000,
                line_total_cents=500000
            )
        ]
    )

@pytest.fixture
def populated_conn(
    conn,
    sample_supplier,
    sample_product,
    sample_po,
    sample_receipt,
    sample_invoice
):
    with conn:
        insert_supplier(conn, sample_supplier)
        insert_product(conn, sample_product)
        insert_purchase_order(conn, sample_po)
        insert_goods_receipt(conn, sample_receipt)
        insert_invoice(conn, sample_invoice)

    return conn

def test_database_tables(conn):
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()

    tables = {row["name"] for row in rows}

    expected = {
        "suppliers",
        "products",
        "purchase_orders",
        "purchase_order_items",
        "goods_receipts",
        "goods_receipt_items",
        "invoices",
        "invoice_items"
    }

    assert expected.issubset(tables)

def test_foreign_keys_enabled(conn):
    result = conn.execute(
        "PRAGMA foreign_keys"
    ).fetchone()[0]

    assert result == 1

def test_supplier_insertion(conn, sample_supplier):
    insert_supplier(conn, sample_supplier)

    result = get_supplier(conn, "SUP-001")

    assert result == sample_supplier

def test_product_insertion(conn, sample_product):
    insert_product(conn, sample_product)

    result = get_product(conn, "PROD-001")

    assert result == sample_product

def test_purchase_order_retrieval(
    populated_conn, sample_po
):
    result = get_purchase_order(
        populated_conn, "PO-001"
    )

    assert result is not None
    assert result == sample_po
    assert len(result.items) == 1
    assert result.items[0].quantity_ordered == 10

def test_goods_receipt_retrieval(
    populated_conn, sample_receipt
):
    results = get_goods_receipts_by_po(
        populated_conn, "PO-001"
    )

    assert len(results) == 1
    assert results[0] == sample_receipt

def test_invoice_retrieval(
    populated_conn, sample_invoice
):
    results = get_invoices_by_po(
        populated_conn, "PO-001"
    )

    assert len(results) == 1
    assert results[0] == sample_invoice

def test_transaction_bundle(populated_conn):
    bundle = get_transaction_bundle(
        populated_conn, "PO-001"
    )

    assert bundle is not None
    assert bundle["purchase_order"].po_id == "PO-001"
    assert bundle["supplier"].supplier_id == "SUP-001"
    assert len(bundle["goods_receipts"]) == 1
    assert len(bundle["invoices"]) == 1

def test_get_all_po_ids(populated_conn):
    assert get_all_po_ids(populated_conn) == ["PO-001"]

def test_purchase_order_summary(populated_conn):
    results = get_purchase_order_summary(
        populated_conn
    )

    assert len(results) == 1
    assert results[0]["supplier_name"] == "Test Supplier"
    assert results[0]["total_amount_cents"] == 500000

def test_duplicate_primary_key(conn, sample_supplier):
    insert_supplier(conn, sample_supplier)

    with pytest.raises(sqlite3.IntegrityError):
        insert_supplier(conn, sample_supplier)

def test_invalid_foreign_key(conn, sample_po):
    with pytest.raises(sqlite3.IntegrityError):
        insert_purchase_order(conn, sample_po)

def test_negative_price(conn):
    with pytest.raises(sqlite3.IntegrityError):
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
            ("PROD-INVALID", "SKU-X", "Invalid", -100)
        )

def test_transaction_rollback(conn, sample_supplier):
    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            insert_supplier(conn, sample_supplier)
            insert_supplier(conn, sample_supplier)

    result = get_supplier(conn, "SUP-001")

    assert result is None

def test_missing_goods_receipt(
    conn,
    sample_supplier,
    sample_product,
    sample_po
):
    insert_supplier(conn, sample_supplier)
    insert_product(conn, sample_product)
    insert_purchase_order(conn, sample_po)

    results = get_orders_without_receipts(conn)

    assert "PO-001" in results
    assert get_goods_receipts_by_po(conn, "PO-001") == []

def test_duplicate_invoice_number(
    populated_conn, sample_invoice
):
    duplicate = sample_invoice.model_copy(
        deep=True,
        update={"invoice_id": "INV-002"}
    )

    duplicate.items[0].invoice_item_id = "INVI-002"

    insert_invoice(populated_conn, duplicate)

    results = get_duplicate_invoice_numbers(
        populated_conn
    )

    assert len(results) == 1
    assert results[0]["invoice_number"] == "BILL-001"
    assert results[0]["invoice_count"] == 2

def test_nullable_product_id(
    populated_conn, sample_invoice
):
    invoice = sample_invoice.model_copy(
        deep=True,
        update={
            "invoice_id": "INV-003",
            "invoice_number": "BILL-003"
        }
    )

    invoice.items[0].invoice_item_id = "INVI-003"
    invoice.items[0].product_id = None

    insert_invoice(populated_conn, invoice)

    results = get_invoices_by_po(
        populated_conn, "PO-001"
    )

    assert any(
        item.product_id is None
        for inv in results
        for item in inv.items
    )

def test_nonexistent_transaction(conn):
    assert get_transaction_bundle(conn, "INVALID") is None
    assert get_purchase_order(conn, "INVALID") is None
    assert get_supplier(conn, "INVALID") is None
    assert get_product(conn, "INVALID") is None
    assert get_invoices_by_po(conn, "INVALID") == []

def test_database_integrity(populated_conn):
    result = populated_conn.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0]

    violations = populated_conn.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()

    assert result == "ok"
    assert violations == []


import sqlite3

from app.schemas.supplier import Supplier
from app.schemas.product import Product
from app.schemas.purchase_order import PurchaseOrder
from app.schemas.goods_receipt import GoodsReceipt
from app.schemas.invoice import Invoice

def insert_supplier(conn: sqlite3.Connection, supplier: Supplier):
    conn.execute(
        """
        INSERT INTO suppliers (
            supplier_id, supplier_name, email, address
        )
        VALUES (?, ?, ?, ?)
        """,
        (
            supplier.supplier_id,
            supplier.supplier_name,
            supplier.email,
            supplier.address
        )
    )

def insert_product(conn: sqlite3.Connection, product: Product):
    conn.execute(
        """
        INSERT INTO products (
            product_id, sku, product_name, category,
            unit_price_cents, unit_of_measure
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            product.product_id,
            product.sku,
            product.product_name,
            product.category,
            product.unit_price_cents,
            product.unit_of_measure
        )
    )

def insert_purchase_order(
    conn: sqlite3.Connection, po: PurchaseOrder
):
    conn.execute(
        """
        INSERT INTO purchase_orders (
            po_id, supplier_id, order_date,
            currency, total_amount_cents
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            po.po_id,
            po.supplier_id,
            po.order_date.isoformat(),
            po.currency,
            po.total_amount_cents
        )
    )

    conn.executemany(
        """
        INSERT INTO purchase_order_items (
            po_item_id, po_id, product_id, description,
            quantity_ordered, unit_price_cents,
            unit_of_measure, line_total_cents
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                item.po_item_id,
                po.po_id,
                item.product_id,
                item.description,
                item.quantity_ordered,
                item.unit_price_cents,
                item.unit_of_measure,
                item.line_total_cents
            )
            for item in po.items
        ]
    )

def insert_goods_receipt(
    conn: sqlite3.Connection, receipt: GoodsReceipt
):
    conn.execute(
        """
        INSERT INTO goods_receipts (
            receipt_id, po_id, receipt_date
        )
        VALUES (?, ?, ?)
        """,
        (
            receipt.receipt_id,
            receipt.po_id,
            receipt.receipt_date.isoformat()
        )
    )

    conn.executemany(
        """
        INSERT INTO goods_receipt_items (
            receipt_item_id, receipt_id, product_id,
            description, quantity_received, unit_of_measure
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            (
                item.receipt_item_id,
                receipt.receipt_id,
                item.product_id,
                item.description,
                item.quantity_received,
                item.unit_of_measure
            )
            for item in receipt.items
        ]
    )

def insert_invoice(
    conn: sqlite3.Connection, invoice: Invoice
):
    conn.execute(
        """
        INSERT INTO invoices (
            invoice_id, invoice_number, po_id,
            supplier_id, invoice_date, currency,
            total_amount_cents
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            invoice.invoice_id,
            invoice.invoice_number,
            invoice.po_id,
            invoice.supplier_id,
            invoice.invoice_date.isoformat(),
            invoice.currency,
            invoice.total_amount_cents
        )
    )

    conn.executemany(
        """
        INSERT INTO invoice_items (
            invoice_item_id, invoice_id, product_id,
            description, quantity_billed, unit_price_cents,
            unit_of_measure, line_total_cents
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                item.invoice_item_id,
                invoice.invoice_id,
                item.product_id,
                item.description,
                item.quantity_billed,
                item.unit_price_cents,
                item.unit_of_measure,
                item.line_total_cents
            )
            for item in invoice.items
        ]
    )

# ==========================================
# Retrieval Functions
# ==========================================

def get_supplier(conn, supplier_id):
    row = conn.execute(
        "SELECT * FROM suppliers WHERE supplier_id = ?",
        (supplier_id,)
    ).fetchone()

    return Supplier.model_validate(dict(row)) if row else None


def get_product(conn, product_id):
    row = conn.execute(
        "SELECT * FROM products WHERE product_id = ?",
        (product_id,)
    ).fetchone()

    return Product.model_validate(dict(row)) if row else None

def get_purchase_order(conn, po_id):
    header = conn.execute(
        "SELECT * FROM purchase_orders WHERE po_id = ?",
        (po_id,)
    ).fetchone()

    if header is None:
        return None

    items = conn.execute(
        """
        SELECT * FROM purchase_order_items
        WHERE po_id = ?
        """,
        (po_id,)
    ).fetchall()

    data = dict(header)
    data["items"] = [dict(item) for item in items]

    return PurchaseOrder.model_validate(data)

def get_goods_receipts_by_po(conn, po_id):
    headers = conn.execute(
        """
        SELECT * FROM goods_receipts
        WHERE po_id = ?
        ORDER BY receipt_date, receipt_id
        """,
        (po_id,)
    ).fetchall()

    receipts = []

    for header in headers:
        items = conn.execute(
            """
            SELECT * FROM goods_receipt_items
            WHERE receipt_id = ?
            """,
            (header["receipt_id"],)
        ).fetchall()

        data = dict(header)
        data["items"] = [dict(item) for item in items]

        receipts.append(
            GoodsReceipt.model_validate(data)
        )

    return receipts

def get_invoices_by_po(conn, po_id):
    headers = conn.execute(
        """
        SELECT * FROM invoices
        WHERE po_id = ?
        ORDER BY invoice_date, invoice_id
        """,
        (po_id,)
    ).fetchall()

    invoices = []

    for header in headers:
        items = conn.execute(
            """
            SELECT * FROM invoice_items
            WHERE invoice_id = ?
            """,
            (header["invoice_id"],)
        ).fetchall()

        data = dict(header)
        data["items"] = [dict(item) for item in items]

        invoices.append(
            Invoice.model_validate(data)
        )

    return invoices

def get_all_po_ids(conn):
    rows = conn.execute(
        """
        SELECT po_id FROM purchase_orders
        ORDER BY po_id
        """
    ).fetchall()

    return [row["po_id"] for row in rows]

def get_transaction_bundle(conn, po_id):
    purchase_order = get_purchase_order(conn, po_id)

    if purchase_order is None:
        return None

    return {
        "purchase_order": purchase_order,
        "supplier": get_supplier(
            conn, purchase_order.supplier_id
        ),
        "goods_receipts": get_goods_receipts_by_po(
            conn, po_id
        ),
        "invoices": get_invoices_by_po(
            conn, po_id
        )
    }

def get_purchase_order_summary(conn):
    rows = conn.execute(
        """
        SELECT
            po.po_id,
            s.supplier_name,
            po.order_date,
            po.total_amount_cents
        FROM purchase_orders AS po
        JOIN suppliers AS s
            ON po.supplier_id = s.supplier_id
        ORDER BY po.po_id
        """
    ).fetchall()

    return [dict(row) for row in rows]

def get_orders_without_receipts(conn):
    rows = conn.execute(
        """
        SELECT po.po_id
        FROM purchase_orders AS po
        LEFT JOIN goods_receipts AS gr
            ON po.po_id = gr.po_id
        WHERE gr.receipt_id IS NULL
        """
    ).fetchall()

    return [row["po_id"] for row in rows]

def get_duplicate_invoice_numbers(conn):
    rows = conn.execute(
        """
        SELECT
            supplier_id,
            invoice_number,
            COUNT(*) AS invoice_count
        FROM invoices
        GROUP BY supplier_id, invoice_number
        HAVING COUNT(*) > 1
        """
    ).fetchall()

    return [dict(row) for row in rows]

def get_invoice(
    conn: sqlite3.Connection,
    invoice_id: str
) -> Invoice | None:

    row = conn.execute(
        """
        SELECT po_id
        FROM invoices
        WHERE invoice_id = ?
        """,
        (invoice_id,)
    ).fetchone()

    if row is None:
        return None

    invoices = get_invoices_by_po(
        conn,
        row["po_id"]
    )

    return next(
        (
            invoice
            for invoice in invoices
            if invoice.invoice_id == invoice_id
        ),
        None
    )


def get_invoices_by_supplier_number(
    conn: sqlite3.Connection,
    supplier_id: str,
    invoice_number: str
) -> list[Invoice]:

    rows = conn.execute(
        """
        SELECT invoice_id
        FROM invoices
        WHERE supplier_id = ?
        AND invoice_number = ?
        ORDER BY invoice_date, invoice_id
        """,
        (supplier_id, invoice_number)
    ).fetchall()

    invoices = []

    for row in rows:

        invoice = get_invoice(
            conn,
            row["invoice_id"]
        )

        if invoice is not None:
            invoices.append(invoice)

    return invoices


def get_all_invoice_ids(
    conn: sqlite3.Connection
) -> list[str]:

    rows = conn.execute(
        """
        SELECT invoice_id
        FROM invoices
        ORDER BY invoice_date, invoice_id
        """
    ).fetchall()

    return [row["invoice_id"] for row in rows]

def get_goods_receipt(
    conn: sqlite3.Connection,
    receipt_id: str,
) -> GoodsReceipt | None:

    row = conn.execute(
        """
        SELECT po_id
        FROM goods_receipts
        WHERE receipt_id = ?
        """,
        (receipt_id,),
    ).fetchone()

    if row is None:

        return None

    receipts = get_goods_receipts_by_po(
        conn,
        row["po_id"],
    )

    return next(
        (
            receipt
            for receipt in receipts
            if receipt.receipt_id == receipt_id
        ),
        None,
    )


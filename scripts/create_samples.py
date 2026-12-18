from app.schemas.product import Product
from app.schemas.supplier import Supplier
from app.schemas.purchase_order import PurchaseOrder, PurchaseOrderItem
from app.schemas.goods_receipt import GoodsReceipt, GoodsReceiptItem
from app.schemas.invoice import Invoice, InvoiceItem

import json
from pathlib import Path
from datetime import date

supplier = Supplier(
    supplier_id="SUP-001",
    supplier_name="OfficeSupply Co.",
    email="sales@example.com",
    address="Phoenix, Arizona"
)

keyboard = Product(
    product_id="P-001",
    sku="KB-001",
    product_name="Wireless Keyboard",
    category="Electronics",
    unit_price_cents=2500
)

mouse = Product(
    product_id="P-002",
    sku="MS-001",
    product_name="Wireless Mouse",
    category="Electronics",
    unit_price_cents=1500
)

products = [keyboard, mouse]

def create_po_items(transaction_id):
    keyboard_item = PurchaseOrderItem(
        po_item_id=f"POI-{transaction_id}-001",
        product_id=keyboard.product_id,
        description=keyboard.product_name,
        quantity_ordered=50,
        unit_price_cents=2500,
        line_total_cents=50 * 2500
    )

    mouse_item = PurchaseOrderItem(
        po_item_id=f"POI-{transaction_id}-002",
        product_id=mouse.product_id,
        description=mouse.product_name,
        quantity_ordered=30,
        unit_price_cents=1500,
        line_total_cents=30 * 1500
    )

    return [keyboard_item, mouse_item]

def create_purchase_order(transaction_id):
    items = create_po_items(transaction_id)

    return PurchaseOrder(
        po_id=f"PO-{1000 + transaction_id}",
        supplier_id=supplier.supplier_id,
        order_date=date(2026, 12, 1),
        currency="USD",
        total_amount_cents=sum(
            item.line_total_cents for item in items
        ),
        items=items
    )

def create_receipt_items(
    transaction_id,
    keyboard_received,
    mouse_received
):
    keyboard_item = GoodsReceiptItem(
        receipt_item_id=f"GRI-{transaction_id}-001",
        product_id=keyboard.product_id,
        description=keyboard.product_name,
        quantity_received=keyboard_received
    )

    mouse_item = GoodsReceiptItem(
        receipt_item_id=f"GRI-{transaction_id}-002",
        product_id=mouse.product_id,
        description=mouse.product_name,
        quantity_received=mouse_received
    )

    return [keyboard_item, mouse_item]

def create_goods_receipt(
    transaction_id,
    po_id,
    keyboard_received,
    mouse_received
):
    items = create_receipt_items(
        transaction_id,
        keyboard_received,
        mouse_received
    )

    return GoodsReceipt(
        receipt_id=f"GRN-{2000 + transaction_id}",
        po_id=po_id,
        receipt_date=date(2026, 12, 5),
        items=items
    )

def create_invoice_items(
    transaction_id,
    keyboard_billed,
    mouse_billed,
    keyboard_price,
    mouse_price
):
    keyboard_item = InvoiceItem(
        invoice_item_id=f"INI-{transaction_id}-001",
        product_id=keyboard.product_id,
        description=keyboard.product_name,
        quantity_billed=keyboard_billed,
        unit_price_cents=keyboard_price,
        line_total_cents=keyboard_billed * keyboard_price
    )

    mouse_item = InvoiceItem(
        invoice_item_id=f"INI-{transaction_id}-002",
        product_id=mouse.product_id,
        description=mouse.product_name,
        quantity_billed=mouse_billed,
        unit_price_cents=mouse_price,
        line_total_cents=mouse_billed * mouse_price
    )

    return [keyboard_item, mouse_item]

def create_invoice(
    transaction_id,
    po_id,
    keyboard_billed,
    mouse_billed,
    keyboard_price,
    mouse_price
):
    items = create_invoice_items(
        transaction_id,
        keyboard_billed,
        mouse_billed,
        keyboard_price,
        mouse_price
    )

    return Invoice(
        invoice_id=f"INV-REC-{transaction_id:03d}",
        invoice_number=f"INV-{3000 + transaction_id}",
        po_id=po_id,
        supplier_id=supplier.supplier_id,
        invoice_date=date(2026, 12, 7),
        currency="USD",
        total_amount_cents=sum(
            item.line_total_cents for item in items
        ),
        items=items
    )

def create_transaction(
    transaction_id,
    keyboard_received=50,
    mouse_received=30,
    keyboard_billed=50,
    mouse_billed=30,
    keyboard_price=2500,
    mouse_price=1500
):
    purchase_order = create_purchase_order(transaction_id)

    goods_receipt = create_goods_receipt(
        transaction_id,
        purchase_order.po_id,
        keyboard_received,
        mouse_received
    )

    invoice = create_invoice(
        transaction_id,
        purchase_order.po_id,
        keyboard_billed,
        mouse_billed,
        keyboard_price,
        mouse_price
    )

    transaction = {
        "supplier": supplier.model_dump(mode="json"),

        "products": [
            product.model_dump(mode="json")
            for product in products
        ],

        "purchase_order": purchase_order.model_dump(
            mode="json"
        ),

        "goods_receipts": [
            goods_receipt.model_dump(mode="json")
        ],

        "invoices": [
            invoice.model_dump(mode="json")
        ]
    }

    return transaction

PROJECT_ROOT = Path(__file__).resolve().parents[1]

SAMPLES_DIR = PROJECT_ROOT / "data" / "samples"

GROUND_TRUTH_DIR = PROJECT_ROOT / "data" / "ground_truth"


def save_json(data, path):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=4)

    print(f"Created: {path.name}")


def main():
    # Scenario 1: Valid transaction
    valid_transaction = create_transaction(
        transaction_id=1
    )

    # Scenario 2: Quantity mismatch
    quantity_mismatch = create_transaction(
        transaction_id=2,
        keyboard_received=40
    )

    # Scenario 3: Price mismatch
    price_mismatch = create_transaction(
        transaction_id=3,
        keyboard_price=3000
    )

    # Save transactions
    save_json(
        valid_transaction,
        SAMPLES_DIR / "valid_transaction.json"
    )

    save_json(
        quantity_mismatch,
        SAMPLES_DIR / "quantity_mismatch.json"
    )

    save_json(
        price_mismatch,
        SAMPLES_DIR / "price_mismatch.json"
    )

    ground_truth = {
        "INV-REC-001": {
            "expected_status": "MATCHED",
            "expected_exceptions": [],
            "disputed_amount_cents": 0
        },

        "INV-REC-002": {
            "expected_status": "EXCEPTION",
            "expected_exceptions": [
                "QUANTITY_MISMATCH"
            ],
            "disputed_amount_cents": 25000
        },

        "INV-REC-003": {
            "expected_status": "EXCEPTION",
            "expected_exceptions": [
                "PRICE_MISMATCH"
            ],
            "disputed_amount_cents": 25000
        }
    }

    save_json(
        ground_truth,
        GROUND_TRUTH_DIR / "sample_labels.json"
    )


if __name__ == "__main__":
    main()
import json
from pathlib import Path
from copy import deepcopy
from pydantic import ValidationError

from app.schemas.supplier import Supplier
from app.schemas.product import Product
from app.schemas.purchase_order import PurchaseOrder
from app.schemas.goods_receipt import GoodsReceipt
from app.schemas.invoice import Invoice

PROJECT_ROOT = Path(__file__).resolve().parents[1]

SAMPLES_DIR = PROJECT_ROOT / "data" / "samples"
GROUND_TRUTH_DIR = PROJECT_ROOT / "data" / "ground_truth"

def load_json(path):
    assert path.is_file(), f"File not found: {path}"

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)

def validate_schemas(data):
    supplier = Supplier.model_validate(data["supplier"])

    products = [
        Product.model_validate(product)
        for product in data["products"]
    ]

    purchase_order = PurchaseOrder.model_validate(
        data["purchase_order"]
    )

    goods_receipts = [
        GoodsReceipt.model_validate(receipt)
        for receipt in data["goods_receipts"]
    ]

    invoices = [
        Invoice.model_validate(invoice)
        for invoice in data["invoices"]
    ]

    return (
        supplier,
        products,
        purchase_order,
        goods_receipts,
        invoices
    )

def validate_relationships(
    supplier,
    products,
    purchase_order,
    goods_receipts,
    invoices
):
    product_ids = {
        product.product_id for product in products
    }

    assert len(product_ids) == len(products), \
        "Duplicate product IDs in catalog"

    # Purchase order supplier
    assert purchase_order.supplier_id == supplier.supplier_id, \
        "Purchase order supplier mismatch"

    # Purchase order products
    for item in purchase_order.items:
        assert item.product_id in product_ids, \
            "Unknown purchase order product"

    # Goods receipt relationships
    for receipt in goods_receipts:
        assert receipt.po_id == purchase_order.po_id, \
            "Goods receipt PO mismatch"

        for item in receipt.items:
            assert item.product_id in product_ids, \
                "Unknown receipt product"

    # Invoice relationships
    for invoice in invoices:
        assert invoice.po_id == purchase_order.po_id, \
            "Invoice PO mismatch"

        assert invoice.supplier_id == supplier.supplier_id, \
            "Invoice supplier mismatch"

        for item in invoice.items:
            assert item.product_id in product_ids, \
                "Unknown invoice product"

def validate_amounts(purchase_order, invoices):

    # Purchase order line totals
    for item in purchase_order.items:
        expected_total = (
            item.quantity_ordered * item.unit_price_cents
        )

        assert item.line_total_cents == expected_total, \
            f"Incorrect PO line total: {item.po_item_id}"

    # Purchase order document total
    expected_po_total = sum(
        item.line_total_cents
        for item in purchase_order.items
    )

    assert purchase_order.total_amount_cents == expected_po_total, \
        "Incorrect purchase order total"

    # Invoice calculations
    for invoice in invoices:

        for item in invoice.items:
            expected_total = (
                item.quantity_billed * item.unit_price_cents
            )

            assert item.line_total_cents == expected_total, \
                f"Incorrect invoice line total: {item.invoice_item_id}"

        expected_invoice_total = sum(
            item.line_total_cents
            for item in invoice.items
        )

        assert invoice.total_amount_cents == expected_invoice_total, \
            f"Incorrect invoice total: {invoice.invoice_id}"

def validate_unique_ids(
    purchase_order,
    goods_receipts,
    invoices,
    seen_ids
):
    current_ids = [purchase_order.po_id]

    for item in purchase_order.items:
        current_ids.append(item.po_item_id)

    for receipt in goods_receipts:
        current_ids.append(receipt.receipt_id)

        for item in receipt.items:
            current_ids.append(item.receipt_item_id)

    for invoice in invoices:
        current_ids.append(invoice.invoice_id)

        for item in invoice.items:
            current_ids.append(item.invoice_item_id)

    for record_id in current_ids:
        assert record_id not in seen_ids, \
            f"Duplicate record ID: {record_id}"

        seen_ids.add(record_id)

def validate_dates(
    purchase_order,
    goods_receipts,
    invoices
):
    for receipt in goods_receipts:
        assert receipt.receipt_date >= purchase_order.order_date, \
            "Receipt date precedes purchase order date"

    for invoice in invoices:
        assert invoice.invoice_date >= purchase_order.order_date, \
            "Invoice date precedes purchase order date"

def validate_transaction(data, seen_ids=None):

    if seen_ids is None:
        seen_ids = set()

    (
        supplier,
        products,
        purchase_order,
        goods_receipts,
        invoices
    ) = validate_schemas(data)

    validate_relationships(
        supplier,
        products,
        purchase_order,
        goods_receipts,
        invoices
    )

    validate_amounts(
        purchase_order,
        invoices
    )

    validate_dates(
        purchase_order,
        goods_receipts,
        invoices
    )

    validate_unique_ids(
        purchase_order,
        goods_receipts,
        invoices,
        seen_ids
    )

    return purchase_order, goods_receipts, invoices

EXPECTED_SCENARIOS = {
    "valid_transaction.json": {
        "invoice_id": "INV-REC-001",
        "keyboard_received": 50,
        "keyboard_price": 2500,
        "invoice_total": 170000,
        "expected_status": "MATCHED",
        "expected_exceptions": [],
        "disputed_amount_cents": 0
    },

    "quantity_mismatch.json": {
        "invoice_id": "INV-REC-002",
        "keyboard_received": 40,
        "keyboard_price": 2500,
        "invoice_total": 170000,
        "expected_status": "EXCEPTION",
        "expected_exceptions": ["QUANTITY_MISMATCH"],
        "disputed_amount_cents": 25000
    },

    "price_mismatch.json": {
        "invoice_id": "INV-REC-003",
        "keyboard_received": 50,
        "keyboard_price": 3000,
        "invoice_total": 195000,
        "expected_status": "EXCEPTION",
        "expected_exceptions": ["PRICE_MISMATCH"],
        "disputed_amount_cents": 25000
    }
}

def validate_scenario(
    filename,
    purchase_order,
    goods_receipts,
    invoices,
    ground_truth
):
    expected = EXPECTED_SCENARIOS[filename]

    assert len(goods_receipts) == 1
    assert len(invoices) == 1

    receipt = goods_receipts[0]
    invoice = invoices[0]

    # Organize line items by product ID
    po_items = {
        item.product_id: item
        for item in purchase_order.items
    }

    receipt_items = {
        item.product_id: item
        for item in receipt.items
    }

    invoice_items = {
        item.product_id: item
        for item in invoice.items
    }

    # Verify product coverage
    assert len(purchase_order.items) == 2
    assert len(receipt.items) == 2
    assert len(invoice.items) == 2

    assert set(po_items) == {"P-001", "P-002"}
    assert set(receipt_items) == {"P-001", "P-002"}
    assert set(invoice_items) == {"P-001", "P-002"}

    # Verify keyboard values
    assert po_items["P-001"].quantity_ordered == 50
    assert po_items["P-001"].unit_price_cents == 2500

    assert receipt_items["P-001"].quantity_received == \
        expected["keyboard_received"]

    assert invoice_items["P-001"].quantity_billed == 50

    assert invoice_items["P-001"].unit_price_cents == \
        expected["keyboard_price"]

    # Verify mouse values
    assert po_items["P-002"].quantity_ordered == 30
    assert po_items["P-002"].unit_price_cents == 1500
    assert receipt_items["P-002"].quantity_received == 30
    assert invoice_items["P-002"].quantity_billed == 30
    assert invoice_items["P-002"].unit_price_cents == 1500

    # Verify document totals
    assert purchase_order.total_amount_cents == 170000

    assert invoice.total_amount_cents == \
        expected["invoice_total"]

    # Verify ground truth
    assert invoice.invoice_id == expected["invoice_id"]

    assert invoice.invoice_id in ground_truth, \
        "Missing ground truth label"

    label = ground_truth[invoice.invoice_id]

    assert label["expected_status"] == \
        expected["expected_status"]

    assert label["expected_exceptions"] == \
        expected["expected_exceptions"]

    assert label["disputed_amount_cents"] == \
        expected["disputed_amount_cents"]

def expect_error(test_name, function, expected_error):
    try:
        function()

    except expected_error:
        print(f"PASS: {test_name}")

    else:
        raise AssertionError(
            f"FAIL: {test_name} - Expected error not raised"
        )

def run_negative_tests(original_data):

    print("\nRunning negative validation tests...\n")

    # Test 1: Empty supplier ID
    data = deepcopy(original_data)
    data["supplier"]["supplier_id"] = ""

    expect_error(
        "Empty supplier ID rejected",
        lambda: validate_transaction(data),
        ValidationError
    )

    # Test 2: Negative product price
    data = deepcopy(original_data)
    data["products"][0]["unit_price_cents"] = -100

    expect_error(
        "Negative product price rejected",
        lambda: validate_transaction(data),
        ValidationError
    )

    # Test 3: Zero ordered quantity
    data = deepcopy(original_data)
    data["purchase_order"]["items"][0]["quantity_ordered"] = 0

    expect_error(
        "Zero ordered quantity rejected",
        lambda: validate_transaction(data),
        ValidationError
    )

    # Test 4: Negative received quantity
    data = deepcopy(original_data)
    data["goods_receipts"][0]["items"][0]["quantity_received"] = -1

    expect_error(
        "Negative received quantity rejected",
        lambda: validate_transaction(data),
        ValidationError
    )

    # Test 5: Zero billed quantity
    data = deepcopy(original_data)
    data["invoices"][0]["items"][0]["quantity_billed"] = 0

    expect_error(
        "Zero billed quantity rejected",
        lambda: validate_transaction(data),
        ValidationError
    )

    # Test 6: Invalid date
    data = deepcopy(original_data)
    data["purchase_order"]["order_date"] = "invalid-date"

    expect_error(
        "Invalid date rejected",
        lambda: validate_transaction(data),
        ValidationError
    )

    # Test 7: Unsupported currency
    data = deepcopy(original_data)
    data["invoices"][0]["currency"] = "EUR"

    expect_error(
        "Unsupported currency rejected",
        lambda: validate_transaction(data),
        ValidationError
    )

    # Test 8: Empty invoice items
    data = deepcopy(original_data)
    data["invoices"][0]["items"] = []

    expect_error(
        "Empty invoice items rejected",
        lambda: validate_transaction(data),
        ValidationError
    )

    # Test 9: Incorrect PO reference
    data = deepcopy(original_data)
    data["invoices"][0]["po_id"] = "PO-INVALID"

    expect_error(
        "Incorrect PO reference rejected",
        lambda: validate_transaction(data),
        AssertionError
    )

    # Test 10: Incorrect document total
    data = deepcopy(original_data)
    data["invoices"][0]["total_amount_cents"] = 100

    expect_error(
        "Incorrect invoice total detected",
        lambda: validate_transaction(data),
        AssertionError
    )

    # Test 11: Duplicate line-item ID
    data = deepcopy(original_data)

    data["purchase_order"]["items"][1]["po_item_id"] = (
        data["purchase_order"]["items"][0]["po_item_id"]
    )

    expect_error(
        "Duplicate line-item ID detected",
        lambda: validate_transaction(data),
        AssertionError
    )

    print("\nAll negative validation tests passed.")

def main():

    files = [
        "valid_transaction.json",
        "quantity_mismatch.json",
        "price_mismatch.json"
    ]

    ground_truth = load_json(
        GROUND_TRUTH_DIR / "sample_labels.json"
    )

    seen_ids = set()
    invoice_ids = set()

    print("Running sample transaction validation...\n")

    for filename in files:

        data = load_json(SAMPLES_DIR / filename)

        purchase_order, goods_receipts, invoices = (
            validate_transaction(data, seen_ids)
        )

        validate_scenario(
            filename,
            purchase_order,
            goods_receipts,
            invoices,
            ground_truth
        )

        invoice_ids.update(
            invoice.invoice_id for invoice in invoices
        )

        print(f"PASS: {filename}")

    # Check for missing or unexpected ground truth entries
    assert invoice_ids == set(ground_truth), \
        "Ground truth invoice IDs do not match sample invoices"

    print("PASS: Ground truth labels")
    print(f"PASS: {len(seen_ids)} unique document and line-item IDs")

    # Run negative tests
    valid_data = load_json(
        SAMPLES_DIR / "valid_transaction.json"
    )

    run_negative_tests(valid_data)

    print("\n" + "=" * 50)
    print("ALL VALIDATION TESTS PASSED")
    print("=" * 50)


if __name__ == "__main__":
    main()
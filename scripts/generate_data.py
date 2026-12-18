from app.schemas.supplier import Supplier
from app.schemas.product import Product

import random
import json

from pathlib import Path
from datetime import date, timedelta
from decimal import Decimal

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

from enum import Enum
from collections import Counter

SEED = 42
NUM_SUPPLIERS = 20
NUM_PRODUCTS = 100
NUM_TRANSACTIONS = 300

random.seed(SEED)

BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = BASE_DIR / "data" / "synthetic"
GROUND_TRUTH_DIR = BASE_DIR / "data" / "ground_truth"

SUPPLIER_PREFIXES = [
    "Vertex", "Global", "Prime", "Nova",
    "Atlas", "Summit", "Pacific", "Apex",
    "Orion", "Metro"
]

SUPPLIER_SUFFIXES = [
    "Electronics", "Technologies", "Industries",
    "Solutions", "Distributors", "Supplies",
    "Trading", "Systems", "Wholesale", "Enterprises"
]

class DiscrepancyType(str, Enum):

    VALID = "valid"
    QUANTITY_MISMATCH = "quantity_mismatch"
    PRICE_MISMATCH = "price_mismatch"
    MISSING_RECEIPT = "missing_receipt"
    DUPLICATE_INVOICE = "duplicate_invoice"
    UNMATCHED_PRODUCT = "unmatched_product"

SCENARIO_DISTRIBUTION = {
    DiscrepancyType.VALID: 0.40,
    DiscrepancyType.QUANTITY_MISMATCH: 0.15,
    DiscrepancyType.PRICE_MISMATCH: 0.15,
    DiscrepancyType.MISSING_RECEIPT: 0.10,
    DiscrepancyType.DUPLICATE_INVOICE: 0.10,
    DiscrepancyType.UNMATCHED_PRODUCT: 0.10
}

ABBREVIATIONS = {
    "Keyboard": "KB",
    "Monitor": "Mon",
    "Headphones": "HP",
    "Hard Drive": "HDD",
    "Network Switch": "Net Switch",
    "Network Adapter": "NIC",
    "Access Point": "AP",
    "Memory Card": "Mem Card",
    "Office Chair": "Ofc Chair",
    "Conference Table": "Conf Table",
    "External SSD": "Ext SSD",
    "Notebook": "NB"
}

SYNONYMS = {
    "Monitor": "Display",
    "Mouse": "Computer Mouse",
    "Webcam": "Web Camera",
    "Ethernet Cable": "LAN Cable",
    "USB Drive": "Flash Drive",
    "Hard Drive": "Hard Disk",
    "Cabinet": "Storage Cabinet",
    "Bookshelf": "Bookcase",
    "Paper Ream": "Printer Paper",
    "Desk": "Work Desk"
}

DESCRIPTION_VARIATION_RATE = 0.40

def print_dataset_summary(
    suppliers,
    products,
    purchase_orders,
    goods_receipts,
    invoices,
    ground_truth_records
):

    scenario_counts = Counter(
        record["discrepancy_type"]
        for record in ground_truth_records
    )

    variation_counts = Counter(
        variation["variation_type"]
        for record in ground_truth_records
        for variation in record["description_variations"]
    )

    total_invoice_items = sum(
        len(invoice.items)
        for invoice in invoices
    )

    total_variations = sum(variation_counts.values())

    print("\n" + "=" * 50)
    print("RECONFLOW DATASET SUMMARY")
    print("=" * 50)

    print(f"Suppliers: {len(suppliers)}")
    print(f"Products: {len(products)}")
    print(f"Purchase orders: {len(purchase_orders)}")
    print(f"Goods receipts: {len(goods_receipts)}")
    print(f"Invoices: {len(invoices)}")
    print(f"Ground truth records: {len(ground_truth_records)}")

    print("\nSCENARIO DISTRIBUTION")

    for scenario, count in scenario_counts.items():

        percentage = (
            count / len(ground_truth_records)
        ) * 100

        print(
            f"{scenario:25s}: "
            f"{count:3d} ({percentage:.1f}%)"
        )

    print("\nDESCRIPTION VARIATIONS")

    for variation_type, count in variation_counts.items():

        print(f"{variation_type:25s}: {count}")

    print(f"\nTotal invoice items: {total_invoice_items}")
    print(f"Modified descriptions: {total_variations}")

    if total_invoice_items:

        rate = (
            total_variations / total_invoice_items
        ) * 100

        print(f"Actual variation rate: {rate:.2f}%")

    print("=" * 50)

def generate_scenario_assignments(count):

    if count <= 0:
        raise ValueError("Count must be positive")

    if abs(sum(SCENARIO_DISTRIBUTION.values()) - 1) > 1e-9:
        raise ValueError("Distribution must sum to 1")

    assignments = []

    for discrepancy_type, percentage in (
        SCENARIO_DISTRIBUTION.items()
    ):

        scenario_count = int(count * percentage)

        assignments.extend(
            [discrepancy_type] * scenario_count
        )

    remaining = count - len(assignments)

    assignments.extend(
        [DiscrepancyType.VALID] * remaining
    )

    random.shuffle(assignments)

    return assignments

def generate_dataset(count, suppliers, products):

    purchase_orders = []
    goods_receipts = []
    invoices = []
    ground_truth_records = []

    assignments = generate_scenario_assignments(count)

    for index, discrepancy_type in enumerate(
        assignments, start=1
    ):

        # Generate a valid transaction
        po = generate_purchase_order(
            index, suppliers, products
        )

        gr = generate_goods_receipt(index, po)

        inv = generate_invoice(index, po, gr)

        # Validate the original transaction
        validate_transactions([po], [gr], [inv], verbose=False)

        # Inject the assigned discrepancy
        po, receipts, scenario_invoices, ground_truth = (
            inject_discrepancy(
                po,
                gr,
                inv,
                products,
                discrepancy_type
            )
        )

        # Apply description variations
        modified_invoices = []
        all_variations = []

        for invoice in scenario_invoices:

            modified_invoice, variations = (
                apply_description_variations(invoice)
            )

            modified_invoices.append(modified_invoice)

            for variation in variations:

                variation["invoice_id"] = invoice.invoice_id

                all_variations.append(variation)

        # Store description variation ground truth
        ground_truth["description_variations"] = (
            all_variations
        )

        # Store canonical product mappings
        ground_truth["product_mappings"] = [
            {
                "invoice_id": invoice.invoice_id,
                "invoice_item_id": item.invoice_item_id,
                "canonical_product_id": item.product_id
            }
            for invoice in modified_invoices
            for item in invoice.items
        ]

        # Collect generated documents
        purchase_orders.append(po)

        goods_receipts.extend(receipts)

        invoices.extend(modified_invoices)

        ground_truth_records.append(ground_truth)

    # Remove predictable document ordering
    random.shuffle(purchase_orders)
    random.shuffle(goods_receipts)
    random.shuffle(invoices)
    random.shuffle(ground_truth_records)

    return (
        purchase_orders,
        goods_receipts,
        invoices,
        ground_truth_records
    )



def abbreviate_description(description):

    for original, abbreviation in sorted(
        ABBREVIATIONS.items(),
        key=lambda pair: len(pair[0]),
        reverse=True
    ):

        if original in description:

            return description.replace(
                original,
                abbreviation,
                1
            )

    return description

def replace_with_synonym(description):

    for original, synonym in sorted(
        SYNONYMS.items(),
        key=lambda pair: len(pair[0]),
        reverse=True
    ):

        if original in description:

            return description.replace(
                original,
                synonym,
                1
            )

    return description

def change_description_case(description):

    return random.choice([
        description.upper(),
        description.lower()
    ])

def reorder_description(description):

    words = description.split()

    if len(words) < 2:
        return description

    brand = words[0]

    product_name = " ".join(words[1:])

    return f"{product_name} - {brand}"

def change_description_format(description):

    separator = random.choice([
        "-",
        "_",
        "  "
    ])

    return separator.join(description.split())

def introduce_typo(description):

    words = description.split()

    eligible_indices = [
        i
        for i, word in enumerate(words)
        if i > 0 and len(word) >= 4 and word.isalpha()
    ]

    if not eligible_indices:
        return description

    word_index = random.choice(eligible_indices)

    word = list(words[word_index])

    position = random.randint(0, len(word) - 2)

    word[position], word[position + 1] = (
        word[position + 1],
        word[position]
    )

    words[word_index] = "".join(word)

    return " ".join(words)

def generate_description_variation(description):

    methods = [
        ("abbreviation", abbreviate_description),
        ("synonym", replace_with_synonym),
        ("case_change", change_description_case),
        ("word_reorder", reorder_description),
        ("format_change", change_description_format),
        ("typo", introduce_typo)
    ]

    random.shuffle(methods)

    for method_name, method in methods:

        modified_description = method(description)

        if modified_description != description:

            return modified_description, method_name

    return description, "unchanged"

def apply_description_variations(
    invoice,
    variation_rate=DESCRIPTION_VARIATION_RATE
):

    if not 0 <= variation_rate <= 1:
        raise ValueError(
            "Variation rate must be between 0 and 1"
        )

    modified_invoice = invoice.model_copy(deep=True)

    variations = []

    for item in modified_invoice.items:

        if random.random() < variation_rate:

            original_description = item.description

            new_description, method = (
                generate_description_variation(
                    original_description
                )
            )

            if new_description == original_description:
                continue

            item.description = new_description

            variations.append({
                "invoice_item_id": item.invoice_item_id,
                "product_id": item.product_id,
                "original_description": original_description,
                "modified_description": new_description,
                "variation_type": method
            })

    modified_invoice = Invoice.model_validate(
        modified_invoice.model_dump()
    )

    return modified_invoice, variations

def recalculate_invoice(invoice):

    for item in invoice.items:

        item.line_total_cents = (
            item.quantity_billed * item.unit_price_cents
        )

    invoice.total_amount_cents = sum(
        item.line_total_cents
        for item in invoice.items
    )

    return Invoice.model_validate(
        invoice.model_dump()
    )

def inject_quantity_mismatch(invoice):

    modified_invoice = invoice.model_copy(deep=True)

    item = random.choice(modified_invoice.items)

    original_quantity = item.quantity_billed

    extra_quantity = random.randint(1, 5)

    item.quantity_billed += extra_quantity

    modified_invoice = recalculate_invoice(
        modified_invoice
    )

    details = {
        "product_id": item.product_id,
        "expected_quantity": original_quantity,
        "actual_quantity": item.quantity_billed,
        "difference": extra_quantity
    }

    return modified_invoice, details

def inject_price_mismatch(invoice):

    modified_invoice = invoice.model_copy(deep=True)

    item = random.choice(modified_invoice.items)

    original_price = item.unit_price_cents

    percentage = random.randint(5, 30)

    increase = max(
        1,
        (original_price * percentage) // 100
    )

    item.unit_price_cents += increase

    modified_invoice = recalculate_invoice(
        modified_invoice
    )

    details = {
        "product_id": item.product_id,
        "expected_price_cents": original_price,
        "actual_price_cents": item.unit_price_cents,
        "difference_cents": increase
    }

    return modified_invoice, details

def inject_missing_receipt(goods_receipt):

    details = {
        "missing_receipt_id": goods_receipt.receipt_id,
        "po_id": goods_receipt.po_id
    }

    return None, details

def inject_duplicate_invoice(invoice):

    duplicate = invoice.model_copy(deep=True)

    duplicate.invoice_id = f"{invoice.invoice_id}-DUP"

    for i, item in enumerate(
        duplicate.items, start=1
    ):

        item.invoice_item_id = (
            f"{duplicate.invoice_id}-ITEM-{i:02d}"
        )

    duplicate = Invoice.model_validate(
        duplicate.model_dump()
    )

    details = {
        "original_invoice_id": invoice.invoice_id,
        "duplicate_invoice_id": duplicate.invoice_id,
        "invoice_number": invoice.invoice_number
    }

    return duplicate, details

def inject_unmatched_product(
    invoice, purchase_order, products
):

    modified_invoice = invoice.model_copy(deep=True)

    item = random.choice(modified_invoice.items)

    original_product_id = item.product_id

    original_description = item.description

    ordered_product_ids = {
        item.product_id
        for item in purchase_order.items
    }

    available_products = [
        product
        for product in products
        if product.product_id not in ordered_product_ids
    ]

    replacement = random.choice(available_products)

    item.product_id = replacement.product_id
    item.description = replacement.product_name
    item.unit_price_cents = replacement.unit_price_cents
    item.unit_of_measure = replacement.unit_of_measure

    modified_invoice = recalculate_invoice(
        modified_invoice
    )

    details = {
        "expected_product_id": original_product_id,
        "actual_product_id": replacement.product_id,
        "expected_description": original_description,
        "actual_description": replacement.product_name
    }

    return modified_invoice, details

def inject_discrepancy(
    purchase_order,
    goods_receipt,
    invoice,
    products,
    discrepancy_type
):

    receipts = [goods_receipt]
    invoices = [invoice]
    details = {}

    if discrepancy_type == DiscrepancyType.QUANTITY_MISMATCH:

        modified, details = inject_quantity_mismatch(
            invoice
        )

        invoices = [modified]

    elif discrepancy_type == DiscrepancyType.PRICE_MISMATCH:

        modified, details = inject_price_mismatch(
            invoice
        )

        invoices = [modified]

    elif discrepancy_type == DiscrepancyType.MISSING_RECEIPT:

        _, details = inject_missing_receipt(
            goods_receipt
        )

        receipts = []

    elif discrepancy_type == DiscrepancyType.DUPLICATE_INVOICE:

        duplicate, details = inject_duplicate_invoice(
            invoice
        )

        invoices.append(duplicate)

    elif discrepancy_type == DiscrepancyType.UNMATCHED_PRODUCT:

        modified, details = inject_unmatched_product(
            invoice, purchase_order, products
        )

        invoices = [modified]

    elif discrepancy_type != DiscrepancyType.VALID:

        raise ValueError("Unknown discrepancy type")

    ground_truth = {
        "po_id": purchase_order.po_id,
        "invoice_ids": [
            inv.invoice_id for inv in invoices
        ],
        "discrepancy_type": discrepancy_type.value,
        "is_matched": discrepancy_type == DiscrepancyType.VALID,
        "details": details
    }

    return purchase_order, receipts, invoices, ground_truth

def generate_suppliers(count=20):
    suppliers = []

    names = [
        f"{prefix} {suffix}"
        for prefix in SUPPLIER_PREFIXES
        for suffix in SUPPLIER_SUFFIXES
    ]

    selected_names = random.sample(names, count)

    for i, name in enumerate(selected_names, start=1):

        supplier = Supplier(
            supplier_id=f"SUP-{i:03d}",
            supplier_name=name,
            email=f"sales@{name.lower().replace(' ', '')}.example",
            address=f"{random.randint(100, 999)} Industrial Drive"
        )

        suppliers.append(supplier)

    return suppliers

PRODUCT_CATEGORIES = {
    "Electronics": [
        "Monitor", "Keyboard", "Mouse",
        "Webcam", "Headphones"
    ],
    "Office Supplies": [
        "Notebook", "Pen Pack", "Stapler",
        "Paper Ream", "Binder"
    ],
    "Networking": [
        "Router", "Ethernet Cable", "Network Switch",
        "Access Point", "Network Adapter"
    ],
    "Storage": [
        "SSD", "Hard Drive", "USB Drive",
        "Memory Card", "External SSD"
    ],
    "Furniture": [
        "Office Chair", "Desk", "Cabinet",
        "Bookshelf", "Conference Table"
    ]
}

BRANDS = [
    "Nova", "Vertex", "Atlas", "Orion"
]

PRICE_RANGES = {
    "Electronics": (1500, 50000),
    "Office Supplies": (100, 5000),
    "Networking": (500, 40000),
    "Storage": (1000, 30000),
    "Furniture": (5000, 100000)
}

def generate_products(count=100):
    products = []

    combinations = [
        (category, brand, product_name)
        for category, names in PRODUCT_CATEGORIES.items()
        for product_name in names
        for brand in BRANDS
    ]

    selected_products = random.sample(combinations, count)

    for i, item in enumerate(selected_products, start=1):

        category, brand, product_name = item

        min_price, max_price = PRICE_RANGES[category]

        product = Product(
            product_id=f"PRD-{i:03d}",
            sku=f"SKU-{i:05d}",
            product_name=f"{brand} {product_name}",
            category=category,
            unit_price_cents=random.randint(min_price, max_price),
            unit_of_measure="EA"
        )

        products.append(product)

    return products

def save_json(records, file_path):

    file_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    data = [
        record.model_dump(mode="json")
        if hasattr(record, "model_dump")
        else record
        for record in records
    ]

    with open(file_path, "w", encoding="utf-8") as file:

        json.dump(data, file, indent=4)

def generate_purchase_order(index, suppliers, products):

    po_id = f"PO-{index:05d}"

    supplier = random.choice(suppliers)

    selected_products = random.sample(
        products,
        random.randint(1, 5)
    )

    order_date = date(2026, 1, 1) + timedelta(
        days=random.randint(0, 300)
    )

    items = []

    for i, product in enumerate(selected_products, start=1):

        quantity = random.randint(1, 50)
        price = product.unit_price_cents

        item = PurchaseOrderItem(
            po_item_id=f"{po_id}-ITEM-{i:02d}",
            product_id=product.product_id,
            description=product.product_name,
            quantity_ordered=quantity,
            unit_price_cents=price,
            unit_of_measure=product.unit_of_measure,
            line_total_cents=quantity * price
        )

        items.append(item)

    total = sum(item.line_total_cents for item in items)

    return PurchaseOrder(
        po_id=po_id,
        supplier_id=supplier.supplier_id,
        order_date=order_date,
        currency="USD",
        total_amount_cents=total,
        items=items
    )

def generate_goods_receipt(index, purchase_order):

    receipt_id = f"GR-{index:05d}"

    receipt_date = purchase_order.order_date + timedelta(
        days=random.randint(1, 14)
    )

    items = []

    for i, po_item in enumerate(
        purchase_order.items, start=1
    ):

        item = GoodsReceiptItem(
            receipt_item_id=f"{receipt_id}-ITEM-{i:02d}",
            product_id=po_item.product_id,
            description=po_item.description,
            quantity_received=po_item.quantity_ordered,
            unit_of_measure=po_item.unit_of_measure
        )

        items.append(item)

    return GoodsReceipt(
        receipt_id=receipt_id,
        po_id=purchase_order.po_id,
        receipt_date=receipt_date,
        items=items
    )

def generate_invoice(index, purchase_order, goods_receipt):

    invoice_id = f"INV-{index:05d}"

    invoice_date = goods_receipt.receipt_date + timedelta(
        days=random.randint(0, 7)
    )

    items = []

    for i, po_item in enumerate(
        purchase_order.items, start=1
    ):

        item = InvoiceItem(
            invoice_item_id=f"{invoice_id}-ITEM-{i:02d}",
            product_id=po_item.product_id,
            description=po_item.description,
            quantity_billed=po_item.quantity_ordered,
            unit_price_cents=po_item.unit_price_cents,
            unit_of_measure=po_item.unit_of_measure,
            line_total_cents=po_item.line_total_cents
        )

        items.append(item)

    total = sum(item.line_total_cents for item in items)

    return Invoice(
        invoice_id=invoice_id,
        invoice_number=f"BILL-{index:05d}",
        po_id=purchase_order.po_id,
        supplier_id=purchase_order.supplier_id,
        invoice_date=invoice_date,
        currency=purchase_order.currency,
        total_amount_cents=total,
        items=items
    )

def generate_transactions(count, suppliers, products):

    purchase_orders = []
    goods_receipts = []
    invoices = []

    for i in range(1, count + 1):

        po = generate_purchase_order(
            i, suppliers, products
        )

        gr = generate_goods_receipt(i, po)

        invoice = generate_invoice(i, po, gr)

        purchase_orders.append(po)
        goods_receipts.append(gr)
        invoices.append(invoice)

    return purchase_orders, goods_receipts, invoices

def validate_transactions(
    purchase_orders, goods_receipts, invoices, verbose=True
):

    assert len(purchase_orders) == len(goods_receipts)
    assert len(purchase_orders) == len(invoices)

    for po, gr, inv in zip(
        purchase_orders, goods_receipts, invoices
    ):

        assert po.po_id == gr.po_id == inv.po_id

        assert po.supplier_id == inv.supplier_id

        assert po.order_date <= gr.receipt_date
        assert gr.receipt_date <= inv.invoice_date

        assert po.total_amount_cents == inv.total_amount_cents

        assert len(po.items) == len(gr.items) == len(inv.items)

        for p, g, i in zip(po.items, gr.items, inv.items):

            assert p.product_id == g.product_id == i.product_id

            assert (
                p.quantity_ordered
                == g.quantity_received
                == i.quantity_billed
            )

            assert p.unit_price_cents == i.unit_price_cents

            assert p.line_total_cents == i.line_total_cents

    if verbose:
        print("All three-way validation checks passed.")

def test_discrepancy_injection(suppliers, products):

    for index, discrepancy_type in enumerate(
        DiscrepancyType, start=1
    ):

        po = generate_purchase_order(
            index, suppliers, products
        )

        gr = generate_goods_receipt(index, po)

        inv = generate_invoice(index, po, gr)

        po, receipts, invoices, ground_truth = (
            inject_discrepancy(
                po,
                gr,
                inv,
                products,
                discrepancy_type
            )
        )

        print("-" * 50)

        print(f"Scenario: {discrepancy_type.value}")
        print(f"PO: {po.po_id}")
        print(f"Receipts: {len(receipts)}")
        print(f"Invoices: {len(invoices)}")

        print(
            json.dumps(
                ground_truth,
                indent=4
            )
        )

def test_description_variations():

    descriptions = [
        "Nova Keyboard",
        "Atlas Monitor",
        "Orion Hard Drive",
        "Vertex Office Chair",
        "Nova Ethernet Cable",
        "Atlas Network Switch"
    ]

    for description in descriptions:

        print("-" * 50)

        print(f"Original: {description}")

        for _ in range(3):

            modified, method = (
                generate_description_variation(
                    description
                )
            )

            print(f"{method}: {modified}")

def test_invoice_variations(suppliers, products):

    po = generate_purchase_order(
        1, suppliers, products
    )

    gr = generate_goods_receipt(1, po)

    invoice = generate_invoice(1, po, gr)

    modified_invoice, variations = (
        apply_description_variations(
            invoice,
            variation_rate=1.0
        )
    )

    print("\nInvoice Description Variation Test")

    for variation in variations:

        print(
            f"Original: "
            f"{variation['original_description']}"
        )

        print(
            f"Modified: "
            f"{variation['modified_description']}"
        )

        print(
            f"Method: "
            f"{variation['variation_type']}"
        )

        print()

    assert (
        invoice.total_amount_cents
        == modified_invoice.total_amount_cents
    )

    for original, modified in zip(
        invoice.items,
        modified_invoice.items
    ):

        assert original.product_id == modified.product_id

        assert (
            original.quantity_billed
            == modified.quantity_billed
        )

        assert (
            original.unit_price_cents
            == modified.unit_price_cents
        )

        assert (
            original.line_total_cents
            == modified.line_total_cents
        )

    validate_transactions(
        [po],
        [gr],
        [modified_invoice]
    )

    print("Description variation tests passed.")

def main():

    random.seed(SEED)

    # Generate catalogs
    suppliers = generate_suppliers(NUM_SUPPLIERS)
    products = generate_products(NUM_PRODUCTS)

    # Validate catalogs
    assert len(suppliers) == NUM_SUPPLIERS
    assert len(products) == NUM_PRODUCTS

    assert len({
        s.supplier_id for s in suppliers
    }) == NUM_SUPPLIERS

    assert len({
        p.product_id for p in products
    }) == NUM_PRODUCTS

    assert len({
        p.sku for p in products
    }) == NUM_PRODUCTS

    assert len({
        p.product_name for p in products
    }) == NUM_PRODUCTS

    assert all(
        p.unit_price_cents > 0
        for p in products
    )

    # Generate complete dataset
    (
        purchase_orders,
        goods_receipts,
        invoices,
        ground_truth_records
    ) = generate_dataset(
        NUM_TRANSACTIONS,
        suppliers,
        products
    )

    # Export catalogs
    save_json(
        suppliers,
        DATA_DIR / "suppliers.json"
    )

    save_json(
        products,
        DATA_DIR / "products.json"
    )

    # Export transaction documents
    save_json(
        purchase_orders,
        DATA_DIR / "purchase_orders.json"
    )

    save_json(
        goods_receipts,
        DATA_DIR / "goods_receipts.json"
    )

    save_json(
        invoices,
        DATA_DIR / "invoices.json"
    )

    # Export ground truth separately
    save_json(
        ground_truth_records,
        GROUND_TRUTH_DIR / "reconciliation_labels.json"
    )

    # Display statistics
    print_dataset_summary(
        suppliers,
        products,
        purchase_orders,
        goods_receipts,
        invoices,
        ground_truth_records
    )

    print("\nDataset generation completed successfully.")


if __name__ == "__main__":
    main()
import random
import json
import pytest

from collections import Counter, defaultdict

from scripts.generate_data import (
    SEED,
    NUM_SUPPLIERS,
    NUM_PRODUCTS,
    NUM_TRANSACTIONS,
    DATA_DIR,
    GROUND_TRUTH_DIR,
    DiscrepancyType,
    generate_suppliers,
    generate_products,
    generate_dataset,
    generate_purchase_order,
    generate_goods_receipt,
    generate_invoice,
    apply_description_variations,
    Supplier,
    Product,
    PurchaseOrder,
    GoodsReceipt,
    Invoice
)

@pytest.fixture(scope="module")
def dataset():

    random.seed(SEED)

    suppliers = generate_suppliers(NUM_SUPPLIERS)
    products = generate_products(NUM_PRODUCTS)

    purchase_orders, goods_receipts, invoices, labels = (
        generate_dataset(
            NUM_TRANSACTIONS,
            suppliers,
            products
        )
    )

    return {
        "suppliers": suppliers,
        "products": products,
        "purchase_orders": purchase_orders,
        "goods_receipts": goods_receipts,
        "invoices": invoices,
        "labels": labels
    }

def test_dataset_counts(dataset):

    assert len(dataset["suppliers"]) == 20

    assert len(dataset["products"]) == 100

    assert len(dataset["purchase_orders"]) == 300

    assert len(dataset["goods_receipts"]) == 270

    assert len(dataset["invoices"]) == 330

    assert len(dataset["labels"]) == 300

def test_scenario_distribution(dataset):

    counts = Counter(
        label["discrepancy_type"]
        for label in dataset["labels"]
    )

    expected = {
        "valid": 120,
        "quantity_mismatch": 45,
        "price_mismatch": 45,
        "missing_receipt": 30,
        "duplicate_invoice": 30,
        "unmatched_product": 30
    }

    assert counts == expected

def test_unique_identifiers(dataset):

    entity_fields = {
        "suppliers": "supplier_id",
        "products": "product_id",
        "purchase_orders": "po_id",
        "goods_receipts": "receipt_id",
        "invoices": "invoice_id"
    }

    for entity, field in entity_fields.items():

        records = dataset[entity]

        ids = [
            getattr(record, field)
            for record in records
        ]

        assert len(ids) == len(set(ids)), (
            f"Duplicate IDs found in {entity}"
        )

def test_unique_line_item_ids(dataset):

    document_fields = {
        "purchase_orders": "po_item_id",
        "goods_receipts": "receipt_item_id",
        "invoices": "invoice_item_id"
    }

    for document_type, field in document_fields.items():

        ids = [
            getattr(item, field)
            for document in dataset[document_type]
            for item in document.items
        ]

        assert len(ids) == len(set(ids))

def test_referential_integrity(dataset):

    supplier_ids = {
        supplier.supplier_id
        for supplier in dataset["suppliers"]
    }

    product_ids = {
        product.product_id
        for product in dataset["products"]
    }

    po_lookup = {
        po.po_id: po
        for po in dataset["purchase_orders"]
    }

    for po in dataset["purchase_orders"]:

        assert po.supplier_id in supplier_ids

        for item in po.items:

            assert item.product_id in product_ids

    for receipt in dataset["goods_receipts"]:

        assert receipt.po_id in po_lookup

        po = po_lookup[receipt.po_id]

        assert receipt.receipt_date >= po.order_date

        for item in receipt.items:

            assert item.product_id in product_ids

    for invoice in dataset["invoices"]:

        assert invoice.po_id in po_lookup

        assert invoice.supplier_id in supplier_ids

        po = po_lookup[invoice.po_id]

        assert invoice.supplier_id == po.supplier_id

        assert invoice.invoice_date >= po.order_date

        for item in invoice.items:

            assert item.product_id in product_ids

def test_purchase_order_totals(dataset):

    for po in dataset["purchase_orders"]:

        for item in po.items:

            assert item.line_total_cents == (
                item.quantity_ordered
                * item.unit_price_cents
            )

        expected_total = sum(
            item.line_total_cents
            for item in po.items
        )

        assert po.total_amount_cents == expected_total

def test_invoice_totals(dataset):

    for invoice in dataset["invoices"]:

        for item in invoice.items:

            assert item.line_total_cents == (
                item.quantity_billed
                * item.unit_price_cents
            )

        expected_total = sum(
            item.line_total_cents
            for item in invoice.items
        )

        assert invoice.total_amount_cents == expected_total

@pytest.fixture(scope="module")
def document_lookup(dataset):

    po_lookup = {
        po.po_id: po
        for po in dataset["purchase_orders"]
    }

    receipt_lookup = defaultdict(list)
    invoice_lookup = defaultdict(list)

    for receipt in dataset["goods_receipts"]:

        receipt_lookup[receipt.po_id].append(receipt)

    for invoice in dataset["invoices"]:

        invoice_lookup[invoice.po_id].append(invoice)

    return po_lookup, receipt_lookup, invoice_lookup

@pytest.mark.parametrize(
    "scenario",
    list(DiscrepancyType)
)
def test_discrepancy_correctness(
    dataset,
    document_lookup,
    scenario
):

    po_lookup, receipt_lookup, invoice_lookup = (
        document_lookup
    )

    labels = [
        label
        for label in dataset["labels"]
        if label["discrepancy_type"] == scenario.value
    ]

    assert labels, f"No records for {scenario.value}"

    for label in labels:

        po_id = label["po_id"]

        po = po_lookup[po_id]
        receipts = receipt_lookup[po_id]
        invoices = invoice_lookup[po_id]

        assert set(label["invoice_ids"]) == {
            inv.invoice_id for inv in invoices
        }

        assert label["is_matched"] == (
            scenario == DiscrepancyType.VALID
        )

        # Check expected document counts
        expected_receipts = (
            0 if scenario == DiscrepancyType.MISSING_RECEIPT
            else 1
        )

        expected_invoices = (
            2 if scenario == DiscrepancyType.DUPLICATE_INVOICE
            else 1
        )

        assert len(receipts) == expected_receipts
        assert len(invoices) == expected_invoices

        po_items = {
            item.product_id: item
            for item in po.items
        }

        # Receipts should match ordered quantities
        for receipt in receipts:

            received = {
                item.product_id: item.quantity_received
                for item in receipt.items
            }

            ordered = {
                item.product_id: item.quantity_ordered
                for item in po.items
            }

            assert received == ordered

        for invoice in invoices:

            inv_items = {
                item.product_id: item
                for item in invoice.items
            }

            missing_products = (
                po_items.keys() - inv_items.keys()
            )

            extra_products = (
                inv_items.keys() - po_items.keys()
            )

            common_products = (
                po_items.keys() & inv_items.keys()
            )

            quantity_errors = [
                product_id
                for product_id in common_products
                if (
                    po_items[product_id].quantity_ordered
                    != inv_items[product_id].quantity_billed
                )
            ]

            price_errors = [
                product_id
                for product_id in common_products
                if (
                    po_items[product_id].unit_price_cents
                    != inv_items[product_id].unit_price_cents
                )
            ]

            if scenario == DiscrepancyType.QUANTITY_MISMATCH:

                assert len(quantity_errors) == 1
                assert not price_errors
                assert not missing_products
                assert not extra_products

                product_id = quantity_errors[0]
                details = label["details"]

                assert details["product_id"] == product_id

                assert details["expected_quantity"] == (
                    po_items[product_id].quantity_ordered
                )

                assert details["actual_quantity"] == (
                    inv_items[product_id].quantity_billed
                )

                assert details["difference"] == (
                    details["actual_quantity"]
                    - details["expected_quantity"]
                )

            elif scenario == DiscrepancyType.PRICE_MISMATCH:

                assert len(price_errors) == 1
                assert not quantity_errors
                assert not missing_products
                assert not extra_products

                product_id = price_errors[0]
                details = label["details"]

                assert details["product_id"] == product_id

                assert details["expected_price_cents"] == (
                    po_items[product_id].unit_price_cents
                )

                assert details["actual_price_cents"] == (
                    inv_items[product_id].unit_price_cents
                )

                assert details["difference_cents"] == (
                    details["actual_price_cents"]
                    - details["expected_price_cents"]
                )

            elif scenario == DiscrepancyType.UNMATCHED_PRODUCT:

                assert len(missing_products) == 1
                assert len(extra_products) == 1
                assert not quantity_errors
                assert not price_errors

                assert label["details"]["expected_product_id"] in (
                    missing_products
                )

                assert label["details"]["actual_product_id"] in (
                    extra_products
                )

            else:

                assert not quantity_errors
                assert not price_errors
                assert not missing_products
                assert not extra_products

        if scenario == DiscrepancyType.DUPLICATE_INVOICE:

            first, second = invoices

            assert first.invoice_id != second.invoice_id

            assert first.invoice_number == second.invoice_number

            assert first.supplier_id == second.supplier_id

            assert first.total_amount_cents == (
                second.total_amount_cents
            )

            assert {
                first.invoice_id,
                second.invoice_id
            } == {
                label["details"]["original_invoice_id"],
                label["details"]["duplicate_invoice_id"]
            }

def test_description_variations(dataset):

    random.seed(SEED)

    po = generate_purchase_order(
        1,
        dataset["suppliers"],
        dataset["products"]
    )

    gr = generate_goods_receipt(1, po)

    invoice = generate_invoice(1, po, gr)

    original_data = invoice.model_dump()

    modified, variations = (
        apply_description_variations(
            invoice,
            variation_rate=1.0
        )
    )

    assert len(variations) == len(invoice.items)

    # Ensure the original invoice was not modified
    assert invoice.model_dump() == original_data

    assert invoice.total_amount_cents == (
        modified.total_amount_cents
    )

    for original, changed in zip(
        invoice.items, modified.items
    ):

        assert original.description != changed.description

        original_fields = original.model_dump(
            exclude={"description"}
        )

        changed_fields = changed.model_dump(
            exclude={"description"}
        )

        assert original_fields == changed_fields

def test_description_variation_rate(dataset):

    total_items = sum(
        len(invoice.items)
        for invoice in dataset["invoices"]
    )

    total_variations = sum(
        len(label["description_variations"])
        for label in dataset["labels"]
    )

    actual_rate = total_variations / total_items

    assert 0.30 <= actual_rate <= 0.50

def test_product_mappings(dataset):

    invoice_lookup = {
        invoice.invoice_id: invoice
        for invoice in dataset["invoices"]
    }

    expected = {
        (invoice.invoice_id, item.invoice_item_id):
        item.product_id

        for invoice in dataset["invoices"]
        for item in invoice.items
    }

    actual = {}

    for label in dataset["labels"]:

        for mapping in label["product_mappings"]:

            invoice_id = mapping["invoice_id"]

            assert invoice_id in invoice_lookup

            key = (
                invoice_id,
                mapping["invoice_item_id"]
            )

            assert key not in actual

            actual[key] = mapping["canonical_product_id"]

    assert actual == expected

def test_reproducibility():

    def generate_snapshot():

        random.seed(SEED)

        suppliers = generate_suppliers(NUM_SUPPLIERS)
        products = generate_products(NUM_PRODUCTS)

        pos, receipts, invoices, labels = (
            generate_dataset(
                20,
                suppliers,
                products
            )
        )

        return {
            "suppliers": [
                s.model_dump(mode="json")
                for s in suppliers
            ],
            "products": [
                p.model_dump(mode="json")
                for p in products
            ],
            "purchase_orders": [
                po.model_dump(mode="json")
                for po in pos
            ],
            "goods_receipts": [
                gr.model_dump(mode="json")
                for gr in receipts
            ],
            "invoices": [
                inv.model_dump(mode="json")
                for inv in invoices
            ],
            "labels": labels
        }

    first = generate_snapshot()
    second = generate_snapshot()

    assert first == second

@pytest.mark.parametrize(
    "filename, model, expected_count",
    [
        ("suppliers.json", Supplier, 20),
        ("products.json", Product, 100),
        ("purchase_orders.json", PurchaseOrder, 300),
        ("goods_receipts.json", GoodsReceipt, 270),
        ("invoices.json", Invoice, 330)
    ]
)
def test_exported_json(
    filename,
    model,
    expected_count
):

    path = DATA_DIR / filename

    assert path.exists(), f"Missing file: {filename}"

    with open(path, encoding="utf-8") as file:

        records = json.load(file)

    assert len(records) == expected_count

    for record in records:

        model.model_validate(record)

def test_exported_ground_truth(dataset):

    path = (
        GROUND_TRUTH_DIR
        / "reconciliation_labels.json"
    )

    assert path.exists()

    with open(path, encoding="utf-8") as file:

        labels = json.load(file)

    assert len(labels) == 300

    assert labels == dataset["labels"]
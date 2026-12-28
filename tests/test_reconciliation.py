import pytest

from datetime import date
from pathlib import Path

from app.database.connection import get_connection

import numpy as np

from datetime import timedelta

from app.reconciliation.product_resolver import (
    PurchaseOrderProductResolver,
)

from app.reconciliation.engine import reconcile_invoice

from app.matching.models import MatchStatus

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

from app.matching.config import (
    MatchingConfig,
    MatchingStrategy,
)

from app.matching.config import (
    MatchingConfig,
    MatchingStrategy,
    load_production_matching_config,
)

from app.reconciliation.engine import (
    reconcile_all_invoices,
)

from app.reconciliation.rules import (
    calculate_received_quantities,
    calculate_previous_billed_quantities,
    check_duplicate_invoice,
    validate_invoice,
)

from app.reconciliation.engine import (
    validate_purchase_order,
    validate_receipts,
    get_eligible_receipts,
    get_previous_invoices,
)

from app.reconciliation import engine

from app.reconciliation.matcher import (
    resolve_po_item,
    match_invoice_item,
    match_receipt_item,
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

    assert result.status == ReconciliationStatus.MATCHED

    assert exception_types(result) == set()

    assert result.total_disputed_amount_cents == 0

    assert len(result.matched_items) == 1

    matched_item = result.matched_items[0]

    assert matched_item.matching_status == MatchingStatus.MATCHED

    assert matched_item.matching_method == "EXACT_DESCRIPTION"

    assert matched_item.matching_confidence == 1.0

    assert matched_item.original_product_id is None

    assert (
        matched_item.product_id
        == transaction["product"].product_id
    )

    assert matched_item.supported_quantity == 100

    assert matched_item.unsupported_quantity == 0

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

class IntegrationEmbeddingModel:

    def __init__(self):

        self.encode_calls = 0

        self.vectors = {
            "test product": [1.0, 0.0, 0.0],
            "test prodct": [0.99, 0.01, 0.0],
            "tset product": [0.98, 0.02, 0.0],
            "unauthorized product": [0.0, 1.0, 0.0],
            "industrial water pump": [-1.0, 0.0, 0.0],
        }

    def encode(
        self,
        sentences,
        *,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    ):

        self.encode_calls += 1

        embeddings = np.asarray(
            [
                self.vectors.get(
                    sentence.lower(),
                    [0.0, 0.0, 0.0],
                )
                for sentence in sentences
            ],
            dtype=np.float32,
        )

        if normalize_embeddings:

            norms = np.linalg.norm(
                embeddings,
                axis=1,
                keepdims=True,
            )

            embeddings = embeddings / np.maximum(
                norms,
                1e-12,
            )

        return embeddings

class FailingEmbeddingModel:

    def encode(self, sentences, **kwargs):

        raise RuntimeError(
            "Simulated embedding model failure"
        )

def update_invoice_item(invoice, **updates):

    item = invoice.items[0].model_copy(
        update=updates
    )

    return invoice.model_copy(
        update={"items": [item]}
    )


def update_receipt_item(receipt, **updates):

    item = receipt.items[0].model_copy(
        update=updates
    )

    return receipt.model_copy(
        update={"items": [item]}
    )

@pytest.fixture
def integration_model(monkeypatch):

    model = IntegrationEmbeddingModel()

    original_init = PurchaseOrderProductResolver.__init__

    def patched_init(
        self,
        purchase_order,
        model=None,
        config=None,
    ):

        original_init(
            self,
            purchase_order=purchase_order,
            model=embedding_model,
            config=(
                config
                if config is not None
                else MatchingConfig(
                    strategy=MatchingStrategy.HYBRID
                )
            ),
        )

    embedding_model = model

    monkeypatch.setattr(
        PurchaseOrderProductResolver,
        "__init__",
        patched_init,
    )

    return embedding_model

def test_hybrid_invoice_typo(
    conn,
    transaction,
    integration_model,
):

    invoice = update_invoice_item(
        transaction["invoice"],
        product_id=None,
        description="Test Prodct",
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"],
    )

    assert result.status == ReconciliationStatus.MATCHED

    assert result.exceptions == []

    assert result.total_disputed_amount_cents == 0

    matched = result.matched_items[0]

    assert matched.matching_status == MatchingStatus.MATCHED

    assert matched.matching_method == "HYBRID"

    assert matched.original_product_id is None

    assert (
        matched.product_id
        == transaction["product"].product_id
    )

    assert matched.matching_confidence is not None

    assert matched.matching_confidence >= 0.85

    assert matched.supported_quantity == 100

    assert matched.unsupported_quantity == 0

    assert integration_model.encode_calls > 0

def test_receipt_missing_product_id(
    conn,
    transaction,
):

    receipt = update_receipt_item(
        transaction["receipt"],
        product_id=None,
    )

    result = save_and_reconcile(
        conn,
        transaction["invoice"],
        receipt,
    )

    assert result.status == ReconciliationStatus.MATCHED

    assert result.exceptions == []

    assert result.total_disputed_amount_cents == 0

    matched = result.matched_items[0]

    assert matched.quantity_received == 100

    assert matched.supported_quantity == 100

    assert (
        receipt.receipt_id
        in matched.evidence.receipt_ids
    )

    assert (
        receipt.items[0].receipt_item_id
        in matched.evidence.receipt_item_ids
    )

def test_hybrid_receipt_typo(
    conn,
    transaction,
    integration_model,
):

    receipt = update_receipt_item(
        transaction["receipt"],
        product_id=None,
        description="Test Prodct",
    )

    result = save_and_reconcile(
        conn,
        transaction["invoice"],
        receipt,
    )

    assert result.status == ReconciliationStatus.MATCHED

    assert result.exceptions == []

    matched = result.matched_items[0]

    assert matched.quantity_received == 100

    assert matched.supported_quantity == 100

    assert matched.unsupported_quantity == 0

    assert (
        receipt.items[0].receipt_item_id
        in matched.evidence.receipt_item_ids
    )

    assert integration_model.encode_calls > 0

def create_historical_invoice(
    invoice,
    quantity=60,
    product_id=None,
    description="Test Product",
):

    original_item = invoice.items[0]

    line_total = (
        quantity * original_item.unit_price_cents
    )

    previous_item = original_item.model_copy(
        update={
            "invoice_item_id": "INV-ITEM-HISTORICAL",
            "product_id": product_id,
            "description": description,
            "quantity_billed": quantity,
            "line_total_cents": line_total,
        }
    )

    return invoice.model_copy(
        update={
            "invoice_id": "INV-HISTORICAL",
            "invoice_number": "HISTORICAL-001",
            "invoice_date": (
                invoice.invoice_date
                - timedelta(days=1)
            ),
            "items": [previous_item],
            "total_amount_cents": line_total,
        }
    )

def test_historical_invoice_missing_product_id(
    conn,
    transaction,
):

    invoice = transaction["invoice"]

    previous = create_historical_invoice(
        invoice,
        quantity=60,
    )

    insert_invoice(conn, previous)

    current = update_invoice_item(
        invoice,
        quantity_billed=40,
        line_total_cents=100000,
    )

    current = current.model_copy(
        update={"total_amount_cents": 100000}
    )

    result = save_and_reconcile(
        conn,
        current,
        transaction["receipt"],
    )

    assert result.status == ReconciliationStatus.MATCHED

    assert result.exceptions == []

    matched = result.matched_items[0]

    assert matched.quantity_received == 100

    assert matched.quantity_previously_billed == 60

    assert matched.supported_quantity == 40

    assert matched.unsupported_quantity == 0

    assert (
        previous.invoice_id
        in matched.evidence.invoice_ids
    )

    assert (
        previous.items[0].invoice_item_id
        in matched.evidence.invoice_item_ids
    )

def test_hybrid_historical_overbilling(
    conn,
    transaction,
    integration_model,
):

    invoice = transaction["invoice"]

    previous = create_historical_invoice(
        invoice,
        quantity=60,
        description="Test Prodct",
    )

    insert_invoice(conn, previous)

    current = update_invoice_item(
        invoice,
        quantity_billed=70,
        line_total_cents=175000,
    )

    current = current.model_copy(
        update={"total_amount_cents": 175000}
    )

    result = save_and_reconcile(
        conn,
        current,
        transaction["receipt"],
    )

    assert result.status == ReconciliationStatus.EXCEPTION

    assert exception_types(result) == {
        ExceptionType.QUANTITY_MISMATCH
    }

    matched = result.matched_items[0]

    assert matched.quantity_received == 100

    assert matched.quantity_previously_billed == 60

    assert matched.supported_quantity == 40

    assert matched.unsupported_quantity == 30

    assert result.total_disputed_amount_cents == 75000

    assert (
        previous.invoice_id
        in matched.evidence.invoice_ids
    )

def test_invoice_conflicting_description(
    conn,
    transaction,
):

    invoice = update_invoice_item(
        transaction["invoice"],
        description="Industrial Water Pump",
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"],
    )

    assert (
        result.status
        == ReconciliationStatus.REVIEW_REQUIRED
    )

    matched = result.matched_items[0]

    assert (
        matched.matching_status
        == MatchingStatus.AMBIGUOUS
    )

    assert matched.po_item_id is None

    assert result.total_disputed_amount_cents is None

    assert result.validation_issues

def test_unresolved_receipt_requires_review(
    conn,
    transaction,
    integration_model,
):

    receipt = update_receipt_item(
        transaction["receipt"],
        product_id=None,
        description="Industrial Water Pump",
    )

    result = save_and_reconcile(
        conn,
        transaction["invoice"],
        receipt,
    )

    assert (
        result.status
        == ReconciliationStatus.REVIEW_REQUIRED
    )

    assert any(
        "Unresolved receipt item" in issue
        for issue in result.validation_issues
    )

    assert result.total_disputed_amount_cents is None

    matched = result.matched_items[0]

    assert (
        receipt.items[0].receipt_item_id
        not in matched.evidence.receipt_item_ids
    )

def test_unresolved_history_requires_review(
    conn,
    transaction,
    integration_model,
):

    previous = create_historical_invoice(
        transaction["invoice"],
        quantity=60,
        description="Industrial Water Pump",
    )

    insert_invoice(conn, previous)

    result = save_and_reconcile(
        conn,
        transaction["invoice"],
        transaction["receipt"],
    )

    assert (
        result.status
        == ReconciliationStatus.REVIEW_REQUIRED
    )

    assert any(
        "Unresolved previous invoice item" in issue
        for issue in result.validation_issues
    )

    assert result.total_disputed_amount_cents is None

def test_model_failure_requires_review(
    conn,
    transaction,
    monkeypatch,
):

    original_init = PurchaseOrderProductResolver.__init__

    def patched_init(
        self,
        purchase_order,
        model=None,
        config=None,
    ):

        original_init(
            self,
            purchase_order=purchase_order,
            model=FailingEmbeddingModel(),
            config=MatchingConfig(
                strategy=MatchingStrategy.HYBRID
            ),
        )

    monkeypatch.setattr(
        PurchaseOrderProductResolver,
        "__init__",
        patched_init,
    )

    invoice = update_invoice_item(
        transaction["invoice"],
        product_id=None,
        description="Test Prodct",
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"],
    )

    assert (
        result.status
        == ReconciliationStatus.REVIEW_REQUIRED
    )

    matched = result.matched_items[0]

    assert (
        matched.matching_status
        == MatchingStatus.AMBIGUOUS
    )

    assert matched.po_item_id is None

    assert result.total_disputed_amount_cents is None

    assert matched.matching_reason is not None
    assert "failed" in matched.matching_reason.lower()

def test_resolver_matching_cache(transaction):

    model = IntegrationEmbeddingModel()

    resolver = PurchaseOrderProductResolver(
        purchase_order=transaction["po"],
        model=model,
        config=MatchingConfig(
            strategy=MatchingStrategy.HYBRID
        ),
    )

    first = resolver.resolve(
        description="Test Prodct",
        product_id=None,
        unit_of_measure="EA",
    )

    calls_after_first = model.encode_calls

    assert calls_after_first > 0

    second = resolver.resolve(
        description="Test Prodct",
        product_id=None,
        unit_of_measure="EA",
    )

    third = resolver.resolve(
        description="Test Prodct",
        product_id=None,
        unit_of_measure="EA",
    )

    assert first.status == MatchStatus.MATCHED

    assert first == second

    assert second == third

    assert model.encode_calls == calls_after_first

    assert first is not second

def test_default_fuzzy_invoice_typo(
    conn,
    transaction,
):

    invoice = update_invoice_item(
        transaction["invoice"],
        product_id=None,
        description="Test Prodct",
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"],
    )

    assert result.status == ReconciliationStatus.MATCHED

    assert result.exceptions == []

    assert result.total_disputed_amount_cents == 0

    matched = result.matched_items[0]

    assert matched.matching_status == MatchingStatus.MATCHED

    assert matched.matching_method == "FUZZY"

    assert matched.product_id == (
        transaction["po"].items[0].product_id
    )

def test_default_fuzzy_does_not_use_embeddings(
    transaction,
):

    model = IntegrationEmbeddingModel()

    resolver = PurchaseOrderProductResolver(
        purchase_order=transaction["po"],
        model=model,
    )

    result = resolver.resolve(
        description="Test Prodct",
        product_id=None,
        unit_of_measure="EA",
    )

    assert result.status.value == "MATCHED"

    assert result.method.value == "FUZZY"

    assert model.encode_calls == 0

def test_default_fuzzy_independent_of_embedding_model(
    transaction,
):

    resolver = PurchaseOrderProductResolver(
        purchase_order=transaction["po"],
        model=FailingEmbeddingModel(),
    )

    result = resolver.resolve(
        description="Test Prodct",
        product_id=None,
        unit_of_measure="EA",
    )

    assert result.status.value == "MATCHED"

    assert result.method.value == "FUZZY"

def test_batch_matching_configuration_propagation(
    conn,
    monkeypatch,
):

    from app.reconciliation import engine

    config = MatchingConfig(
        strategy=MatchingStrategy.EXACT
    )

    received = []

    expected_ids = [
        "TEST-INV-001",
        "TEST-INV-002",
    ]

    monkeypatch.setattr(
        engine,
        "get_all_invoice_ids",
        lambda connection: expected_ids,
    )

    def fake_reconcile_invoice(
        conn,
        invoice_id,
        model=None,
        matching_config=None,
    ):

        received.append({
            "invoice_id": invoice_id,
            "config": matching_config,
        })

        return invoice_id

    monkeypatch.setattr(
        engine,
        "reconcile_invoice",
        fake_reconcile_invoice,
    )

    results = engine.reconcile_all_invoices(
        conn=conn,
        matching_config=config,
    )

    assert results == expected_ids

    assert len(received) == 2

    assert all(
        record["config"] is config
        for record in received
    )

def test_explicit_exact_matching_strategy(transaction):

    purchase_order = transaction["po"]

    resolver = PurchaseOrderProductResolver(
        purchase_order=purchase_order,
        config=MatchingConfig(
            strategy=MatchingStrategy.EXACT
        ),
    )

    result = resolver.resolve(
        description="Test Prodct",
        product_id=None,
        unit_of_measure="EA",
    )

    assert result.status.value == "UNMATCHED"

    assert result.matched_product_id is None


def test_production_fuzzy_matching_strategy(transaction):

    purchase_order = transaction["po"]

    resolver = PurchaseOrderProductResolver(
        purchase_order=purchase_order,
        config=load_production_matching_config(),
    )

    result = resolver.resolve(
        description="Test Prodct",
        product_id=None,
        unit_of_measure="EA",
    )

    assert result.status.value == "MATCHED"

    assert result.method.value == "FUZZY"

    assert result.matched_product_id == (
        purchase_order.items[0].product_id
    )

def test_batch_embedding_model_propagation(
    conn,
    monkeypatch,
):

    from app.reconciliation import engine

    embedding_model = IntegrationEmbeddingModel()

    received_models = []

    monkeypatch.setattr(
        engine,
        "get_all_invoice_ids",
        lambda connection: ["INV-TEST-001"],
    )

    def fake_reconcile_invoice(
        conn,
        invoice_id,
        model=None,
        matching_config=None,
    ):

        received_models.append(model)

        return invoice_id

    monkeypatch.setattr(
        engine,
        "reconcile_invoice",
        fake_reconcile_invoice,
    )

    engine.reconcile_all_invoices(
        conn=conn,
        matching_config=MatchingConfig(
            strategy=MatchingStrategy.HYBRID
        ),
        model=embedding_model,
    )

    assert len(received_models) == 1

    assert received_models[0] is embedding_model

def test_invoice_matching_configuration_propagation(
    conn,
    transaction,
    monkeypatch,
):

    config = MatchingConfig(
        strategy=MatchingStrategy.EXACT
    )

    received_configs = []

    original_init = PurchaseOrderProductResolver.__init__

    def patched_init(
        self,
        purchase_order,
        model=None,
        config=None,
    ):

        received_configs.append(config)

        original_init(
            self,
            purchase_order=purchase_order,
            model=model,
            config=config,
        )

    monkeypatch.setattr(
        PurchaseOrderProductResolver,
        "__init__",
        patched_init,
    )

    # Use the same transaction persistence helper
    # used by the existing reconciliation tests.

@pytest.mark.parametrize(
    "invalid_field,invalid_value",
    [
        ("product_id", "UNKNOWN-PRODUCT"),
        ("unit_of_measure", "BOX"),
    ],
)
def test_received_quantities_ignore_invalid_items(
    transaction,
    invalid_field,
    invalid_value,
):

    po = transaction["po"]
    receipt = transaction["receipt"]

    invalid_item = receipt.items[0].model_copy(
        update={invalid_field: invalid_value}
    )

    invalid_receipt = receipt.model_copy(
        update={"items": [invalid_item]}
    )

    assert calculate_received_quantities(
        po,
        [invalid_receipt],
    ) == {}


def test_received_quantities_ignore_unrelated_po(
    transaction,
):

    receipt = transaction["receipt"].model_copy(
        update={"po_id": "OTHER-PO"}
    )

    assert calculate_received_quantities(
        transaction["po"],
        [receipt],
    ) == {}


def test_received_quantities_empty_receipts(
    transaction,
):

    assert calculate_received_quantities(
        transaction["po"],
        [],
    ) == {}

@pytest.mark.parametrize(
    "field,value",
    [
        ("po_id", "OTHER-PO"),
        ("supplier_id", "OTHER-SUPPLIER"),
    ],
)
def test_previous_quantities_ignore_unrelated_invoices(
    transaction,
    field,
    value,
):

    invoice = transaction["invoice"].model_copy(
        update={field: value}
    )

    assert calculate_previous_billed_quantities(
        transaction["po"],
        [invoice],
    ) == {}


def test_previous_quantities_ignore_excluded_invoice(
    transaction,
):

    invoice = transaction["invoice"]

    assert calculate_previous_billed_quantities(
        transaction["po"],
        [invoice],
        excluded_invoice_ids={invoice.invoice_id},
    ) == {}


@pytest.mark.parametrize(
    "field,value",
    [
        ("product_id", "UNKNOWN-PRODUCT"),
        ("unit_of_measure", "BOX"),
    ],
)
def test_previous_quantities_ignore_invalid_items(
    transaction,
    field,
    value,
):

    invoice = transaction["invoice"]

    invalid_item = invoice.items[0].model_copy(
        update={field: value}
    )

    invalid_invoice = invoice.model_copy(
        update={"items": [invalid_item]}
    )

    assert calculate_previous_billed_quantities(
        transaction["po"],
        [invalid_invoice],
    ) == {}


def test_previous_quantities_accumulate_multiple_invoices(
    transaction,
):

    invoice = transaction["invoice"]

    first = make_invoice(
        invoice,
        quantity=30,
        invoice_id="INV-FIRST",
    )

    second = make_invoice(
        invoice,
        quantity=40,
        invoice_id="INV-SECOND",
    )

    result = calculate_previous_billed_quantities(
        transaction["po"],
        [first, second],
    )

    assert result == {
        "PO-ITEM-TEST": 70
    }

@pytest.mark.parametrize(
    "updates",
    [
        {},
        {
            "invoice_id": "INV-OTHER",
            "supplier_id": "OTHER-SUPPLIER",
        },
        {
            "invoice_id": "INV-OTHER",
            "invoice_number": "OTHER-BILL",
        },
    ],
)
def test_duplicate_invoice_false_positive_prevention(
    transaction,
    updates,
):

    invoice = transaction["invoice"]

    other = invoice.model_copy(
        update=updates
    )

    assert check_duplicate_invoice(
        invoice,
        [other],
    ) is None


def test_multiple_duplicate_invoices(
    transaction,
):

    invoice = transaction["invoice"]

    duplicate_one = invoice.model_copy(
        update={"invoice_id": "INV-DUP-001"}
    )

    duplicate_two = invoice.model_copy(
        update={"invoice_id": "INV-DUP-002"}
    )

    result = check_duplicate_invoice(
        invoice,
        [invoice, duplicate_one, duplicate_two],
    )

    assert result is not None

    assert result.exception_type == (
        ExceptionType.DUPLICATE_INVOICE
    )

    assert result.expected_value == 1
    assert result.actual_value == 3
    assert result.difference == 2

    assert set(result.evidence.invoice_ids) == {
        invoice.invoice_id,
        "INV-DUP-001",
        "INV-DUP-002",
    }

@pytest.mark.parametrize(
    "field,value,expected_issue",
    [
        (
            "po_id",
            "OTHER-PO",
            "Purchase order ID mismatch",
        ),
        (
            "supplier_id",
            "OTHER-SUPPLIER",
            "Supplier ID mismatch",
        ),
        (
            "currency",
            "EUR",
            "Currency mismatch",
        ),
        (
            "total_amount_cents",
            250001,
            "Incorrect invoice document total",
        ),
    ],
)
def test_invoice_validation_header_mismatch(
    transaction,
    field,
    value,
    expected_issue,
):

    invoice = transaction["invoice"].model_copy(
        update={field: value}
    )

    issues = validate_invoice(
        invoice,
        transaction["po"],
    )

    assert expected_issue in issues


def test_invoice_validation_incorrect_line_total(
    transaction,
):

    invoice = transaction["invoice"]

    item = invoice.items[0].model_copy(
        update={"line_total_cents": 250001}
    )

    invalid_invoice = invoice.model_copy(
        update={
            "items": [item],
            "total_amount_cents": 250001,
        }
    )

    issues = validate_invoice(
        invalid_invoice,
        transaction["po"],
    )

    assert issues == [
        "Incorrect line total: INV-ITEM-TEST"
    ]


def test_invoice_validation_multiple_issues(
    transaction,
):

    invoice = transaction["invoice"].model_copy(
        update={
            "po_id": "OTHER-PO",
            "supplier_id": "OTHER-SUPPLIER",
            "currency": "EUR",
            "total_amount_cents": 1,
        }
    )

    issues = validate_invoice(
        invoice,
        transaction["po"],
    )

    assert set(issues) == {
        "Purchase order ID mismatch",
        "Supplier ID mismatch",
        "Currency mismatch",
        "Incorrect invoice document total",
    }

def test_invalid_po_line_total(transaction):

    po = transaction["po"]

    item = po.items[0].model_copy(
        update={"line_total_cents": 250001}
    )

    invalid_po = po.model_copy(
        update={
            "items": [item],
            "total_amount_cents": 250001,
        }
    )

    assert validate_purchase_order(invalid_po) == [
        "Incorrect PO line total: PO-ITEM-TEST"
    ]


def test_invalid_po_document_total(transaction):

    po = transaction["po"].model_copy(
        update={"total_amount_cents": 250001}
    )

    assert validate_purchase_order(po) == [
        "Incorrect purchase order total"
    ]


def test_invalid_po_line_and_document_total(transaction):

    po = transaction["po"]

    item = po.items[0].model_copy(
        update={"line_total_cents": 250001}
    )

    invalid_po = po.model_copy(
        update={"items": [item]}
    )

    assert set(validate_purchase_order(invalid_po)) == {
        "Incorrect PO line total: PO-ITEM-TEST",
        "Incorrect purchase order total",
    }

def test_receipt_unit_mismatch_validation(transaction):

    receipt = transaction["receipt"]

    item = receipt.items[0].model_copy(
        update={"unit_of_measure": "BOX"}
    )

    invalid_receipt = receipt.model_copy(
        update={"items": [item]}
    )

    assert validate_receipts(
        transaction["po"],
        [invalid_receipt],
    ) == [
        "Receipt unit mismatch: GRN-ITEM-TEST"
    ]


def test_valid_receipt_without_explicit_resolver(transaction):

    assert validate_receipts(
        transaction["po"],
        [transaction["receipt"]],
    ) == []

def test_engine_missing_purchase_order(
    conn,
    transaction,
    monkeypatch,
):

    invoice = transaction["invoice"]

    insert_invoice(conn, invoice)
    conn.commit()

    monkeypatch.setattr(
        engine,
        "get_transaction_bundle",
        lambda *args, **kwargs: None,
    )

    with pytest.raises(
        ValueError,
        match="Purchase order not found: PO-TEST",
    ):
        reconcile_invoice(
            conn,
            invoice.invoice_id,
        )

def test_invoice_predates_purchase_order(
    conn,
    transaction,
):

    invoice = transaction["invoice"].model_copy(
        update={"invoice_date": date(2025, 12, 31)}
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"],
    )

    assert result.status == ReconciliationStatus.REVIEW_REQUIRED

    assert "Invoice predates purchase order" in (
        result.validation_issues
    )

    assert result.total_disputed_amount_cents is None


def test_receipt_predates_purchase_order(
    conn,
    transaction,
):

    receipt = transaction["receipt"].model_copy(
        update={"receipt_date": date(2025, 12, 31)}
    )

    result = save_and_reconcile(
        conn,
        transaction["invoice"],
        receipt,
    )

    assert result.status == ReconciliationStatus.REVIEW_REQUIRED

    assert (
        "Receipt predates purchase order: GRN-TEST"
        in result.validation_issues
    )

    assert result.total_disputed_amount_cents is None

def test_receipt_eligibility_boundaries(transaction):

    invoice = transaction["invoice"]
    receipt = transaction["receipt"]

    same_day = receipt.model_copy(
        update={
            "receipt_id": "GRN-SAME-DAY",
            "receipt_date": invoice.invoice_date,
        }
    )

    future = receipt.model_copy(
        update={
            "receipt_id": "GRN-FUTURE",
            "receipt_date": (
                invoice.invoice_date + timedelta(days=1)
            ),
        }
    )

    unrelated = receipt.model_copy(
        update={
            "receipt_id": "GRN-OTHER",
            "po_id": "OTHER-PO",
        }
    )

    result = get_eligible_receipts(
        invoice,
        [receipt, same_day, future, unrelated],
    )

    assert result == [receipt, same_day]

def test_previous_invoice_ordering_boundaries(transaction):

    invoice = transaction["invoice"]

    earlier = invoice.model_copy(
        update={
            "invoice_id": "INV-EARLIER",
            "invoice_date": (
                invoice.invoice_date - timedelta(days=1)
            ),
        }
    )

    same_day_before = invoice.model_copy(
        update={"invoice_id": "INV-AAA"}
    )

    same_day_after = invoice.model_copy(
        update={"invoice_id": "INV-ZZZ"}
    )

    future = invoice.model_copy(
        update={
            "invoice_id": "INV-FUTURE",
            "invoice_date": (
                invoice.invoice_date + timedelta(days=1)
            ),
        }
    )

    unrelated = earlier.model_copy(
        update={"po_id": "OTHER-PO"}
    )

    result = get_previous_invoices(
        invoice,
        [
            earlier,
            same_day_before,
            same_day_after,
            future,
            unrelated,
            invoice,
        ],
    )

    assert result == [earlier, same_day_before]

def test_unknown_financial_impact_requires_review(
    conn,
    transaction,
    monkeypatch,
):

    monkeypatch.setattr(
        engine,
        "calculate_total_disputed_amount",
        lambda *args, **kwargs: None,
    )

    result = save_and_reconcile(
        conn,
        transaction["invoice"],
        transaction["receipt"],
    )

    assert result.status == ReconciliationStatus.REVIEW_REQUIRED

    assert result.total_disputed_amount_cents is None

    assert result.validation_issues == [
        "Unable to calculate reliable disputed amount"
    ]

def test_validation_issues_override_exception_status(
    conn,
    transaction,
):

    invoice = make_invoice(
        transaction["invoice"],
        quantity=120,
        price=3000,
    )

    invoice = invoice.model_copy(
        update={
            "total_amount_cents": (
                invoice.total_amount_cents + 1
            )
        }
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"],
    )

    assert result.status == ReconciliationStatus.REVIEW_REQUIRED

    assert result.total_disputed_amount_cents is None

    assert "Incorrect invoice document total" in (
        result.validation_issues
    )

    assert exception_types(result) == {
        ExceptionType.QUANTITY_MISMATCH,
        ExceptionType.PRICE_MISMATCH,
    }

def test_engine_empty_batch(conn):

    assert reconcile_all_invoices(conn) == []

def test_repeated_reconciliation_consistency(
    conn,
    transaction,
):

    first = save_and_reconcile(
        conn,
        transaction["invoice"],
        transaction["receipt"],
    )

    second = reconcile_invoice(
        conn,
        transaction["invoice"].invoice_id,
    )

    assert first.model_dump(
        exclude={"reconciled_at"}
    ) == second.model_dump(
        exclude={"reconciled_at"}
    )

def test_invalid_historical_invoice_requires_review(
    conn,
    transaction,
):

    invoice = transaction["invoice"]

    previous = make_invoice(
        invoice,
        quantity=20,
        invoice_id="INV-PREVIOUS",
        invoice_number="BILL-PREVIOUS",
        invoice_date=invoice.invoice_date - timedelta(days=1),
    )

    previous = previous.model_copy(
        update={
            "total_amount_cents": previous.total_amount_cents + 1,
            "items": [
                previous.items[0].model_copy(
                    update={"invoice_item_id": "INV-ITEM-PREVIOUS"}
                )
            ],
        }
    )

    insert_invoice(conn, previous)

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"],
    )

    assert result.status == ReconciliationStatus.REVIEW_REQUIRED

    assert result.total_disputed_amount_cents is None

    assert (
        "Previous invoice INV-PREVIOUS: "
        "Incorrect invoice document total"
    ) in result.validation_issues

def test_historical_supplier_isolation(
    conn,
    transaction,
):

    invoice = transaction["invoice"]

    other_supplier = Supplier(
        supplier_id="SUP-OTHER",
        supplier_name="Other Supplier",
    )

    insert_supplier(conn, other_supplier)

    previous = make_invoice(
        invoice,
        quantity=20,
        invoice_id="INV-PREVIOUS",
        invoice_number="BILL-PREVIOUS",
        supplier_id="SUP-OTHER",
        invoice_date=invoice.invoice_date - timedelta(days=1),
    )

    previous = previous.model_copy(
        update={
            "items": [
                previous.items[0].model_copy(
                    update={"invoice_item_id": "INV-ITEM-PREVIOUS"}
                )
            ]
        }
    )

    insert_invoice(conn, previous)

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"],
    )

    assert result.status == ReconciliationStatus.REVIEW_REQUIRED

    assert result.total_disputed_amount_cents is None

    assert (
        "Previous invoice INV-PREVIOUS: Supplier ID mismatch"
        in result.validation_issues
    )

    matched = result.matched_items[0]

    assert matched.quantity_previously_billed == 0

    assert "INV-PREVIOUS" not in matched.evidence.invoice_ids

def test_engine_current_supplier_mismatch(
    conn,
    transaction,
):

    insert_supplier(
        conn,
        Supplier(
            supplier_id="SUP-OTHER",
            supplier_name="Other Supplier",
        ),
    )

    invoice = transaction["invoice"].model_copy(
        update={"supplier_id": "SUP-OTHER"}
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"],
    )

    assert result.status == ReconciliationStatus.REVIEW_REQUIRED

    assert "Supplier ID mismatch" in result.validation_issues

    assert result.total_disputed_amount_cents is None

    assert result.matched_items[0].supported_quantity is None

    assert result.matched_items[0].unsupported_quantity is None

def test_engine_repeated_invoice_item_identifiers(
    conn,
    transaction,
    monkeypatch,
):

    invoice = transaction["invoice"]

    malformed_invoice = invoice.model_copy(
        update={
            "items": [
                invoice.items[0],
                invoice.items[0].model_copy(deep=True),
            ],
            "total_amount_cents": invoice.total_amount_cents * 2,
        }
    )

    monkeypatch.setattr(
        engine,
        "get_invoice",
        lambda *args, **kwargs: malformed_invoice,
    )

    result = save_and_reconcile(
        conn,
        invoice,
        transaction["receipt"],
    )

    assert result.status == ReconciliationStatus.REVIEW_REQUIRED

    assert (
        "Repeated invoice item identifiers"
        in result.validation_issues
    )

    assert result.total_disputed_amount_cents is None

def test_receipt_evidence_document_deduplication(
    conn,
    transaction,
):

    receipt = transaction["receipt"]

    first = receipt.items[0].model_copy(
        update={
            "quantity_received": 40,
        }
    )

    second = receipt.items[0].model_copy(
        update={
            "receipt_item_id": "GRN-ITEM-SECOND",
            "quantity_received": 60,
        }
    )

    receipt = receipt.model_copy(
        update={"items": [first, second]}
    )

    result = save_and_reconcile(
        conn,
        transaction["invoice"],
        receipt,
    )

    assert result.status == ReconciliationStatus.MATCHED

    matched = result.matched_items[0]

    assert matched.quantity_received == 100

    assert matched.evidence.receipt_ids == [
        receipt.receipt_id
    ]

    assert set(matched.evidence.receipt_item_ids) == {
        first.receipt_item_id,
        second.receipt_item_id,
    }

def test_resolve_po_item_rejects_unknown_resolved_product(
    transaction,
    monkeypatch,
):

    po = transaction["po"]
    item = transaction["invoice"].items[0]

    resolver = PurchaseOrderProductResolver(po)

    valid_result = resolver.resolve(
        description=item.description,
        product_id=item.product_id,
        unit_of_measure=item.unit_of_measure,
    )

    assert valid_result.status == MatchStatus.MATCHED

    invalid_result = valid_result.model_copy(
        update={"matched_product_id": "UNKNOWN-PRODUCT"}
    )

    monkeypatch.setattr(
        resolver,
        "resolve",
        lambda **kwargs: invalid_result,
    )

    status, po_item = resolve_po_item(
        description=item.description,
        product_id=item.product_id,
        unit_of_measure=item.unit_of_measure,
        po_index=build_po_index(po),
        resolver=resolver,
    )

    assert status == MatchingStatus.UNMATCHED
    assert po_item is None

def test_resolve_po_item_rejects_incompatible_unit(
    transaction,
    monkeypatch,
):

    po = transaction["po"]
    item = transaction["invoice"].items[0]

    resolver = PurchaseOrderProductResolver(po)

    valid_result = resolver.resolve(
        description=item.description,
        product_id=item.product_id,
        unit_of_measure="EA",
    )

    assert valid_result.status == MatchStatus.MATCHED

    monkeypatch.setattr(
        resolver,
        "resolve",
        lambda **kwargs: valid_result,
    )

    status, po_item = resolve_po_item(
        description=item.description,
        product_id=item.product_id,
        unit_of_measure="BOX",
        po_index=build_po_index(po),
        resolver=resolver,
    )

    assert status == MatchingStatus.AMBIGUOUS
    assert po_item is None

@pytest.mark.parametrize(
    "duplicate_product,expected_status",
    [
        (False, MatchingStatus.UNMATCHED),
        (True, MatchingStatus.AMBIGUOUS),
    ],
)
def test_invoice_matching_requires_unique_po_line(
    transaction,
    monkeypatch,
    duplicate_product,
    expected_status,
):

    po = transaction["po"]
    item = transaction["invoice"].items[0]

    resolver = PurchaseOrderProductResolver(po)

    result = resolver.resolve(
        description=item.description,
        product_id=item.product_id,
        unit_of_measure=item.unit_of_measure,
    )

    assert result.status == MatchStatus.MATCHED

    if duplicate_product:

        duplicate = po.items[0].model_copy(
            update={"po_item_id": "PO-ITEM-SECOND"}
        )

        po = po.model_copy(
            update={"items": [po.items[0], duplicate]}
        )

    else:

        result = result.model_copy(
            update={"matched_product_id": "UNKNOWN-PRODUCT"}
        )

    monkeypatch.setattr(
        resolver,
        "resolve",
        lambda **kwargs: result,
    )

    matched = match_invoice_item(
        invoice_item=item,
        purchase_order=po,
        po_index=build_po_index(po),
        resolver=resolver,
    )

    assert matched.matching_status == expected_status
    assert matched.po_item_id is None
    assert matched.quantity_ordered is None
    assert matched.po_unit_price_cents is None
    assert matched.evidence.po_item_ids == []

def test_invoice_review_rejects_unauthorized_explicit_id(
    transaction,
    monkeypatch,
):

    po = transaction["po"]

    item = transaction["invoice"].items[0].model_copy(
        update={"product_id": "UNKNOWN-PRODUCT"}
    )

    resolver = PurchaseOrderProductResolver(po)

    result = resolver.resolve(
        description=item.description,
        product_id=item.product_id,
        unit_of_measure=item.unit_of_measure,
    )

    review_result = result.model_copy(
        update={"status": MatchStatus.REVIEW_REQUIRED}
    )

    monkeypatch.setattr(
        resolver,
        "resolve",
        lambda **kwargs: review_result,
    )

    matched = match_invoice_item(
        invoice_item=item,
        purchase_order=po,
        po_index=build_po_index(po),
        resolver=resolver,
    )

    assert matched.matching_status == MatchingStatus.UNMATCHED
    assert matched.po_item_id is None

    assert matched.matching_reason == (
        "Provided product ID is not authorized "
        "by the purchase order."
    )

def test_invoice_item_matching_default_resolver(transaction):

    po = transaction["po"]

    matched = match_invoice_item(
        invoice_item=transaction["invoice"].items[0],
        purchase_order=po,
        po_index=build_po_index(po),
    )

    assert matched.matching_status == MatchingStatus.MATCHED
    assert matched.po_item_id == "PO-ITEM-TEST"


def test_receipt_matching_without_resolver(transaction):

    po = transaction["po"]

    status, item = match_receipt_item(
        receipt_item=transaction["receipt"].items[0],
        po_index=build_po_index(po),
    )

    assert status == MatchingStatus.MATCHED
    assert item == po.items[0]

def test_resolver_catalog_duplicate_product_ids(transaction):

    po = transaction["po"]

    duplicate = po.items[0].model_copy(
        update={"po_item_id": "PO-ITEM-SECOND"}
    )

    po = po.model_copy(
        update={"items": [po.items[0], duplicate]}
    )

    resolver = PurchaseOrderProductResolver(po)

    assert len(resolver.product_catalog) == 1

    status, item = resolve_po_item(
        description=po.items[0].description,
        product_id=po.items[0].product_id,
        unit_of_measure="EA",
        po_index=build_po_index(po),
        resolver=resolver,
    )

    assert status == MatchingStatus.AMBIGUOUS
    assert item is None


def test_resolver_catalog_skips_missing_product_id(transaction):

    po = transaction["po"]

    malformed_item = po.items[0].model_copy(
        update={"product_id": None}
    )

    po = po.model_copy(
        update={"items": [malformed_item]}
    )

    resolver = PurchaseOrderProductResolver(po)

    assert resolver.product_catalog == []

def test_resolver_cache_mutation_isolation(transaction):

    resolver = PurchaseOrderProductResolver(
        transaction["po"]
    )

    item = transaction["invoice"].items[0]

    def resolve():
        return resolver.resolve(
            description=item.description,
            product_id=item.product_id,
            unit_of_measure=item.unit_of_measure,
        )

    first = resolve()

    expected = first.model_dump()

    first.reason = "Modified result"
    first.candidates.clear()

    second = resolve()

    assert second.model_dump() == expected

    second.reason = "Modified cached result"

    third = resolve()

    assert third.model_dump() == expected

def test_resolver_cache_key_isolation(
    transaction,
    monkeypatch,
):

    resolver = PurchaseOrderProductResolver(
        transaction["po"]
    )

    original_match = resolver.matcher.match

    calls = []

    def tracked_match(**kwargs):

        calls.append(kwargs)

        return original_match(**kwargs)

    monkeypatch.setattr(
        resolver.matcher,
        "match",
        tracked_match,
    )

    queries = [
        ("Test Product", "PROD-TEST", "EA"),
        ("Different Product", "PROD-TEST", "EA"),
        ("Test Product", "UNKNOWN-PRODUCT", "EA"),
        ("Test Product", "PROD-TEST", "BOX"),
    ]

    for description, product_id, unit in queries:

        resolver.resolve(
            description=description,
            product_id=product_id,
            unit_of_measure=unit,
        )

    assert len(calls) == 4

    for description, product_id, unit in queries:

        resolver.resolve(
            description=description,
            product_id=product_id,
            unit_of_measure=unit,
        )

    assert len(calls) == 4

def test_matching_strategy_missing_fuzzy_matcher(
    transaction,
    monkeypatch,
):

    resolver = PurchaseOrderProductResolver(
        transaction["po"],
        config=MatchingConfig(
            strategy=MatchingStrategy.FUZZY
        ),
    )

    matcher = resolver.matcher

    monkeypatch.setattr(
        matcher,
        "fuzzy_matcher",
        None,
    )

    with pytest.raises(
        RuntimeError,
        match="Matching strategy was not initialized",
    ):

        matcher.match(
            description="Completely unrelated description",
            product_id=None,
            unit_of_measure="EA",
        )

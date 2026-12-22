import pytest

from datetime import date
from pathlib import Path

from app.database.connection import get_connection

import numpy as np
import pytest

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


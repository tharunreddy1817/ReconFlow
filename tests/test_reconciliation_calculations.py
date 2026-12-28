import pytest

from app.reconciliation.calculations import (
    calculate_line_total,
    calculate_line_disputed_amount,
    calculate_total_disputed_amount,
)

from app.schemas.reconciliation import (
    MatchedLineItem,
    MatchingStatus,
    ExceptionType,
    ReconciliationException,
)


@pytest.fixture
def matched_item():

    return MatchedLineItem(
        invoice_item_id="INV-ITEM-001",
        po_item_id="PO-ITEM-001",
        product_id="PRD-001",
        matching_status=MatchingStatus.MATCHED,
        quantity_ordered=10,
        quantity_received=8,
        quantity_previously_billed=0,
        quantity_billed=10,
        supported_quantity=8,
        unsupported_quantity=2,
        po_unit_price_cents=1000,
        invoice_unit_price_cents=1200,
    )

@pytest.mark.parametrize(
    "quantity,price,expected",
    [
        (0, 1000, 0),
        (10, 0, 0),
        (3, 1, 3),
        (1_000_000, 1_000_000, 1_000_000_000_000),
    ],
)
def test_line_total_boundaries(
    quantity,
    price,
    expected,
):
    assert calculate_line_total(
        quantity,
        price,
    ) == expected


@pytest.mark.parametrize(
    "field",
    [
        "supported_quantity",
        "unsupported_quantity",
        "po_unit_price_cents",
    ],
)
def test_missing_financial_information(
    matched_item,
    field,
):

    setattr(matched_item, field, None)

    assert calculate_line_disputed_amount(
        matched_item
    ) is None


@pytest.mark.parametrize(
    "supported,unsupported",
    [
        (7, 2),
        (8, 3),
        (0, 0),
    ],
)
def test_inconsistent_quantity_allocation(
    matched_item,
    supported,
    unsupported,
):

    matched_item.supported_quantity = supported
    matched_item.unsupported_quantity = unsupported

    assert calculate_line_disputed_amount(
        matched_item
    ) is None


def test_combined_dispute_no_double_counting(
    matched_item,
):

    assert calculate_line_disputed_amount(
        matched_item
    ) == 4000


def test_underbilling_does_not_offset_quantity_dispute(
    matched_item,
):

    matched_item.invoice_unit_price_cents = 800

    assert calculate_line_disputed_amount(
        matched_item
    ) == 1600


@pytest.mark.parametrize(
    "status",
    [
        MatchingStatus.UNMATCHED,
        MatchingStatus.AMBIGUOUS,
    ],
)
def test_unresolved_product_full_line_dispute(
    matched_item,
    status,
):

    matched_item.matching_status = status

    assert calculate_line_disputed_amount(
        matched_item
    ) == 12000

def test_duplicate_line_ids_rejected(
    matched_item,
):

    duplicate = matched_item.model_copy(deep=True)

    assert calculate_total_disputed_amount(
        matched_items=[matched_item, duplicate],
        exceptions=[],
        invoice_total_cents=24000,
    ) is None


def test_empty_matched_items():

    assert calculate_total_disputed_amount(
        matched_items=[],
        exceptions=[],
        invoice_total_cents=0,
    ) is None


def test_incorrect_invoice_total(
    matched_item,
):

    assert calculate_total_disputed_amount(
        matched_items=[matched_item],
        exceptions=[],
        invoice_total_cents=11999,
    ) is None


def test_unknown_line_dispute_propagates(
    matched_item,
):

    matched_item.supported_quantity = None

    assert calculate_total_disputed_amount(
        matched_items=[matched_item],
        exceptions=[],
        invoice_total_cents=12000,
    ) is None


def test_validation_issues_prevent_financial_estimate(
    matched_item,
):

    assert calculate_total_disputed_amount(
        matched_items=[matched_item],
        exceptions=[],
        invoice_total_cents=12000,
        validation_issues=["Incorrect line total"],
    ) is None


def test_multiple_full_invoice_exceptions_not_summed(
    matched_item,
):

    exceptions = [
        ReconciliationException(
            exception_type=ExceptionType.MISSING_RECEIPT,
            message="Missing receipt",
        ),
        ReconciliationException(
            exception_type=ExceptionType.DUPLICATE_INVOICE,
            message="Duplicate invoice",
        ),
    ]

    assert calculate_total_disputed_amount(
        matched_items=[matched_item],
        exceptions=exceptions,
        invoice_total_cents=12000,
    ) == 12000


def test_multiple_distinct_line_disputes(
    matched_item,
):

    second = matched_item.model_copy(
        deep=True,
        update={
            "invoice_item_id": "INV-ITEM-002",
        },
    )

    assert calculate_total_disputed_amount(
        matched_items=[matched_item, second],
        exceptions=[],
        invoice_total_cents=24000,
    ) == 8000


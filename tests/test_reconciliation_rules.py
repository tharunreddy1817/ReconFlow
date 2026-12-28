import pytest

from app.reconciliation.rules import (
    check_unmatched_product,
    check_quantity_mismatch,
    check_price_mismatch,
)

from app.schemas.reconciliation import (
    MatchedLineItem,
    MatchingStatus,
    ExceptionType,
)


@pytest.fixture
def matched_item():

    return MatchedLineItem(
        invoice_item_id="INV-ITEM-001",
        po_item_id="PO-ITEM-001",
        product_id="PRD-001",
        matching_status=MatchingStatus.MATCHED,
        quantity_ordered=10,
        quantity_billed=5,
        po_unit_price_cents=1000,
        invoice_unit_price_cents=1000,
    )

@pytest.mark.parametrize(
    "status,expected_message",
    [
        (
            MatchingStatus.AMBIGUOUS,
            "Product identification requires manual review",
        ),
        (
            MatchingStatus.UNMATCHED,
            "No reliable purchase order item found",
        ),
    ],
)
def test_unmatched_product_fallback_message(
    matched_item,
    status,
    expected_message,
):

    matched_item.matching_status = status
    matched_item.matching_reason = None

    result = check_unmatched_product(matched_item)

    assert result is not None
    assert result.exception_type == ExceptionType.UNMATCHED_PRODUCT
    assert result.message == expected_message
    assert result.invoice_item_id == matched_item.invoice_item_id


def test_unmatched_product_preserves_reason(
    matched_item,
):

    matched_item.matching_status = MatchingStatus.AMBIGUOUS
    matched_item.matching_reason = "Conflicting product identifiers"

    result = check_unmatched_product(matched_item)

    assert result is not None
    assert result.message == matched_item.matching_reason

@pytest.mark.parametrize(
    "status",
    [
        MatchingStatus.UNMATCHED,
        MatchingStatus.AMBIGUOUS,
    ],
)
def test_quantity_rule_skips_unresolved_products(
    matched_item,
    status,
):

    matched_item.matching_status = status

    result = check_quantity_mismatch(
        matched_item,
        received_quantity=10,
        previously_billed=0,
    )

    assert result is None
    assert matched_item.supported_quantity is None
    assert matched_item.unsupported_quantity is None


def test_quantity_rule_missing_ordered_quantity(
    matched_item,
):

    matched_item.quantity_ordered = None

    result = check_quantity_mismatch(
        matched_item,
        received_quantity=10,
        previously_billed=0,
    )

    assert result is None
    assert matched_item.supported_quantity is None


@pytest.mark.parametrize(
    "received,previously_billed,supported,unsupported",
    [
        (0, 0, 0, 5),
        (10, 10, 0, 5),
        (10, 15, 0, 5),
        (20, 8, 2, 3),
        (3, 0, 3, 2),
        (10, 5, 5, 0),
    ],
)
def test_quantity_availability_boundaries(
    matched_item,
    received,
    previously_billed,
    supported,
    unsupported,
):

    result = check_quantity_mismatch(
        matched_item,
        received_quantity=received,
        previously_billed=previously_billed,
    )

    assert matched_item.supported_quantity == supported
    assert matched_item.unsupported_quantity == unsupported

    assert supported + unsupported == matched_item.quantity_billed

    if unsupported == 0:
        assert result is None
    else:
        assert result is not None
        assert result.exception_type == ExceptionType.QUANTITY_MISMATCH
        assert result.difference == unsupported
        assert result.disputed_amount_cents == unsupported * 1000

@pytest.mark.parametrize(
    "status",
    [
        MatchingStatus.UNMATCHED,
        MatchingStatus.AMBIGUOUS,
    ],
)
def test_price_rule_skips_unresolved_products(
    matched_item,
    status,
):

    matched_item.matching_status = status
    matched_item.invoice_unit_price_cents = 2000

    assert check_price_mismatch(matched_item) is None


def test_price_rule_missing_po_price(
    matched_item,
):

    matched_item.po_unit_price_cents = None

    assert check_price_mismatch(matched_item) is None


@pytest.mark.parametrize(
    "po_price,invoice_price,difference,disputed",
    [
        (1000, 1000, 0, 0),
        (1000, 1001, 1, 5),
        (1000, 999, -1, 0),
        (0, 1000, 1000, 5000),
        (1000, 0, -1000, 0),
        (0, 0, 0, 0),
    ],
)
def test_price_difference_boundaries(
    matched_item,
    po_price,
    invoice_price,
    difference,
    disputed,
):

    matched_item.po_unit_price_cents = po_price
    matched_item.invoice_unit_price_cents = invoice_price

    result = check_price_mismatch(matched_item)

    if difference == 0:
        assert result is None
    else:
        assert result is not None
        assert result.exception_type == ExceptionType.PRICE_MISMATCH
        assert result.difference == difference
        assert result.financial_difference_cents == difference * 5
        assert result.disputed_amount_cents == disputed


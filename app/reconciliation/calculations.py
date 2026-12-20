from app.schemas.reconciliation import (
    MatchedLineItem,
    MatchingStatus,
    ExceptionType,
    ReconciliationException
)

def calculate_line_total(
    quantity: int,
    unit_price_cents: int
) -> int:

    return quantity * unit_price_cents


def calculate_quantity_discrepancy(
    unsupported_quantity: int,
    invoice_unit_price_cents: int
) -> int:

    return (
        unsupported_quantity
        * invoice_unit_price_cents
    )


def calculate_price_difference(
    quantity: int,
    po_unit_price_cents: int,
    invoice_unit_price_cents: int
) -> int:

    return quantity * (
        invoice_unit_price_cents
        - po_unit_price_cents
    )

def calculate_line_disputed_amount(
    item: MatchedLineItem
) -> int | None:

    # Unmatched or ambiguous products
    if item.matching_status != MatchingStatus.MATCHED:

        return calculate_line_total(
            item.quantity_billed,
            item.invoice_unit_price_cents
        )

    # Insufficient information
    if (
        item.supported_quantity is None
        or item.unsupported_quantity is None
        or item.po_unit_price_cents is None
    ):
        return None

    # Verify quantity consistency
    if (
        item.supported_quantity
        + item.unsupported_quantity
        != item.quantity_billed
    ):
        return None

    # Quantity discrepancy
    quantity_dispute = calculate_quantity_discrepancy(
        item.unsupported_quantity,
        item.invoice_unit_price_cents
    )

    # Price discrepancy on supported units only
    price_dispute = max(
        0,
        calculate_price_difference(
            item.supported_quantity,
            item.po_unit_price_cents,
            item.invoice_unit_price_cents
        )
    )

    return quantity_dispute + price_dispute

def calculate_total_disputed_amount(
    matched_items: list[MatchedLineItem],
    exceptions: list[ReconciliationException],
    invoice_total_cents: int,
    validation_issues: list[str] | None = None
) -> int | None:

    # Invalid or unreliable financial information
    if validation_issues:
        return None

    # Ensure all invoice lines are represented once
    item_ids = [
        item.invoice_item_id
        for item in matched_items
    ]

    if len(item_ids) != len(set(item_ids)):
        return None

    calculated_total = sum(
        calculate_line_total(
            item.quantity_billed,
            item.invoice_unit_price_cents
        )
        for item in matched_items
    )

    if not matched_items:
        return None

    if calculated_total != invoice_total_cents:
        return None

    # Exceptions affecting the entire invoice
    full_invoice_exceptions = {
        ExceptionType.MISSING_RECEIPT,
        ExceptionType.DUPLICATE_INVOICE
    }

    for exception in exceptions:

        if exception.exception_type in full_invoice_exceptions:
            return invoice_total_cents

    # Calculate individual line discrepancies
    total_disputed = 0

    for item in matched_items:

        disputed_amount = calculate_line_disputed_amount(
            item
        )

        if disputed_amount is None:
            return None

        total_disputed += disputed_amount

    return total_disputed


from app.schemas.purchase_order import PurchaseOrder
from app.schemas.goods_receipt import GoodsReceipt
from app.schemas.invoice import Invoice

from app.schemas.reconciliation import (
    ExceptionType,
    MatchingStatus,
    MatchedLineItem,
    ReconciliationException,
    DocumentEvidence
)

from app.reconciliation.product_resolver import (
    PurchaseOrderProductResolver,
)

from app.reconciliation.matcher import resolve_po_item

from app.reconciliation.matcher import (
    build_po_index,
    find_exact_match,
    match_receipt_item
)

from app.reconciliation.calculations import (
    calculate_line_total,
    calculate_quantity_discrepancy,
    calculate_price_difference
)

def check_missing_receipt(
    purchase_order: PurchaseOrder,
    receipts: list[GoodsReceipt],
    invoice: Invoice
) -> ReconciliationException | None:

    if receipts:
        return None

    return ReconciliationException(
        exception_type=ExceptionType.MISSING_RECEIPT,

        message="No goods receipt exists for this purchase order",

        expected_value="Goods receipt available",
        actual_value="No goods receipt",

        evidence=DocumentEvidence(
            po_id=purchase_order.po_id,
            invoice_ids=[invoice.invoice_id]
        ),

        recommended_action=(
            "Request delivery evidence from the receiving department."
        )
    )

def check_duplicate_invoice(
    invoice: Invoice,
    related_invoices: list[Invoice]
) -> ReconciliationException | None:

    duplicates = [
        other
        for other in related_invoices
        if other.invoice_id != invoice.invoice_id
        and other.supplier_id == invoice.supplier_id
        and other.invoice_number == invoice.invoice_number
    ]

    if not duplicates:
        return None

    duplicate_ids = [
        other.invoice_id
        for other in duplicates
    ]

    return ReconciliationException(
        exception_type=ExceptionType.DUPLICATE_INVOICE,

        message="Potential duplicate supplier invoice detected",

        expected_value=1,
        actual_value=len(duplicates) + 1,

        difference=len(duplicates),

        evidence=DocumentEvidence(
            po_id=invoice.po_id,
            invoice_ids=[
                invoice.invoice_id,
                *duplicate_ids
            ]
        ),

        recommended_action=(
            "Compare related invoices and verify whether "
            "a duplicate submission or correction occurred."
        )
    )

def check_unmatched_product(
    matched_item: MatchedLineItem
) -> ReconciliationException | None:

    if matched_item.matching_status == MatchingStatus.MATCHED:
        return None

    if matched_item.matching_reason:

        message = matched_item.matching_reason

    elif matched_item.matching_status == MatchingStatus.AMBIGUOUS:

        message = "Product identification requires manual review"

    else:

        message = "No reliable purchase order item found"

    return ReconciliationException(
        exception_type=ExceptionType.UNMATCHED_PRODUCT,

        message=message,

        product_id=matched_item.product_id,
        invoice_item_id=matched_item.invoice_item_id,

        expected_value="Unique authorized PO item",
        actual_value=matched_item.matching_status.value,

        evidence=matched_item.evidence,

        recommended_action=(
            "Verify product identifiers, descriptions "
            "and authorized purchase order items."
        )
    )

def calculate_received_quantities(
    purchase_order: PurchaseOrder,
    receipts: list[GoodsReceipt],
    resolver: PurchaseOrderProductResolver | None = None,
) -> dict[str, int]:

    po_index = build_po_index(purchase_order)

    if resolver is None:

        resolver = PurchaseOrderProductResolver(
            purchase_order
        )

    quantities: dict[str, int] = {}

    for receipt in receipts:

        if receipt.po_id != purchase_order.po_id:
            continue

        for item in receipt.items:

            status, po_item = match_receipt_item(
                receipt_item=item,
                po_index=po_index,
                resolver=resolver,
            )

            if (
                status != MatchingStatus.MATCHED
                or po_item is None
            ):
                continue

            if item.unit_of_measure != po_item.unit_of_measure:
                continue

            item_id = po_item.po_item_id

            quantities[item_id] = (
                quantities.get(item_id, 0)
                + item.quantity_received
            )

    return quantities

def calculate_previous_billed_quantities(
    purchase_order: PurchaseOrder,
    previous_invoices: list[Invoice],
    excluded_invoice_ids: set[str] | None = None,
    resolver: PurchaseOrderProductResolver | None = None,
) -> dict[str, int]:

    po_index = build_po_index(purchase_order)

    if resolver is None:

        resolver = PurchaseOrderProductResolver(
            purchase_order
        )

    excluded = excluded_invoice_ids or set()

    quantities: dict[str, int] = {}

    for invoice in previous_invoices:

        if invoice.invoice_id in excluded:
            continue

        if invoice.po_id != purchase_order.po_id:
            continue

        if invoice.supplier_id != purchase_order.supplier_id:
            continue

        for item in invoice.items:

            status, po_item = resolve_po_item(
                description=item.description,
                product_id=item.product_id,
                unit_of_measure=item.unit_of_measure,
                po_index=po_index,
                resolver=resolver,
            )

            if (
                status != MatchingStatus.MATCHED
                or po_item is None
            ):
                continue

            if item.unit_of_measure != po_item.unit_of_measure:
                continue

            item_id = po_item.po_item_id

            quantities[item_id] = (
                quantities.get(item_id, 0)
                + item.quantity_billed
            )

    return quantities

def check_quantity_mismatch(
    matched_item: MatchedLineItem,
    received_quantity: int,
    previously_billed: int
) -> ReconciliationException | None:

    if matched_item.matching_status != MatchingStatus.MATCHED:
        return None

    if matched_item.quantity_ordered is None:
        return None

    maximum_supported = min(
        matched_item.quantity_ordered,
        received_quantity
    )

    available = max(
        0,
        maximum_supported - previously_billed
    )

    supported = min(
        matched_item.quantity_billed,
        available
    )

    unsupported = (
        matched_item.quantity_billed - supported
    )

    matched_item.quantity_received = received_quantity

    matched_item.quantity_previously_billed = (
        previously_billed
    )

    matched_item.supported_quantity = supported
    matched_item.unsupported_quantity = unsupported

    if unsupported == 0:
        return None

    disputed_amount = calculate_quantity_discrepancy(
        unsupported,
        matched_item.invoice_unit_price_cents
    )

    return ReconciliationException(
        exception_type=ExceptionType.QUANTITY_MISMATCH,

        message=(
            "Billed quantity exceeds available "
            "supported quantity"
        ),

        product_id=matched_item.product_id,
        invoice_item_id=matched_item.invoice_item_id,

        expected_value=available,
        actual_value=matched_item.quantity_billed,

        difference=unsupported,

        disputed_amount_cents=disputed_amount,

        evidence=matched_item.evidence,

        recommended_action=(
            "Verify delivered quantities and request "
            "a corrected invoice if necessary."
        )
    )

def check_price_mismatch(
    matched_item: MatchedLineItem
) -> ReconciliationException | None:

    if matched_item.matching_status != MatchingStatus.MATCHED:
        return None

    if matched_item.po_unit_price_cents is None:
        return None

    expected_price = matched_item.po_unit_price_cents

    actual_price = matched_item.invoice_unit_price_cents

    difference = actual_price - expected_price

    if difference == 0:
        return None

    financial_difference = calculate_price_difference(
        matched_item.quantity_billed,
        expected_price,
        actual_price
    )

    return ReconciliationException(
        exception_type=ExceptionType.PRICE_MISMATCH,

        message="Invoice unit price differs from PO unit price",

        product_id=matched_item.product_id,
        invoice_item_id=matched_item.invoice_item_id,

        expected_value=expected_price,
        actual_value=actual_price,

        difference=difference,

        financial_difference_cents=financial_difference,

        disputed_amount_cents=max(
            0,
            financial_difference
        ),

        evidence=matched_item.evidence,

        recommended_action=(
            "Verify authorized price changes or "
            "request a corrected invoice."
        )
    )

def validate_invoice(
    invoice: Invoice,
    purchase_order: PurchaseOrder
) -> list[str]:

    issues = []

    if invoice.po_id != purchase_order.po_id:
        issues.append("Purchase order ID mismatch")

    if invoice.supplier_id != purchase_order.supplier_id:
        issues.append("Supplier ID mismatch")

    if invoice.currency != purchase_order.currency:
        issues.append("Currency mismatch")

    po_index = build_po_index(purchase_order)

    for item in invoice.items:

        expected_total = calculate_line_total(
            item.quantity_billed,
            item.unit_price_cents
        )

        if item.line_total_cents != expected_total:
            issues.append(
                f"Incorrect line total: {item.invoice_item_id}"
            )

        status, po_item = find_exact_match(
            item.product_id,
            po_index
        )

        if status == MatchingStatus.MATCHED and po_item is not None:

            if item.unit_of_measure != po_item.unit_of_measure:
                issues.append(
                    f"Unit mismatch: {item.invoice_item_id}"
                )

    calculated_total = sum(
        item.line_total_cents
        for item in invoice.items
    )

    if invoice.total_amount_cents != calculated_total:
        issues.append("Incorrect invoice document total")

    return issues


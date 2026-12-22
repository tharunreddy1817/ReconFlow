import sqlite3

from app.database.repository import (
    get_invoice,
    get_transaction_bundle,
    get_invoices_by_supplier_number,
    get_all_invoice_ids
)

from app.schemas.invoice import Invoice
from app.schemas.purchase_order import PurchaseOrder
from app.schemas.goods_receipt import GoodsReceipt

from app.schemas.reconciliation import (
    ReconciliationResult,
    ReconciliationStatus,
    ReconciliationException,
    MatchingStatus,
    DocumentEvidence
)

from app.reconciliation.matcher import (
    build_po_index,
    find_exact_match,
    match_invoice_items,
    resolve_po_item,
    match_receipt_item,
)

from app.reconciliation.rules import (
    check_missing_receipt,
    check_duplicate_invoice,
    check_unmatched_product,
    check_quantity_mismatch,
    check_price_mismatch,
    calculate_received_quantities,
    calculate_previous_billed_quantities,
    validate_invoice
)

from app.reconciliation.calculations import (
    calculate_total_disputed_amount
)

from app.reconciliation.product_resolver import (
    PurchaseOrderProductResolver,
)

from app.matching.semantic_matcher import EmbeddingModel

from app.matching.config import MatchingConfig

def get_eligible_receipts(
    invoice: Invoice,
    receipts: list[GoodsReceipt]
) -> list[GoodsReceipt]:

    return [
        receipt
        for receipt in receipts
        if receipt.po_id == invoice.po_id
        and receipt.receipt_date <= invoice.invoice_date
    ]


def get_previous_invoices(
    invoice: Invoice,
    invoices: list[Invoice]
) -> list[Invoice]:

    current_key = (
        invoice.invoice_date,
        invoice.invoice_id
    )

    return [
        other
        for other in invoices
        if other.po_id == invoice.po_id
        and other.invoice_id != invoice.invoice_id
        and (
            other.invoice_date,
            other.invoice_id
        ) < current_key
    ]

def get_suspected_duplicate_ids(
    conn: sqlite3.Connection,
    invoices: list[Invoice]
) -> set[str]:

    excluded_ids = set()

    for invoice in invoices:

        related = get_invoices_by_supplier_number(
            conn,
            invoice.supplier_id,
            invoice.invoice_number
        )

        if len(related) > 1:
            excluded_ids.add(invoice.invoice_id)

    return excluded_ids

def validate_purchase_order(
    purchase_order: PurchaseOrder
) -> list[str]:

    issues = []

    for item in purchase_order.items:

        expected_total = (
            item.quantity_ordered
            * item.unit_price_cents
        )

        if item.line_total_cents != expected_total:

            issues.append(
                f"Incorrect PO line total: {item.po_item_id}"
            )

    calculated_total = sum(
        item.line_total_cents
        for item in purchase_order.items
    )

    if purchase_order.total_amount_cents != calculated_total:
        issues.append("Incorrect purchase order total")

    return issues

def validate_receipts(
    purchase_order: PurchaseOrder,
    receipts: list[GoodsReceipt],
    resolver: PurchaseOrderProductResolver | None = None,
) -> list[str]:

    issues = []

    po_index = build_po_index(purchase_order)

    if resolver is None:

        resolver = PurchaseOrderProductResolver(
            purchase_order
        )

    for receipt in receipts:

        for item in receipt.items:

            # Preserve existing explicit unit mismatch check
            exact_status, exact_item = find_exact_match(
                item.product_id,
                po_index,
            )

            if (
                exact_status == MatchingStatus.MATCHED
                and exact_item is not None
                and item.unit_of_measure
                != exact_item.unit_of_measure
            ):

                issues.append(
                    f"Receipt unit mismatch: "
                    f"{item.receipt_item_id}"
                )

                continue

            status, po_item = match_receipt_item(
                receipt_item=item,
                po_index=po_index,
                resolver=resolver,
            )

            if (
                status != MatchingStatus.MATCHED
                or po_item is None
            ):

                issues.append(
                    f"Unresolved receipt item: "
                    f"{item.receipt_item_id}"
                )

                continue

    return issues

def reconcile_invoice(
    conn: sqlite3.Connection,
    invoice_id: str,
    model: EmbeddingModel | None = None,
    matching_config: MatchingConfig | None = None,
) -> ReconciliationResult:

    invoice = get_invoice(conn, invoice_id)

    if invoice is None:
        raise ValueError(
            f"Invoice not found: {invoice_id}"
        )

    bundle = get_transaction_bundle(
        conn,
        invoice.po_id
    )

    if bundle is None:
        raise ValueError(
            f"Purchase order not found: {invoice.po_id}"
        )

    po = bundle["purchase_order"]
    po_index = build_po_index(po)

    resolver = PurchaseOrderProductResolver(
        purchase_order=po,
        model=model,
        config=matching_config,
    )

    receipts = get_eligible_receipts(
        invoice,
        bundle["goods_receipts"]
    )

    previous_invoices = get_previous_invoices(
        invoice,
        bundle["invoices"]
    )

    related_invoices = get_invoices_by_supplier_number(
        conn,
        invoice.supplier_id,
        invoice.invoice_number
    )

    exceptions: list[ReconciliationException] = []

    validation_issues = validate_invoice(
        invoice,
        po
    )

    validation_issues.extend(
        validate_purchase_order(po)
    )

    validation_issues.extend(
        validate_receipts(
            purchase_order=po,
            receipts=receipts,
            resolver=resolver,
        )
    )

    if invoice.invoice_date < po.order_date:
        validation_issues.append(
            "Invoice predates purchase order"
        )

    for receipt in receipts:

        if receipt.receipt_date < po.order_date:

            validation_issues.append(
                f"Receipt predates purchase order: "
                f"{receipt.receipt_id}"
            )

    duplicate_exception = check_duplicate_invoice(
        invoice,
        related_invoices
    )

    if duplicate_exception is not None:
        exceptions.append(duplicate_exception)

    missing_receipt_exception = check_missing_receipt(
        po,
        receipts,
        invoice
    )

    if missing_receipt_exception is not None:
        exceptions.append(missing_receipt_exception)

    excluded_ids = get_suspected_duplicate_ids(
        conn,
        previous_invoices
    )

    if excluded_ids:

        validation_issues.append(
            "Unresolved duplicate invoice history: "
            + ", ".join(sorted(excluded_ids))
        )

    for previous in previous_invoices:

        if previous.invoice_id in excluded_ids:
            continue

        previous_issues = validate_invoice(
            previous,
            po
        )

        for issue in previous_issues:

            validation_issues.append(
                f"Previous invoice "
                f"{previous.invoice_id}: {issue}"
            )

        for item in previous.items:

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

                validation_issues.append(
                    f"Unresolved previous invoice item: "
                    f"{item.invoice_item_id}"
                )

    received_quantities = calculate_received_quantities(
        purchase_order=po,
        receipts=receipts,
        resolver=resolver,
    )

    billed_quantities = calculate_previous_billed_quantities(
        purchase_order=po,
        previous_invoices=previous_invoices,
        excluded_invoice_ids=excluded_ids,
        resolver=resolver,
    )

    matched_items = match_invoice_items(
        invoice_items=invoice.items,
        purchase_order=po,
        resolver=resolver,
    )

    invoice_item_map = {
        item.invoice_item_id: item
        for item in invoice.items
    }

    po_item_map = {
        item.po_item_id: item
        for item in po.items
    }

    if len(invoice_item_map) != len(invoice.items):

        validation_issues.append(
            "Repeated invoice item identifiers"
        )

    identity_valid = (
        invoice.po_id == po.po_id
        and invoice.supplier_id == po.supplier_id
        and invoice.currency == po.currency
    )

    for matched_item in matched_items:

        matched_item.evidence.invoice_ids.append(
            invoice.invoice_id
        )

        if (
            matched_item.matching_status
            == MatchingStatus.AMBIGUOUS
        ):

            validation_issues.append(
                f"Product matching requires review: "
                f"{matched_item.invoice_item_id}. "
                f"{matched_item.matching_reason}"
            )

        unmatched_exception = check_unmatched_product(
            matched_item
        )

        if unmatched_exception is not None:

            exceptions.append(unmatched_exception)
            continue

        item_id = matched_item.po_item_id

        if item_id is None:
            continue

        invoice_item = invoice_item_map[
            matched_item.invoice_item_id
        ]

        po_item = po_item_map[item_id]

        if not identity_valid:
            continue

        if (
            invoice_item.unit_of_measure
            != po_item.unit_of_measure
        ):
            continue

        received = received_quantities.get(
            item_id, 0
        )

        previously_billed = billed_quantities.get(
            item_id, 0
        )

        # Attach supporting receipt evidence
        for receipt in receipts:

            for receipt_item in receipt.items:

                receipt_status, resolved_po_item = (
                    match_receipt_item(
                        receipt_item=receipt_item,
                        po_index=po_index,
                        resolver=resolver,
                    )
                )

                if (
                    receipt_status == MatchingStatus.MATCHED
                    and resolved_po_item is not None
                    and resolved_po_item.po_item_id == item_id
                ):

                    if (
                        receipt.receipt_id
                        not in matched_item.evidence.receipt_ids
                    ):

                        matched_item.evidence.receipt_ids.append(
                            receipt.receipt_id
                        )

                    matched_item.evidence.receipt_item_ids.append(
                        receipt_item.receipt_item_id
                    )

        # Attach relevant previous billing evidence
        for previous in previous_invoices:

            if previous.invoice_id in excluded_ids:
                continue

            if previous.supplier_id != po.supplier_id:
                continue

            if previous.po_id != po.po_id:
                continue

            for previous_item in previous.items:

                previous_status, resolved_po_item = (
                    resolve_po_item(
                        description=previous_item.description,
                        product_id=previous_item.product_id,
                        unit_of_measure=previous_item.unit_of_measure,
                        po_index=po_index,
                        resolver=resolver,
                    )
                )

                if (
                    previous_status == MatchingStatus.MATCHED
                    and resolved_po_item is not None
                    and resolved_po_item.po_item_id == item_id
                ):

                    if (
                        previous.invoice_id
                        not in matched_item.evidence.invoice_ids
                    ):

                        matched_item.evidence.invoice_ids.append(
                            previous.invoice_id
                        )

                    matched_item.evidence.invoice_item_ids.append(
                        previous_item.invoice_item_id
                    )

        quantity_exception = check_quantity_mismatch(
            matched_item,
            received,
            previously_billed,
        )

        # Avoid redundant quantity exceptions when
        # the entire receipt document is missing.
        if (
            quantity_exception is not None
            and missing_receipt_exception is None
        ):

            exceptions.append(quantity_exception)

        price_exception = check_price_mismatch(
            matched_item
        )

        if price_exception is not None:

            exceptions.append(price_exception)

        # Reserve quantities for subsequent lines
        # within the same invoice.
        billed_quantities[item_id] = (
            previously_billed
            + matched_item.quantity_billed
        )

    total_disputed = calculate_total_disputed_amount(
        matched_items=matched_items,
        exceptions=exceptions,
        invoice_total_cents=invoice.total_amount_cents,
        validation_issues=validation_issues
    )

    if total_disputed is None and not validation_issues:

        validation_issues.append(
            "Unable to calculate reliable disputed amount"
        )

    if validation_issues:

        status = ReconciliationStatus.REVIEW_REQUIRED

    elif exceptions:

        status = ReconciliationStatus.EXCEPTION

    else:

        status = ReconciliationStatus.MATCHED

    return ReconciliationResult(
        invoice_id=invoice.invoice_id,
        po_id=po.po_id,
        supplier_id=invoice.supplier_id,

        status=status,

        matched_items=matched_items,
        exceptions=exceptions,

        validation_issues=validation_issues,

        invoice_total_cents=invoice.total_amount_cents,

        total_disputed_amount_cents=total_disputed,

        evidence=DocumentEvidence(
            po_id=po.po_id,

            invoice_ids=sorted({
                invoice.invoice_id,
                *[
                    item.invoice_id
                    for item in previous_invoices
                ],
                *[
                    item.invoice_id
                    for item in related_invoices
                ]
            }),

            receipt_ids=[
                receipt.receipt_id
                for receipt in receipts
            ]
        )
    )

def reconcile_all_invoices(
    conn: sqlite3.Connection,
    matching_config: MatchingConfig | None = None,
    model: EmbeddingModel | None = None,
) -> list[ReconciliationResult]:

    results = []

    for invoice_id in get_all_invoice_ids(conn):

        result = reconcile_invoice(
            conn=conn,
            invoice_id=invoice_id,
            model=model,
            matching_config=matching_config,
        )

        results.append(result)

    return results
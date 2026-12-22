from app.schemas.purchase_order import (
    PurchaseOrder,
    PurchaseOrderItem
)
from app.schemas.invoice import InvoiceItem
from app.schemas.goods_receipt import GoodsReceiptItem

from app.schemas.reconciliation import (
    MatchingStatus,
    MatchedLineItem,
    DocumentEvidence
)

from app.matching.models import MatchStatus

from app.matching.normalizer import normalize_product_id

from app.reconciliation.product_resolver import (
    PurchaseOrderProductResolver,
)

def build_po_index(
    purchase_order: PurchaseOrder
) -> dict[str, list[PurchaseOrderItem]]:

    index = {}

    for item in purchase_order.items:
        if item.product_id not in index:
            index[item.product_id] = []

        index[item.product_id].append(item)

    return index

def find_exact_match(
    product_id: str | None,
    po_index: dict[str, list[PurchaseOrderItem]]
) -> tuple[MatchingStatus, PurchaseOrderItem | None]:

    if not product_id:
        return MatchingStatus.UNMATCHED, None

    candidates = po_index.get(product_id, [])

    if len(candidates) == 0:
        return MatchingStatus.UNMATCHED, None

    if len(candidates) > 1:
        return MatchingStatus.AMBIGUOUS, None

    return MatchingStatus.MATCHED, candidates[0]

def resolve_po_item(
    description: str,
    product_id: str | None,
    unit_of_measure: str,
    po_index: dict[str, list[PurchaseOrderItem]],
    resolver: PurchaseOrderProductResolver,
) -> tuple[MatchingStatus, PurchaseOrderItem | None]:

    normalized_id = normalize_product_id(product_id)

    # Explicit unauthorized product
    if normalized_id is not None:

        status, po_item = find_exact_match(
            normalized_id,
            po_index,
        )

        if status != MatchingStatus.MATCHED:
            return status, None

    # Resolve using exact, fuzzy and semantic matching
    result = resolver.resolve(
        description=description,
        product_id=product_id,
        unit_of_measure=unit_of_measure,
    )

    if result.status == MatchStatus.REVIEW_REQUIRED:

        return MatchingStatus.AMBIGUOUS, None

    if result.status == MatchStatus.UNMATCHED:

        return MatchingStatus.UNMATCHED, None

    # Resolve product to a unique PO line
    status, po_item = find_exact_match(
        result.matched_product_id,
        po_index,
    )

    if status != MatchingStatus.MATCHED or po_item is None:

        return status, None

    # Preserve strict unit validation
    if unit_of_measure != po_item.unit_of_measure:

        return MatchingStatus.AMBIGUOUS, None

    return MatchingStatus.MATCHED, po_item

def match_invoice_item(
    invoice_item: InvoiceItem,
    purchase_order: PurchaseOrder,
    po_index: dict[str, list[PurchaseOrderItem]],
    resolver: PurchaseOrderProductResolver | None = None,
) -> MatchedLineItem:

    if resolver is None:

        resolver = PurchaseOrderProductResolver(
            purchase_order
        )

    match_result = resolver.resolve(
        description=invoice_item.description,
        product_id=invoice_item.product_id,
        unit_of_measure=invoice_item.unit_of_measure,
    )

    po_item = None

    resolved_product_id = invoice_item.product_id

    matching_reason = match_result.reason

    # Convert matching result into reconciliation status
    if match_result.status == MatchStatus.MATCHED:

        status, po_item = find_exact_match(
            match_result.matched_product_id,
            po_index,
        )

        if (
            status == MatchingStatus.MATCHED
            and po_item is not None
        ):

            resolved_product_id = po_item.product_id

        else:

            matching_reason = (
                "Product identified, but the corresponding "
                "purchase order line is missing or ambiguous."
            )

    elif match_result.status == MatchStatus.REVIEW_REQUIRED:

        if (
            invoice_item.product_id
            and invoice_item.product_id not in po_index
        ):

            status = MatchingStatus.UNMATCHED

            matching_reason = (
                "Provided product ID is not authorized "
                "by the purchase order."
            )

        else:

            status = MatchingStatus.AMBIGUOUS

    else:

        status = MatchingStatus.UNMATCHED

    return MatchedLineItem(
        invoice_item_id=invoice_item.invoice_item_id,

        po_item_id=(
            po_item.po_item_id if po_item else None
        ),

        product_id=resolved_product_id,

        original_product_id=invoice_item.product_id,

        matching_status=status,

        matching_method=match_result.method.value,

        matching_confidence=match_result.confidence,

        matching_reason=matching_reason,

        matching_candidates=match_result.candidates,

        quantity_ordered=(
            po_item.quantity_ordered if po_item else None
        ),

        quantity_billed=invoice_item.quantity_billed,

        po_unit_price_cents=(
            po_item.unit_price_cents if po_item else None
        ),

        invoice_unit_price_cents=(
            invoice_item.unit_price_cents
        ),

        evidence=DocumentEvidence(
            po_id=purchase_order.po_id,

            po_item_ids=(
                [po_item.po_item_id] if po_item else []
            ),

            invoice_item_ids=[
                invoice_item.invoice_item_id
            ],
        ),
    )

def match_receipt_item(
    receipt_item: GoodsReceiptItem,
    po_index: dict[str, list[PurchaseOrderItem]],
    resolver: PurchaseOrderProductResolver | None = None,
) -> tuple[MatchingStatus, PurchaseOrderItem | None]:

    # Preserve backward compatibility
    if resolver is None:

        return find_exact_match(
            receipt_item.product_id,
            po_index,
        )

    return resolve_po_item(
        description=receipt_item.description,
        product_id=receipt_item.product_id,
        unit_of_measure=receipt_item.unit_of_measure,
        po_index=po_index,
        resolver=resolver,
    )

def match_invoice_items(
    invoice_items: list[InvoiceItem],
    purchase_order: PurchaseOrder,
    resolver: PurchaseOrderProductResolver | None = None,
) -> list[MatchedLineItem]:

    po_index = build_po_index(purchase_order)

    if resolver is None:

        resolver = PurchaseOrderProductResolver(
            purchase_order
        )

    results = []

    for item in invoice_items:

        result = match_invoice_item(
            invoice_item=item,
            purchase_order=purchase_order,
            po_index=po_index,
            resolver=resolver,
        )

        results.append(result)

    return results

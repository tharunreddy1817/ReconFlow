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

def match_invoice_item(
    invoice_item: InvoiceItem,
    purchase_order: PurchaseOrder,
    po_index: dict[str, list[PurchaseOrderItem]]
) -> MatchedLineItem:

    status, po_item = find_exact_match(
        invoice_item.product_id,
        po_index
    )

    return MatchedLineItem(
        invoice_item_id=invoice_item.invoice_item_id,

        po_item_id=(
            po_item.po_item_id if po_item else None
        ),

        product_id=invoice_item.product_id,

        matching_status=status,

        matching_method=(
            "EXACT_ID" if po_item else None
        ),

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
            ]
        )
    )

def match_receipt_item(
    receipt_item: GoodsReceiptItem,
    po_index: dict[str, list[PurchaseOrderItem]]
) -> tuple[MatchingStatus, PurchaseOrderItem | None]:

    return find_exact_match(
        receipt_item.product_id,
        po_index
    )

def match_invoice_items(
    invoice_items: list[InvoiceItem],
    purchase_order: PurchaseOrder
) -> list[MatchedLineItem]:

    po_index = build_po_index(purchase_order)

    results = []

    for item in invoice_items:
        result = match_invoice_item(
            item,
            purchase_order,
            po_index
        )

        results.append(result)

    return results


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

from app.information_extraction.classifier import (
    DocumentType
)


StructuredDocument = PurchaseOrder | GoodsReceipt | Invoice


def generate_item_id(
    document_id: str,
    index: int
) -> str:

    return f"{document_id}-EXT-{index:03d}"


def convert_purchase_order(
    header: dict,
    items: list[dict]
) -> PurchaseOrder:

    validated_items = []

    for index, item in enumerate(items, start=1):

        item_data = {
            **item,
            "po_item_id": generate_item_id(
                header["po_id"],
                index
            )
        }

        validated_items.append(
            PurchaseOrderItem.model_validate(item_data)
        )

    return PurchaseOrder.model_validate({
        **header,
        "items": validated_items
    })


def convert_goods_receipt(
    header: dict,
    items: list[dict]
) -> GoodsReceipt:

    validated_items = []

    for index, item in enumerate(items, start=1):

        item_data = {
            **item,
            "receipt_item_id": generate_item_id(
                header["receipt_id"],
                index
            )
        }

        validated_items.append(
            GoodsReceiptItem.model_validate(item_data)
        )

    return GoodsReceipt.model_validate({
        **header,
        "items": validated_items
    })


def convert_invoice(
    header: dict,
    items: list[dict]
) -> Invoice:

    validated_items = []

    for index, item in enumerate(items, start=1):

        item_data = {
            **item,
            "invoice_item_id": generate_item_id(
                header["invoice_id"],
                index
            )
        }

        validated_items.append(
            InvoiceItem.model_validate(item_data)
        )

    return Invoice.model_validate({
        **header,
        "items": validated_items
    })


def convert_document(
    document_type: DocumentType,
    header: dict,
    items: list[dict]
) -> StructuredDocument:

    if document_type == DocumentType.PURCHASE_ORDER:

        return convert_purchase_order(header, items)

    if document_type == DocumentType.GOODS_RECEIPT:

        return convert_goods_receipt(header, items)

    if document_type == DocumentType.INVOICE:

        return convert_invoice(header, items)

    raise ValueError(
        f"Unsupported document type: {document_type}"
    )
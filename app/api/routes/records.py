
from fastapi import APIRouter, HTTPException

from app.api.dependencies import DatabaseDependency

from app.database.repository import (
    get_purchase_order,
    get_goods_receipt,
    get_invoice,
)

from app.schemas.purchase_order import PurchaseOrder
from app.schemas.goods_receipt import GoodsReceipt
from app.schemas.invoice import Invoice

from typing import Annotated

from fastapi import Query

from app.api.schemas import PaginatedResponse

from app.schemas.dashboard import InvoiceSummary

from app.database.reconciliation_repository import (
    list_invoice_summaries,
    count_invoices,
)

router = APIRouter(tags=["Records"])


@router.get(
    "/purchase-orders/{po_id}",
    response_model=PurchaseOrder,
)
def retrieve_purchase_order(
    po_id: str,
    conn: DatabaseDependency,
) -> PurchaseOrder:

    purchase_order = get_purchase_order(
        conn,
        po_id,
    )

    if purchase_order is None:

        raise HTTPException(
            status_code=404,
            detail=f"Purchase order not found: {po_id}",
        )

    return purchase_order


@router.get(
    "/goods-receipts/{receipt_id}",
    response_model=GoodsReceipt,
)
def retrieve_goods_receipt(
    receipt_id: str,
    conn: DatabaseDependency,
) -> GoodsReceipt:

    receipt = get_goods_receipt(
        conn,
        receipt_id,
    )

    if receipt is None:

        raise HTTPException(
            status_code=404,
            detail=f"Goods receipt not found: {receipt_id}",
        )

    return receipt

@router.get(
    "/invoices",
    response_model=PaginatedResponse[InvoiceSummary],
)
def retrieve_invoices(
    conn: DatabaseDependency,
    limit: Annotated[
        int,
        Query(ge=1, le=100),
    ] = 50,
    offset: Annotated[
        int,
        Query(ge=0),
    ] = 0,
) -> PaginatedResponse[InvoiceSummary]:

    conn.execute("BEGIN")

    try:

        total = count_invoices(conn)

        invoices = list_invoice_summaries(
            conn,
            limit=limit,
            offset=offset,
        )

    finally:

        conn.rollback()

    return PaginatedResponse[InvoiceSummary](
        items=invoices,
        total=total,
        limit=limit,
        offset=offset,
    )

@router.get(
    "/invoices/{invoice_id}",
    response_model=Invoice,
)
def retrieve_invoice(
    invoice_id: str,
    conn: DatabaseDependency,
) -> Invoice:

    invoice = get_invoice(
        conn,
        invoice_id,
    )

    if invoice is None:

        raise HTTPException(
            status_code=404,
            detail=f"Invoice not found: {invoice_id}",
        )

    return invoice

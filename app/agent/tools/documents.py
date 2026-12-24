from pathlib import Path
from typing import Any

from app.database import repository

from app.agent.tools.base import (
    DEFAULT_DB_PATH,
    read_only_connection,
    require_record,
    serialize_record,
)


def get_invoice(
    invoice_id: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:

    with read_only_connection(db_path) as conn:

        invoice = require_record(
            repository.get_invoice(conn, invoice_id),
            "Invoice",
            invoice_id,
        )

        return {
            "source": "invoice",
            "invoice_id": invoice_id,
            "invoice": serialize_record(invoice),
        }


def get_purchase_order(
    po_id: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:

    with read_only_connection(db_path) as conn:

        purchase_order = require_record(
            repository.get_purchase_order(conn, po_id),
            "Purchase order",
            po_id,
        )

        return {
            "source": "purchase_order",
            "po_id": po_id,
            "purchase_order": serialize_record(
                purchase_order
            ),
        }


def get_goods_receipts(
    po_id: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:

    with read_only_connection(db_path) as conn:

        require_record(
            repository.get_purchase_order(conn, po_id),
            "Purchase order",
            po_id,
        )

        receipts = repository.get_goods_receipts_by_po(
            conn,
            po_id,
        )

        return {
            "source": "goods_receipts",
            "po_id": po_id,
            "receipt_count": len(receipts),
            "goods_receipts": serialize_record(receipts),
        }
from pathlib import Path
from typing import Any

from app.database import repository

from app.agent.tools.base import (
    DEFAULT_DB_PATH,
    read_only_connection,
    require_record,
    serialize_record,
)


def _validate_limit(limit: int) -> None:

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= 100
    ):
        raise ValueError(
            "limit must be an integer between 1 and 100"
        )


def get_previous_invoices(
    invoice_id: str,
    limit: int = 20,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:

    _validate_limit(limit)

    with read_only_connection(db_path) as conn:

        invoice = require_record(
            repository.get_invoice(conn, invoice_id),
            "Invoice",
            invoice_id,
        )

        related_invoices = repository.get_invoices_by_po(
            conn,
            invoice.po_id,
        )

        same_number_invoices = (
            repository.get_invoices_by_supplier_number(
                conn,
                invoice.supplier_id,
                invoice.invoice_number,
            )
        )

        current_key = (
            invoice.invoice_date,
            invoice.invoice_id,
        )

        previous = [
            item
            for item in related_invoices
            if (
                item.invoice_date,
                item.invoice_id,
            ) < current_key
        ]

        duplicate_candidates = [
            item
            for item in same_number_invoices
            if item.invoice_id != invoice_id
        ]

        previous.sort(
            key=lambda item: (
                item.invoice_date,
                item.invoice_id,
            ),
            reverse=True,
        )

        duplicate_candidates.sort(
            key=lambda item: (
                item.invoice_date,
                item.invoice_id,
            ),
            reverse=True,
        )

        return {
            "source": "invoice_history",
            "invoice_id": invoice_id,
            "po_id": invoice.po_id,
            "supplier_id": invoice.supplier_id,
            "previous_invoice_count": len(previous),
            "duplicate_candidate_count": len(
                duplicate_candidates
            ),
            "previous_invoices": serialize_record(
                previous[:limit]
            ),
            "duplicate_candidates": serialize_record(
                duplicate_candidates[:limit]
            ),
            "truncated": (
                len(previous) > limit
                or len(duplicate_candidates) > limit
            ),
        }


def get_supplier_history(
    supplier_id: str,
    limit: int = 20,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:

    _validate_limit(limit)

    with read_only_connection(db_path) as conn:

        supplier = require_record(
            repository.get_supplier(conn, supplier_id),
            "Supplier",
            supplier_id,
        )

        total_count = conn.execute(
            """
            SELECT COUNT(*)
            FROM invoices
            WHERE supplier_id = ?
            """,
            (supplier_id,),
        ).fetchone()[0]

        rows = conn.execute(
            """
            SELECT invoice_id
            FROM invoices
            WHERE supplier_id = ?
            ORDER BY invoice_date DESC, invoice_id DESC
            LIMIT ?
            """,
            (supplier_id, limit),
        ).fetchall()

        invoices = [
            require_record(
                repository.get_invoice(
                    conn,
                    row["invoice_id"],
                ),
                "Invoice",
                row["invoice_id"],
            )
            for row in rows
        ]

        return {
            "source": "supplier_history",
            "supplier_id": supplier_id,
            "supplier": serialize_record(supplier),
            "total_invoice_count": total_count,
            "returned_invoice_count": len(invoices),
            "invoices": serialize_record(invoices),
            "truncated": total_count > len(invoices),
        }
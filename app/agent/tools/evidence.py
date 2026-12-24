from pathlib import Path
from typing import Any

from app.database import repository

from app.database.reconciliation_repository import (
    get_latest_reconciliation_result,
)

from app.agent.tools.base import (
    DEFAULT_DB_PATH,
    EvidenceUnavailableError,
    read_only_connection,
    require_record,
    serialize_record,
)


def _load_reconciliation_evidence(
    invoice_id: str,
    db_path: str | Path,
) -> dict[str, Any]:

    with read_only_connection(db_path) as conn:

        require_record(
            repository.get_invoice(conn, invoice_id),
            "Invoice",
            invoice_id,
        )

        stored_result = get_latest_reconciliation_result(
            conn,
            invoice_id,
        )

        if stored_result is None:
            raise EvidenceUnavailableError(
                "No persisted reconciliation result "
                f"found for invoice: {invoice_id}"
            )

        return serialize_record(stored_result)


def get_matching_evidence(
    invoice_id: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:

    evidence = _load_reconciliation_evidence(
        invoice_id,
        db_path,
    )

    return {
        "source": "persisted_reconciliation",
        "invoice_id": invoice_id,
        "purpose": "product_matching_investigation",
        "reconciliation_evidence": evidence,
    }


def calculate_discrepancy(
    invoice_id: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:

    evidence = _load_reconciliation_evidence(
        invoice_id,
        db_path,
    )

    return {
        "source": "deterministic_reconciliation_engine",
        "invoice_id": invoice_id,
        "purpose": "financial_discrepancy_investigation",
        "calculation_method": (
            "Previously computed reconciliation result"
        ),
        "reconciliation_evidence": evidence,
    }
import json
import sqlite3

from uuid import uuid4

from app.schemas.reconciliation_persistence import (
    ReconciliationRun,
    ReconciliationRunStatus,
    StoredReconciliationResult,
)

from app.matching.config import MatchingConfig

from app.schemas.reconciliation import (
    MatchedLineItem,
    ReconciliationException,
    ReconciliationResult,
)

def _to_json(value) -> str:

    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
    )

def insert_reconciliation_run(
    conn: sqlite3.Connection,
    run: ReconciliationRun,
) -> None:

    run = ReconciliationRun.model_validate(
        run.model_dump()
    )

    if run.status != ReconciliationRunStatus.RUNNING:

        raise ValueError(
            "New reconciliation runs must "
            "have RUNNING status"
        )

    conn.execute(
        """
        INSERT INTO reconciliation_runs (
            run_id,
            run_type,
            matching_strategy,
            matching_config_json,
            status,
            started_at,
            completed_at,
            total_invoices,
            successful_invoices,
            failed_invoices,
            error_message
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run.run_id,
            run.run_type.value,
            run.matching_config.strategy.value,
            run.matching_config.model_dump_json(),
            run.status.value,
            run.started_at.isoformat(),
            None,
            run.total_invoices,
            run.successful_invoices,
            run.failed_invoices,
            run.error_message,
        ),
    )

def update_reconciliation_run(
    conn: sqlite3.Connection,
    run: ReconciliationRun,
) -> None:

    run = ReconciliationRun.model_validate(
        run.model_dump()
    )

    if run.status == ReconciliationRunStatus.RUNNING:

        raise ValueError(
            "Run update requires a terminal status"
        )

    existing = conn.execute(
        """
        SELECT *
        FROM reconciliation_runs
        WHERE run_id = ?
        """,
        (run.run_id,),
    ).fetchone()

    if existing is None:

        raise ValueError(
            f"Reconciliation run not found: {run.run_id}"
        )

    if existing["status"] != "RUNNING":

        raise ValueError(
            "Finished reconciliation runs "
            "cannot be modified"
        )

    if (
        existing["total_invoices"]
        != run.total_invoices
    ):

        raise ValueError(
            "Run invoice count cannot be modified"
        )

    if (
        existing["run_type"] != run.run_type.value
        or existing["started_at"]
        != run.started_at.isoformat()
        or existing["matching_strategy"]
        != run.matching_config.strategy.value
        or json.loads(existing["matching_config_json"])
        != run.matching_config.model_dump(mode="json")
    ):

        raise ValueError(
            "Original run metadata cannot be modified"
        )

    persisted_count = conn.execute(
        """
        SELECT COUNT(*)
        FROM reconciliation_results
        WHERE run_id = ?
        """,
        (run.run_id,),
    ).fetchone()[0]

    if persisted_count != run.successful_invoices:

        raise ValueError(
            "Successful invoice count does not "
            "match persisted reconciliation results"
        )

    cursor = conn.execute(
        """
        UPDATE reconciliation_runs
        SET
            status = ?,
            completed_at = ?,
            successful_invoices = ?,
            failed_invoices = ?,
            error_message = ?
        WHERE run_id = ?
        AND status = 'RUNNING'
        """,
        (
            run.status.value,
            run.completed_at.isoformat() if run.completed_at is not None else None,
            run.successful_invoices,
            run.failed_invoices,
            run.error_message,
            run.run_id,
        ),
    )

    if cursor.rowcount != 1:

        raise RuntimeError(
            "Reconciliation run update failed"
        )

def _insert_matched_items(
    conn: sqlite3.Connection,
    stored: StoredReconciliationResult,
) -> None:

    rows = []

    for position, item in enumerate(
        stored.result.matched_items
    ):

        data = item.model_dump(mode="json")

        rows.append(
            (
                str(uuid4()),
                stored.result_id,
                position,
                data["invoice_item_id"],
                data["po_item_id"],
                data["product_id"],
                data["original_product_id"],
                data["matching_status"],
                data["matching_method"],
                data["matching_confidence"],
                data["matching_reason"],
                _to_json(data["matching_candidates"]),
                data["quantity_ordered"],
                data["quantity_received"],
                data["quantity_previously_billed"],
                data["quantity_billed"],
                data["supported_quantity"],
                data["unsupported_quantity"],
                data["po_unit_price_cents"],
                data["invoice_unit_price_cents"],
                _to_json(data["evidence"]),
            )
        )

    conn.executemany(
        """
        INSERT INTO reconciliation_matched_items (
            matched_item_id,
            result_id,
            item_position,
            invoice_item_id,
            po_item_id,
            product_id,
            original_product_id,
            matching_status,
            matching_method,
            matching_confidence,
            matching_reason,
            matching_candidates_json,
            quantity_ordered,
            quantity_received,
            quantity_previously_billed,
            quantity_billed,
            supported_quantity,
            unsupported_quantity,
            po_unit_price_cents,
            invoice_unit_price_cents,
            evidence_json
        )
        VALUES (
            ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?
        )
        """,
        rows,
    )

def _insert_exceptions(
    conn: sqlite3.Connection,
    stored: StoredReconciliationResult,
) -> None:

    rows = []

    for position, exception in enumerate(
        stored.result.exceptions
    ):

        data = exception.model_dump(mode="json")

        rows.append(
            (
                str(uuid4()),
                stored.result_id,
                position,
                data["exception_type"],
                data["message"],
                data["product_id"],
                data["invoice_item_id"],
                _to_json(data["expected_value"]),
                _to_json(data["actual_value"]),
                data["difference"],
                data["financial_difference_cents"],
                data["disputed_amount_cents"],
                _to_json(data["evidence"]),
                data["recommended_action"],
            )
        )

    conn.executemany(
        """
        INSERT INTO reconciliation_exceptions (
            exception_id,
            result_id,
            exception_position,
            exception_type,
            message,
            product_id,
            invoice_item_id,
            expected_value_json,
            actual_value_json,
            difference,
            financial_difference_cents,
            disputed_amount_cents,
            evidence_json,
            recommended_action
        )
        VALUES (
            ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?
        )
        """,
        rows,
    )

def insert_reconciliation_result(
    conn: sqlite3.Connection,
    stored: StoredReconciliationResult,
) -> None:

    if not conn.in_transaction:

        raise RuntimeError(
            "Result persistence requires "
            "an active database transaction"
        )

    stored = StoredReconciliationResult.model_validate(
        stored.model_dump()
    )

    result = stored.result

    data = result.model_dump(mode="json")

    savepoint = f"result_{uuid4().hex}"

    conn.execute(
        f"SAVEPOINT {savepoint}"
    )

    try:

        run = conn.execute(
            """
            SELECT status, total_invoices
            FROM reconciliation_runs
            WHERE run_id = ?
            """,
            (stored.run_id,),
        ).fetchone()

        if run is None:

            raise ValueError(
                f"Run not found: {stored.run_id}"
            )

        if run["status"] != "RUNNING":

            raise ValueError(
                "Results cannot be added "
                "to a finished run"
            )

        count = conn.execute(
            """
            SELECT COUNT(*)
            FROM reconciliation_results
            WHERE run_id = ?
            """,
            (stored.run_id,),
        ).fetchone()[0]

        if count >= run["total_invoices"]:

            raise ValueError(
                "Run invoice capacity exceeded"
            )

        invoice = conn.execute(
            """
            SELECT po_id, supplier_id
            FROM invoices
            WHERE invoice_id = ?
            """,
            (result.invoice_id,),
        ).fetchone()

        if invoice is None:

            raise ValueError(
                f"Invoice not found: {result.invoice_id}"
            )

        if (
            invoice["po_id"] != result.po_id
            or invoice["supplier_id"] != result.supplier_id
        ):

            raise ValueError(
                "Result identifiers do not "
                "match the original invoice"
            )

        conn.execute(
            """
            INSERT INTO reconciliation_results (
                result_id,
                run_id,
                invoice_id,
                po_id,
                supplier_id,
                status,
                invoice_total_cents,
                total_disputed_amount_cents,
                validation_issues_json,
                evidence_json,
                review_status,
                reconciled_at
            )
            VALUES (
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?
            )
            """,
            (
                stored.result_id,
                stored.run_id,
                result.invoice_id,
                result.po_id,
                result.supplier_id,
                data["status"],
                result.invoice_total_cents,
                result.total_disputed_amount_cents,
                _to_json(data["validation_issues"]),
                _to_json(data["evidence"]),
                data["review_status"],
                result.reconciled_at.isoformat(),
            ),
        )

        _insert_matched_items(
            conn,
            stored,
        )

        _insert_exceptions(
            conn,
            stored,
        )

    except BaseException:

        conn.execute(
            f"ROLLBACK TO SAVEPOINT {savepoint}"
        )

        conn.execute(
            f"RELEASE SAVEPOINT {savepoint}"
        )

        raise

    else:

        conn.execute(
            f"RELEASE SAVEPOINT {savepoint}"
        )

def _row_to_run(
    row: sqlite3.Row,
) -> ReconciliationRun:

    return ReconciliationRun(
        run_id=row["run_id"],
        run_type=row["run_type"],
        matching_config=MatchingConfig.model_validate_json(
            row["matching_config_json"]
        ),
        status=row["status"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
        total_invoices=row["total_invoices"],
        successful_invoices=row["successful_invoices"],
        failed_invoices=row["failed_invoices"],
        error_message=row["error_message"],
    )


def get_reconciliation_run(
    conn: sqlite3.Connection,
    run_id: str,
) -> ReconciliationRun | None:

    row = conn.execute(
        """
        SELECT *
        FROM reconciliation_runs
        WHERE run_id = ?
        """,
        (run_id,),
    ).fetchone()

    if row is None:

        return None

    return _row_to_run(row)

def _get_matched_items(
    conn: sqlite3.Connection,
    result_id: str,
) -> list[MatchedLineItem]:

    rows = conn.execute(
        """
        SELECT *
        FROM reconciliation_matched_items
        WHERE result_id = ?
        ORDER BY item_position
        """,
        (result_id,),
    ).fetchall()

    items = []

    for row in rows:

        item = MatchedLineItem(
            invoice_item_id=row["invoice_item_id"],
            po_item_id=row["po_item_id"],
            product_id=row["product_id"],
            original_product_id=row["original_product_id"],
            matching_status=row["matching_status"],
            matching_method=row["matching_method"],
            matching_confidence=row["matching_confidence"],
            matching_reason=row["matching_reason"],
            matching_candidates=json.loads(
                row["matching_candidates_json"]
            ),
            quantity_ordered=row["quantity_ordered"],
            quantity_received=row["quantity_received"],
            quantity_previously_billed=row[
                "quantity_previously_billed"
            ],
            quantity_billed=row["quantity_billed"],
            supported_quantity=row["supported_quantity"],
            unsupported_quantity=row["unsupported_quantity"],
            po_unit_price_cents=row["po_unit_price_cents"],
            invoice_unit_price_cents=row[
                "invoice_unit_price_cents"
            ],
            evidence=json.loads(
                row["evidence_json"]
            ),
        )

        items.append(item)

    return items

def _get_exceptions(
    conn: sqlite3.Connection,
    result_id: str,
) -> list[ReconciliationException]:

    rows = conn.execute(
        """
        SELECT *
        FROM reconciliation_exceptions
        WHERE result_id = ?
        ORDER BY exception_position
        """,
        (result_id,),
    ).fetchall()

    exceptions = []

    for row in rows:

        exception = ReconciliationException(
            exception_type=row["exception_type"],
            message=row["message"],
            product_id=row["product_id"],
            invoice_item_id=row["invoice_item_id"],
            expected_value=(
                json.loads(row["expected_value_json"])
                if row["expected_value_json"] is not None
                else None
            ),
            actual_value=(
                json.loads(row["actual_value_json"])
                if row["actual_value_json"] is not None
                else None
            ),
            difference=row["difference"],
            financial_difference_cents=row[
                "financial_difference_cents"
            ],
            disputed_amount_cents=row[
                "disputed_amount_cents"
            ],
            evidence=json.loads(
                row["evidence_json"]
            ),
            recommended_action=row[
                "recommended_action"
            ],
        )

        exceptions.append(exception)

    return exceptions

def _row_to_result(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
) -> StoredReconciliationResult:

    result_id = row["result_id"]

    result = ReconciliationResult(
        invoice_id=row["invoice_id"],
        po_id=row["po_id"],
        supplier_id=row["supplier_id"],
        status=row["status"],
        matched_items=_get_matched_items(
            conn,
            result_id,
        ),
        exceptions=_get_exceptions(
            conn,
            result_id,
        ),
        validation_issues=json.loads(
            row["validation_issues_json"]
        ),
        invoice_total_cents=row[
            "invoice_total_cents"
        ],
        total_disputed_amount_cents=row[
            "total_disputed_amount_cents"
        ],
        evidence=json.loads(
            row["evidence_json"]
        ),
        review_status=row["review_status"],
        reconciled_at=row["reconciled_at"],
    )

    return StoredReconciliationResult(
        result_id=result_id,
        run_id=row["run_id"],
        result=result,
    )


def get_reconciliation_result(
    conn: sqlite3.Connection,
    result_id: str,
) -> StoredReconciliationResult | None:

    row = conn.execute(
        """
        SELECT *
        FROM reconciliation_results
        WHERE result_id = ?
        """,
        (result_id,),
    ).fetchone()

    if row is None:

        return None

    return _row_to_result(
        conn,
        row,
    )

def get_latest_reconciliation_result(
    conn: sqlite3.Connection,
    invoice_id: str,
) -> StoredReconciliationResult | None:

    row = conn.execute(
        """
        SELECT r.*
        FROM reconciliation_results AS r
        JOIN reconciliation_runs AS run
            ON r.run_id = run.run_id
        WHERE r.invoice_id = ?
        AND run.status IN ('COMPLETED', 'PARTIAL')
        ORDER BY
            r.reconciled_at DESC,
            r.rowid DESC
        LIMIT 1
        """,
        (invoice_id,),
    ).fetchone()

    if row is None:

        return None

    return _row_to_result(
        conn,
        row,
    )

def get_invoice_reconciliation_history(
    conn: sqlite3.Connection,
    invoice_id: str,
    limit: int = 50,
    offset: int = 0,
) -> list[StoredReconciliationResult]:

    if not 1 <= limit <= 500:

        raise ValueError(
            "limit must be between 1 and 500"
        )

    if offset < 0:

        raise ValueError(
            "offset cannot be negative"
        )

    rows = conn.execute(
        """
        SELECT r.*
        FROM reconciliation_results AS r
        JOIN reconciliation_runs AS run
            ON r.run_id = run.run_id
        WHERE r.invoice_id = ?
        AND run.status IN ('COMPLETED', 'PARTIAL')
        ORDER BY
            r.reconciled_at DESC,
            r.rowid DESC
        LIMIT ? OFFSET ?
        """,
        (
            invoice_id,
            limit,
            offset,
        ),
    ).fetchall()

    return [
        _row_to_result(conn, row)
        for row in rows
    ]

def get_run_reconciliation_results(
    conn: sqlite3.Connection,
    run_id: str,
) -> list[StoredReconciliationResult]:

    rows = conn.execute(
        """
        SELECT *
        FROM reconciliation_results
        WHERE run_id = ?
        ORDER BY
            reconciled_at,
            rowid
        """,
        (run_id,),
    ).fetchall()

    return [
        _row_to_result(conn, row)
        for row in rows
    ]

def list_reconciliation_runs(
    conn: sqlite3.Connection,
    limit: int = 50,
    offset: int = 0,
) -> list[ReconciliationRun]:

    if not 1 <= limit <= 500:

        raise ValueError(
            "limit must be between 1 and 500"
        )

    if offset < 0:

        raise ValueError(
            "offset cannot be negative"
        )

    rows = conn.execute(
        """
        SELECT *
        FROM reconciliation_runs
        ORDER BY
            started_at DESC,
            rowid DESC
        LIMIT ? OFFSET ?
        """,
        (
            limit,
            offset,
        ),
    ).fetchall()

    return [
        _row_to_run(row)
        for row in rows
    ]


def count_invoice_reconciliation_history(
    conn: sqlite3.Connection,
    invoice_id: str,
) -> int:

    row = conn.execute(
        """
        SELECT COUNT(*)
        FROM reconciliation_results AS r
        JOIN reconciliation_runs AS run
            ON r.run_id = run.run_id
        WHERE r.invoice_id = ?
        AND run.status IN ('COMPLETED', 'PARTIAL')
        """,
        (invoice_id,),
    ).fetchone()

    return int(row[0])

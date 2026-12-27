
from typing import Annotated

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
)

from app.api.dependencies import (
    DatabaseDependency,
    ReconciliationServiceDependency,
)

from app.api.schemas import (
    BatchReconciliationRequest,
    PaginatedResponse,
)

from app.database.repository import (
    get_invoice,
)

from app.database.reconciliation_repository import (
    get_latest_reconciliation_result,
    get_invoice_reconciliation_history,
    count_invoice_reconciliation_history,
)

from app.schemas.reconciliation_persistence import (
    ReconciliationRun,
    StoredReconciliationResult,
)

from app.schemas.dashboard import (
    ReconciliationSummary,
)

from app.schemas.reconciliation import (
    ReconciliationStatus,
)

from app.database.reconciliation_repository import (
    list_latest_reconciliation_results,
    count_latest_reconciliation_results,
    list_reconciliation_runs,
    count_reconciliation_runs,
    get_reconciliation_summary,
)

router = APIRouter(
    prefix="/reconciliation",
    tags=["Reconciliation"],
)


def ensure_invoice_exists(
    conn,
    invoice_id: str,
) -> None:

    invoice = get_invoice(
        conn,
        invoice_id,
    )

    if invoice is None:

        raise HTTPException(
            status_code=404,
            detail=f"Invoice not found: {invoice_id}",
        )


# ------------------------------------------
# Batch reconciliation
# ------------------------------------------

@router.post(
    "/batch",
    response_model=ReconciliationRun,
)
def reconcile_batch(
    service: ReconciliationServiceDependency,
    request: BatchReconciliationRequest | None = None,
) -> ReconciliationRun:

    invoice_ids = (
        request.invoice_ids
        if request is not None
        else None
    )

    run = service.reconcile_all_and_persist(
        invoice_ids=invoice_ids,
    )

    # Preserve detailed errors in the database,
    # but avoid exposing internal exceptions.
    if run.error_message is not None:

        return run.model_copy(
            update={
                "error_message": (
                    f"{run.failed_invoices} invoice(s) "
                    "could not be reconciled."
                )
            }
        )

    return run


# ------------------------------------------
# Individual reconciliation
# ------------------------------------------

@router.post(
    "/{invoice_id}",
    response_model=StoredReconciliationResult,
)
def reconcile_single_invoice(
    invoice_id: str,
    conn: DatabaseDependency,
    service: ReconciliationServiceDependency,
) -> StoredReconciliationResult:

    ensure_invoice_exists(
        conn,
        invoice_id,
    )

    return service.reconcile_and_persist(
        invoice_id,
    )


@router.get(
    "/results",
    response_model=PaginatedResponse[
        StoredReconciliationResult
    ],
)
def retrieve_latest_results(
    conn: DatabaseDependency,
    status: ReconciliationStatus | None = None,
    limit: Annotated[
        int,
        Query(ge=1, le=100),
    ] = 50,
    offset: Annotated[
        int,
        Query(ge=0),
    ] = 0,
) -> PaginatedResponse[StoredReconciliationResult]:

    conn.execute("BEGIN")

    try:

        total = count_latest_reconciliation_results(
            conn,
            status=status,
        )

        results = list_latest_reconciliation_results(
            conn,
            status=status,
            limit=limit,
            offset=offset,
        )

    finally:

        conn.rollback()

    return PaginatedResponse[
        StoredReconciliationResult
    ](
        items=results,
        total=total,
        limit=limit,
        offset=offset,
    )

@router.get(
    "/runs",
    response_model=PaginatedResponse[
        ReconciliationRun
    ],
)
def retrieve_reconciliation_runs(
    conn: DatabaseDependency,
    limit: Annotated[
        int,
        Query(ge=1, le=100),
    ] = 50,
    offset: Annotated[
        int,
        Query(ge=0),
    ] = 0,
) -> PaginatedResponse[ReconciliationRun]:

    conn.execute("BEGIN")

    try:

        total = count_reconciliation_runs(conn)

        runs = list_reconciliation_runs(
            conn,
            limit=limit,
            offset=offset,
        )

    finally:

        conn.rollback()

    public_runs = []

    for run in runs:

        if run.error_message is not None:

            run = run.model_copy(
                update={
                    "error_message": (
                        f"{run.failed_invoices} invoice(s) "
                        "could not be reconciled."
                    )
                }
            )

        public_runs.append(run)

    return PaginatedResponse[
        ReconciliationRun
    ](
        items=public_runs,
        total=total,
        limit=limit,
        offset=offset,
    )

@router.get(
    "/summary",
    response_model=ReconciliationSummary,
)
def retrieve_reconciliation_summary(
    conn: DatabaseDependency,
) -> ReconciliationSummary:

    conn.execute("BEGIN")

    try:

        summary = get_reconciliation_summary(
            conn
        )

    finally:

        conn.rollback()

    return summary

# ------------------------------------------
# Latest reconciliation result
# ------------------------------------------

@router.get(
    "/{invoice_id}",
    response_model=StoredReconciliationResult,
)
def retrieve_latest_reconciliation(
    invoice_id: str,
    conn: DatabaseDependency,
) -> StoredReconciliationResult:

    ensure_invoice_exists(
        conn,
        invoice_id,
    )

    result = get_latest_reconciliation_result(
        conn,
        invoice_id,
    )

    if result is None:

        raise HTTPException(
            status_code=404,
            detail=(
                "No reconciliation result found "
                f"for invoice: {invoice_id}"
            ),
        )

    return result


# ------------------------------------------
# Reconciliation history
# ------------------------------------------

@router.get(
    "/{invoice_id}/history",
    response_model=PaginatedResponse[
        StoredReconciliationResult
    ],
)
def retrieve_reconciliation_history(
    invoice_id: str,
    conn: DatabaseDependency,
    limit: Annotated[
        int,
        Query(ge=1, le=100),
    ] = 50,
    offset: Annotated[
        int,
        Query(ge=0),
    ] = 0,
) -> PaginatedResponse[StoredReconciliationResult]:

    conn.execute("BEGIN")

    try:

        ensure_invoice_exists(
            conn,
            invoice_id,
        )

        total = count_invoice_reconciliation_history(
            conn,
            invoice_id,
        )

        results = get_invoice_reconciliation_history(
            conn,
            invoice_id,
            limit=limit,
            offset=offset,
        )

    finally:

        conn.rollback()

    return PaginatedResponse[
        StoredReconciliationResult
    ](
        items=results,
        total=total,
        limit=limit,
        offset=offset,
    )

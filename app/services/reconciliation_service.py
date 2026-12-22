from contextlib import closing
from pathlib import Path

from app.database.connection import (
    DB_PATH,
    get_connection,
)

from app.matching.config import (
    PRODUCTION_CONFIG_PATH,
    MatchingConfig,
    load_matching_config,
)

from app.matching.semantic_matcher import (
    EmbeddingModel,
)

from app.reconciliation.engine import (
    reconcile_invoice,
    reconcile_all_invoices,
)

from app.schemas.reconciliation import (
    ReconciliationResult,
)

from datetime import datetime, timezone

from app.database.repository import (
    get_all_invoice_ids,
)

from app.database.reconciliation_repository import (
    insert_reconciliation_run,
    update_reconciliation_run,
    insert_reconciliation_result,
    get_reconciliation_run,
    get_reconciliation_result,
    get_latest_reconciliation_result,
    get_invoice_reconciliation_history,
    get_run_reconciliation_results,
    list_reconciliation_runs,
)

from app.schemas.reconciliation_persistence import (
    ReconciliationRun,
    ReconciliationRunType,
    ReconciliationRunStatus,
    StoredReconciliationResult,
)

class ReconciliationService:

    def __init__(
        self,
        db_path: str | Path = DB_PATH,
        matching_config: MatchingConfig | None = None,
        model: EmbeddingModel | None = None,
    ):

        self.db_path = Path(db_path)

        self.matching_config = (
            matching_config
            if matching_config is not None
            else load_matching_config(
                PRODUCTION_CONFIG_PATH
            )
        )

        self.model = model

    def reconcile(
        self,
        invoice_id: str,
    ) -> ReconciliationResult:

        with closing(
            get_connection(self.db_path)
        ) as conn:

            return reconcile_invoice(
                conn=conn,
                invoice_id=invoice_id,
                matching_config=self.matching_config,
                model=self.model,
            )

    def reconcile_all(
        self,
    ) -> list[ReconciliationResult]:

        with closing(
            get_connection(self.db_path)
        ) as conn:

            return reconcile_all_invoices(
                conn=conn,
                matching_config=self.matching_config,
                model=self.model,
            )

    def _finalize_run(
        self,
        run: ReconciliationRun,
        successful: int,
        failed: int,
        errors: list[str],
    ) -> ReconciliationRun:

        if failed == 0:

            status = ReconciliationRunStatus.COMPLETED

        elif successful == 0:

            status = ReconciliationRunStatus.FAILED

        else:

            status = ReconciliationRunStatus.PARTIAL

        return ReconciliationRun.model_validate({
            **run.model_dump(),
            "status": status,
            "successful_invoices": successful,
            "failed_invoices": failed,
            "completed_at": datetime.now(timezone.utc),
            "error_message": (
                "\n".join(errors)
                if errors
                else None
            ),
        })

    def reconcile_and_persist(
        self,
        invoice_id: str,
    ) -> StoredReconciliationResult:

        run = ReconciliationRun(
            run_type=ReconciliationRunType.SINGLE,
            matching_config=self.matching_config,
            total_invoices=1,
        )

        with closing(
            get_connection(self.db_path)
        ) as conn:

            # Create and commit the execution record.
            with conn:

                insert_reconciliation_run(
                    conn,
                    run,
                )

            try:

                result = reconcile_invoice(
                    conn=conn,
                    invoice_id=invoice_id,
                    matching_config=run.matching_config,
                    model=self.model,
                )

                stored = StoredReconciliationResult(
                    run_id=run.run_id,
                    result=result,
                )

                completed = self._finalize_run(
                    run=run,
                    successful=1,
                    failed=0,
                    errors=[],
                )

                with conn:

                    conn.execute("BEGIN IMMEDIATE")

                    insert_reconciliation_result(
                        conn,
                        stored,
                    )

                    update_reconciliation_run(
                        conn,
                        completed,
                    )

            except Exception as exc:

                failed = self._finalize_run(
                    run=run,
                    successful=0,
                    failed=1,
                    errors=[
                        f"{invoice_id}: "
                        f"{type(exc).__name__}: {exc}"
                    ],
                )

                with conn:

                    update_reconciliation_run(
                        conn,
                        failed,
                    )

                raise

        return stored

    
    def reconcile_all_and_persist(
        self,
        invoice_ids: list[str] | None = None,
    ) -> ReconciliationRun:

        with closing(
            get_connection(self.db_path)
        ) as conn:

            if invoice_ids is None:

                invoice_ids = get_all_invoice_ids(conn)

            else:

                invoice_ids = list(invoice_ids)

                if not invoice_ids:

                    raise ValueError(
                        "Invoice IDs cannot be empty"
                    )

                if any(
                    not invoice_id.strip()
                    for invoice_id in invoice_ids
                ):

                    raise ValueError(
                        "Invoice IDs cannot be blank"
                    )

                if len(invoice_ids) != len(set(invoice_ids)):

                    raise ValueError(
                        "Duplicate invoice IDs are not allowed"
                    )

            run = ReconciliationRun(
                run_type=ReconciliationRunType.BATCH,
                matching_config=self.matching_config,
                total_invoices=len(invoice_ids),
            )

            with conn:

                insert_reconciliation_run(
                    conn,
                    run,
                )

            successful = 0
            failed = 0
            errors = []

            for invoice_id in invoice_ids:

                try:

                    result = reconcile_invoice(
                        conn=conn,
                        invoice_id=invoice_id,
                        matching_config=run.matching_config,
                        model=self.model,
                    )

                    stored = StoredReconciliationResult(
                        run_id=run.run_id,
                        result=result,
                    )

                    with conn:

                        conn.execute("BEGIN IMMEDIATE")

                        insert_reconciliation_result(
                            conn,
                            stored,
                        )

                except Exception as exc:

                    failed += 1

                    errors.append(
                        f"{invoice_id}: "
                        f"{type(exc).__name__}: {exc}"
                    )

                else:

                    successful += 1

            completed = self._finalize_run(
                run=run,
                successful=successful,
                failed=failed,
                errors=errors,
            )

            with conn:

                update_reconciliation_run(
                    conn,
                    completed,
                )

        return completed

    def get_run(
        self,
        run_id: str,
    ) -> ReconciliationRun | None:

        with closing(
            get_connection(self.db_path)
        ) as conn:

            return get_reconciliation_run(
                conn,
                run_id,
            )


    def get_result(
        self,
        result_id: str,
    ) -> StoredReconciliationResult | None:

        with closing(
            get_connection(self.db_path)
        ) as conn:

            return get_reconciliation_result(
                conn,
                result_id,
            )


    def get_latest_result(
        self,
        invoice_id: str,
    ) -> StoredReconciliationResult | None:

        with closing(
            get_connection(self.db_path)
        ) as conn:

            return get_latest_reconciliation_result(
                conn,
                invoice_id,
            )


    def get_invoice_history(
        self,
        invoice_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[StoredReconciliationResult]:

        with closing(
            get_connection(self.db_path)
        ) as conn:

            return get_invoice_reconciliation_history(
                conn,
                invoice_id,
                limit=limit,
                offset=offset,
            )


    def get_run_results(
        self,
        run_id: str,
    ) -> list[StoredReconciliationResult]:

        with closing(
            get_connection(self.db_path)
        ) as conn:

            return get_run_reconciliation_results(
                conn,
                run_id,
            )


    def list_runs(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ReconciliationRun]:

        with closing(
            get_connection(self.db_path)
        ) as conn:

            return list_reconciliation_runs(
                conn,
                limit=limit,
                offset=offset,
            )
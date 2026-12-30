from datetime import datetime, timezone
from pathlib import Path

from app.agent.config import AgentConfig

from app.agent.models import InvestigationRequest

from app.agent.investigation_models import (
    InvestigationOutcome,
    InvestigationStatus,
)

from app.agent.investigator import (
    StructuredInvestigator,
)

from app.agent.providers.base import BaseLLMProvider

from app.agent.report_validator import (
    InvestigationValidationError,
)

from app.database.connection import (
    DB_PATH,
    get_connection,
)

from app.database.repository import get_invoice

from app.database.investigation_repository import (
    insert_investigation,
    get_investigation,
    get_invoice_investigation_history,
    list_investigations,
    count_investigations,
    count_invoice_investigations,
    review_investigation,
    get_investigation_reviews,
    InvestigationNotFoundError,
    StaleInvestigationError,
)

from app.schemas.investigation_persistence import (
    StoredInvestigation,
    InvestigationReview,
    InvestigationReviewRequest,
)

from app.schemas.reconciliation import ReviewStatus

from app.agent.providers.demo_provider import (
    build_demo_provider,
)

class InvestigationServiceError(ValueError):
    pass


class InvestigationInvoiceNotFoundError(
    InvestigationServiceError
):
    pass


class InvestigationService:

    def __init__(
        self,
        db_path: str | Path = DB_PATH,
        config: AgentConfig | None = None,
        provider: BaseLLMProvider | None = None,
        *,
        offline_demo: bool = False,
    ):
        if offline_demo and provider is not None:
            raise ValueError(
                "External providers are not allowed in offline demo mode"
            )

        self._db_path = Path(db_path).resolve()
        self._offline_demo = offline_demo

        self._investigator = (
            None
            if offline_demo
            else StructuredInvestigator(
                config=config,
                provider=provider,
                db_path=self._db_path,
            )
        )

    def _ensure_invoice_exists(
        self,
        invoice_id: str,
    ) -> None:

        conn = get_connection(self._db_path)

        try:

            invoice = get_invoice(
                conn,
                invoice_id,
            )

            if invoice is None:

                raise InvestigationInvoiceNotFoundError(
                    "Invoice not found"
                )

        finally:

            conn.close()

    def investigate_invoice(
        self,
        request: InvestigationRequest,
    ) -> StoredInvestigation:

        request = InvestigationRequest.model_validate(
            request.model_dump()
        )

        self._ensure_invoice_exists(
            request.invoice_id
        )

        created_at = datetime.now(timezone.utc)

        # No write transaction is held during
        # external LLM execution.
        if self._offline_demo:
            investigator = StructuredInvestigator(
                config=AgentConfig(
                    provider="mock",
                    model_name="offline-demo",
                ),
                provider=build_demo_provider(
                    request,
                    self._db_path,
                ),
                db_path=self._db_path,
            )
        else:
            investigator = self._investigator

        if investigator is None:
            raise InvestigationServiceError(
                "Investigator is not configured"
            )

        outcome = investigator.investigate(request)

        if outcome.invoice_id != request.invoice_id:

            raise InvestigationServiceError(
                "Investigation invoice ID mismatch"
            )

        completed_at = datetime.now(timezone.utc)

        is_completed = (
            outcome.status
            == InvestigationStatus.COMPLETED
        )

        record = StoredInvestigation(
            question=request.question,

            reconciliation_result_id=(
                outcome.report.reconciliation_result_id
                if outcome.report is not None
                else None
            ),

            outcome=outcome,

            review_status=(
                ReviewStatus.PENDING
                if is_completed
                else None
            ),

            created_at=created_at,

            completed_at=completed_at,
        )

        conn = get_connection(self._db_path)

        try:

            conn.execute("BEGIN IMMEDIATE")

            try:

                insert_investigation(
                    conn,
                    record,
                )

            except (
                StaleInvestigationError,
                InvestigationValidationError,
            ):

                conn.rollback()

                # Evidence changed after the agent
                # completed. Persist a failed outcome
                # instead of an outdated report.
                record = StoredInvestigation(
                    investigation_id=(
                        record.investigation_id
                    ),

                    reconciliation_result_id=(
                        record.reconciliation_result_id
                    ),

                    question=request.question,

                    outcome=InvestigationOutcome(
                        invoice_id=request.invoice_id,

                        status=(
                            InvestigationStatus
                            .VALIDATION_FAILED
                        ),

                        execution=outcome.execution,

                        error_message=(
                            "Investigation evidence "
                            "failed persistence validation"
                        ),
                    ),

                    created_at=created_at,

                    completed_at=datetime.now(
                        timezone.utc
                    ),
                )

                conn.execute("BEGIN IMMEDIATE")

                insert_investigation(
                    conn,
                    record,
                )

            conn.commit()

            return record

        except Exception:

            conn.rollback()

            raise

        finally:

            conn.close()

    def get_investigation(
        self,
        investigation_id: str,
    ) -> StoredInvestigation:

        conn = get_connection(self._db_path)

        try:

            record = get_investigation(
                conn,
                investigation_id,
            )

            if record is None:

                raise InvestigationNotFoundError(
                    "Investigation not found"
                )

            return record

        finally:

            conn.close()

    def get_invoice_history(
        self,
        invoice_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[StoredInvestigation]:

        self._ensure_invoice_exists(invoice_id)

        conn = get_connection(self._db_path)

        try:

            return get_invoice_investigation_history(
                conn,
                invoice_id,
                limit=limit,
                offset=offset,
            )

        finally:

            conn.close()

    def list_investigations(
        self,
        status: InvestigationStatus | None = None,
        review_status: ReviewStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[StoredInvestigation]:

        conn = get_connection(self._db_path)

        try:

            return list_investigations(
                conn,
                status=status,
                review_status=review_status,
                limit=limit,
                offset=offset,
            )

        finally:

            conn.close()

    def count_invoice_investigations(
        self,
        invoice_id: str,
    ) -> int:

        self._ensure_invoice_exists(invoice_id)

        conn = get_connection(self._db_path)

        try:

            return count_invoice_investigations(
                conn,
                invoice_id,
            )

        finally:

            conn.close()

    def review_investigation(
        self,
        investigation_id: str,
        request: InvestigationReviewRequest,
    ) -> InvestigationReview:

        conn = get_connection(self._db_path)

        try:

            conn.execute("BEGIN IMMEDIATE")

            review = review_investigation(
                conn,
                investigation_id,
                request,
            )

            conn.commit()

            return review

        except Exception:

            conn.rollback()

            raise

        finally:

            conn.close()

    def get_investigation_reviews(
        self,
        investigation_id: str,
    ) -> list[InvestigationReview]:

        conn = get_connection(self._db_path)

        try:

            record = get_investigation(
                conn,
                investigation_id,
            )

            if record is None:

                raise InvestigationNotFoundError(
                    "Investigation not found"
                )

            return get_investigation_reviews(
                conn,
                investigation_id,
            )

        finally:

            conn.close()

    def get_investigation_page(
        self,
        status: InvestigationStatus | None = None,
        review_status: ReviewStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[StoredInvestigation], int]:

        conn = get_connection(self._db_path)

        try:

            conn.execute("BEGIN")

            total = count_investigations(
                conn,
                status=status,
                review_status=review_status,
            )

            records = list_investigations(
                conn,
                status=status,
                review_status=review_status,
                limit=limit,
                offset=offset,
            )

            return records, total

        finally:

            conn.rollback()
            conn.close()

    def get_invoice_investigation_page(
        self,
        invoice_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[StoredInvestigation], int]:

        conn = get_connection(self._db_path)

        try:

            conn.execute("BEGIN")

            if get_invoice(conn, invoice_id) is None:

                raise InvestigationInvoiceNotFoundError(
                    "Invoice not found"
                )

            total = count_invoice_investigations(
                conn,
                invoice_id,
            )

            records = get_invoice_investigation_history(
                conn,
                invoice_id,
                limit=limit,
                offset=offset,
            )

            return records, total

        finally:

            conn.rollback()
            conn.close()
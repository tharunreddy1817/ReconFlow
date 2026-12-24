from pathlib import Path

from pydantic import ValidationError

from app.agent.config import AgentConfig

from app.agent.executor import AgentExecutor

from app.agent.models import (
    AgentExecution,
    AgentStatus,
    InvestigationRequest,
)

from app.agent.investigation_models import (
    InvestigationOutcome,
    InvestigationStatus,
)

from app.agent.providers.base import BaseLLMProvider

from app.agent.report_models import InvestigationDraft

from app.agent.report_validator import (
    InvestigationReportValidator,
    InvestigationValidationError,
)

from app.agent.tools.base import (
    DEFAULT_DB_PATH,
    read_only_connection,
)

from app.database.reconciliation_repository import (
    get_latest_reconciliation_result,
)

from app.schemas.reconciliation_persistence import (
    StoredReconciliationResult,
)


class StructuredInvestigator:

    def __init__(
        self,
        config: AgentConfig | None = None,
        provider: BaseLLMProvider | None = None,
        db_path: str | Path = DEFAULT_DB_PATH,
    ):

        self._db_path = Path(db_path).resolve()

        self._executor = AgentExecutor(
            config=config,
            provider=provider,
            db_path=self._db_path,
        )

    def _load_snapshot(
        self,
        invoice_id: str,
    ) -> StoredReconciliationResult | None:

        with read_only_connection(
            self._db_path
        ) as conn:

            return get_latest_reconciliation_result(
                conn,
                invoice_id,
            )

    @staticmethod
    def _failure(
        request: InvestigationRequest,
        status: InvestigationStatus,
        error_message: str,
        execution: AgentExecution | None = None,
    ) -> InvestigationOutcome:

        return InvestigationOutcome(
            invoice_id=request.invoice_id,
            status=status,
            execution=execution,
            error_message=error_message,
        )

    def investigate(
        self,
        request: InvestigationRequest,
    ) -> InvestigationOutcome:

        execution = None

        try:

            snapshot = self._load_snapshot(
                request.invoice_id
            )

            if snapshot is None:

                return self._failure(
                    request,
                    InvestigationStatus.EVIDENCE_UNAVAILABLE,
                    "No persisted reconciliation result "
                    "is available for this invoice",
                )

            execution = self._executor.investigate(
                request,
                structured=True,
            )

            if execution.status == AgentStatus.LIMIT_REACHED:

                return self._failure(
                    request,
                    InvestigationStatus.LIMIT_REACHED,
                    execution.error_message
                    or "Investigation limit reached",
                    execution,
                )

            if execution.status != AgentStatus.COMPLETED:

                return self._failure(
                    request,
                    InvestigationStatus.EXECUTION_FAILED,
                    execution.error_message
                    or "Agent execution failed",
                    execution,
                )

            if not execution.final_response:

                return self._failure(
                    request,
                    InvestigationStatus.INVALID_RESPONSE,
                    "Agent returned an empty response",
                    execution,
                )

            try:

                draft = InvestigationDraft.model_validate_json(
                    execution.final_response
                )

            except ValidationError:

                return self._failure(
                    request,
                    InvestigationStatus.INVALID_RESPONSE,
                    "Agent response does not conform "
                    "to the investigation schema",
                    execution,
                )

            tool_results = [
                result
                for step in execution.steps
                for result in step.tool_results
            ]

            try:

                validator = InvestigationReportValidator(
                    stored_result=snapshot,
                    tool_results=tool_results,
                )

                report = validator.validate(draft)

            except (
                InvestigationValidationError,
                ValidationError,
            ):

                return self._failure(
                    request,
                    InvestigationStatus.VALIDATION_FAILED,
                    "Investigation report failed "
                    "evidence or policy validation",
                    execution,
                )

            # Check whether a newer reconciliation
            # appeared during the investigation.
            latest_snapshot = self._load_snapshot(
                request.invoice_id
            )

            if latest_snapshot != snapshot:

                return self._failure(
                    request,
                    InvestigationStatus.VALIDATION_FAILED,
                    "Reconciliation evidence changed "
                    "during the investigation",
                    execution,
                )

            return InvestigationOutcome(
                invoice_id=request.invoice_id,
                status=InvestigationStatus.COMPLETED,
                execution=execution,
                report=report,
            )

        except Exception:

            return self._failure(
                request,
                InvestigationStatus.INTERNAL_ERROR,
                "Internal investigation failure",
                execution,
            )
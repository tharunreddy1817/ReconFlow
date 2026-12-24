from datetime import datetime

from pydantic import BaseModel, Field

from app.agent.investigation_models import (
    InvestigationStatus,
)

from app.agent.report_models import InvestigationReport

from app.schemas.investigation_persistence import (
    StoredInvestigation,
)

from app.schemas.reconciliation import ReviewStatus


PUBLIC_ERROR_MESSAGES = {
    InvestigationStatus.EVIDENCE_UNAVAILABLE:
        "No reconciliation evidence is available.",

    InvestigationStatus.EXECUTION_FAILED:
        "Investigation execution failed.",

    InvestigationStatus.LIMIT_REACHED:
        "Investigation execution limit reached.",

    InvestigationStatus.INVALID_RESPONSE:
        "Agent returned an invalid investigation response.",

    InvestigationStatus.VALIDATION_FAILED:
        "Investigation failed evidence or policy validation.",

    InvestigationStatus.INTERNAL_ERROR:
        "An internal investigation error occurred.",
}


class InvestigationExecutionSummary(BaseModel):

    total_tool_calls: int = Field(ge=0)

    total_input_tokens: int = Field(ge=0)

    total_output_tokens: int = Field(ge=0)

    total_tokens: int = Field(ge=0)

    duration_seconds: float | None = Field(
        default=None,
        ge=0,
    )


class InvestigationResponse(BaseModel):

    investigation_id: str

    invoice_id: str

    reconciliation_result_id: str | None

    status: InvestigationStatus

    review_status: ReviewStatus | None

    report: InvestigationReport | None

    execution_summary: (
        InvestigationExecutionSummary | None
    )

    error_message: str | None

    created_at: datetime

    completed_at: datetime

    @classmethod
    def from_record(
        cls,
        record: StoredInvestigation,
    ) -> "InvestigationResponse":

        outcome = record.outcome

        execution = outcome.execution

        execution_summary = None

        if execution is not None:

            duration = None

            if execution.completed_at is not None:

                duration = max(
                    0.0,
                    (
                        execution.completed_at
                        - execution.started_at
                    ).total_seconds(),
                )

            execution_summary = (
                InvestigationExecutionSummary(
                    total_tool_calls=(
                        execution.total_tool_calls
                    ),

                    total_input_tokens=(
                        execution.total_input_tokens
                    ),

                    total_output_tokens=(
                        execution.total_output_tokens
                    ),

                    total_tokens=(
                        execution.total_input_tokens
                        + execution.total_output_tokens
                    ),

                    duration_seconds=duration,
                )
            )

        return cls(
            investigation_id=record.investigation_id,

            invoice_id=outcome.invoice_id,

            reconciliation_result_id=(
                record.reconciliation_result_id
            ),

            status=outcome.status,

            review_status=record.review_status,

            report=outcome.report,

            execution_summary=execution_summary,

            error_message=PUBLIC_ERROR_MESSAGES.get(
                outcome.status
            ),

            created_at=record.created_at,

            completed_at=record.completed_at,
        )
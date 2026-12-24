from enum import Enum

from pydantic import (
    BaseModel,
    ConfigDict,
    model_validator,
)

from app.agent.models import (
    AgentExecution,
    AgentStatus,
)

from app.agent.report_models import (
    InvestigationReport,
)


class InvestigationStatus(str, Enum):

    COMPLETED = "COMPLETED"

    EVIDENCE_UNAVAILABLE = "EVIDENCE_UNAVAILABLE"

    EXECUTION_FAILED = "EXECUTION_FAILED"

    LIMIT_REACHED = "LIMIT_REACHED"

    INVALID_RESPONSE = "INVALID_RESPONSE"

    VALIDATION_FAILED = "VALIDATION_FAILED"

    INTERNAL_ERROR = "INTERNAL_ERROR"


class InvestigationOutcome(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
    )

    invoice_id: str

    status: InvestigationStatus

    execution: AgentExecution | None = None

    report: InvestigationReport | None = None

    error_message: str | None = None

    @model_validator(mode="after")
    def validate_outcome(self):

        if self.execution is not None:

            if self.execution.invoice_id != self.invoice_id:

                raise ValueError(
                    "Execution invoice ID mismatch"
                )

        if self.status == InvestigationStatus.COMPLETED:

            if self.report is None:

                raise ValueError(
                    "Completed investigation requires a report"
                )

            if (
                self.execution is None
                or self.execution.status
                != AgentStatus.COMPLETED
            ):

                raise ValueError(
                    "Completed investigation requires "
                    "successful agent execution"
                )

            if self.report.invoice_id != self.invoice_id:

                raise ValueError(
                    "Report invoice ID mismatch"
                )

            if self.error_message is not None:

                raise ValueError(
                    "Completed investigation cannot "
                    "contain an error"
                )

        else:

            if self.report is not None:

                raise ValueError(
                    "Failed investigation cannot "
                    "contain a validated report"
                )

            if not self.error_message:

                raise ValueError(
                    "Failed investigation requires "
                    "an error message"
                )

        return self
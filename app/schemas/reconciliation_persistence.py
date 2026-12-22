from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from pydantic import (
    BaseModel,
    Field,
    model_validator,
)

from app.matching.config import MatchingConfig

from app.schemas.reconciliation import (
    ReconciliationResult,
)


class ReconciliationRunType(str, Enum):

    SINGLE = "SINGLE"
    BATCH = "BATCH"


class ReconciliationRunStatus(str, Enum):

    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class ReconciliationRun(BaseModel):

    run_id: str = Field(
        default_factory=lambda: str(uuid4()),
        min_length=1,
    )

    run_type: ReconciliationRunType

    matching_config: MatchingConfig

    status: ReconciliationRunStatus = (
        ReconciliationRunStatus.RUNNING
    )

    started_at: datetime = Field(
        default_factory=lambda: datetime.now(
            timezone.utc
        )
    )

    completed_at: datetime | None = None

    total_invoices: int = Field(
        default=0,
        ge=0,
    )

    successful_invoices: int = Field(
        default=0,
        ge=0,
    )

    failed_invoices: int = Field(
        default=0,
        ge=0,
    )

    error_message: str | None = None

    @model_validator(mode="after")
    def validate_run(self):

        processed = (
            self.successful_invoices
            + self.failed_invoices
        )

        if processed > self.total_invoices:

            raise ValueError(
                "Processed invoices cannot exceed "
                "total invoices"
            )

        if (
            self.run_type
            == ReconciliationRunType.SINGLE
            and self.total_invoices != 1
        ):

            raise ValueError(
                "Single reconciliation runs must "
                "contain exactly one invoice"
            )

        if (
            self.started_at.utcoffset() is None
        ):

            raise ValueError(
                "started_at must be timezone-aware"
            )

        if self.completed_at is not None:

            if self.completed_at.utcoffset() is None:

                raise ValueError(
                    "completed_at must be timezone-aware"
                )

            if self.completed_at < self.started_at:

                raise ValueError(
                    "Completion time cannot precede "
                    "start time"
                )

        if self.status == ReconciliationRunStatus.RUNNING:

            if self.completed_at is not None:

                raise ValueError(
                    "Running executions cannot have "
                    "a completion timestamp"
                )

        else:

            if self.completed_at is None:

                raise ValueError(
                    "Finished executions require "
                    "a completion timestamp"
                )

        if self.status == ReconciliationRunStatus.COMPLETED:

            if (
                self.failed_invoices != 0
                or self.successful_invoices
                != self.total_invoices
            ):

                raise ValueError(
                    "Completed executions must "
                    "successfully process all invoices"
                )

        if self.status == ReconciliationRunStatus.PARTIAL:

            if (
                self.successful_invoices == 0
                or self.failed_invoices == 0
                or processed != self.total_invoices
            ):

                raise ValueError(
                    "Partial executions require both "
                    "successful and failed invoices"
                )

        if self.status == ReconciliationRunStatus.FAILED:

            if self.successful_invoices != 0:

                raise ValueError(
                    "Failed executions cannot contain "
                    "successful invoices"
                )

        return self


class StoredReconciliationResult(BaseModel):

    result_id: str = Field(
        default_factory=lambda: str(uuid4()),
        min_length=1,
    )

    run_id: str = Field(
        min_length=1,
    )

    result: ReconciliationResult
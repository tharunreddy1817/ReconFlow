from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.agent.investigation_models import (
    InvestigationOutcome,
    InvestigationStatus,
)

from app.schemas.reconciliation import ReviewStatus


RecordID = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
    ),
]


def utc_now() -> datetime:

    return datetime.now(timezone.utc)


class StoredInvestigation(BaseModel):

    model_config = ConfigDict(extra="forbid")

    investigation_id: RecordID = Field(
        default_factory=lambda: str(uuid4())
    )

    reconciliation_result_id: RecordID | None = None

    question: str | None = Field(
        default=None,
        min_length=1,
        max_length=2000,
    )

    outcome: InvestigationOutcome

    review_status: ReviewStatus | None = None

    created_at: datetime = Field(
        default_factory=utc_now
    )

    completed_at: datetime = Field(
        default_factory=utc_now
    )

    @model_validator(mode="after")
    def validate_record(self):

        if (
            self.created_at.utcoffset() is None
            or self.completed_at.utcoffset() is None
        ):

            raise ValueError(
                "Investigation timestamps must "
                "be timezone-aware"
            )

        if self.completed_at < self.created_at:

            raise ValueError(
                "Completion cannot precede creation"
            )

        if (
            self.outcome.status
            == InvestigationStatus.COMPLETED
        ):

            if self.outcome.report is None:

                raise ValueError(
                    "Completed investigation requires report"
                )

            if self.review_status is None:

                raise ValueError(
                    "Completed investigation requires "
                    "review status"
                )

            if (
                self.reconciliation_result_id
                != self.outcome.report.reconciliation_result_id
            ):

                raise ValueError(
                    "Reconciliation result ID mismatch"
                )

            if (
                self.outcome.report.review_status
                != ReviewStatus.PENDING
            ):

                raise ValueError(
                    "Original investigation report "
                    "must remain pending"
                )

        elif self.review_status is not None:

            raise ValueError(
                "Failed investigation cannot "
                "have review status"
            )

        return self


class InvestigationReviewRequest(BaseModel):

    model_config = ConfigDict(extra="forbid")

    reviewer_id: RecordID

    decision: Literal[
        ReviewStatus.APPROVED,
        ReviewStatus.REJECTED,
    ]

    comment: str | None = Field(
        default=None,
        max_length=2000,
    )


class InvestigationReview(BaseModel):

    model_config = ConfigDict(extra="forbid")

    review_id: RecordID = Field(
        default_factory=lambda: str(uuid4())
    )

    investigation_id: RecordID

    reviewer_id: RecordID

    previous_status: Literal[
        ReviewStatus.PENDING
    ] = ReviewStatus.PENDING

    decision: Literal[
        ReviewStatus.APPROVED,
        ReviewStatus.REJECTED,
    ]

    comment: str | None = Field(
        default=None,
        max_length=2000,
    )

    reviewed_at: datetime = Field(
        default_factory=utc_now
    )

    @model_validator(mode="after")
    def validate_timestamp(self):

        if self.reviewed_at.utcoffset() is None:

            raise ValueError(
                "Review timestamp must be timezone-aware"
            )

        return self
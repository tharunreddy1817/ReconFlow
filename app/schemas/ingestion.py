from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from pydantic import (
    BaseModel,
    Field,
    model_validator,
)

from app.schemas.information_extraction import (
    InformationExtractionResult,
)


class IngestionStatus(str, Enum):

    PROCESSING = "PROCESSING"

    INGESTED = "INGESTED"

    SKIPPED_DUPLICATE_FILE = "SKIPPED_DUPLICATE_FILE"

    SKIPPED_EXISTING_ENTITY = "SKIPPED_EXISTING_ENTITY"

    CONFLICT = "CONFLICT"

    FAILED = "FAILED"


SUCCESSFUL_INGESTION_STATUSES = frozenset({
    IngestionStatus.INGESTED,
    IngestionStatus.SKIPPED_DUPLICATE_FILE,
    IngestionStatus.SKIPPED_EXISTING_ENTITY,
})

class IngestionRecord(BaseModel):

    ingestion_id: str = Field(
        default_factory=lambda: str(uuid4()),
        min_length=1,
    )

    file_name: str = Field(min_length=1)

    file_hash: str | None = Field(
        default=None,
        pattern=r"^[a-f0-9]{64}$",
    )

    file_size_bytes: int | None = Field(
        default=None,
        ge=0,
    )

    document_type: str | None = None

    entity_id: str | None = None

    status: IngestionStatus = (
        IngestionStatus.PROCESSING
    )

    extraction_method: str | None = None

    extraction_confidence: float | None = Field(
        default=None,
        ge=0,
        le=1,
    )

    extraction_stage: str | None = None

    error_message: str | None = None

    started_at: datetime = Field(
        default_factory=lambda: datetime.now(
            timezone.utc
        )
    )

    completed_at: datetime | None = None

    @model_validator(mode="after")
    def validate_ingestion(self):

        if self.started_at.utcoffset() is None:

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
                    "Completion time cannot precede start time"
                )

        if self.status == IngestionStatus.PROCESSING:

            if self.completed_at is not None:

                raise ValueError(
                    "Processing ingestions cannot have "
                    "a completion timestamp"
                )

        elif self.completed_at is None:

            raise ValueError(
                "Finished ingestions require "
                "a completion timestamp"
            )

        if self.status in SUCCESSFUL_INGESTION_STATUSES:

            if (
                self.file_hash is None
                or self.file_size_bytes is None
                or not self.document_type
                or not self.entity_id
            ):

                raise ValueError(
                    "Successful ingestion requires "
                    "file metadata and entity identity"
                )

            if self.error_message is not None:

                raise ValueError(
                    "Successful ingestion cannot "
                    "contain an error message"
                )

        if self.status in {
            IngestionStatus.FAILED,
            IngestionStatus.CONFLICT,
        }:

            if not (
                self.error_message
                and self.error_message.strip()
            ):

                raise ValueError(
                    "Failed or conflicting ingestion "
                    "requires an error message"
                )

        return self

class IngestionResult(BaseModel):

    record: IngestionRecord

    extraction_result: (
        InformationExtractionResult | None
    ) = None

    @property
    def success(self) -> bool:

        return (
            self.record.status
            in SUCCESSFUL_INGESTION_STATUSES
        )

    @property
    def inserted(self) -> bool:

        return (
            self.record.status
            == IngestionStatus.INGESTED
        )

    @property
    def skipped(self) -> bool:

        return self.record.status in {
            IngestionStatus.SKIPPED_DUPLICATE_FILE,
            IngestionStatus.SKIPPED_EXISTING_ENTITY,
        }


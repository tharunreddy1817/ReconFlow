import os
from dataclasses import dataclass

MAX_UPLOAD_SIZE = 20 * 1024 * 1024

SUPPORTED_DOCUMENT_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

INGESTION_STATUSES = (
    "PROCESSING",
    "INGESTED",
    "SKIPPED_DUPLICATE_FILE",
    "SKIPPED_EXISTING_ENTITY",
    "CONFLICT",
    "FAILED",
)

INVESTIGATION_STATUSES = (
    "COMPLETED",
    "EVIDENCE_UNAVAILABLE",
    "EXECUTION_FAILED",
    "LIMIT_REACHED",
    "INVALID_RESPONSE",
    "VALIDATION_FAILED",
    "INTERNAL_ERROR",
)

INVESTIGATION_REVIEW_STATUSES = (
    "PENDING",
    "APPROVED",
    "REJECTED",
)

INVESTIGABLE_RECONCILIATION_STATUSES = (
    "EXCEPTION",
    "REVIEW_REQUIRED",
)

MAX_INVESTIGATION_QUESTION_LENGTH = 2000

REVIEW_DECISIONS = (
    "APPROVED",
    "REJECTED",
)

MAX_REVIEWER_ID_LENGTH = 128

MAX_REVIEW_COMMENT_LENGTH = 2000

REVIEW_HISTORY_STATUSES = (
    "APPROVED",
    "REJECTED",
)

@dataclass(frozen=True)
class DashboardConfig:

    api_base_url: str = "http://127.0.0.1:8000"

    connect_timeout: float = 5.0

    request_timeout: float = 30.0

    upload_timeout: float = 180.0

    reconciliation_timeout: float = 180.0

    investigation_timeout: float = 240.0

    page_size: int = 50

    def __post_init__(self) -> None:

        if not self.api_base_url.startswith(
            ("http://", "https://")
        ):
            raise ValueError(
                "API base URL must use HTTP or HTTPS"
            )

        timeouts = (
            self.connect_timeout,
            self.request_timeout,
            self.upload_timeout,
            self.reconciliation_timeout,
            self.investigation_timeout,
        )

        if any(timeout <= 0 for timeout in timeouts):
            raise ValueError(
                "Timeouts must be positive"
            )

        if not 1 <= self.page_size <= 100:
            raise ValueError(
                "Page size must be between 1 and 100"
            )

    @classmethod
    def from_env(cls) -> "DashboardConfig":

        return cls(
            api_base_url=os.getenv(
                "RECONFLOW_API_BASE_URL",
                "http://127.0.0.1:8000",
            ).rstrip("/")
        )


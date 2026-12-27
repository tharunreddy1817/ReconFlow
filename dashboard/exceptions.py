from typing import Any


class DashboardAPIError(Exception):

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
        field: str | None = None,
        ingestion_record: dict[str, Any] | None = None,
    ) -> None:

        super().__init__(message)

        self.message = message
        self.status_code = status_code
        self.code = code
        self.field = field
        self.ingestion_record = ingestion_record


class APIConnectionError(DashboardAPIError):
    pass


class APITimeoutError(DashboardAPIError):
    pass


class APIValidationError(DashboardAPIError):
    pass


class APINotFoundError(DashboardAPIError):
    pass


class APIConflictError(DashboardAPIError):
    pass


class APIServerError(DashboardAPIError):
    pass


class APIResponseError(DashboardAPIError):
    pass
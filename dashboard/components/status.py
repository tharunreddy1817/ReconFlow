import streamlit as st

from dashboard.exceptions import (
    DashboardAPIError,
    APIConnectionError,
    APITimeoutError,
    APIValidationError,
    APINotFoundError,
    APIConflictError,
    APIServerError,
)

from dashboard.formatters import format_status


SUCCESS_STATUSES = frozenset({
    "HEALTHY",
    "MATCHED",
    "INGESTED",
    "COMPLETED",
    "APPROVED",
})

WARNING_STATUSES = frozenset({
    "PENDING",
    "PROCESSING",
    "REVIEW_REQUIRED",
    "SKIPPED_DUPLICATE_FILE",
    "SKIPPED_EXISTING_ENTITY",
})

ERROR_STATUSES = frozenset({
    "EXCEPTION",
    "FAILED",
    "CONFLICT",
    "REJECTED",
    "EVIDENCE_UNAVAILABLE",
    "EXECUTION_FAILED",
    "LIMIT_REACHED",
    "INVALID_RESPONSE",
    "VALIDATION_FAILED",
    "INTERNAL_ERROR",
})


def render_status(
    status: str | None,
) -> None:

    label = format_status(status)

    if status in SUCCESS_STATUSES:

        st.success(label)

    elif status in WARNING_STATUSES:

        st.warning(label)

    elif status in ERROR_STATUSES:

        st.error(label)

    else:

        st.info(label)


def render_api_error(
    error: DashboardAPIError,
    *,
    mutation: bool = False,
) -> None:

    if isinstance(error, APIConnectionError):

        st.error(
            "Unable to connect to the ReconFlow backend."
        )

    elif isinstance(error, APITimeoutError):

        st.warning("The backend request timed out.")

    elif isinstance(error, APIValidationError):

        st.warning(error.message)

    elif isinstance(error, APINotFoundError):

        st.warning("The requested record was not found.")

    elif isinstance(error, APIConflictError):

        st.warning(error.message)

    elif isinstance(error, APIServerError):

        st.error(
            "An internal backend error occurred."
        )

    else:

        st.error("The backend request failed.")

    if mutation and (
        error.status_code is None
        or error.status_code >= 500
    ):

        st.info(
            "The operation may have been processed. "
            "Check the latest records before retrying."
        )
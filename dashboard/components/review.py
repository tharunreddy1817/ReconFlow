from typing import Any

import streamlit as st

from dashboard.config import (
    REVIEW_DECISIONS,
    MAX_REVIEWER_ID_LENGTH,
    MAX_REVIEW_COMMENT_LENGTH,
    REVIEW_HISTORY_STATUSES,
)

from dashboard.components.metrics import (
    Metric,
    render_metrics,
)

from dashboard.components.status import (
    render_status,
)

from dashboard.formatters import (
    format_timestamp,
)

def is_review_eligible(
    investigation: dict[str, Any],
) -> bool:

    return (
        investigation.get("status") == "COMPLETED"
        and investigation.get("review_status") == "PENDING"
        and isinstance(
            investigation.get("report"),
            dict,
        )
        and bool(investigation["report"])
    )

def validate_review_input(
    reviewer_id: str,
    decision: str | None,
    comment: str | None = None,
) -> tuple[str, str, str | None]:

    reviewer_id = reviewer_id.strip()

    if not reviewer_id:

        raise ValueError(
            "Reviewer ID is required."
        )

    if len(reviewer_id) > MAX_REVIEWER_ID_LENGTH:

        raise ValueError(
            f"Reviewer ID cannot exceed "
            f"{MAX_REVIEWER_ID_LENGTH} characters."
        )

    if decision not in REVIEW_DECISIONS:

        raise ValueError(
            "Select a valid review decision."
        )

    if comment is not None:

        if len(comment) > MAX_REVIEW_COMMENT_LENGTH:

            raise ValueError(
                f"Review comment cannot exceed "
                f"{MAX_REVIEW_COMMENT_LENGTH} characters."
            )

        comment = comment.strip() or None

    return reviewer_id, decision, comment

def render_review_metrics(
    *,
    pending: int | None,
    approved: int | None,
    rejected: int | None,
) -> None:

    render_metrics(
        [
            Metric(
                label="Pending reviews",
                value=(
                    pending
                    if pending is not None
                    else "Unavailable"
                ),
            ),

            Metric(
                label="Approved",
                value=(
                    approved
                    if approved is not None
                    else "Unavailable"
                ),
            ),

            Metric(
                label="Rejected",
                value=(
                    rejected
                    if rejected is not None
                    else "Unavailable"
                ),
            ),
        ],

        columns=3,
    )

def render_review_record(
    review: dict[str, Any],
) -> None:

    with st.container(border=True):

        render_status(
            review.get("decision")
        )

        left, right = st.columns(2)

        with left:

            st.caption("Reviewer ID")

            st.text(
                review.get("reviewer_id") or "—"
            )

        with right:

            st.caption("Reviewed at")

            st.text(
                format_timestamp(
                    review.get("reviewed_at")
                )
            )

        st.caption("Previous review status")

        render_status(
            review.get("previous_status")
        )

        st.caption("Review comment")

        comment = review.get("comment")

        if comment:

            st.text(comment)

        else:

            st.caption("No comment provided.")

        with st.expander("Audit identifiers"):

            st.caption("Review ID")

            st.text(
                review.get("review_id") or "—"
            )

            st.caption("Investigation ID")

            st.text(
                review.get("investigation_id") or "—"
            )

def render_review_history(
    reviews: list[dict[str, Any]],
) -> None:

    st.subheader("Review audit trail")

    if not reviews:

        st.info(
            "No human review records found."
        )

        return

    st.caption(
        f"Review records: {len(reviews)}"
    )

    for review in reviews:

        render_review_record(review)

def is_reviewed_investigation(
    investigation: dict[str, Any],
) -> bool:

    report = investigation.get("report")

    return (
        investigation.get("status") == "COMPLETED"

        and investigation.get("review_status")
        in REVIEW_HISTORY_STATUSES

        and isinstance(report, dict)

        and bool(report)
    )

def get_review_audit_issues(
    investigation: dict[str, Any],
    reviews: list[dict[str, Any]],
) -> list[str]:

    issues: list[str] = []

    if not is_reviewed_investigation(
        investigation
    ):

        issues.append(
            "Investigation is not in a valid "
            "reviewed state."
        )

        return issues

    if not reviews:

        issues.append(
            "The investigation has a recorded "
            "review status but no review audit record."
        )

        return issues

    if len(reviews) != 1:

        issues.append(
            "Unexpected number of review audit records."
        )

    investigation_id = investigation.get(
        "investigation_id"
    )

    review_status = investigation.get(
        "review_status"
    )

    for review in reviews:

        if (
            review.get("investigation_id")
            != investigation_id
        ):

            issues.append(
                "A review record references "
                "a different investigation."
            )

        if review.get("decision") != review_status:

            issues.append(
                "A review decision does not match "
                "the current investigation review status."
            )

        if review.get("previous_status") != "PENDING":

            issues.append(
                "A review record has an unexpected "
                "previous review status."
            )

    return issues
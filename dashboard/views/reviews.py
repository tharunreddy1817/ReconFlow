from typing import Any

import pandas as pd
import streamlit as st

from dashboard.api_client import ReconFlowAPIClient

from dashboard.navigation import (
    navigate_to_investigation_details,
)

from dashboard.exceptions import DashboardAPIError

from dashboard.components.investigation_report import (
    render_investigation_report,
    render_investigation_freshness,
)

from dashboard.config import (
    INVESTIGATION_REVIEW_STATUSES,
    REVIEW_DECISIONS,
    MAX_REVIEWER_ID_LENGTH,
    MAX_REVIEW_COMMENT_LENGTH,
    REVIEW_HISTORY_STATUSES,
)

from dashboard.components.review import (
    is_review_eligible,
    validate_review_input,
    render_review_metrics,
    render_review_record,
)

from dashboard.components.status import (
    render_status,
    render_api_error,
)

from dashboard.components.pagination import (
    render_pagination,
)

from dashboard.formatters import (
    format_currency,
    format_status,
    format_timestamp,
)



def load_review_counts(
    client: ReconFlowAPIClient,
) -> dict[str, int | None]:

    counts = {}

    for status in INVESTIGATION_REVIEW_STATUSES:

        try:

            page = client.list_investigations(
                status="COMPLETED",
                review_status=status,
                limit=1,
                offset=0,
            )

            counts[status] = page["total"]

        except DashboardAPIError:

            counts[status] = None

    return counts

def render_review_overview(
    client: ReconFlowAPIClient,
) -> None:

    counts = load_review_counts(client)

    render_review_metrics(
        pending=counts["PENDING"],
        approved=counts["APPROVED"],
        rejected=counts["REJECTED"],
    )

    if any(
        count is None
        for count in counts.values()
    ):

        st.warning(
            "Some review statistics could not "
            "be retrieved."
        )

def render_pending_review_table(
    investigations: list[dict[str, Any]],
) -> None:

    rows = []

    for investigation in investigations:

        report = (
            investigation.get("report") or {}
        )

        draft = report.get("draft") or {}

        rows.append(
            {
                "Invoice ID": (
                    investigation["invoice_id"]
                ),

                "Investigation ID": (
                    investigation["investigation_id"]
                ),

                "Review Status": format_status(
                    investigation.get("review_status")
                ),

                "Invoice Total": format_currency(
                    report.get("invoice_total_cents")
                ),

                "Disputed Amount": format_currency(
                    report.get(
                        "total_disputed_amount_cents"
                    )
                ),

                "Findings": len(
                    draft.get("findings", [])
                ),

                "Recommendations": len(
                    draft.get("recommendations", [])
                ),

                "Completed At": format_timestamp(
                    investigation.get("completed_at")
                ),
            }
        )

    st.dataframe(
        pd.DataFrame(rows),
        width="stretch",
        hide_index=True,
    )

def render_review_investigation_selector(
    investigations: list[dict[str, Any]],
    *,
    selection_key: str,
    widget_key: str,
) -> str | None:

    investigation_ids = [
        investigation["investigation_id"]
        for investigation in investigations
    ]

    labels = {
        investigation["investigation_id"]: (
            f"{investigation['invoice_id']} | "
            f"{format_status(investigation.get('review_status'))} | "
            f"{investigation['investigation_id']}"
        )

        for investigation in investigations
    }

    options = [None, *investigation_ids]

    current_selection = st.session_state.get(
        selection_key
    )

    if current_selection not in options:

        current_selection = None

    if (
        widget_key in st.session_state
        and st.session_state[widget_key] not in options
    ):

        del st.session_state[widget_key]

    selected = st.selectbox(
        "Select investigation",

        options=options,

        index=options.index(
            current_selection
        ),

        format_func=lambda value: (
            "Select an investigation"
            if value is None
            else labels[value]
        ),

        key=widget_key,
    )

    st.session_state[selection_key] = selected

    return selected

def load_review_investigation(
    client: ReconFlowAPIClient,
    investigation_id: str,
) -> dict[str, Any] | None:

    try:

        return client.get_investigation(
            investigation_id
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return None


def render_review_record(
    review: dict[str, Any],
) -> None:

    st.json(review)

def render_pending_review_details(
    client: ReconFlowAPIClient,
    investigation_id: str,
) -> None:

    st.divider()

    st.subheader(
        "Selected investigation"
    )

    investigation = load_review_investigation(
        client,
        investigation_id,
    )

    if investigation is None:

        return

    if (
        investigation.get("investigation_id")
        != investigation_id
    ):

        st.error(
            "The retrieved investigation does "
            "not match the selected investigation."
        )

        return

    render_investigation_freshness(client, investigation)

    render_investigation_report(
        investigation
    )

    if not is_review_eligible(
        investigation
    ):

        st.warning(
            "This investigation is no longer "
            "eligible for review. Refresh the "
            "pending review queue."
        )

        return

    st.info(
        "This investigation is awaiting "
        "human review."
    )

    if is_review_submission_blocked(
        investigation_id
    ):

        render_review_submission_recovery(
            client,
            investigation,
        )

        return

    render_review_form(
        client,
        investigation,
    )

def render_pending_reviews(
    client: ReconFlowAPIClient,
) -> None:

    st.subheader("Pending review queue")

    st.caption(
        "Completed AI investigations awaiting "
        "human review."
    )

    st.button(
        "Refresh pending reviews",
        key="refresh_pending_reviews",
    )

    limit = client.config.page_size

    offset = st.session_state[
        "pending_review_offset"
    ]

    try:

        page = client.list_investigations(
            status="COMPLETED",
            review_status="PENDING",
            limit=limit,
            offset=offset,
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return

    investigations = page["items"]

    if investigations:

        render_pending_review_table(
            investigations
        )

    elif page["total"] == 0:

        st.session_state[
            "selected_pending_review_id"
        ] = None

        st.info(
            "No investigations are awaiting "
            "human review."
        )

    else:

        st.session_state[
            "selected_pending_review_id"
        ] = None

        st.info(
            "No pending investigations found "
            "on this page."
        )

    render_pagination(
        total=page["total"],
        returned=len(investigations),
        limit=limit,
        offset=offset,
        state_key="pending_review_offset",
        key_prefix="pending_review",
    )

    if not investigations:

        return

    investigation_id = (
        render_review_investigation_selector(
            investigations,

            selection_key=(
                "selected_pending_review_id"
            ),

            widget_key=(
                f"pending_review_selector_{offset}"
            ),
        )
    )

    if investigation_id is None:

        st.info(
            "Select an investigation to "
            "inspect its review details."
        )

        return

    render_pending_review_details(
        client,
        investigation_id,
    )

def is_review_submission_blocked(
    investigation_id: str,
) -> bool:

    return investigation_id in st.session_state[
        "review_submission_blocked_ids"
    ]


def block_review_submission(
    investigation_id: str,
) -> None:

    blocked_ids = set(
        st.session_state[
            "review_submission_blocked_ids"
        ]
    )

    blocked_ids.add(investigation_id)

    st.session_state[
        "review_submission_blocked_ids"
    ] = sorted(blocked_ids)


def unblock_review_submission(
    investigation_id: str,
) -> None:

    blocked_ids = set(
        st.session_state[
            "review_submission_blocked_ids"
        ]
    )

    blocked_ids.discard(investigation_id)

    st.session_state[
        "review_submission_blocked_ids"
    ] = sorted(blocked_ids)


def reset_review_form(
    investigation_id: str,
) -> None:

    versions = dict(
        st.session_state[
            "review_form_versions"
        ]
    )

    versions[investigation_id] = (
        versions.get(investigation_id, 0) + 1
    )

    st.session_state[
        "review_form_versions"
    ] = versions

def should_block_review_submission(
    error: DashboardAPIError,
) -> bool:
    if error.status_code is None:

        return True

    return (
        error.status_code == 404
        or error.status_code == 409
        or error.status_code >= 500
    )

def submit_review_decision(
    client: ReconFlowAPIClient,
    investigation_id: str,
    *,
    reviewer_id: str,
    decision: str | None,
    comment: str | None,
    confirmed: bool,
) -> None:

    if is_review_submission_blocked(
        investigation_id
    ):

        st.warning(
            "Review submission is currently blocked."
        )

        return

    if not confirmed:

        st.warning(
            "Confirm that you have reviewed "
            "the evidence and recommendations."
        )

        return

    try:

        reviewer_id, decision, comment = (
            validate_review_input(
                reviewer_id=reviewer_id,
                decision=decision,
                comment=comment,
            )
        )

    except ValueError as error:

        st.error(str(error))

        return

    # Retrieve the latest persisted investigation
    # immediately before attempting the mutation.

    investigation = load_review_investigation(
        client,
        investigation_id,
    )

    if investigation is None:

        block_review_submission(
            investigation_id
        )

        reset_review_form(
            investigation_id
        )

        return

    if (
        investigation.get("investigation_id")
        != investigation_id
        or not is_review_eligible(investigation)
    ):

        block_review_submission(
            investigation_id
        )

        reset_review_form(
            investigation_id
        )

        st.warning(
            "This investigation is no longer "
            "eligible for review."
        )

        return

    st.session_state[
        "last_review_result"
    ] = None

    try:

        with st.spinner(
            "Recording human review..."
        ):

            review = client.submit_review(
                investigation_id,

                reviewer_id=reviewer_id,

                decision=decision,

                comment=comment,
            )

    except DashboardAPIError as error:

        if should_block_review_submission(
            error
        ):

            block_review_submission(
                investigation_id
            )

        reset_review_form(
            investigation_id
        )

        render_api_error(
            error,
            mutation=True,
        )

        return

    if (
        review.get("investigation_id")
        != investigation_id

        or review.get("decision")
        != decision

        or not review.get("review_id")
    ):

        block_review_submission(
            investigation_id
        )

        reset_review_form(
            investigation_id
        )

        st.error(
            "The review response could not be "
            "verified. Check the persisted review "
            "status before continuing."
        )

        return

    st.session_state[
        "last_review_result"
    ] = review

    block_review_submission(
        investigation_id
    )

    reset_review_form(
        investigation_id
    )

    st.session_state[
        "selected_pending_review_id"
    ] = None

    st.session_state[
        "pending_review_offset"
    ] = 0

    st.rerun()

def render_review_form(
    client: ReconFlowAPIClient,
    investigation: dict[str, Any],
) -> None:

    if not is_review_eligible(
        investigation
    ):

        return

    investigation_id = (
        investigation["investigation_id"]
    )

    if is_review_submission_blocked(
        investigation_id
    ):

        return

    version = st.session_state[
        "review_form_versions"
    ].get(
        investigation_id,
        0,
    )

    suffix = (
        f"{investigation_id}_{version}"
    )

    st.subheader(
        "Record human review"
    )

    st.warning(
        "Approving this report accepts its "
        "recommendations. It does not authorize "
        "payment or execute resolution actions."
    )

    with st.form(
        key=f"review_form_{suffix}",
    ):

        reviewer_id = st.text_input(
            "Reviewer ID",

            max_chars=MAX_REVIEWER_ID_LENGTH,

            key=f"reviewer_id_{suffix}",

            help=(
                "Enter your reviewer identifier. "
                "Identity is self-reported in "
                "the current MVP."
            ),
        )

        decision = st.radio(
            "Review decision",

            options=REVIEW_DECISIONS,

            index=None,

            format_func=lambda value: {
                "APPROVED": "Approve report",
                "REJECTED": "Reject report",
            }[value],

            key=f"review_decision_{suffix}",
        )

        comment = st.text_area(
            "Review comment",

            max_chars=MAX_REVIEW_COMMENT_LENGTH,

            key=f"review_comment_{suffix}",

            placeholder=(
                "Explain your decision or "
                "record additional observations."
            ),
        )

        confirmed = st.checkbox(
            "I have reviewed the evidence, "
            "recommendations and uncertainties.",

            key=f"review_confirmation_{suffix}",
        )

        submitted = st.form_submit_button(
            "Submit review",
            type="primary",
        )

    if submitted:

        submit_review_decision(
            client,
            investigation_id,

            reviewer_id=reviewer_id,

            decision=decision,

            comment=comment,

            confirmed=confirmed,
        )

def render_review_submission_recovery(
    client: ReconFlowAPIClient,
    investigation: dict[str, Any],
) -> None:

    investigation_id = (
        investigation["investigation_id"]
    )

    if not is_review_submission_blocked(
        investigation_id
    ):

        return

    if not is_review_eligible(
        investigation
    ):

        st.info(
            "This investigation cannot receive "
            "another review decision."
        )

        return

    st.warning(
        "Review submission is temporarily blocked. "
        "A previous request may have been processed "
        "or rejected because its evidence was stale."
    )

    try:

        reviews = client.list_reviews(
            investigation_id
        )

    except DashboardAPIError as error:

        render_api_error(error)

        st.info(
            "Review history must be available "
            "before another attempt."
        )

        return

    if reviews:

        st.warning(
            "Persisted review records already exist. "
            "Another submission is not permitted."
        )

        for review in reviews:

            render_review_record(review)

        return

    st.info(
        "The investigation currently reports "
        "PENDING and no persisted review records "
        "were found. This does not guarantee that "
        "a previous request is no longer in progress "
        "or that the evidence is still valid."
    )

    acknowledged = st.checkbox(
        "I checked the current review status "
        "and understand that another attempt "
        "may still be rejected.",

        key=(
            f"review_recovery_ack_"
            f"{investigation_id}_"
            f"{st.session_state['review_form_versions'].get(investigation_id, 0)}"
        ),
    )

    if st.button(
        "Enable another review attempt",

        key=f"enable_review_{investigation_id}",

        disabled=not acknowledged,
    ) and acknowledged:

        unblock_review_submission(
            investigation_id
        )

        reset_review_form(
            investigation_id
        )

        st.rerun()

def render_last_review_result() -> None:

    review = st.session_state.get(
        "last_review_result"
    )

    if review is None:

        return

    st.success(
        "Human review recorded successfully."
    )

    st.caption(
        "Most recent successful review "
        "in this dashboard session."
    )

    render_review_record(review)

    if st.button(
        "Dismiss review confirmation",
        key="dismiss_review_confirmation",
    ):

        st.session_state[
            "last_review_result"
        ] = None

        st.rerun()

def reset_review_history_pagination() -> None:

    st.session_state[
        "review_history_offset"
    ] = 0

    st.session_state[
        "selected_review_history_id"
    ] = None

def render_review_history_table(
    investigations: list[dict[str, Any]],
) -> None:

    rows = []

    for investigation in investigations:

        report = investigation.get("report") or {}

        rows.append({
            "Invoice ID": investigation["invoice_id"],

            "Investigation ID": investigation[
                "investigation_id"
            ],

            "Review Status": format_status(
                investigation["review_status"]
            ),

            "Reconciliation Status": format_status(
                report.get("reconciliation_status")
            ),

            "Invoice Total": format_currency(
                report.get("invoice_total_cents")
            ),

            "Disputed Amount": format_currency(
                report.get(
                    "total_disputed_amount_cents"
                )
            ),

            "Investigation Completed": format_timestamp(
                investigation["completed_at"]
            ),
        })

    st.dataframe(
        pd.DataFrame(rows),
        width="stretch",
        hide_index=True,
    )

def load_review_history(
    client: ReconFlowAPIClient,
    *,
    review_status: str,
    offset: int,
) -> dict[str, Any] | None:

    if review_status not in REVIEW_HISTORY_STATUSES:

        raise ValueError(
            "Invalid review history status."
        )

    try:

        return client.list_investigations(
            status="COMPLETED",
            review_status=review_status,
            limit=client.config.page_size,
            offset=offset,
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return None

def render_reviewed_investigation_audit(
    client: ReconFlowAPIClient,
    investigation: dict[str, Any],
) -> None:

    investigation_id = investigation[
        "investigation_id"
    ]

    reviews = load_review_audit_records(
        client,
        investigation_id,
    )

    if reviews is None:

        st.warning(
            "The review audit trail is currently "
            "unavailable."
        )

        return

    issues = get_review_audit_issues(
        investigation,
        reviews,
    )

    if issues:

        st.error(
            "Review audit consistency checks failed."
        )

        for issue in issues:

            st.text(issue)

        st.warning(
            "The audit trail cannot be presented "
            "as verified review history."
        )

        return

    render_review_history(reviews)

def render_review_history_details(
    client: ReconFlowAPIClient,
    investigation_id: str,
    *,
    expected_review_status: str,
) -> None:

    st.divider()

    st.subheader(
        "Selected reviewed investigation"
    )

    investigation = load_review_investigation(
        client,
        investigation_id,
    )

    if investigation is None:

        return

    if (
        investigation.get("investigation_id")
        != investigation_id
    ):

        st.error(
            "The retrieved investigation does "
            "not match the selected investigation."
        )

        return

    if not is_reviewed_investigation(
        investigation
    ):

        st.warning(
            "This investigation is not in a valid "
            "reviewed state. Refresh the review history."
        )

        return

    if (
        investigation.get("review_status")
        != expected_review_status
    ):

        st.warning(
            "The investigation review status does "
            "not match the selected history filter. "
            "Refresh the review history."
        )

        return

    st.caption(
        "Historical investigation and review records "
        "are read-only."
    )

    render_investigation_freshness(client, investigation)

    render_investigation_report(
        investigation
    )

    st.divider()

    render_reviewed_investigation_audit(
        client,
        investigation,
    )

    st.info(
        "A human review decision does not "
        "automatically resolve invoice discrepancies, "
        "execute recommendations or authorize payment."
    )

def render_review_history_workspace(
    client: ReconFlowAPIClient,
) -> None:

    st.subheader("Review history")

    st.caption(
        "Inspect previously approved and rejected "
        "investigations and their recorded decisions."
    )

    review_status = st.selectbox(
        "Review status",
        options=REVIEW_HISTORY_STATUSES,
        format_func=format_status,
        key="review_history_filter",
        on_change=reset_review_history_pagination,
    )

    st.button(
        "Refresh history",
        key="refresh_review_history",
    )

    offset = st.session_state[
        "review_history_offset"
    ]

    page = load_review_history(
        client,
        review_status=review_status,
        offset=offset,
    )

    if page is None:

        return

    investigations = page["items"]

    total = page["total"]

    if investigations:

        render_review_history_table(
            investigations
        )

    else:

        st.session_state[
            "selected_review_history_id"
        ] = None

        if total == 0:

            st.info(
                f"No {review_status.lower()} "
                "investigations found."
            )

        else:

            st.info(
                "No reviewed investigations "
                "found on this page."
            )

    render_pagination(
        total=total,
        returned=len(investigations),
        limit=page["limit"],
        offset=page["offset"],
        state_key="review_history_offset",
        key_prefix="review_history",
    )

    if not investigations:

        return

    investigation_id = (
        render_review_investigation_selector(
            investigations,
            selection_key=(
                "selected_review_history_id"
            ),
            widget_key=(
                f"review_history_selector_"
                f"{review_status}_{offset}"
            ),
        )
    )

    if investigation_id is not None:

        render_review_history_details(
            client,
            investigation_id,
            expected_review_status=review_status,
        )

def load_review_audit_records(
    client: ReconFlowAPIClient,
    investigation_id: str,
) -> list[dict[str, Any]] | None:

    try:

        return client.list_reviews(
            investigation_id
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return None

from dashboard.components.review import (
    is_review_eligible,
    is_reviewed_investigation,
    validate_review_input,
    render_review_metrics,
    render_review_record,
    render_review_history,
    get_review_audit_issues,
)

def clear_review_navigation_context() -> None:

    st.session_state[
        "review_navigation_investigation_id"
    ] = None

def render_pinned_review(
    client: ReconFlowAPIClient,
) -> bool:

    investigation_id = st.session_state.get(
        "review_navigation_investigation_id"
    )

    if investigation_id is None:

        return False

    st.subheader("Opened investigation")

    st.caption(
        "This investigation was opened directly "
        "from the Investigations workspace."
    )

    st.text(
        f"Investigation ID: {investigation_id}"
    )

    left, right = st.columns(2)

    with left:

        st.button(
            "Back to investigation",

            key="pinned_review_back",

            on_click=(
                navigate_to_investigation_details
            ),

            args=(investigation_id,),
        )

    with right:

        st.button(
            "Return to review workspace",

            key="clear_pinned_review",

            on_click=(
                clear_review_navigation_context
            ),
        )

    investigation = load_review_investigation(
        client,
        investigation_id,
    )

    if investigation is None:

        return True

    if (
        investigation.get("investigation_id")
        != investigation_id
    ):

        st.error(
            "The retrieved investigation does "
            "not match the selected investigation."
        )

        return True

    if is_review_eligible(investigation):

        render_pending_review_details(
            client,
            investigation_id,
        )

    elif is_reviewed_investigation(
        investigation
    ):

        render_review_history_details(
            client,
            investigation_id,

            expected_review_status=(
                investigation["review_status"]
            ),
        )

    else:

        st.warning(
            "This investigation is not eligible "
            "for human review."
        )

        render_investigation_freshness(client, investigation)

        render_investigation_report(
            investigation
        )

    return True

def render(
    client: ReconFlowAPIClient,
) -> None:

    st.title("Human Review")

    st.caption(
        "Inspect AI investigation reports "
        "and record human review decisions."
    )

    render_review_overview(client)
    render_last_review_result()

    st.divider()

    if render_pinned_review(client):

        return

    workspace = st.radio(
        "Review workspace",

        options=[
            "Pending reviews",
            "Review history",
        ],

        horizontal=True,

        key="review_workspace",
    )

    if workspace == "Pending reviews":

        render_pending_reviews(client)

    else:

        render_review_history_workspace(client)

from typing import Any

import streamlit as st


VALID_VIEWS = frozenset(
    {
        "Overview",
        "Documents",
        "Reconciliation",
        "Investigations",
        "Human Review",
    }
)


def request_navigation(
    view: str,
    **context: Any,
) -> None:

    if view not in VALID_VIEWS:

        raise ValueError(
            f"Unsupported dashboard view: {view}"
        )

    st.session_state["pending_navigation"] = {
        "view": view,
        "context": context,
    }


def apply_pending_navigation() -> None:

    navigation = st.session_state.pop(
        "pending_navigation",
        None,
    )

    if navigation is None:

        return

    st.session_state["active_view"] = (
        navigation["view"]
    )

    for key, value in navigation["context"].items():

        st.session_state[key] = value

def navigate_to_investigation(
    invoice_id: str,
) -> None:

    request_navigation(
        "Investigations",

        investigation_workspace=(
            "New investigation"
        ),

        investigation_invoice_id=invoice_id,

        investigation_navigation_invoice_id=(
            invoice_id
        ),

        last_investigation_result=None,
    )


def navigate_to_invoice_investigations(
    invoice_id: str,
) -> None:

    request_navigation(
        "Investigations",

        investigation_workspace=(
            "Invoice investigations"
        ),

        invoice_investigation_invoice_id=(
            invoice_id
        ),

        invoice_history_navigation_invoice_id=(
            invoice_id
        ),

        invoice_investigation_history_offset=0,

        selected_invoice_investigation_id=None,
    )


def navigate_to_human_review(
    investigation_id: str,
    review_status: str = "PENDING",
) -> None:

    if review_status not in (
        "PENDING",
        "APPROVED",
        "REJECTED",
    ):

        raise ValueError(
            "Invalid review navigation status."
        )

    workspace = (
        "Pending reviews"
        if review_status == "PENDING"
        else "Review history"
    )

    context = {
        "review_workspace": workspace,

        "selected_investigation_id":
            investigation_id,

        "review_navigation_investigation_id":
            investigation_id,

        "selected_pending_review_id": None,

        "selected_review_history_id": None,

        "investigation_detail_navigation_id": None,
    }

    if review_status == "PENDING":

        context["pending_review_offset"] = 0

    else:

        context["review_history_offset"] = 0

        context["review_history_filter"] = (
            review_status
        )

    request_navigation(
        "Human Review",
        **context,
    )

def navigate_to_investigation_details(
    investigation_id: str,
) -> None:

    request_navigation(
        "Investigations",

        investigation_workspace=(
            "Investigation history"
        ),

        selected_investigation_id=(
            investigation_id
        ),

        investigation_detail_navigation_id=(
            investigation_id
        ),

        review_navigation_investigation_id=None,
    )
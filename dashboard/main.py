import streamlit as st

from dashboard.api_client import ReconFlowAPIClient
from dashboard.config import DashboardConfig
from dashboard.exceptions import DashboardAPIError

from dashboard.navigation import (
    apply_pending_navigation,
)

from dashboard.components.status import (
    render_api_error,
)

from dashboard.views import (
    overview,
    documents,
    reconciliation,
    investigations,
    reviews,
)


VIEWS = {
    "Overview": overview.render,
    "Documents": documents.render,
    "Reconciliation": reconciliation.render,
    "Investigations": investigations.render,
    "Human Review": reviews.render,
}


def initialize_session_state() -> None:

    defaults = {
        "active_view": "Overview",
        "selected_invoice_id": None,
        "selected_investigation_id": None,
        "selected_ingestion_id": None,
        "backend_health": None,

        # Document ingestion state
        "last_ingestion_result": None,
        "ingestion_history_offset": 0,
        "ingestion_status_filter": "All",

        # Reconciliation state
        "last_reconciliation_result": None,
        "last_batch_run": None,
        "invoice_list_offset": 0,
        "reconciliation_history_offset": 0,
        "reconciliation_status_filter": "All",
        "reconciliation_run_offset": 0,

        "selected_batch_invoice_ids": [],
        "latest_results_offset": 0,
        "selected_reconciliation_result_id": None,
        "selected_reconciliation_run_id": None,

        "batch_invoice_offset": 0,
        "batch_execution_mode": "Selected invoices",
        "batch_confirmation": False,
        "invoice_history_offset": 0,
        "batch_confirmation_reset_pending": False,

        # AI investigation workspace
        "investigation_workspace": "New investigation",

        # New investigation
        "investigation_invoice_offset": 0,
        "investigation_invoice_id": None,
        "last_investigation_result": None,

        # Investigation history
        "investigation_history_offset": 0,
        "investigation_status_filter": "All",
        "investigation_review_filter": "All",
        "selected_investigation_id": None,

        # Invoice-specific investigation history
        "invoice_investigation_offset": 0,
        "invoice_investigation_history_offset": 0,
        "invoice_investigation_invoice_id": None,
        "selected_invoice_investigation_id": None,

        "pending_navigation": None,

        "investigation_navigation_invoice_id": None,

        "invoice_history_navigation_invoice_id": None,

        "review_navigation_investigation_id": None,

        "review_workspace": "Pending reviews",

        "pending_review_offset": 0,

        "selected_pending_review_id": None,

        "review_history_offset": 0,

        "review_history_filter": "APPROVED",

        "selected_review_history_id": None,

        "last_review_result": None,

        "review_submission_blocked_ids": [],
        "review_form_versions": {},

        "investigation_detail_navigation_id": None,
    }

    for key, value in defaults.items():

        if key not in st.session_state:

            st.session_state[key] = value


def refresh_backend_health(
    client: ReconFlowAPIClient,
) -> None:

    try:

        health = client.get_health()

        st.session_state.backend_health = (
            health.get("status") == "healthy"
        )

    except DashboardAPIError:

        st.session_state.backend_health = False


def render_sidebar(
    client: ReconFlowAPIClient,
) -> str:

    with st.sidebar:

        st.title("ReconFlow")

        st.caption(
            "Intelligent Accounts Payable"
        )

        st.divider()

        selected_view = st.radio(
            "Navigation",
            options=list(VIEWS),
            key="active_view",
        )

        st.divider()

        refresh_requested = st.button(
            "Refresh connection",
            use_container_width=True,
        )

        if (
            st.session_state.backend_health is None
            or refresh_requested
        ):

            refresh_backend_health(client)

        if st.session_state.backend_health:

            st.success("Backend online")

        else:

            st.error("Backend unavailable")

        st.caption(
            f"API: {client.base_url}"
        )

        st.divider()

        st.caption("ReconFlow · MVP")

        return selected_view


def main() -> None:

    st.set_page_config(
        page_title="ReconFlow",
        page_icon="📊",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    initialize_session_state()
    apply_pending_navigation()

    try:

        config = DashboardConfig.from_env()

    except ValueError:

        st.error(
            "Invalid dashboard configuration."
        )

        return

    client = ReconFlowAPIClient(
        config=config
    )

    try:

        selected_view = render_sidebar(
            client
        )

        render_view = VIEWS[selected_view]

        render_view(client)

    except DashboardAPIError as error:

        render_api_error(error)

    finally:

        client.close()


if __name__ == "__main__":

    main()
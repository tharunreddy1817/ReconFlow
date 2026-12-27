from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

from dashboard.exceptions import (
    APIConnectionError,
)

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DASHBOARD_PATH = PROJECT_ROOT / "dashboard" / "main.py"

def test_dashboard_initializes(dashboard):

    assert not dashboard.exception

    assert dashboard.session_state[
        "active_view"
    ] == "Overview"

    assert dashboard.session_state[
        "backend_health"
    ] is True


@pytest.mark.parametrize(
    "view",
    [
        "Overview",
        "Documents",
        "Reconciliation",
        "Investigations",
        "Human Review",
    ],
)
def test_dashboard_navigation(
    dashboard,
    view,
):

    dashboard.sidebar.radio[0].set_value(
        view
    ).run()

    assert not dashboard.exception

    assert dashboard.session_state[
        "active_view"
    ] == view

    titles = [
        title.value
        for title in dashboard.title
    ]

    expected_titles = {
        "Investigations": "AI Investigations",
    }

    expected_title = expected_titles.get(
        view,
        view,
    )

    assert expected_title in titles


def test_session_state_preserved(dashboard):

    dashboard.session_state[
        "selected_invoice_id"
    ] = "INV-001"

    dashboard.sidebar.radio[0].set_value(
        "Investigations"
    ).run()

    assert dashboard.session_state[
        "selected_invoice_id"
    ] == "INV-001"


def test_backend_unavailable():

    with patch(
        "dashboard.api_client."
        "ReconFlowAPIClient.get_health",
        side_effect=APIConnectionError(
            "Connection failed"
        ),
    ):

        app = AppTest.from_file(
            str(DASHBOARD_PATH),
            default_timeout=15,
        ).run()

    assert not app.exception

    assert app.session_state[
        "backend_health"
    ] is False


def test_refresh_backend_connection(dashboard):

    with patch(
        "dashboard.api_client."
        "ReconFlowAPIClient.get_health",
        side_effect=APIConnectionError(
            "Connection failed"
        ),
    ):

        dashboard.sidebar.button[0].click().run()

    assert not dashboard.exception

    assert dashboard.session_state[
        "backend_health"
    ] is False

@pytest.fixture
def dashboard():

    with (
        patch(
            "dashboard.api_client."
            "ReconFlowAPIClient.get_health",
            return_value={
                "status": "healthy",
                "service": "ReconFlow",
            },
        ),
        patch(
            "dashboard.api_client."
            "ReconFlowAPIClient.list_ingestions",
            return_value={
                "items": [],
                "total": 0,
                "limit": 50,
                "offset": 0,
            },
        ),
        patch(
            "dashboard.api_client."
            "ReconFlowAPIClient.list_invoices",
            return_value={
                "items": [],
                "total": 0,
                "limit": 50,
                "offset": 0,
            },
        ),
        patch(
            "dashboard.api_client."
            "ReconFlowAPIClient.get_reconciliation_summary",
            return_value={
                "total_invoices": 0,
                "reconciled_invoices": 0,
                "unreconciled_invoices": 0,
                "matched_invoices": 0,
                "exception_invoices": 0,
                "review_required_invoices": 0,
                "total_invoice_amount_cents": 0,
                "known_disputed_amount_cents": 0,
                "unknown_disputed_amount_invoices": 0,
                "total_exceptions": 0,
                "exception_counts": {},
            },
        ),
        patch(
            "dashboard.api_client."
            "ReconFlowAPIClient.list_investigations",
            return_value={
                "items": [],
                "total": 0,
                "limit": 1,
                "offset": 0,
            },
        ),
        patch(
            "dashboard.api_client."
            "ReconFlowAPIClient.list_reconciliation_runs",
            return_value={
                "items": [],
                "total": 0,
                "limit": 5,
                "offset": 0,
            },
        ),
    ):

        app = AppTest.from_file(
            str(DASHBOARD_PATH),
            default_timeout=15,
        )

        app.run()

        yield app
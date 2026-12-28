import pytest

from dashboard.views.investigations import (
    is_investigation_eligible,
)

from unittest.mock import MagicMock

from dashboard.views import investigations as investigation_view

@pytest.mark.parametrize(
    "status,expected",
    [
        ("EXCEPTION", True),
        ("REVIEW_REQUIRED", True),
        ("MATCHED", False),
        ("UNKNOWN", False),
    ],
)
def test_investigation_eligibility(
    status,
    expected,
):

    stored = {
        "result_id": "RESULT-001",
        "result": {
            "status": status,
        },
    }

    assert (
        is_investigation_eligible(stored)
        is expected
    )


def test_missing_reconciliation_is_not_eligible():

    assert (
        is_investigation_eligible(None)
        is False
    )

@pytest.mark.parametrize(
    "stored",
    [
        None,
        {
            "invoice_id": "INV-OTHER",
            "investigation_id": "INVESTIGATION-001",
        },
    ],
)
def test_latest_outcome_ignores_unrelated_state(
    monkeypatch,
    stored,
):

    streamlit = MagicMock()
    client = MagicMock()

    streamlit.session_state = {
        "last_investigation_result": stored,
    }

    monkeypatch.setattr(
        investigation_view,
        "st",
        streamlit,
    )

    investigation_view.render_latest_investigation_outcome(
        client,
        invoice_id="INV-001",
        reconciliation_result_id="RESULT-001",
    )

    client.get_investigation.assert_not_called()

    streamlit.subheader.assert_not_called()

@pytest.mark.parametrize(
    "current_result_id,expected_warning",
    [
        ("RESULT-001", False),
        ("RESULT-002", True),
        (None, True),
    ],
)
def test_latest_outcome_stale_evidence_warning(
    monkeypatch,
    current_result_id,
    expected_warning,
):

    streamlit = MagicMock()
    client = MagicMock()

    investigation = {
        "investigation_id": "INVESTIGATION-001",
        "invoice_id": "INV-001",
        "status": "COMPLETED",
        "reconciliation_result_id": "RESULT-001",
    }

    streamlit.session_state.get.return_value = {
        "investigation_id": "INVESTIGATION-001",
        "invoice_id": "INV-001",
    }

    client.get_investigation.return_value = investigation

    report_renderer = MagicMock()
    review_renderer = MagicMock()

    monkeypatch.setattr(
        investigation_view,
        "st",
        streamlit,
    )

    monkeypatch.setattr(
        investigation_view,
        "render_investigation_report",
        report_renderer,
    )

    monkeypatch.setattr(
        investigation_view,
        "render_investigation_review_actions",
        review_renderer,
    )

    investigation_view.render_latest_investigation_outcome(
        client,
        invoice_id="INV-001",
        reconciliation_result_id=current_result_id,
    )

    client.get_investigation.assert_called_once_with(
        "INVESTIGATION-001"
    )

    assert (
        streamlit.session_state.last_investigation_result
        == investigation
    )

    assert streamlit.warning.called == expected_warning

    report_renderer.assert_called_once_with(investigation)

    review_renderer.assert_called_once_with(investigation)


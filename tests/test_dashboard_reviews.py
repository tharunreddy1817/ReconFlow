from pathlib import Path
from unittest.mock import MagicMock

import pytest

from dashboard.views.reviews import (
    load_review_counts,
)

from dashboard.exceptions import (
    DashboardAPIError,
    APIConflictError,
    APINotFoundError,
    APIConnectionError,
)

from dashboard.views.reviews import (
    should_block_review_submission,
)

from dashboard.exceptions import (
    APIConflictError,
    APINotFoundError,
    APITimeoutError,
    APIValidationError,
    APIServerError,
    APIResponseError,
)


from dashboard.components.review import (
    is_review_eligible,
    validate_review_input,
    render_review_metrics,
    render_review_record,
    is_reviewed_investigation,
    get_review_audit_issues,
)

from dashboard.components.investigation_report import (
    render_investigation_report,
)

from streamlit.testing.v1 import AppTest

from dashboard.api_client import ReconFlowAPIClient
from dashboard.config import DashboardConfig

from unittest.mock import MagicMock

from dashboard.views import reviews as review_view

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DASHBOARD_PATH = (
    PROJECT_ROOT / "dashboard" / "main.py"
)


from dashboard.config import (
    INVESTIGATION_REVIEW_STATUSES,
    REVIEW_DECISIONS,
    MAX_REVIEWER_ID_LENGTH,
    MAX_REVIEW_COMMENT_LENGTH,
)


def test_review_decisions():

    assert REVIEW_DECISIONS == (
        "APPROVED",
        "REJECTED",
    )


def test_pending_is_not_review_decision():

    assert "PENDING" not in REVIEW_DECISIONS

    assert "PENDING" in INVESTIGATION_REVIEW_STATUSES


def test_review_decisions_are_valid_statuses():

    assert set(REVIEW_DECISIONS).issubset(
        INVESTIGATION_REVIEW_STATUSES
    )


def test_review_validation_limits():

    assert MAX_REVIEWER_ID_LENGTH == 128

    assert MAX_REVIEW_COMMENT_LENGTH == 2000

def test_review_session_state_initialization(
    monkeypatch,
):

    client = MagicMock(
        spec=ReconFlowAPIClient
    )

    client.config = DashboardConfig()

    client.base_url = client.config.api_base_url

    client.get_health.return_value = {
        "status": "healthy",
        "service": "ReconFlow",
    }

    monkeypatch.setattr(
        "dashboard.api_client.ReconFlowAPIClient",
        lambda *args, **kwargs: client,
    )

    app = AppTest.from_file(
        str(DASHBOARD_PATH),
        default_timeout=15,
    )

    app.session_state["active_view"] = (
        "Human Review"
    )

    client.list_investigations.return_value = {
        "items": [],
        "total": 0,
        "limit": 50,
        "offset": 0,
    }

    app.run()

    assert not app.exception

    expected_state = {
        "review_workspace": "Pending reviews",

        "pending_review_offset": 0,

        "selected_pending_review_id": None,

        "review_history_offset": 0,

        "review_history_filter": "APPROVED",

        "selected_review_history_id": None,

        "last_review_result": None,

        "review_submission_blocked_ids": [],

        "review_form_versions": {},

        "review_navigation_investigation_id": None,
    }

    for key, expected in expected_state.items():

        assert app.session_state[key] == expected

    client.submit_review.assert_not_called()

    client.investigate_invoice.assert_not_called()

@pytest.mark.parametrize(
    "status,review_status,report,expected",

    [
        (
            "COMPLETED",
            "PENDING",
            {"draft": {}},
            True,
        ),

        (
            "COMPLETED",
            "APPROVED",
            {"draft": {}},
            False,
        ),

        (
            "COMPLETED",
            "REJECTED",
            {"draft": {}},
            False,
        ),

        (
            "COMPLETED",
            "PENDING",
            None,
            False,
        ),

        (
            "COMPLETED",
            "PENDING",
            {},
            False,
        ),

        (
            "EXECUTION_FAILED",
            None,
            None,
            False,
        ),

        (
            "VALIDATION_FAILED",
            None,
            None,
            False,
        ),

        (
            "COMPLETED",
            None,
            {"draft": {}},
            False,
        ),
    ],
)
def test_review_eligibility(
    status,
    review_status,
    report,
    expected,
):

    investigation = {
        "status": status,
        "review_status": review_status,
        "report": report,
    }

    assert (
        is_review_eligible(investigation)
        is expected
    )

def test_review_eligibility_missing_fields():

    assert not is_review_eligible({})

def test_review_eligibility_uses_current_status():

    investigation = {
        "status": "COMPLETED",

        "review_status": "APPROVED",

        "report": {
            "review_status": "PENDING",
        },
    }

    assert not is_review_eligible(
        investigation
    )

@pytest.mark.parametrize(
    "decision",
    [
        "APPROVED",
        "REJECTED",
    ],
)
def test_valid_review_input(decision):

    result = validate_review_input(
        reviewer_id="analyst-01",
        decision=decision,
        comment="Evidence reviewed.",
    )

    assert result == (
        "analyst-01",
        decision,
        "Evidence reviewed.",
    )

def test_review_input_normalization():

    result = validate_review_input(
        reviewer_id="  analyst-01  ",
        decision="APPROVED",
        comment="  Evidence reviewed.  ",
    )

    assert result == (
        "analyst-01",
        "APPROVED",
        "Evidence reviewed.",
    )

@pytest.mark.parametrize(
    "comment",
    [
        None,
        "",
        "   ",
    ],
)
def test_empty_review_comment(comment):

    result = validate_review_input(
        reviewer_id="analyst-01",
        decision="APPROVED",
        comment=comment,
    )

    assert result == (
        "analyst-01",
        "APPROVED",
        None,
    )

@pytest.mark.parametrize(
    "reviewer_id",
    [
        "",
        "   ",
    ],
)
def test_empty_reviewer_id(reviewer_id):

    with pytest.raises(
        ValueError,
        match="Reviewer ID is required",
    ):

        validate_review_input(
            reviewer_id=reviewer_id,
            decision="APPROVED",
        )

def test_reviewer_id_exceeds_limit():

    with pytest.raises(
        ValueError,
        match="Reviewer ID cannot exceed",
    ):

        validate_review_input(
            reviewer_id="a" * 129,
            decision="APPROVED",
        )

@pytest.mark.parametrize(
    "decision",
    [
        None,
        "",
        "PENDING",
        "approved",
        "INVALID",
    ],
)
def test_invalid_review_decision(decision):

    with pytest.raises(
        ValueError,
        match="Select a valid review decision",
    ):

        validate_review_input(
            reviewer_id="analyst-01",
            decision=decision,
        )

def test_review_comment_exceeds_limit():

    with pytest.raises(
        ValueError,
        match="Review comment cannot exceed",
    ):

        validate_review_input(
            reviewer_id="analyst-01",
            decision="APPROVED",
            comment="a" * 2001,
        )

def test_review_input_boundary_lengths():

    reviewer_id = "a" * 128

    comment = "b" * 2000

    result = validate_review_input(
        reviewer_id=reviewer_id,
        decision="REJECTED",
        comment=comment,
    )

    assert result == (
        reviewer_id,
        "REJECTED",
        comment,
    )

def test_render_review_metrics():

    app = AppTest.from_string(
        """
from dashboard.components.review import (
    render_review_metrics,
)

render_review_metrics(
    pending=12,
    approved=24,
    rejected=3,
)
"""
    ).run()

    assert not app.exception

    metrics = {
        metric.label: metric.value
        for metric in app.metric
    }

    assert metrics == {
        "Pending reviews": "12",
        "Approved": "24",
        "Rejected": "3",
    }

def test_render_unavailable_review_metrics():

    app = AppTest.from_string(
        """
from dashboard.components.review import (
    render_review_metrics,
)

render_review_metrics(
    pending=None,
    approved=0,
    rejected=None,
)
"""
    ).run()

    assert not app.exception

    metrics = {
        metric.label: metric.value
        for metric in app.metric
    }

    assert metrics == {
        "Pending reviews": "Unavailable",
        "Approved": "0",
        "Rejected": "Unavailable",
    }

def test_render_empty_review_history():

    app = AppTest.from_string(
        """
from dashboard.components.review import (
    render_review_history,
)

render_review_history([])
"""
    ).run()

    assert not app.exception

    assert any(
        "No human review records found"
        in element.value
        for element in app.info
    )

def make_review_record(
    decision="APPROVED",
    comment: str | None = "Evidence reviewed.",
):

    return {
        "review_id": "review-001",

        "investigation_id": "investigation-001",

        "reviewer_id": "analyst-01",

        "previous_status": "PENDING",

        "decision": decision,

        "comment": comment,

        "reviewed_at": (
            "2026-12-27T04:30:00+00:00"
        ),
    }

@pytest.mark.parametrize(
    "decision",
    [
        "APPROVED",
        "REJECTED",
    ],
)
def test_render_review_record(decision):

    review = make_review_record(
        decision=decision
    )

    app = AppTest.from_string(
        f"""
from dashboard.components.review import (
    render_review_record,
)

render_review_record({review!r})
"""
    ).run()

    assert not app.exception

    text_values = [
        element.value
        for element in app.text
    ]

    assert "analyst-01" in text_values

    assert "Evidence reviewed." in text_values

    assert "review-001" in text_values

    assert "investigation-001" in text_values

    assert (
        "2026-12-27 04:30:00 UTC"
        in text_values
    )

    if decision == "APPROVED":

        assert any(
            element.value == "Approved"
            for element in app.success
        )

    else:

        assert any(
            element.value == "Rejected"
            for element in app.error
        )

def test_render_review_without_comment():

    review = make_review_record(
        comment=None
    )

    app = AppTest.from_string(
        f"""
from dashboard.components.review import (
    render_review_record,
)

render_review_record({review!r})
"""
    ).run()

    assert not app.exception

    assert any(
        "No comment provided."
        in element.value
        for element in app.caption
    )

def test_render_populated_review_history():

    reviews = [
        make_review_record()
    ]

    app = AppTest.from_string(
        f"""
from dashboard.components.review import (
    render_review_history,
)

render_review_history({reviews!r})
"""
    ).run()

    assert not app.exception

    assert any(
        element.value == "Review audit trail"
        for element in app.subheader
    )

    assert any(
        element.value == "Review records: 1"
        for element in app.caption
    )

    assert any(
        element.value == "analyst-01"
        for element in app.text
    )

def test_review_comment_rendered_as_plain_text():

    comment = "<script>alert('test')</script>"

    review = make_review_record(
        comment=comment
    )

    app = AppTest.from_string(
        f"""
from dashboard.components.review import (
    render_review_record,
)

render_review_record({review!r})
"""
    ).run()

    assert not app.exception

    assert any(
        element.value == comment
        for element in app.text
    )

def test_load_review_counts():

    client = MagicMock(
        spec=ReconFlowAPIClient
    )

    client.list_investigations.side_effect = [
        {"total": 12},
        {"total": 24},
        {"total": 3},
    ]

    counts = load_review_counts(client)

    assert counts == {
        "PENDING": 12,
        "APPROVED": 24,
        "REJECTED": 3,
    }

    for status in INVESTIGATION_REVIEW_STATUSES:

        client.list_investigations.assert_any_call(
            status="COMPLETED",
            review_status=status,
            limit=1,
            offset=0,
        )

    assert (
        client.list_investigations.call_count
        == 3
    )

def test_load_empty_review_counts():

    client = MagicMock(
        spec=ReconFlowAPIClient
    )

    client.list_investigations.return_value = {
        "total": 0,
    }

    assert load_review_counts(client) == {
        "PENDING": 0,
        "APPROVED": 0,
        "REJECTED": 0,
    }

def test_load_review_counts_partial_failure():

    client = MagicMock(
        spec=ReconFlowAPIClient
    )

    client.list_investigations.side_effect = [
        {"total": 12},

        APIConnectionError(
            "Backend unavailable."
        ),

        {"total": 3},
    ]

    assert load_review_counts(client) == {
        "PENDING": 12,
        "APPROVED": None,
        "REJECTED": 3,
    }

def test_load_review_counts_complete_failure():

    client = MagicMock(
        spec=ReconFlowAPIClient
    )

    client.list_investigations.side_effect = (
        APIConnectionError(
            "Backend unavailable."
        )
    )

    assert load_review_counts(client) == {
        "PENDING": None,
        "APPROVED": None,
        "REJECTED": None,
    }

@pytest.mark.parametrize(
    "error,expected",

    [
        (
            APIConflictError(
                "Conflict",
                status_code=409,
            ),
            True,
        ),

        (
            APINotFoundError(
                "Not found",
                status_code=404,
            ),
            True,
        ),

        (
            APITimeoutError(
                "Request timed out"
            ),
            True,
        ),

        (
            APIConnectionError(
                "Connection failed"
            ),
            True,
        ),

        (
            APIServerError(
                "Server error",
                status_code=500,
            ),
            True,
        ),

        (
            APIResponseError(
                "Invalid response"
            ),
            True,
        ),

        (
            APIValidationError(
                "Invalid request",
                status_code=422,
            ),
            False,
        ),
    ],
)
def test_should_block_review_submission(
    error,
    expected,
):

    assert (
        should_block_review_submission(error)
        is expected
    )

@pytest.mark.parametrize(
    "status,review_status,report,expected",
    [
        (
            "COMPLETED",
            "APPROVED",
            {"draft": {}},
            True,
        ),
        (
            "COMPLETED",
            "REJECTED",
            {"draft": {}},
            True,
        ),
        (
            "COMPLETED",
            "PENDING",
            {"draft": {}},
            False,
        ),
        (
            "EXECUTION_FAILED",
            None,
            None,
            False,
        ),
        (
            "COMPLETED",
            "APPROVED",
            None,
            False,
        ),
        (
            "COMPLETED",
            "APPROVED",
            {},
            False,
        ),
        (
            "COMPLETED",
            "APPROVED",
            "invalid report",
            False,
        ),
        (
            "COMPLETED",
            None,
            {"draft": {}},
            False,
        ),
    ],
)
def test_reviewed_investigation_eligibility(
    status,
    review_status,
    report,
    expected,
):

    investigation = {
        "status": status,
        "review_status": review_status,
        "report": report,
    }

    assert (
        is_reviewed_investigation(investigation)
        is expected
    )

def make_audit_investigation(
    review_status="APPROVED",
):

    return {
        "investigation_id": "investigation-001",
        "status": "COMPLETED",
        "review_status": review_status,
        "report": {
            "draft": {},
            "review_status": "PENDING",
        },
    }


def make_audit_record(
    *,
    investigation_id="investigation-001",
    decision="APPROVED",
    previous_status="PENDING",
):

    return {
        "review_id": "review-001",
        "investigation_id": investigation_id,
        "decision": decision,
        "previous_status": previous_status,
        "reviewer_id": "analyst-01",
        "comment": "Evidence reviewed.",
        "reviewed_at": "2026-12-27T04:30:00+00:00",
    }

@pytest.mark.parametrize(
    "decision",
    ["APPROVED", "REJECTED"],
)
def test_valid_review_audit(decision):

    investigation = make_audit_investigation(
        decision
    )

    reviews = [
        make_audit_record(decision=decision)
    ]

    assert get_review_audit_issues(
        investigation,
        reviews,
    ) == []

def test_missing_review_audit_record():

    issues = get_review_audit_issues(
        make_audit_investigation(),
        [],
    )

    assert any(
        "no review audit record" in issue.lower()
        for issue in issues
    )

def test_multiple_review_audit_records():

    first = make_audit_record()

    second = {
        **make_audit_record(),
        "review_id": "review-002",
    }

    issues = get_review_audit_issues(
        make_audit_investigation(),
        [first, second],
    )

    assert any(
        "unexpected number" in issue.lower()
        for issue in issues
    )

def test_review_audit_investigation_mismatch():

    reviews = [
        make_audit_record(
            investigation_id="different-investigation"
        )
    ]

    issues = get_review_audit_issues(
        make_audit_investigation(),
        reviews,
    )

    assert any(
        "different investigation" in issue.lower()
        for issue in issues
    )

def test_review_audit_decision_mismatch():

    reviews = [
        make_audit_record(
            decision="REJECTED"
        )
    ]

    issues = get_review_audit_issues(
        make_audit_investigation("APPROVED"),
        reviews,
    )

    assert any(
        "does not match" in issue.lower()
        for issue in issues
    )

def test_review_audit_invalid_previous_status():

    reviews = [
        make_audit_record(
            previous_status="APPROVED"
        )
    ]

    issues = get_review_audit_issues(
        make_audit_investigation(),
        reviews,
    )

    assert any(
        "previous review status" in issue.lower()
        for issue in issues
    )

def test_pending_investigation_invalid_audit():

    issues = get_review_audit_issues(
        make_audit_investigation("PENDING"),
        [make_audit_record()],
    )

    assert any(
        "not in a valid reviewed state"
        in issue.lower()

        for issue in issues
    )

def test_review_maximum_reviewer_id_length():

    reviewer_id = "a" * MAX_REVIEWER_ID_LENGTH

    result = validate_review_input(
        reviewer_id,
        "APPROVED",
        None,
    )

    assert result == (
        reviewer_id,
        "APPROVED",
        None,
    )

def test_review_maximum_comment_length():

    comment = "a" * MAX_REVIEW_COMMENT_LENGTH

    result = validate_review_input(
        "analyst-01",
        "REJECTED",
        comment,
    )

    assert result == (
        "analyst-01",
        "REJECTED",
        comment,
    )

def test_review_unicode_input():

    result = validate_review_input(
        "analyst-日本",
        "APPROVED",
        "Reviewed — evidence is sufficient.",
    )

    assert result == (
        "analyst-日本",
        "APPROVED",
        "Reviewed — evidence is sufficient.",
    )

@pytest.mark.parametrize(
    "eligible,blocked",
    [
        (False, False),
        (True, True),
    ],
)
def test_review_form_safety_guards(
    monkeypatch,
    eligible,
    blocked,
):

    streamlit = MagicMock()
    client = MagicMock()

    monkeypatch.setattr(
        review_view,
        "st",
        streamlit,
    )

    monkeypatch.setattr(
        review_view,
        "is_review_eligible",
        MagicMock(return_value=eligible),
    )

    monkeypatch.setattr(
        review_view,
        "is_review_submission_blocked",
        MagicMock(return_value=blocked),
    )

    review_view.render_review_form(
        client,
        {
            "investigation_id": "INVESTIGATION-001",
        },
    )

    streamlit.form.assert_not_called()

    streamlit.form_submit_button.assert_not_called()

    assert client.mock_calls == []

@pytest.mark.parametrize(
    "status",
    [
        "PENDING",
        "INVALID",
        "",
    ],
)
def test_invalid_review_history_status(status):

    client = MagicMock()

    with pytest.raises(
        ValueError,
        match="Invalid review history status",
    ):

        review_view.load_review_history(
            client,
            review_status=status,
            offset=0,
        )

    client.list_investigations.assert_not_called()

def test_reset_review_history_state(monkeypatch):

    streamlit = MagicMock()

    streamlit.session_state = {
        "review_history_offset": 100,
        "selected_review_history_id": "INVESTIGATION-001",
        "unrelated_state": "preserve",
    }

    monkeypatch.setattr(
        review_view,
        "st",
        streamlit,
    )

    review_view.reset_review_history_pagination()

    assert (
        streamlit.session_state["review_history_offset"]
        == 0
    )

    assert (
        streamlit.session_state["selected_review_history_id"]
        is None
    )

    assert (
        streamlit.session_state["unrelated_state"]
        == "preserve"
    )

@pytest.mark.parametrize(
    "blocked,confirmed,expected_message",
    [
        (
            True,
            True,
            "Review submission is currently blocked.",
        ),
        (
            False,
            False,
            "Confirm that you have reviewed "
            "the evidence and recommendations.",
        ),
    ],
)
def test_review_submission_early_safety_guards(
    monkeypatch,
    blocked,
    confirmed,
    expected_message,
):

    streamlit = MagicMock()
    client = MagicMock()

    monkeypatch.setattr(
        review_view,
        "st",
        streamlit,
    )

    monkeypatch.setattr(
        review_view,
        "is_review_submission_blocked",
        MagicMock(return_value=blocked),
    )

    review_view.submit_review_decision(
        client,
        "INVESTIGATION-001",
        reviewer_id="REVIEWER-001",
        decision="APPROVED",
        comment="Reviewed evidence.",
        confirmed=confirmed,
    )

    streamlit.warning.assert_called_once_with(
        expected_message
    )

    assert client.mock_calls == []

@pytest.mark.parametrize(
    "investigation",
    [
        None,
        {
            "investigation_id": "INVESTIGATION-OTHER",
        },
        {
            "investigation_id": "INVESTIGATION-001",
            "status": "COMPLETED",
            "review_status": "APPROVED",
        },
    ],
)
def test_review_submission_rejects_invalid_current_state(
    monkeypatch,
    investigation,
):

    streamlit = MagicMock()
    client = MagicMock()

    block_submission = MagicMock()
    reset_form = MagicMock()

    monkeypatch.setattr(
        review_view,
        "st",
        streamlit,
    )

    monkeypatch.setattr(
        review_view,
        "is_review_submission_blocked",
        MagicMock(return_value=False),
    )

    monkeypatch.setattr(
        review_view,
        "load_review_investigation",
        MagicMock(return_value=investigation),
    )

    monkeypatch.setattr(
        review_view,
        "block_review_submission",
        block_submission,
    )

    monkeypatch.setattr(
        review_view,
        "reset_review_form",
        reset_form,
    )

    review_view.submit_review_decision(
        client,
        "INVESTIGATION-001",
        reviewer_id="REVIEWER-001",
        decision="APPROVED",
        comment="Reviewed evidence.",
        confirmed=True,
    )

    block_submission.assert_called_once_with(
        "INVESTIGATION-001"
    )

    reset_form.assert_called_once_with(
        "INVESTIGATION-001"
    )

    assert client.mock_calls == []

    streamlit.success.assert_not_called()

@pytest.mark.parametrize(
    "blocked,eligible",
    [
        (False, True),
        (True, False),
    ],
)
def test_review_recovery_safety_guards(
    monkeypatch,
    blocked,
    eligible,
):

    streamlit = MagicMock()
    client = MagicMock()

    monkeypatch.setattr(
        review_view,
        "st",
        streamlit,
    )

    monkeypatch.setattr(
        review_view,
        "is_review_submission_blocked",
        MagicMock(return_value=blocked),
    )

    monkeypatch.setattr(
        review_view,
        "is_review_eligible",
        MagicMock(return_value=eligible),
    )

    review_view.render_review_submission_recovery(
        client,
        {
            "investigation_id": "INVESTIGATION-001",
        },
    )

    assert client.mock_calls == []

    streamlit.button.assert_not_called()

    if blocked and not eligible:

        streamlit.info.assert_called_once_with(
            "This investigation cannot receive "
            "another review decision."
        )


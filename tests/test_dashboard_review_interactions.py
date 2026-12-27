from pathlib import Path
from unittest.mock import MagicMock

import pytest

from streamlit.testing.v1 import AppTest

from dashboard.exceptions import (
    APIConflictError,
    APITimeoutError,
    APIValidationError,
    APIServerError,
    APIResponseError,
)

from dashboard.api_client import ReconFlowAPIClient
from dashboard.config import DashboardConfig

from dashboard.exceptions import (
    APIConnectionError,
    APINotFoundError,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DASHBOARD_PATH = (
    PROJECT_ROOT / "dashboard" / "main.py"
)

INVESTIGATION_ID = (
    "11111111-1111-4111-8111-111111111111"
)

INVOICE_ID = "INV-00002"

RESULT_ID = (
    "22222222-2222-4222-8222-222222222222"
)

TIMESTAMP = "2026-12-27T04:30:00+00:00"

def make_review_investigation(
    *,
    investigation_id=INVESTIGATION_ID,
    review_status="PENDING",
    disputed_amount_cents: int | None = 2654073,
):

    return {
        "investigation_id": investigation_id,

        "invoice_id": INVOICE_ID,

        "reconciliation_result_id": RESULT_ID,

        "status": "COMPLETED",

        "review_status": review_status,

        "report": {
            "invoice_id": INVOICE_ID,

            "reconciliation_result_id": RESULT_ID,

            "reconciliation_status": "EXCEPTION",

            "invoice_total_cents": 2654073,

            "total_disputed_amount_cents": (
                disputed_amount_cents
            ),

            "review_status": "PENDING",

            "requires_human_approval": True,

            "draft": {
                "summary": (
                    "The invoice has an unresolved "
                    "missing goods receipt exception."
                ),

                "findings": [
                    {
                        "exception_index": 0,

                        "exception_type": (
                            "MISSING_RECEIPT"
                        ),

                        "explanation": (
                            "Delivery cannot be verified."
                        ),

                        "possible_causes": [
                            "Receipt not recorded."
                        ],

                        "evidence": [
                            {
                                "call_id": "call-001",

                                "description": (
                                    "No goods receipt exists."
                                ),
                            }
                        ],
                    }
                ],

                "recommendations": [
                    {
                        "exception_index": 0,

                        "action": (
                            "REQUEST_GOODS_RECEIPT"
                        ),

                        "rationale": (
                            "Obtain delivery evidence."
                        ),

                        "evidence": [
                            {
                                "call_id": "call-001",

                                "description": (
                                    "No goods receipt exists."
                                ),
                            }
                        ],

                        "requires_human_approval": True,
                    }
                ],

                "uncertainties": [
                    "Actual delivery status is unknown."
                ],
            },
        },

        "execution_summary": {
            "total_tool_calls": 3,

            "total_input_tokens": 1500,

            "total_output_tokens": 500,

            "total_tokens": 2000,

            "duration_seconds": 4.25,
        },

        "error_message": None,

        "created_at": TIMESTAMP,

        "completed_at": TIMESTAMP,
    }

def make_page(
    items,
    *,
    total=None,
    limit=50,
    offset=0,
):

    return {
        "items": items,

        "total": (
            len(items)
            if total is None
            else total
        ),

        "limit": limit,

        "offset": offset,
    }


def make_review_page_provider(
    investigations,
):

    def get_page(
        *,
        status=None,
        review_status=None,
        limit=50,
        offset=0,
    ):

        matching = [
            investigation

            for investigation in investigations

            if (
                status is None
                or investigation["status"] == status
            )

            and (
                review_status is None
                or investigation["review_status"]
                == review_status
            )
        ]

        return make_page(
            matching[offset:offset + limit],

            total=len(matching),

            limit=limit,

            offset=offset,
        )

    return get_page

@pytest.fixture
def api_client(monkeypatch):

    client = MagicMock(
        spec=ReconFlowAPIClient
    )

    client.config = DashboardConfig()

    client.base_url = (
        client.config.api_base_url
    )

    client.get_health.return_value = {
        "status": "healthy",
        "service": "ReconFlow",
    }

    client.list_investigations.side_effect = (
        make_review_page_provider([])
    )

    client.get_investigation.return_value = (
        make_review_investigation()
    )

    client.list_reviews.return_value = []

    monkeypatch.setattr(
        "dashboard.api_client.ReconFlowAPIClient",

        lambda *args, **kwargs: client,
    )

    return client

def open_review_workspace(
    workspace="Pending reviews",
):

    app = AppTest.from_file(
        str(DASHBOARD_PATH),
        default_timeout=15,
    )

    app.session_state["active_view"] = (
        "Human Review"
    )

    app.session_state["review_workspace"] = (
        workspace
    )

    app.run()

    assert not app.exception

    return app

def test_empty_pending_review_queue(
    api_client,
):

    app = open_review_workspace()

    assert any(
        "No investigations are awaiting"
        in element.value

        for element in app.info
    )

    api_client.list_investigations.assert_any_call(
        status="COMPLETED",
        review_status="PENDING",
        limit=50,
        offset=0,
    )

    api_client.get_investigation.assert_not_called()

    api_client.submit_review.assert_not_called()

    api_client.investigate_invoice.assert_not_called()

def test_populated_pending_review_queue(
    api_client,
):

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            [make_review_investigation()]
        )
    )

    app = open_review_workspace()

    assert app.dataframe

    selector = app.selectbox(
        key="pending_review_selector_0"
    )

    assert any(
        INVESTIGATION_ID in option

        for option in selector.options
    )

    api_client.get_investigation.assert_not_called()

    api_client.submit_review.assert_not_called()

def test_review_overview_metrics(
    api_client,
):

    investigations = [
        make_review_investigation(
            investigation_id="pending-001",
        ),

        make_review_investigation(
            investigation_id="pending-002",
        ),

        make_review_investigation(
            investigation_id="approved-001",
            review_status="APPROVED",
        ),

        make_review_investigation(
            investigation_id="rejected-001",
            review_status="REJECTED",
        ),
    ]

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            investigations
        )
    )

    app = open_review_workspace()

    metrics = {
        metric.label: metric.value
        for metric in app.metric
    }

    assert metrics == {
        "Pending reviews": "2",
        "Approved": "1",
        "Rejected": "1",
    }

    api_client.submit_review.assert_not_called()

def test_pending_queue_excludes_reviewed_investigations(
    api_client,
):

    investigations = [
        make_review_investigation(
            investigation_id="pending-001",
        ),

        make_review_investigation(
            investigation_id="approved-001",
            review_status="APPROVED",
        ),

        make_review_investigation(
            investigation_id="rejected-001",
            review_status="REJECTED",
        ),
    ]

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            investigations
        )
    )

    app = open_review_workspace()

    selector = app.selectbox(
        key="pending_review_selector_0"
    )

    options = " ".join(selector.options)

    assert "pending-001" in options

    assert "approved-001" not in options

    assert "rejected-001" not in options

    api_client.submit_review.assert_not_called()

def test_select_pending_review(
    api_client,
):

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            [make_review_investigation()]
        )
    )

    app = open_review_workspace()

    app.selectbox(
        key="pending_review_selector_0"
    ).set_value(
        INVESTIGATION_ID
    ).run()

    assert not app.exception

    assert (
        app.session_state[
            "selected_pending_review_id"
        ] == INVESTIGATION_ID
    )

    api_client.get_investigation.assert_called_once_with(
        INVESTIGATION_ID
    )

    assert any(
        "awaiting human review"
        in element.value

        for element in app.info
    )

    api_client.submit_review.assert_not_called()

    api_client.investigate_invoice.assert_not_called()

@pytest.mark.parametrize(
    "review_status",
    [
        "APPROVED",
        "REJECTED",
    ],
)
def test_stale_pending_review_selection(
    api_client,
    review_status,
):

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            [make_review_investigation()]
        )
    )

    api_client.get_investigation.return_value = (
        make_review_investigation(
            review_status=review_status
        )
    )

    app = open_review_workspace()

    app.selectbox(
        key="pending_review_selector_0"
    ).set_value(
        INVESTIGATION_ID
    ).run()

    assert not app.exception

    assert any(
        "no longer eligible for review"
        in element.value

        for element in app.warning
    )

    api_client.submit_review.assert_not_called()

def test_pending_review_not_found(
    api_client,
):

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            [make_review_investigation()]
        )
    )

    api_client.get_investigation.side_effect = (
        APINotFoundError(
            "Investigation not found.",
            status_code=404,
        )
    )

    app = open_review_workspace()

    app.selectbox(
        key="pending_review_selector_0"
    ).set_value(
        INVESTIGATION_ID
    ).run()

    assert not app.exception

    assert app.warning

    api_client.submit_review.assert_not_called()

def test_pending_review_queue_api_failure(
    api_client,
):

    api_client.list_investigations.side_effect = (
        APIConnectionError(
            "Backend unavailable."
        )
    )

    app = open_review_workspace()

    assert app.error

    assert not any(
        "No investigations are awaiting"
        in element.value

        for element in app.info
    )

    api_client.get_investigation.assert_not_called()

    api_client.submit_review.assert_not_called()

def test_refresh_pending_review_queue(
    api_client,
):

    app = open_review_workspace()

    api_client.list_investigations.reset_mock()

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            [make_review_investigation()]
        )
    )

    app.button(
        key="refresh_pending_reviews"
    ).click().run()

    assert not app.exception

    api_client.list_investigations.assert_any_call(
        status="COMPLETED",
        review_status="PENDING",
        limit=50,
        offset=0,
    )

    assert app.dataframe

    api_client.submit_review.assert_not_called()

    api_client.investigate_invoice.assert_not_called()

def test_pending_review_next_page(
    api_client,
):

    investigations = [
        make_review_investigation(
            investigation_id=f"investigation-{index:03d}"
        )

        for index in range(120)
    ]

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            investigations
        )
    )

    app = open_review_workspace()

    app.button(
        key="pending_review_next"
    ).click().run()

    assert not app.exception

    assert (
        app.session_state[
            "pending_review_offset"
        ] == 50
    )

    api_client.list_investigations.assert_any_call(
        status="COMPLETED",
        review_status="PENDING",
        limit=50,
        offset=50,
    )

    api_client.submit_review.assert_not_called()

def test_pending_review_last_page(
    api_client,
):

    investigations = [
        make_review_investigation(
            investigation_id=f"investigation-{index:03d}"
        )

        for index in range(120)
    ]

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            investigations
        )
    )

    app = open_review_workspace()

    for _ in range(2):

        app.button(
            key="pending_review_next"
        ).click().run()

        assert not app.exception

    assert (
        app.session_state[
            "pending_review_offset"
        ] == 100
    )

    assert app.button(
        key="pending_review_next"
    ).disabled

    api_client.submit_review.assert_not_called()

def make_persisted_review(
    *,
    investigation_id=INVESTIGATION_ID,
    reviewer_id="analyst-01",
    decision: str | None = "APPROVED",
    comment=None,
):

    return {
        "review_id": (
            "33333333-3333-4333-8333-333333333333"
        ),

        "investigation_id": investigation_id,

        "reviewer_id": reviewer_id,

        "previous_status": "PENDING",

        "decision": decision,

        "comment": comment,

        "reviewed_at": TIMESTAMP,
    }

def open_selected_review(
    api_client,
):

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            [make_review_investigation()]
        )
    )

    app = open_review_workspace()

    app.selectbox(
        key="pending_review_selector_0"
    ).set_value(
        INVESTIGATION_ID
    ).run()

    assert not app.exception

    return app

def fill_review_form(
    app,
    *,
    reviewer_id="analyst-01",
    decision: str | None = "APPROVED",
    comment="Evidence reviewed.",
    confirmed=True,
):

    version = app.session_state[
        "review_form_versions"
    ].get(
        INVESTIGATION_ID,
        0,
    )

    suffix = (
        f"{INVESTIGATION_ID}_{version}"
    )

    app.text_input(
        key=f"reviewer_id_{suffix}"
    ).set_value(
        reviewer_id
    )

    app.radio(
        key=f"review_decision_{suffix}"
    ).set_value(
        decision
    )

    app.text_area(
        key=f"review_comment_{suffix}"
    ).set_value(
        comment
    )

    app.checkbox(
        key=f"review_confirmation_{suffix}"
    ).set_value(
        confirmed
    )

    return app

def get_review_submit_button(app):

    buttons = [
        button

        for button in app.button

        if button.key

        and button.key.startswith(
            f"FormSubmitter:review_form_{INVESTIGATION_ID}_"
        )
    ]

    assert len(buttons) == 1

    return buttons[0]

def test_selected_review_displays_report(
    api_client,
):

    app = open_selected_review(
        api_client
    )

    text_values = [
        str(getattr(element, "value", ""))

        for element_type in (
            "text",
            "markdown",
            "caption",
            "info",
            "warning",
            "success",
            "error",
            "header",
            "subheader",
        )

        for element in app.get(element_type)
    ]

    print("\nRENDERED CONTENT:")

    for index, value in enumerate(text_values):
        print(f"{index}: {value!r}")

    print("\nINVESTIGATION REPORT:")

    print(
        api_client.get_investigation.return_value["report"]
    )

    assert any(
        "missing goods receipt exception"
        in value

        for value in text_values
    )

    assert any(
        "No goods receipt exists"
        in value

        for value in text_values
    )

    api_client.submit_review.assert_not_called()

    api_client.investigate_invoice.assert_not_called()

def test_review_decision_has_no_default(
    api_client,
):

    app = open_selected_review(
        api_client
    )

    assert app.radio(
        key=f"review_decision_{INVESTIGATION_ID}_0"
    ).value is None

    assert not app.checkbox(
        key=f"review_confirmation_{INVESTIGATION_ID}_0"
    ).value

    api_client.submit_review.assert_not_called()

def test_review_form_input_does_not_submit(
    api_client,
):

    app = open_selected_review(
        api_client
    )

    fill_review_form(app)

    app.run()

    assert not app.exception

    api_client.submit_review.assert_not_called()

def test_review_requires_confirmation(
    api_client,
):

    app = open_selected_review(
        api_client
    )

    fill_review_form(
        app,
        confirmed=False,
    )

    get_review_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert any(
        "Confirm that you have reviewed"
        in element.value

        for element in app.warning
    )

    api_client.submit_review.assert_not_called()

def test_review_requires_reviewer_id(
    api_client,
):

    app = open_selected_review(
        api_client
    )

    fill_review_form(
        app,
        reviewer_id="   ",
    )

    get_review_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert any(
        "Reviewer ID is required"
        in element.value

        for element in app.error
    )

    api_client.submit_review.assert_not_called()

def test_review_requires_decision(
    api_client,
):

    app = open_selected_review(
        api_client
    )

    fill_review_form(
        app,
        decision=None,
    )

    get_review_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert any(
        "Select a valid review decision"
        in element.value

        for element in app.error
    )

    api_client.submit_review.assert_not_called()

def configure_successful_review(
    api_client,
):

    investigation = (
        make_review_investigation()
    )

    investigations = [
        investigation
    ]

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            investigations
        )
    )

    api_client.get_investigation.side_effect = (
        lambda investigation_id: investigation
    )

    persisted_reviews = []

    api_client.list_reviews.side_effect = (
        lambda investigation_id: persisted_reviews
    )

    def submit_review(
        investigation_id,
        *,
        reviewer_id,
        decision,
        comment=None,
    ):

        review = make_persisted_review(
            investigation_id=investigation_id,

            reviewer_id=reviewer_id,

            decision=decision,

            comment=comment,
        )

        investigation[
            "review_status"
        ] = decision

        persisted_reviews.append(review)

        return review

    api_client.submit_review.side_effect = (
        submit_review
    )

@pytest.mark.parametrize(
    "decision",
    [
        "APPROVED",
        "REJECTED",
    ],
)
def test_successful_review_submission(
    api_client,
    decision,
):

    configure_successful_review(
        api_client
    )

    app = open_review_workspace()

    app.selectbox(
        key="pending_review_selector_0"
    ).set_value(
        INVESTIGATION_ID
    ).run()

    fill_review_form(
        app,
        decision=decision,
    )

    get_review_submit_button(
        app
    ).click().run()

    assert not app.exception

    api_client.submit_review.assert_called_once_with(
        INVESTIGATION_ID,

        reviewer_id="analyst-01",

        decision=decision,

        comment="Evidence reviewed.",
    )

    assert (
        app.session_state[
            "last_review_result"
        ]["decision"] == decision
    )

    assert any(
        "Human review recorded successfully"
        in element.value

        for element in app.success
    )

    assert any(
        "No investigations are awaiting"
        in element.value

        for element in app.info
    )

    metrics = {
        metric.label: metric.value
        for metric in app.metric
    }

    assert metrics[
        "Pending reviews"
    ] == "0"

    assert metrics[
        "Approved"
        if decision == "APPROVED"
        else "Rejected"
    ] == "1"

    api_client.investigate_invoice.assert_not_called()

    # Subsequent reruns must not repeat the POST.

    app.run()

    assert not app.exception

    assert (
        api_client.submit_review.call_count
        == 1
    )

def test_review_submission_normalizes_input(
    api_client,
):

    configure_successful_review(
        api_client
    )

    app = open_review_workspace()

    app.selectbox(
        key="pending_review_selector_0"
    ).set_value(
        INVESTIGATION_ID
    ).run()

    fill_review_form(
        app,

        reviewer_id="  analyst-01  ",

        comment="   ",
    )

    get_review_submit_button(
        app
    ).click().run()

    assert not app.exception

    api_client.submit_review.assert_called_once_with(
        INVESTIGATION_ID,

        reviewer_id="analyst-01",

        decision="APPROVED",

        comment=None,
    )

def test_review_state_changes_before_submission(
    api_client,
):

    app = open_selected_review(
        api_client
    )

    api_client.get_investigation.return_value = (
        make_review_investigation(
            review_status="APPROVED"
        )
    )

    fill_review_form(app)

    get_review_submit_button(
        app
    ).click().run()

    assert not app.exception

    api_client.submit_review.assert_not_called()

    assert any(
        "no longer eligible for review"
        in element.value

        for element in app.warning
    )

def test_review_rejects_mismatched_investigation(
    api_client,
):

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            [make_review_investigation()]
        )
    )

    api_client.get_investigation.return_value = (
        make_review_investigation(
            investigation_id="different-investigation"
        )
    )

    app = open_review_workspace()

    app.selectbox(
        key="pending_review_selector_0"
    ).set_value(
        INVESTIGATION_ID
    ).run()

    assert not app.exception

    assert any(
        "does not match the selected investigation"
        in element.value

        for element in app.error
    )

    api_client.submit_review.assert_not_called()

@pytest.mark.parametrize(
    "error",

    [
        APITimeoutError(
            "Request timed out."
        ),

        APIConnectionError(
            "Connection failed."
        ),

        APIServerError(
            "Server error.",
            status_code=500,
        ),

        APIConflictError(
            "Investigation evidence is no longer "
            "current or valid.",
            status_code=409,
        ),

        APIResponseError(
            "Invalid response."
        ),
    ],
)
def test_review_submission_failure_blocks_retry(
    api_client,
    error,
):

    app = open_selected_review(
        api_client
    )

    api_client.submit_review.side_effect = error

    fill_review_form(app)

    get_review_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert INVESTIGATION_ID in app.session_state[
        "review_submission_blocked_ids"
    ]

    assert (
        api_client.submit_review.call_count
        == 1
    )

    assert app.session_state[
        "last_review_result"
    ] is None

    app.run()

    assert not app.exception

    assert any(
        "temporarily blocked"
        in element.value

        for element in app.warning
    )

    assert (
        api_client.submit_review.call_count
        == 1
    )

    assert not any(
        button.key

        and button.key.startswith(
            f"FormSubmitter:review_form_{INVESTIGATION_ID}_"
        )

        for button in app.button
    )

def test_review_validation_failure(
    api_client,
):

    app = open_selected_review(
        api_client
    )

    api_client.submit_review.side_effect = (
        APIValidationError(
            "Invalid review request.",
            status_code=422,
        )
    )

    fill_review_form(app)

    get_review_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert any(
        "Invalid review request." in element.value

        for element in [
            *app.error,
            *app.warning,
        ]
    )

    assert INVESTIGATION_ID not in app.session_state[
        "review_submission_blocked_ids"
    ]

    app.run()

    assert not app.exception

    assert not app.checkbox(
        key=f"review_confirmation_{INVESTIGATION_ID}_1"
    ).value

    assert (
        api_client.submit_review.call_count
        == 1
    )

def test_review_invalid_success_response(
    api_client,
):

    app = open_selected_review(
        api_client
    )

    api_client.submit_review.return_value = {
        "investigation_id": "wrong-investigation",

        "decision": "APPROVED",

        "review_id": "review-001",
    }

    fill_review_form(app)

    get_review_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert INVESTIGATION_ID in app.session_state[
        "review_submission_blocked_ids"
    ]

    assert app.session_state[
        "last_review_result"
    ] is None

    assert any(
        "response could not be verified"
        in element.value

        for element in app.error
    )

    api_client.submit_review.assert_called_once()

def test_review_recovery_requires_acknowledgement(
    api_client,
):

    app = open_selected_review(
        api_client
    )

    app.session_state[
        "review_submission_blocked_ids"
    ] = [
        INVESTIGATION_ID
    ]

    app.run()

    assert not app.exception

    assert app.button(
        key=f"enable_review_{INVESTIGATION_ID}"
    ).disabled

    api_client.submit_review.assert_not_called()

def test_review_recovery_enables_new_attempt(
    api_client,
):

    app = open_selected_review(
        api_client
    )

    app.session_state[
        "review_submission_blocked_ids"
    ] = [
        INVESTIGATION_ID
    ]

    app.run()

    app.checkbox(
        key=f"review_recovery_ack_{INVESTIGATION_ID}_0"
    ).check().run()

    app.button(
        key=f"enable_review_{INVESTIGATION_ID}"
    ).click().run()

    assert not app.exception

    assert INVESTIGATION_ID not in app.session_state[
        "review_submission_blocked_ids"
    ]

    assert app.radio(
        key=f"review_decision_{INVESTIGATION_ID}_1"
    ).value is None

    assert not app.checkbox(
        key=f"review_confirmation_{INVESTIGATION_ID}_1"
    ).value

    api_client.submit_review.assert_not_called()

def test_review_recovery_existing_audit_record(
    api_client,
):

    app = open_selected_review(
        api_client
    )

    api_client.list_reviews.return_value = [
        make_persisted_review()
    ]

    app.session_state[
        "review_submission_blocked_ids"
    ] = [
        INVESTIGATION_ID
    ]

    app.run()

    assert not app.exception

    assert any(
        "Persisted review records already exist"
        in element.value

        for element in app.warning
    )

    assert not any(
        button.key
        == f"enable_review_{INVESTIGATION_ID}"

        for button in app.button
    )

    api_client.submit_review.assert_not_called()

def test_review_recovery_api_failure(
    api_client,
):

    app = open_selected_review(
        api_client
    )

    api_client.list_reviews.side_effect = (
        APIConnectionError(
            "Backend unavailable."
        )
    )

    app.session_state[
        "review_submission_blocked_ids"
    ] = [
        INVESTIGATION_ID
    ]

    app.run()

    assert not app.exception

    assert app.error

    assert INVESTIGATION_ID in app.session_state[
        "review_submission_blocked_ids"
    ]

    assert not any(
        button.key
        == f"enable_review_{INVESTIGATION_ID}"

        for button in app.button
    )

    api_client.submit_review.assert_not_called()

def open_history_workspace(
    review_status="APPROVED",
):

    app = open_review_workspace(
        "Review history"
    )

    if (
        app.session_state["review_history_filter"]
        != review_status
    ):

        app.selectbox(
            key="review_history_filter"
        ).select(review_status).run()

    assert not app.exception

    return app

def open_selected_history(
    api_client,
    *,
    review_status="APPROVED",
):

    investigation = make_review_investigation(
        review_status=review_status,
    )

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            [investigation]
        )
    )

    api_client.get_investigation.return_value = (
        investigation
    )

    api_client.list_reviews.return_value = [
        make_persisted_review(
            decision=review_status,
            comment="Historical evidence reviewed.",
        )
    ]

    app = open_history_workspace(
        review_status
    )

    app.selectbox(
        key=f"review_history_selector_{review_status}_0"
    ).select(INVESTIGATION_ID).run()

    assert not app.exception

    return app

def collect_history_content(app):

    return "\n".join(
        str(element.value)

        for element_type in (
            "text",
            "markdown",
            "caption",
            "info",
            "warning",
            "success",
            "error",
            "header",
            "subheader",
        )

        for element in app.get(element_type)
    )

@pytest.mark.parametrize(
    "review_status",
    ["APPROVED", "REJECTED"],
)
def test_empty_review_history(
    api_client,
    review_status,
):

    app = open_history_workspace(
        review_status
    )

    assert any(
        f"No {review_status.lower()} investigations found."
        in element.value

        for element in app.info
    )

    assert not app.dataframe

    api_client.get_investigation.assert_not_called()

    api_client.list_reviews.assert_not_called()

    api_client.submit_review.assert_not_called()

def test_approved_history_filter(api_client):

    approved = make_review_investigation(
        investigation_id=INVESTIGATION_ID,
        review_status="APPROVED",
    )

    rejected = make_review_investigation(
        investigation_id="rejected-001",
        review_status="REJECTED",
    )

    pending = make_review_investigation(
        investigation_id="pending-001",
        review_status="PENDING",
    )

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            [approved, rejected, pending]
        )
    )

    app = open_history_workspace()

    table = app.dataframe[0].value

    assert table["Investigation ID"].tolist() == [
        INVESTIGATION_ID
    ]

    api_client.list_investigations.assert_any_call(
        status="COMPLETED",
        review_status="APPROVED",
        limit=api_client.config.page_size,
        offset=0,
    )

def test_switch_review_history_filter(api_client):

    approved = make_review_investigation(
        review_status="APPROVED",
    )

    rejected = make_review_investigation(
        investigation_id="rejected-001",
        review_status="REJECTED",
    )

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            [approved, rejected]
        )
    )

    app = open_history_workspace()

    app.selectbox(
        key="review_history_filter"
    ).select("REJECTED").run()

    assert not app.exception

    table = app.dataframe[0].value

    assert table["Investigation ID"].tolist() == [
        "rejected-001"
    ]

    assert (
        app.session_state["review_history_offset"]
        == 0
    )

    assert (
        app.session_state["selected_review_history_id"]
        is None
    )
@pytest.mark.parametrize(
    "review_status",
    ["APPROVED", "REJECTED"],
)
def test_history_displays_investigation_report(
    api_client,
    review_status,
):

    app = open_selected_history(
        api_client,
        review_status=review_status,
    )

    content = collect_history_content(app)

    assert (
        "The invoice has an unresolved "
        "missing goods receipt exception."
        in content
    )

    assert "No goods receipt exists." in content

    assert "Actual delivery status is unknown." in content

    api_client.get_investigation.assert_called_with(
        INVESTIGATION_ID
    )

@pytest.mark.parametrize(
    "review_status",
    ["APPROVED", "REJECTED"],
)
def test_history_displays_audit_record(
    api_client,
    review_status,
):

    app = open_selected_history(
        api_client,
        review_status=review_status,
    )

    content = collect_history_content(app)

    assert "Review audit trail" in content

    assert "analyst-01" in content

    assert "Historical evidence reviewed." in content

    assert "2026-12-27 04:30:00 UTC" in content

    api_client.list_reviews.assert_called_with(
        INVESTIGATION_ID
    )

def test_review_history_is_read_only(api_client):

    app = open_selected_history(api_client)

    assert not any(
        button.label == "Submit review"
        for button in app.button
    )

    assert not any(
        str(widget.key).startswith("reviewer_id_")
        for widget in app.text_input
    )

    api_client.submit_review.assert_not_called()

    app.run()

    assert not app.exception

    api_client.submit_review.assert_not_called()

def test_history_missing_audit_record(api_client):

    app = open_selected_history(api_client)

    api_client.list_reviews.return_value = []

    app.run()

    assert not app.exception

    assert any(
        "Review audit consistency checks failed."
        in element.value

        for element in app.error
    )

    assert (
        "no review audit record"
        in collect_history_content(app).lower()
    )

    api_client.submit_review.assert_not_called()

def test_history_inconsistent_audit_decision(
    api_client,
):

    app = open_selected_history(api_client)

    api_client.list_reviews.return_value = [
        make_persisted_review(
            decision="REJECTED"
        )
    ]

    app.run()

    assert not app.exception

    assert any(
        "Review audit consistency checks failed."
        in element.value

        for element in app.error
    )

    assert (
        "does not match"
        in collect_history_content(app).lower()
    )

def test_history_audit_api_failure(api_client):

    app = open_selected_history(api_client)

    api_client.list_reviews.side_effect = (
        APIConnectionError(
            "Connection unavailable."
        )
    )

    app.run()

    assert not app.exception

    assert any(
        "audit trail is currently unavailable"
        in element.value.lower()

        for element in app.warning
    )

    assert not any(
        "Review audit consistency checks failed."
        in element.value

        for element in app.error
    )

    api_client.submit_review.assert_not_called()

def test_history_investigation_status_mismatch(
    api_client,
):

    app = open_selected_history(api_client)

    api_client.list_reviews.reset_mock()

    api_client.get_investigation.return_value = (
        make_review_investigation(
            review_status="REJECTED",
        )
    )

    app.run()

    assert not app.exception

    assert any(
        "does not match the selected history filter"
        in element.value.lower()

        for element in app.warning
    )

    api_client.list_reviews.assert_not_called()

    api_client.submit_review.assert_not_called()

def test_history_pending_investigation(api_client):

    app = open_selected_history(api_client)

    api_client.list_reviews.reset_mock()

    api_client.get_investigation.return_value = (
        make_review_investigation(
            review_status="PENDING",
        )
    )

    app.run()

    assert not app.exception

    assert any(
        "not in a valid reviewed state"
        in element.value.lower()

        for element in app.warning
    )

    api_client.list_reviews.assert_not_called()

    api_client.submit_review.assert_not_called()

def test_history_investigation_id_mismatch(
    api_client,
):

    app = open_selected_history(api_client)

    api_client.list_reviews.reset_mock()

    api_client.get_investigation.return_value = (
        make_review_investigation(
            investigation_id="different-investigation",
            review_status="APPROVED",
        )
    )

    app.run()

    assert not app.exception

    assert any(
        "does not match the selected investigation"
        in element.value.lower()

        for element in app.error
    )

    api_client.list_reviews.assert_not_called()

def test_review_history_pagination(api_client):

    page_size = api_client.config.page_size

    investigations = [
        make_review_investigation(
            investigation_id=f"history-{index:04d}",
            review_status="APPROVED",
        )

        for index in range(page_size + 1)
    ]

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            investigations
        )
    )

    app = open_history_workspace()

    assert len(app.dataframe[0].value) == page_size

    app.button(
        key="review_history_next"
    ).click().run()

    assert not app.exception

    assert (
        app.session_state["review_history_offset"]
        == page_size
    )

    assert len(app.dataframe[0].value) == 1

    api_client.list_investigations.assert_any_call(
        status="COMPLETED",
        review_status="APPROVED",
        limit=page_size,
        offset=page_size,
    )

    assert app.button(
        key="review_history_next"
    ).disabled

    app.button(
        key="review_history_previous"
    ).click().run()

    assert (
        app.session_state["review_history_offset"]
        == 0
    )

def test_history_filter_resets_pagination(
    api_client,
):

    investigations = [
        make_review_investigation(
            investigation_id=f"approved-{index:04d}",
            review_status="APPROVED",
        )

        for index in range(
            api_client.config.page_size + 1
        )
    ]

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            investigations
        )
    )

    app = open_history_workspace()

    app.button(
        key="review_history_next"
    ).click().run()

    assert (
        app.session_state["review_history_offset"]
        > 0
    )

    app.selectbox(
        key="review_history_filter"
    ).select("REJECTED").run()

    assert not app.exception

    assert (
        app.session_state["review_history_offset"]
        == 0
    )

    assert (
        app.session_state["selected_review_history_id"]
        is None
    )

def test_refresh_review_history(api_client):

    app = open_history_workspace()

    api_client.list_investigations.reset_mock()

    app.button(
        key="refresh_review_history"
    ).click().run()

    assert not app.exception

    api_client.list_investigations.assert_any_call(
        status="COMPLETED",
        review_status="APPROVED",
        limit=api_client.config.page_size,
        offset=0,
    )

    api_client.submit_review.assert_not_called()

def test_review_history_listing_failure(
    api_client,
):

    api_client.list_investigations.side_effect = (
        APIConnectionError(
            "Connection unavailable."
        )
    )

    app = open_history_workspace()

    assert not app.exception

    assert app.error or app.warning

    assert not any(
        "No approved investigations found."
        in element.value

        for element in app.info
    )

    api_client.get_investigation.assert_not_called()

    api_client.submit_review.assert_not_called()

def open_pinned_review(
    api_client,
    *,
    review_status="PENDING",
):

    investigation = make_review_investigation(
        review_status=review_status,
    )

    api_client.get_investigation.return_value = investigation

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            [investigation]
        )
    )

    if review_status in ("APPROVED", "REJECTED"):

        api_client.list_reviews.return_value = [
            make_persisted_review(
                decision=review_status,
                comment="Evidence reviewed.",
            )
        ]

    else:

        api_client.list_reviews.return_value = []

    app = AppTest.from_file(
        str(DASHBOARD_PATH),
        default_timeout=15,
    )

    app.session_state["active_view"] = "Human Review"

    app.session_state[
        "review_navigation_investigation_id"
    ] = INVESTIGATION_ID

    app.run()

    assert not app.exception

    return app

def has_review_submit_button(app):

    return any(
        button.label == "Submit review"
        for button in app.button
    )

def test_pinned_pending_investigation(api_client):

    app = open_pinned_review(api_client)

    assert (
        app.session_state["active_view"]
        == "Human Review"
    )

    assert has_review_submit_button(app)

    assert "Opened investigation" in collect_history_content(app)

    api_client.get_investigation.assert_called_with(
        INVESTIGATION_ID
    )

    api_client.submit_review.assert_not_called()

def test_pinned_review_independent_of_queue(api_client):

    app = open_pinned_review(api_client)

    api_client.list_investigations.side_effect = (
        make_review_page_provider([])
    )

    app.run()

    assert not app.exception

    assert has_review_submit_button(app)

    api_client.get_investigation.assert_called_with(
        INVESTIGATION_ID
    )

    api_client.submit_review.assert_not_called()

@pytest.mark.parametrize(
    "review_status",
    ["APPROVED", "REJECTED"],
)
def test_pinned_reviewed_investigation(
    api_client,
    review_status,
):

    app = open_pinned_review(
        api_client,
        review_status=review_status,
    )

    content = collect_history_content(app)

    assert "Review audit trail" in content

    assert "analyst-01" in content

    assert "Evidence reviewed." in content

    assert not has_review_submit_button(app)

    api_client.list_reviews.assert_called_with(
        INVESTIGATION_ID
    )

    api_client.submit_review.assert_not_called()

@pytest.mark.parametrize(
    "review_status",
    ["APPROVED", "REJECTED"],
)
def test_pinned_review_status_changes(
    api_client,
    review_status,
):

    app = open_pinned_review(api_client)

    assert has_review_submit_button(app)

    api_client.get_investigation.return_value = (
        make_review_investigation(
            review_status=review_status,
        )
    )

    api_client.list_reviews.return_value = [
        make_persisted_review(
            decision=review_status,
        )
    ]

    app.run()

    assert not app.exception

    assert not has_review_submit_button(app)

    assert (
        "Review audit trail"
        in collect_history_content(app)
    )

    api_client.submit_review.assert_not_called()

def test_clear_pinned_review_context(api_client):

    app = open_pinned_review(api_client)

    app.button(
        key="clear_pinned_review"
    ).click().run()

    assert not app.exception

    assert (
        app.session_state[
            "review_navigation_investigation_id"
        ]
        is None
    )

    assert (
        app.session_state["active_view"]
        == "Human Review"
    )

    assert any(
        widget.key == "review_workspace"
        for widget in app.radio
    )

    api_client.submit_review.assert_not_called()

def test_review_back_to_investigation(api_client):

    app = open_pinned_review(api_client)

    app.button(
        key="pinned_review_back"
    ).click().run()

    assert not app.exception

    assert (
        app.session_state["active_view"]
        == "Investigations"
    )

    assert (
        app.session_state[
            "investigation_detail_navigation_id"
        ]
        == INVESTIGATION_ID
    )

    assert (
        app.session_state[
            "review_navigation_investigation_id"
        ]
        is None
    )

    assert (
        "The invoice has an unresolved "
        "missing goods receipt exception."
        in collect_history_content(app)
    )

    api_client.submit_review.assert_not_called()

    api_client.investigate_invoice.assert_not_called()

@pytest.mark.parametrize(
    "review_status,button_prefix",
    [
        ("PENDING", "review_investigation"),
        ("APPROVED", "view_review"),
        ("REJECTED", "view_review"),
    ],
)
def test_review_navigation_round_trip(
    api_client,
    review_status,
    button_prefix,
):

    app = open_pinned_review(
        api_client,
        review_status=review_status,
    )

    app.button(
        key="pinned_review_back"
    ).click().run()

    assert not app.exception

    assert (
        app.session_state["active_view"]
        == "Investigations"
    )

    app.button(
        key=f"{button_prefix}_{INVESTIGATION_ID}"
    ).click().run()

    assert not app.exception

    assert (
        app.session_state["active_view"]
        == "Human Review"
    )

    assert (
        app.session_state[
            "review_navigation_investigation_id"
        ]
        == INVESTIGATION_ID
    )

    assert (
        has_review_submit_button(app)
        == (review_status == "PENDING")
    )

    api_client.submit_review.assert_not_called()

    api_client.investigate_invoice.assert_not_called()

def test_clear_pinned_investigation_context(api_client):

    app = open_pinned_review(api_client)

    app.button(
        key="pinned_review_back"
    ).click().run()

    app.button(
        key="clear_pinned_investigation"
    ).click().run()

    assert not app.exception

    assert (
        app.session_state[
            "investigation_detail_navigation_id"
        ]
        is None
    )

    assert any(
        widget.key == "investigation_workspace"
        for widget in app.radio
    )

    api_client.submit_review.assert_not_called()

    api_client.investigate_invoice.assert_not_called()

def test_pinned_failed_investigation(api_client):

    app = open_pinned_review(api_client)

    investigation = make_review_investigation()

    investigation.update({
        "status": "EXECUTION_FAILED",
        "review_status": None,
        "report": None,
        "error_message": "Investigation execution failed.",
    })

    api_client.get_investigation.return_value = investigation

    app.run()

    assert not app.exception

    assert not has_review_submit_button(app)

    assert (
        "not eligible for human review"
        in collect_history_content(app).lower()
    )

    api_client.submit_review.assert_not_called()

def test_pinned_investigation_not_found(api_client):

    app = open_pinned_review(api_client)

    api_client.get_investigation.side_effect = (
        APINotFoundError(
            "Investigation not found.",
            status_code=404,
        )
    )

    app.run()

    assert not app.exception

    assert not has_review_submit_button(app)

    assert app.warning or app.error

    api_client.submit_review.assert_not_called()

def test_pinned_investigation_id_mismatch(api_client):

    app = open_pinned_review(api_client)

    api_client.get_investigation.return_value = (
        make_review_investigation(
            investigation_id="different-investigation",
        )
    )

    app.run()

    assert not app.exception

    assert not has_review_submit_button(app)

    assert (
        "does not match the selected investigation"
        in collect_history_content(app).lower()
    )

    api_client.submit_review.assert_not_called()

@pytest.mark.parametrize(
    "decision",
    ["APPROVED", "REJECTED"],
)
def test_successful_review_preserves_pinned_context(
    api_client,
    decision,
):

    app = open_pinned_review(api_client)

    configure_successful_review(api_client)

    app.run()

    fill_review_form(
        app,
        decision=decision,
        confirmed=True,
    )

    get_review_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert (
        app.session_state[
            "review_navigation_investigation_id"
        ]
        == INVESTIGATION_ID
    )

    assert not has_review_submit_button(app)

    assert (
        "Review audit trail"
        in collect_history_content(app)
    )

    api_client.submit_review.assert_called_once()

    app.run()

    assert not app.exception

    api_client.submit_review.assert_called_once()

@pytest.mark.parametrize(
    "report",
    [None, {}],
)
def test_pinned_review_missing_report(
    api_client,
    report,
):

    app = open_pinned_review(api_client)

    investigation = make_review_investigation()

    investigation["report"] = report

    api_client.get_investigation.return_value = (
        investigation
    )

    app.run()

    assert not app.exception

    assert not has_review_submit_button(app)

    api_client.submit_review.assert_not_called()

@pytest.mark.parametrize(
    "decision",
    ["APPROVED", "REJECTED"],
)
def test_review_status_changes_between_requests(
    api_client,
    decision,
):

    app = open_pinned_review(api_client)

    pending = make_review_investigation(
        review_status="PENDING",
    )

    reviewed = make_review_investigation(
        review_status=decision,
    )

    api_client.get_investigation.side_effect = [
        pending,
        reviewed,
    ]

    app.run()

    assert not app.exception

    assert not has_review_submit_button(app)

    api_client.submit_review.assert_not_called()

def test_history_multiple_audit_records(
    api_client,
):

    app = open_selected_history(api_client)

    first = make_persisted_review(
        decision="APPROVED",
    )

    second = {
        **first,
        "review_id": "duplicate-review-002",
    }

    api_client.list_reviews.return_value = [
        first,
        second,
    ]

    app.run()

    assert not app.exception

    content = collect_history_content(app)

    assert (
        "Review audit consistency checks failed."
        in content
    )

    assert (
        "unexpected number of review audit records"
        in content.lower()
    )

    api_client.submit_review.assert_not_called()

def test_history_audit_investigation_mismatch(
    api_client,
):

    app = open_selected_history(api_client)

    api_client.list_reviews.return_value = [
        make_persisted_review(
            investigation_id="different-investigation",
            decision="APPROVED",
        )
    ]

    app.run()

    assert not app.exception

    content = collect_history_content(app)

    assert (
        "Review audit consistency checks failed."
        in content
    )

    assert (
        "different investigation"
        in content.lower()
    )

    api_client.submit_review.assert_not_called()

def test_history_audit_invalid_previous_status(
    api_client,
):

    app = open_selected_history(api_client)

    review = make_persisted_review(
        decision="APPROVED",
    )

    review["previous_status"] = "REJECTED"

    api_client.list_reviews.return_value = [
        review
    ]

    app.run()

    assert not app.exception

    content = collect_history_content(app)

    assert (
        "Review audit consistency checks failed."
        in content
    )

    assert (
        "unexpected previous review status"
        in content.lower()
    )

    api_client.submit_review.assert_not_called()

@pytest.mark.parametrize(
    "review_status",
    ["APPROVED", "REJECTED"],
)
def test_history_unknown_disputed_amount(
    api_client,
    review_status,
):

    investigation = make_review_investigation(
        review_status=review_status,
        disputed_amount_cents=None,
    )

    api_client.list_investigations.side_effect = (
        make_review_page_provider(
            [investigation]
        )
    )

    api_client.get_investigation.return_value = (
        investigation
    )

    api_client.list_reviews.return_value = [
        make_persisted_review(
            decision=review_status,
        )
    ]

    app = open_history_workspace(
        review_status
    )

    table = app.dataframe[0].value

    assert (
        table["Disputed Amount"].tolist()
        == ["Unknown"]
    )

    app.selectbox(
        key=f"review_history_selector_{review_status}_0"
    ).select(INVESTIGATION_ID).run()

    assert not app.exception

    disputed_metrics = [
        metric

        for metric in app.metric

        if "disputed" in metric.label.lower()
    ]

    assert disputed_metrics

    assert all(
        metric.value == "Unknown"
        for metric in disputed_metrics
    )

    api_client.submit_review.assert_not_called()

def test_review_recovery_acknowledgement_no_submission(
    api_client,
):

    app = open_selected_review(api_client)

    api_client.submit_review.side_effect = (
        APIConnectionError(
            "Connection interrupted."
        )
    )

    fill_review_form(
        app,
        confirmed=True,
    )

    get_review_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert (
        INVESTIGATION_ID
        in app.session_state[
            "review_submission_blocked_ids"
        ]
    )

    version = app.session_state[
        "review_form_versions"
    ][INVESTIGATION_ID]

    app.run()

    assert not app.exception

    print("FORM VERSION:", version)

    print(
        "CHECKBOXES:",
        [(widget.key, widget.label)
        for widget in app.checkbox],
    )

    print(
        "BUTTONS:",
        [(widget.key, widget.label)
        for widget in app.button],
    )

    print(
        "BLOCKED IDS:",
        app.session_state["review_submission_blocked_ids"],
    )

    print(
        "RENDERED CONTENT:",
        collect_history_content(app),
    )

    app.checkbox(
        key=(
            f"review_recovery_ack_"
            f"{INVESTIGATION_ID}_{version}"
        )
    ).check().run()

    assert not app.exception

    assert (
        INVESTIGATION_ID
        in app.session_state[
            "review_submission_blocked_ids"
        ]
    )

    api_client.submit_review.assert_called_once()

    assert not has_review_submit_button(app)

@pytest.mark.parametrize(
    "status,review_status,report",
    [
        ("EXECUTION_FAILED", None, None),
        ("COMPLETED", "PENDING", None),
    ],
)
def test_ineligible_investigation_no_review_navigation(
    api_client,
    status,
    review_status,
    report,
):

    app = open_pinned_review(api_client)

    investigation = make_review_investigation()

    investigation.update({
        "status": status,
        "review_status": review_status,
        "report": report,
    })

    api_client.get_investigation.return_value = (
        investigation
    )

    app.button(
        key="pinned_review_back"
    ).click().run()

    assert not app.exception

    assert (
        app.session_state["active_view"]
        == "Investigations"
    )

    assert not any(
        button.label in (
            "Review this investigation",
            "View review decision",
        )

        for button in app.button
    )

    api_client.submit_review.assert_not_called()

    api_client.investigate_invoice.assert_not_called()


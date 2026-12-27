from pathlib import Path
from unittest.mock import MagicMock

import pytest
from streamlit.testing.v1 import AppTest

from dashboard.exceptions import (
    APIConnectionError,
    APITimeoutError,
    APIValidationError,
    APINotFoundError,
    APIServerError,
    APIResponseError,
)

from dashboard.api_client import ReconFlowAPIClient
from dashboard.config import DashboardConfig


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DASHBOARD_PATH = (
    PROJECT_ROOT / "dashboard" / "main.py"
)

INVOICE_ID = "INV-00002"

OTHER_INVOICE_ID = "INV-00275"

INVESTIGATION_ID = (
    "11111111-1111-4111-8111-111111111111"
)

RESULT_ID = (
    "22222222-2222-4222-8222-222222222222"
)

TIMESTAMP = "2026-12-26T12:00:00+00:00"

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

def make_invoice(
    invoice_id=INVOICE_ID,
    status="EXCEPTION",
):

    return {
        "invoice_id": invoice_id,

        "invoice_number": invoice_id,

        "po_id": "PO-00002",

        "supplier_id": "SUP-007",

        "invoice_date": "2026-12-26",

        "currency": "USD",

        "total_amount_cents": 2654073,

        "reconciliation_status": status,
    }

def make_failed_investigation():

    return {
        "investigation_id": INVESTIGATION_ID,

        "invoice_id": INVOICE_ID,

        "reconciliation_result_id": None,

        "status": "EXECUTION_FAILED",

        "review_status": None,

        "report": None,

        "execution_summary": {
            "total_tool_calls": 0,

            "total_input_tokens": 0,

            "total_output_tokens": 0,

            "total_tokens": 0,

            "duration_seconds": 0.25,
        },

        "error_message": (
            "Investigation execution failed."
        ),

        "created_at": TIMESTAMP,

        "completed_at": TIMESTAMP,
    }

def make_completed_investigation(
    review_status="PENDING",
    disputed_amount_cents: int | None = 2654073,
):

    evidence = {
        "call_id": "call-001",

        "description": (
            "No goods receipt exists "
            "for purchase order PO-00002."
        ),
    }

    return {
        "investigation_id": INVESTIGATION_ID,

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
                            "Delivery cannot be verified "
                            "using available records."
                        ),

                        "evidence": [evidence],

                        "possible_causes": [
                            "Receipt not recorded."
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
                            "Obtain delivery evidence "
                            "before approving payment."
                        ),

                        "evidence": [evidence],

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

def open_completed_investigation(
    api_client,
    investigation,
):

    api_client.list_investigations.return_value = (
        make_page([investigation])
    )

    api_client.get_investigation.return_value = (
        investigation
    )

    app = open_investigation_workspace(
        "Investigation history"
    )

    app.selectbox(
        key="investigation_history_selector_All_All_0"
    ).set_value(
        investigation["investigation_id"]
    ).run()

    assert not app.exception

    return app

def collect_rendered_text(app):

    values = []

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
    ):

        for element in app.get(element_type):

            values.append(
                str(element.value)
            )

    return "\n".join(values)

def make_reconciliation(
    invoice_id=INVOICE_ID,
    status="EXCEPTION",
):

    return {
        "result_id": RESULT_ID,

        "run_id": "test-run",

        "result": {
            "invoice_id": invoice_id,

            "po_id": "PO-00002",

            "supplier_id": "SUP-007",

            "status": status,

            "invoice_total_cents": 2654073,

            "total_disputed_amount_cents": (
                0 if status == "MATCHED"
                else 2654073
            ),

            "reconciled_at": TIMESTAMP,

            "exceptions": (
                []
                if status == "MATCHED"
                else [
                    {
                        "exception_type": (
                            "MISSING_RECEIPT"
                        ),

                        "message": (
                            "No goods receipt exists."
                        ),
                    }
                ]
            ),
        },
    }

@pytest.fixture
def api_client(monkeypatch):

    client = MagicMock(
        spec=ReconFlowAPIClient
    )

    client.config = DashboardConfig()

    client.base_url = client.config.api_base_url

    client.get_health.return_value = {
        "status": "healthy",

        "service": "ReconFlow",
    }

    client.list_invoices.return_value = (
        make_page([make_invoice()])
    )

    client.list_investigations.return_value = (
        make_page([])
    )

    client.list_invoice_investigations.return_value = (
        make_page([])
    )

    client.get_reconciliation.return_value = (
        make_reconciliation()
    )

    client.get_investigation.return_value = (
        make_failed_investigation()
    )

    client.investigate_invoice.return_value = (
        make_failed_investigation()
    )

    monkeypatch.setattr(
        "dashboard.api_client.ReconFlowAPIClient",

        lambda *args, **kwargs: client,
    )

    return client

def open_investigation_workspace(
    workspace,
):

    app = AppTest.from_file(
        str(DASHBOARD_PATH),

        default_timeout=15,
    )

    app.session_state["active_view"] = (
        "Investigations"
    )

    app.session_state[
        "investigation_workspace"
    ] = workspace

    app.run()

    assert not app.exception

    return app

def open_new_investigation(
    api_client,
    status="EXCEPTION",
):

    api_client.list_invoices.return_value = (
        make_page(
            [make_invoice(status=status)]
        )
    )

    api_client.get_reconciliation.return_value = (
        make_reconciliation(status=status)
    )

    app = open_investigation_workspace(
        "New investigation"
    )

    app.selectbox(
        key="new_investigation_selector_0"
    ).set_value(
        INVOICE_ID
    ).run()

    assert not app.exception

    return app

def get_investigation_submit_button(app):

    buttons = [
        button

        for button in app.button

        if button.key
        and button.key.startswith(
            f"FormSubmitter:investigation_form_{INVOICE_ID}-"
        )
    ]

    assert len(buttons) == 1

    return buttons[0]

def assert_investigation_submission_unavailable(app):

    submit_buttons = [
        button
        for button in app.button
        if button.key
        and button.key.startswith(
            f"FormSubmitter:investigation_form_{INVOICE_ID}-"
        )
    ]

    assert (
        not submit_buttons
        or all(
            button.disabled
            for button in submit_buttons
        )
    )

def make_paginated_investigations(
    total=120,
):

    def get_page(
        *,
        status=None,
        review_status=None,
        limit=50,
        offset=0,
    ):

        items = []

        for index in range(
            offset,
            min(offset + limit, total),
        ):

            investigation = (
                make_failed_investigation()
            )

            investigation["investigation_id"] = (
                f"00000000-0000-4000-8000-{index + 1:012d}"
            )

            items.append(investigation)

        return make_page(
            items,
            total=total,
            limit=limit,
            offset=offset,
        )

    return get_page

def make_paginated_invoice_investigations(
    total=120,
):

    get_page = make_paginated_investigations(
        total=total
    )

    def get_invoice_page(
        invoice_id,
        *,
        limit=50,
        offset=0,
    ):

        page = get_page(
            limit=limit,
            offset=offset,
        )

        for investigation in page["items"]:

            investigation["invoice_id"] = (
                invoice_id
            )

        return page

    return get_invoice_page

def open_reconciliation_navigation_actions(
    status="EXCEPTION",
):

    app = AppTest.from_string(
        f"""
from dashboard.views.reconciliation import (
    render_investigation_actions,
)

stored = {{
    "result_id": "{RESULT_ID}",

    "result": {{
        "invoice_id": "{INVOICE_ID}",
        "status": "{status}",
    }},
}}

render_investigation_actions(stored)
""",

        default_timeout=15,
    )

    app.run()

    assert not app.exception

    return app


def test_empty_investigation_history(
    api_client,
):

    app = open_investigation_workspace(
        "Investigation history"
    )

    assert any(
        "No investigations found" in item.value

        for item in app.info
    )

    api_client.list_investigations.assert_called_once_with(
        status=None,

        review_status=None,

        limit=50,

        offset=0,
    )

    api_client.investigate_invoice.assert_not_called()

def test_investigation_status_filter(
    api_client,
):

    app = open_investigation_workspace(
        "Investigation history"
    )

    app.selectbox(
        key="investigation_status_filter"
    ).set_value(
        "EXECUTION_FAILED"
    ).run()

    assert not app.exception

    api_client.list_investigations.assert_called_with(
        status="EXECUTION_FAILED",

        review_status=None,

        limit=50,

        offset=0,
    )

    api_client.investigate_invoice.assert_not_called()

def test_investigation_review_filter(
    api_client,
):

    app = open_investigation_workspace(
        "Investigation history"
    )

    app.selectbox(
        key="investigation_review_filter"
    ).set_value(
        "PENDING"
    ).run()

    assert not app.exception

    api_client.list_investigations.assert_called_with(
        status=None,

        review_status="PENDING",

        limit=50,

        offset=0,
    )

    api_client.investigate_invoice.assert_not_called()

def test_failed_investigation_details(
    api_client,
):

    api_client.list_investigations.return_value = (
        make_page(
            [make_failed_investigation()]
        )
    )

    app = open_investigation_workspace(
        "Investigation history"
    )

    app.selectbox(
        key=(
            "investigation_history_selector_"
            "All_All_0"
        )
    ).set_value(
        INVESTIGATION_ID
    ).run()

    assert not app.exception

    api_client.get_investigation.assert_called_with(
        INVESTIGATION_ID
    )

    assert any(
        "Investigation execution failed"
        in item.value

        for item in app.error
    )

    api_client.investigate_invoice.assert_not_called()

def test_filter_resets_history_pagination(
    api_client,
):

    app = open_investigation_workspace(
        "Investigation history"
    )

    app.session_state[
        "investigation_history_offset"
    ] = 50

    app.session_state[
        "selected_investigation_id"
    ] = INVESTIGATION_ID

    app.selectbox(
        key="investigation_status_filter"
    ).set_value(
        "COMPLETED"
    ).run()

    assert not app.exception

    assert (
        app.session_state[
            "investigation_history_offset"
        ] == 0
    )

    assert (
        app.session_state[
            "selected_investigation_id"
        ] is None
    )

    api_client.list_investigations.assert_called_with(
        status="COMPLETED",

        review_status=None,

        limit=50,

        offset=0,
    )

def test_invoice_history_without_selection(
    api_client,
):

    app = open_investigation_workspace(
        "Invoice investigations"
    )

    assert any(
        "Select an invoice" in item.value

        for item in app.info
    )

    api_client.list_invoice_investigations.assert_not_called()

    api_client.investigate_invoice.assert_not_called()

def test_selected_invoice_history(
    api_client,
):

    app = open_investigation_workspace(
        "Invoice investigations"
    )

    app.selectbox(
        key="invoice_investigation_selector_0"
    ).set_value(
        INVOICE_ID
    ).run()

    assert not app.exception

    api_client.list_invoice_investigations.assert_called_with(
        INVOICE_ID,

        limit=50,

        offset=0,
    )

    assert any(
        "No investigations found" in item.value

        for item in app.info
    )

    api_client.investigate_invoice.assert_not_called()

def test_invoice_history_metrics(
    api_client,
):

    api_client.list_invoice_investigations.return_value = (
        make_page(
            [make_failed_investigation()]
        )
    )

    app = open_investigation_workspace(
        "Invoice investigations"
    )

    app.selectbox(
        key="invoice_investigation_selector_0"
    ).set_value(
        INVOICE_ID
    ).run()

    assert not app.exception

    metrics = {
        metric.label: metric.value

        for metric in app.metric
    }

    assert metrics["Total investigations"] == "1"

    assert metrics["Completed on page"] == "0"

    assert metrics["Failed on page"] == "1"

    assert metrics["Pending review on page"] == "0"

    api_client.investigate_invoice.assert_not_called()

def test_navigation_to_off_page_invoice(
    api_client,
):

    api_client.get_reconciliation.return_value = (
        make_reconciliation(
            invoice_id=OTHER_INVOICE_ID
        )
    )

    app = AppTest.from_file(
        str(DASHBOARD_PATH),

        default_timeout=15,
    )

    app.session_state["pending_navigation"] = {
        "view": "Investigations",

        "context": {
            "investigation_workspace": (
                "New investigation"
            ),

            "investigation_invoice_id": (
                OTHER_INVOICE_ID
            ),

            "investigation_navigation_invoice_id": (
                OTHER_INVOICE_ID
            ),

            "last_investigation_result": None,
        },
    }

    app.run()

    assert not app.exception

    assert (
        app.session_state["active_view"]
        == "Investigations"
    )

    api_client.get_reconciliation.assert_called_with(
        OTHER_INVOICE_ID
    )

    api_client.list_invoices.assert_not_called()

    api_client.investigate_invoice.assert_not_called()

def test_navigation_to_invoice_history(
    api_client,
):

    app = AppTest.from_file(
        str(DASHBOARD_PATH),

        default_timeout=15,
    )

    app.session_state["pending_navigation"] = {
        "view": "Investigations",

        "context": {
            "investigation_workspace": (
                "Invoice investigations"
            ),

            "invoice_investigation_invoice_id": (
                OTHER_INVOICE_ID
            ),

            "invoice_history_navigation_invoice_id": (
                OTHER_INVOICE_ID
            ),

            "invoice_investigation_history_offset": 0,

            "selected_invoice_investigation_id": None,
        },
    }

    app.run()

    assert not app.exception

    api_client.list_invoice_investigations.assert_called_with(
        OTHER_INVOICE_ID,

        limit=50,

        offset=0,
    )

    api_client.list_invoices.assert_not_called()

    api_client.investigate_invoice.assert_not_called()

def test_completed_investigation_report(
    api_client,
):

    investigation = make_completed_investigation()

    app = open_completed_investigation(
        api_client,
        investigation,
    )

    rendered = collect_rendered_text(app)

    assert (
        investigation["report"]["draft"]["summary"]
        in rendered
    )

    assert (
        "Delivery cannot be verified "
        "using available records."
        in rendered
    )

    assert (
        "Obtain delivery evidence "
        "before approving payment."
        in rendered
    )

    assert (
        "Actual delivery status is unknown."
        in rendered
    )

    api_client.get_investigation.assert_called_with(
        INVESTIGATION_ID
    )

    api_client.investigate_invoice.assert_not_called()

def test_completed_investigation_evidence(
    api_client,
):

    app = open_completed_investigation(
        api_client,

        make_completed_investigation(),
    )

    rendered = collect_rendered_text(app)

    assert "call-001" in rendered

    assert (
        "No goods receipt exists "
        "for purchase order PO-00002."
        in rendered
    )

    api_client.investigate_invoice.assert_not_called()

@pytest.mark.parametrize(
    "review_status,expected_label,element_type",

    [
        ("PENDING", "Pending", "warning"),

        ("APPROVED", "Approved", "success"),

        ("REJECTED", "Rejected", "error"),
    ],
)
def test_current_investigation_review_status(
    api_client,
    review_status,
    expected_label,
    element_type,
):

    investigation = make_completed_investigation(
        review_status=review_status
    )

    app = open_completed_investigation(
        api_client,
        investigation,
    )

    assert (
        investigation["report"]["review_status"]
        == "PENDING"
    )

    assert any(
        str(getattr(element, "value", "")).strip().lower()
        == expected_label.lower()

        for element in app.get(element_type)
    )

    api_client.investigate_invoice.assert_not_called()

def test_unknown_investigation_financial_impact(
    api_client,
):

    investigation = make_completed_investigation(
        disputed_amount_cents=None
    )

    app = open_completed_investigation(
        api_client,
        investigation,
    )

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

    api_client.investigate_invoice.assert_not_called()

def test_investigation_execution_metrics(
    api_client,
):

    app = open_completed_investigation(
        api_client,

        make_completed_investigation(),
    )

    metrics = {
        metric.label.lower(): metric.value

        for metric in app.metric
    }

    assert metrics["tool calls"] == "3"

    assert metrics["total tokens"] == "2000"

    assert metrics["duration"] == "4.25 s"

    api_client.investigate_invoice.assert_not_called()

def test_completed_investigation_missing_report(
    api_client,
):

    investigation = make_completed_investigation()

    investigation["report"] = None

    app = open_completed_investigation(
        api_client,
        investigation,
    )

    assert app.error

    assert any(
        "report" in str(element.value).lower()

        for element in app.error
    )

    api_client.investigate_invoice.assert_not_called()

def test_open_workspace_does_not_execute(
    api_client,
):

    app = open_investigation_workspace(
        "New investigation"
    )

    assert not app.exception

    api_client.get_reconciliation.assert_not_called()

    api_client.investigate_invoice.assert_not_called()

def test_select_invoice_does_not_execute(
    api_client,
):

    app = open_new_investigation(
        api_client
    )

    api_client.get_reconciliation.assert_called_with(
        INVOICE_ID
    )

    assert not get_investigation_submit_button(
        app
    ).disabled

    api_client.investigate_invoice.assert_not_called()

def test_enter_question_does_not_execute(
    api_client,
):

    app = open_new_investigation(
        api_client
    )

    app.text_area[0].set_value(
        "Why is the goods receipt missing?"
    ).run()

    assert not app.exception

    api_client.investigate_invoice.assert_not_called()

def test_explicit_investigation_submission(
    api_client,
):

    investigation = make_completed_investigation()

    api_client.investigate_invoice.return_value = (
        investigation
    )

    api_client.get_investigation.return_value = (
        investigation
    )

    app = open_new_investigation(
        api_client
    )

    question = "Why is the goods receipt missing?"

    app.text_area[0].set_value(question)

    get_investigation_submit_button(
        app
    ).click().run()

    assert not app.exception

    api_client.investigate_invoice.assert_called_once_with(
        INVOICE_ID,

        question=question,
    )

    assert (
        app.session_state[
            "last_investigation_result"
        ]["investigation_id"]
        == INVESTIGATION_ID
    )

    rendered = collect_rendered_text(app)

    assert (
        investigation["report"]["draft"]["summary"]
        in rendered
    )

@pytest.mark.parametrize(
    "question,expected_question",

    [
        ("", None),

        ("   ", None),

        (
            "  Verify delivery status.  ",
            "Verify delivery status.",
        ),
    ],
)
def test_investigation_question_normalization(
    api_client,
    question,
    expected_question,
):

    app = open_new_investigation(
        api_client
    )

    app.text_area[0].set_value(
        question
    )

    get_investigation_submit_button(
        app
    ).click().run()

    assert not app.exception

    api_client.investigate_invoice.assert_called_once_with(
        INVOICE_ID,

        question=expected_question,
    )

def test_reruns_do_not_duplicate_investigation(
    api_client,
):

    investigation = make_completed_investigation()

    api_client.investigate_invoice.return_value = (
        investigation
    )

    api_client.get_investigation.return_value = (
        investigation
    )

    app = open_new_investigation(
        api_client
    )

    get_investigation_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert (
        api_client.investigate_invoice.call_count
        == 1
    )

    for _ in range(3):

        app.run()

        assert not app.exception

        assert (
            api_client.investigate_invoice.call_count
            == 1
        )

    assert (
        app.session_state[
            "last_investigation_result"
        ]["investigation_id"]
        == INVESTIGATION_ID
    )

    api_client.get_investigation.assert_called_with(
        INVESTIGATION_ID
    )

def test_explicit_resubmission_is_allowed(
    api_client,
):

    app = open_new_investigation(
        api_client
    )

    get_investigation_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert (
        api_client.investigate_invoice.call_count
        == 1
    )

    app.run()

    assert not app.exception

    assert (
        api_client.investigate_invoice.call_count
        == 1
    )

    get_investigation_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert (
        api_client.investigate_invoice.call_count
        == 2
    )

def test_matched_invoice_cannot_execute(
    api_client,
):

    app = open_new_investigation(
        api_client,

        status="MATCHED",
    )

    assert not app.exception

    submit_buttons = [
        button

        for button in app.button

        if button.key
        and button.key.startswith(
            f"FormSubmitter:investigation_form_{INVOICE_ID}-"
        )
    ]

    assert (
        not submit_buttons
        or all(
            button.disabled
            for button in submit_buttons
        )
    )

    api_client.investigate_invoice.assert_not_called()

def test_review_required_invoice_is_eligible(
    api_client,
):

    app = open_new_investigation(
        api_client,

        status="REVIEW_REQUIRED",
    )

    submit_button = (
        get_investigation_submit_button(app)
    )

    assert not submit_button.disabled

    api_client.investigate_invoice.assert_not_called()

    submit_button.click().run()

    assert not app.exception

    api_client.investigate_invoice.assert_called_once()

@pytest.mark.parametrize(
    "error",

    [
        APIConnectionError(
            "Connection failed."
        ),

        APIServerError(
            "Server request failed.",
            status_code=500,
        ),
    ],
)
def test_investigation_history_api_failure(
    api_client,
    error,
):

    api_client.list_investigations.side_effect = (
        error
    )

    app = open_investigation_workspace(
        "Investigation history"
    )

    assert not app.exception

    assert app.error

    api_client.list_investigations.assert_called_once()

    api_client.investigate_invoice.assert_not_called()

def test_invoice_investigation_history_api_failure(
    api_client,
):

    api_client.list_invoice_investigations.side_effect = (
        APIConnectionError(
            "Connection failed."
        )
    )

    app = open_investigation_workspace(
        "Invoice investigations"
    )

    app.selectbox(
        key="invoice_investigation_selector_0"
    ).set_value(
        INVOICE_ID
    ).run()

    assert not app.exception

    assert app.error

    api_client.list_invoice_investigations.assert_called_once_with(
        INVOICE_ID,
        limit=50,
        offset=0,
    )

    api_client.investigate_invoice.assert_not_called()

def test_missing_reconciliation_prevents_investigation(
    api_client,
):

    api_client.get_reconciliation.side_effect = (
        APINotFoundError(
            "Reconciliation result not found.",
            status_code=404,
        )
    )

    app = open_new_investigation(
        api_client
    )

    assert not app.exception

    assert app.warning

    assert_investigation_submission_unavailable(
        app
    )

    api_client.investigate_invoice.assert_not_called()

@pytest.mark.parametrize(
    "error",

    [
        APIConnectionError(
            "Connection failed."
        ),

        APIServerError(
            "Server request failed.",
            status_code=500,
        ),
    ],
)
def test_reconciliation_context_api_failure(
    api_client,
    error,
):

    api_client.get_reconciliation.side_effect = (
        error
    )

    app = open_new_investigation(
        api_client
    )

    assert not app.exception

    assert app.error

    assert_investigation_submission_unavailable(
        app
    )

    api_client.investigate_invoice.assert_not_called()

def test_investigation_submission_timeout(
    api_client,
):

    api_client.investigate_invoice.side_effect = (
        APITimeoutError(
            "Investigation request timed out."
        )
    )

    app = open_new_investigation(
        api_client
    )

    get_investigation_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert app.warning

    rendered = collect_rendered_text(app)

    assert (
        "The operation may have been processed"
        in rendered
    )

    assert (
        "Check the latest records before retrying"
        in rendered
    )

    api_client.investigate_invoice.assert_called_once()

    assert (
        app.session_state[
            "last_investigation_result"
        ] is None
    )

    for _ in range(3):

        app.run()

        assert not app.exception

        assert (
            api_client.investigate_invoice.call_count
            == 1
        )

@pytest.mark.parametrize(
    "error",

    [
        APIConnectionError(
            "Connection failed."
        ),

        APIServerError(
            "Server request failed.",
            status_code=500,
        ),
    ],
)
def test_investigation_submission_api_failure(
    api_client,
    error,
):

    api_client.investigate_invoice.side_effect = (
        error
    )

    app = open_new_investigation(
        api_client
    )

    get_investigation_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert app.error

    rendered = collect_rendered_text(app)

    assert (
        "The operation may have been processed"
        in rendered
    )

    assert (
        app.session_state[
            "last_investigation_result"
        ] is None
    )

    api_client.investigate_invoice.assert_called_once()

    app.run()

    assert not app.exception

    api_client.investigate_invoice.assert_called_once()

def test_investigation_submission_validation_failure(
    api_client,
):

    api_client.investigate_invoice.side_effect = (
        APIValidationError(
            "Invalid investigation question.",
            status_code=422,
            field="question",
        )
    )

    app = open_new_investigation(
        api_client
    )

    get_investigation_submit_button(
        app
    ).click().run()

    assert not app.exception

    rendered = collect_rendered_text(app)

    assert (
        "Invalid investigation question."
        in rendered
    )

    assert (
        "The operation may have been processed"
        not in rendered
    )

    assert (
        app.session_state[
            "last_investigation_result"
        ] is None
    )

    api_client.investigate_invoice.assert_called_once()

    app.run()

    api_client.investigate_invoice.assert_called_once()

@pytest.mark.parametrize(
    "error",

    [
        APINotFoundError(
            "Investigation not found.",
            status_code=404,
        ),

        APIConnectionError(
            "Connection failed."
        ),

        APIServerError(
            "Server request failed.",
            status_code=500,
        ),
    ],
)
def test_investigation_report_retrieval_failure(
    api_client,
    error,
):

    investigation = make_completed_investigation()

    api_client.list_investigations.return_value = (
        make_page([investigation])
    )

    api_client.get_investigation.side_effect = (
        error
    )

    app = open_investigation_workspace(
        "Investigation history"
    )

    app.selectbox(
        key="investigation_history_selector_All_All_0"
    ).set_value(
        INVESTIGATION_ID
    ).run()

    assert not app.exception

    if isinstance(error, APINotFoundError):
        assert app.warning
        assert not app.error
    else:
        assert app.error

    api_client.get_investigation.assert_called_once_with(
        INVESTIGATION_ID
    )

    rendered = collect_rendered_text(app)

    assert (
        investigation["report"]["draft"]["summary"]
        not in rendered
    )

    api_client.investigate_invoice.assert_not_called()

def test_invalid_investigation_api_response(
    api_client,
):

    api_client.investigate_invoice.side_effect = (
        APIResponseError(
            "Invalid API response."
        )
    )

    app = open_new_investigation(
        api_client
    )

    get_investigation_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert app.error

    assert (
        app.session_state[
            "last_investigation_result"
        ] is None
    )

    api_client.investigate_invoice.assert_called_once()

    app.run()

    api_client.investigate_invoice.assert_called_once()

def test_failed_resubmission_clears_previous_result(
    api_client,
):

    investigation = make_completed_investigation()

    api_client.investigate_invoice.side_effect = [
        investigation,

        APITimeoutError(
            "Investigation request timed out."
        ),
    ]

    api_client.get_investigation.return_value = (
        investigation
    )

    app = open_new_investigation(
        api_client
    )

    get_investigation_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert (
        app.session_state[
            "last_investigation_result"
        ]["investigation_id"]
        == INVESTIGATION_ID
    )

    summary = (
        investigation["report"]["draft"]["summary"]
    )

    assert summary in collect_rendered_text(app)

    get_investigation_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert (
        app.session_state[
            "last_investigation_result"
        ] is None
    )

    assert summary not in collect_rendered_text(app)

    assert app.warning

    assert (
        api_client.investigate_invoice.call_count
        == 2
    )

    app.run()

    assert not app.exception

    assert (
        api_client.investigate_invoice.call_count
        == 2
    )

def test_investigation_server_error_is_sanitized(
    api_client,
):

    internal_message = (
        "sqlite3.OperationalError: "
        "internal database failure"
    )

    api_client.investigate_invoice.side_effect = (
        APIServerError(
            internal_message,
            status_code=500,
        )
    )

    app = open_new_investigation(
        api_client
    )

    get_investigation_submit_button(
        app
    ).click().run()

    assert not app.exception

    assert app.error

    rendered = collect_rendered_text(app)

    assert internal_message not in rendered

    assert "sqlite3.OperationalError" not in rendered

    api_client.investigate_invoice.assert_called_once()

def test_investigation_history_next_page(
    api_client,
):

    api_client.list_investigations.side_effect = (
        make_paginated_investigations()
    )

    app = open_investigation_workspace(
        "Investigation history"
    )

    app.button(
        key="investigation_history_next"
    ).click().run()

    assert not app.exception

    assert (
        app.session_state[
            "investigation_history_offset"
        ] == 50
    )

    api_client.list_investigations.assert_called_with(
        status=None,
        review_status=None,
        limit=50,
        offset=50,
    )

    api_client.investigate_invoice.assert_not_called()

def test_investigation_history_previous_page(
    api_client,
):

    api_client.list_investigations.side_effect = (
        make_paginated_investigations()
    )

    app = open_investigation_workspace(
        "Investigation history"
    )

    app.button(
        key="investigation_history_next"
    ).click().run()

    app.button(
        key="investigation_history_previous"
    ).click().run()

    assert not app.exception

    assert (
        app.session_state[
            "investigation_history_offset"
        ] == 0
    )

    api_client.list_investigations.assert_called_with(
        status=None,
        review_status=None,
        limit=50,
        offset=0,
    )

    api_client.investigate_invoice.assert_not_called()

def test_investigation_history_first_page_boundary(
    api_client,
):

    api_client.list_investigations.side_effect = (
        make_paginated_investigations()
    )

    app = open_investigation_workspace(
        "Investigation history"
    )

    assert app.button(
        key="investigation_history_previous"
    ).disabled

    assert not app.button(
        key="investigation_history_next"
    ).disabled

    api_client.investigate_invoice.assert_not_called()

def test_investigation_history_last_page_boundary(
    api_client,
):

    api_client.list_investigations.side_effect = (
        make_paginated_investigations()
    )

    app = open_investigation_workspace(
        "Investigation history"
    )

    for _ in range(2):

        app.button(
            key="investigation_history_next"
        ).click().run()

        assert not app.exception

    assert (
        app.session_state[
            "investigation_history_offset"
        ] == 100
    )

    assert app.button(
        key="investigation_history_next"
    ).disabled

    assert not app.button(
        key="investigation_history_previous"
    ).disabled

    api_client.list_investigations.assert_called_with(
        status=None,
        review_status=None,
        limit=50,
        offset=100,
    )

    api_client.investigate_invoice.assert_not_called()

def test_history_filter_resets_actual_pagination(
    api_client,
):

    api_client.list_investigations.side_effect = (
        make_paginated_investigations()
    )

    app = open_investigation_workspace(
        "Investigation history"
    )

    app.button(
        key="investigation_history_next"
    ).click().run()

    assert (
        app.session_state[
            "investigation_history_offset"
        ] == 50
    )

    app.selectbox(
        key="investigation_status_filter"
    ).set_value(
        "EXECUTION_FAILED"
    ).run()

    assert not app.exception

    assert (
        app.session_state[
            "investigation_history_offset"
        ] == 0
    )

    api_client.list_investigations.assert_called_with(
        status="EXECUTION_FAILED",
        review_status=None,
        limit=50,
        offset=0,
    )

    api_client.investigate_invoice.assert_not_called()

def test_invoice_investigation_history_pagination(
    api_client,
):

    api_client.list_invoice_investigations.side_effect = (
        make_paginated_invoice_investigations()
    )

    app = open_investigation_workspace(
        "Invoice investigations"
    )

    app.selectbox(
        key="invoice_investigation_selector_0"
    ).set_value(
        INVOICE_ID
    ).run()

    app.button(
        key="invoice_investigation_history_next"
    ).click().run()

    assert not app.exception

    assert (
        app.session_state[
            "invoice_investigation_history_offset"
        ] == 50
    )

    api_client.list_invoice_investigations.assert_called_with(
        INVOICE_ID,
        limit=50,
        offset=50,
    )

    api_client.investigate_invoice.assert_not_called()

def test_invoice_change_resets_history_pagination(
    api_client,
):

    api_client.list_invoices.return_value = (
        make_page(
            [
                make_invoice(
                    invoice_id=INVOICE_ID
                ),

                make_invoice(
                    invoice_id=OTHER_INVOICE_ID
                ),
            ]
        )
    )

    api_client.list_invoice_investigations.side_effect = (
        make_paginated_invoice_investigations()
    )

    app = open_investigation_workspace(
        "Invoice investigations"
    )

    app.selectbox(
        key="invoice_investigation_selector_0"
    ).set_value(
        INVOICE_ID
    ).run()

    app.button(
        key="invoice_investigation_history_next"
    ).click().run()

    assert (
        app.session_state[
            "invoice_investigation_history_offset"
        ] == 50
    )

    app.selectbox(
        key="invoice_investigation_selector_0"
    ).set_value(
        OTHER_INVOICE_ID
    ).run()

    assert not app.exception

    assert (
        app.session_state[
            "invoice_investigation_history_offset"
        ] == 0
    )

    assert (
        app.session_state[
            "selected_invoice_investigation_id"
        ] is None
    )

    api_client.list_invoice_investigations.assert_called_with(
        OTHER_INVOICE_ID,
        limit=50,
        offset=0,
    )

    api_client.investigate_invoice.assert_not_called()

def test_clear_investigation_navigation_context(
    api_client,
):

    api_client.get_reconciliation.return_value = (
        make_reconciliation(
            invoice_id=OTHER_INVOICE_ID
        )
    )

    app = AppTest.from_file(
        str(DASHBOARD_PATH),
        default_timeout=15,
    )

    app.session_state["pending_navigation"] = {
        "view": "Investigations",

        "context": {
            "investigation_workspace": (
                "New investigation"
            ),

            "investigation_invoice_id": (
                OTHER_INVOICE_ID
            ),

            "investigation_navigation_invoice_id": (
                OTHER_INVOICE_ID
            ),

            "last_investigation_result": None,
        },
    }

    app.run()

    assert not app.exception

    api_client.list_invoices.assert_not_called()

    app.button(
        key="clear_investigation_navigation_invoice_id"
    ).click().run()

    assert not app.exception

    assert (
        app.session_state[
            "investigation_navigation_invoice_id"
        ] is None
    )

    assert (
        app.session_state[
            "investigation_invoice_id"
        ] is None
    )

    api_client.list_invoices.assert_called()

    api_client.investigate_invoice.assert_not_called()

def test_clear_invoice_history_navigation_context(
    api_client,
):

    app = AppTest.from_file(
        str(DASHBOARD_PATH),
        default_timeout=15,
    )

    app.session_state["pending_navigation"] = {
        "view": "Investigations",

        "context": {
            "investigation_workspace": (
                "Invoice investigations"
            ),

            "invoice_investigation_invoice_id": (
                OTHER_INVOICE_ID
            ),

            "invoice_history_navigation_invoice_id": (
                OTHER_INVOICE_ID
            ),

            "invoice_investigation_history_offset": 0,

            "selected_invoice_investigation_id": None,
        },
    }

    app.run()

    assert not app.exception

    api_client.list_invoices.assert_not_called()

    app.button(
        key="clear_invoice_history_navigation_invoice_id"
    ).click().run()

    assert not app.exception

    assert (
        app.session_state[
            "invoice_history_navigation_invoice_id"
        ] is None
    )

    assert (
        app.session_state[
            "invoice_investigation_invoice_id"
        ] is None
    )

    assert (
        app.session_state[
            "invoice_investigation_history_offset"
        ] == 0
    )

    api_client.list_invoices.assert_called()

    api_client.investigate_invoice.assert_not_called()

def test_reconciliation_investigate_button():

    app = open_reconciliation_navigation_actions()

    app.button(
        key=f"investigate_{RESULT_ID}"
    ).click().run()

    assert not app.exception

    navigation = app.session_state[
        "pending_navigation"
    ]

    assert navigation["view"] == "Investigations"

    context = navigation["context"]

    assert (
        context["investigation_workspace"]
        == "New investigation"
    )

    assert (
        context["investigation_invoice_id"]
        == INVOICE_ID
    )

    assert (
        context["investigation_navigation_invoice_id"]
        == INVOICE_ID
    )

    assert context["last_investigation_result"] is None

def test_reconciliation_investigation_history_button():

    app = open_reconciliation_navigation_actions()

    app.button(
        key=f"investigation_history_{RESULT_ID}"
    ).click().run()

    assert not app.exception

    navigation = app.session_state[
        "pending_navigation"
    ]

    assert navigation["view"] == "Investigations"

    context = navigation["context"]

    assert (
        context["investigation_workspace"]
        == "Invoice investigations"
    )

    assert (
        context["invoice_investigation_invoice_id"]
        == INVOICE_ID
    )

    assert (
        context["invoice_history_navigation_invoice_id"]
        == INVOICE_ID
    )

    assert (
        context["invoice_investigation_history_offset"]
        == 0
    )

    assert (
        context["selected_invoice_investigation_id"]
        is None
    )

@pytest.mark.parametrize(
    "status,expected_disabled",

    [
        ("MATCHED", True),

        ("EXCEPTION", False),

        ("REVIEW_REQUIRED", False),
    ],
)
def test_reconciliation_investigate_button_eligibility(
    status,
    expected_disabled,
):

    app = open_reconciliation_navigation_actions(
        status=status
    )

    investigate_button = app.button(
        key=f"investigate_{RESULT_ID}"
    )

    history_button = app.button(
        key=f"investigation_history_{RESULT_ID}"
    )

    assert (
        investigate_button.disabled
        == expected_disabled
    )

    assert not history_button.disabled


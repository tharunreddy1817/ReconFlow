from unittest.mock import patch

from dashboard.components import investigation_report


def make_investigation(
    status="COMPLETED",
    report=None,
    execution=None,
):

    return {
        "investigation_id": "INVESTIGATION-001",
        "invoice_id": "INV-00002",
        "reconciliation_result_id": "RESULT-001",
        "status": status,
        "review_status": (
            "PENDING"
            if status == "COMPLETED"
            else None
        ),
        "report": report,
        "execution_summary": execution,
        "error_message": (
            None
            if status == "COMPLETED"
            else "Investigation execution failed."
        ),
        "created_at": "2026-12-26T12:00:00+00:00",
        "completed_at": "2026-12-26T12:00:10+00:00",
    }


def make_report():

    return {
        "invoice_id": "INV-00002",
        "reconciliation_result_id": "RESULT-001",
        "reconciliation_status": "EXCEPTION",
        "invoice_total_cents": 2654073,
        "total_disputed_amount_cents": None,
        "review_status": "PENDING",
        "requires_human_approval": True,
        "draft": {
            "summary": "Investigation completed.",
            "findings": [],
            "recommendations": [],
            "uncertainties": [],
        },
    }

def test_completed_investigation_renders_report():

    report = make_report()

    investigation = make_investigation(
        report=report,
    )

    with (
        patch.object(
            investigation_report,
            "render_investigation_metadata",
        ),
        patch.object(
            investigation_report,
            "render_investigation_financials",
        ) as financials,
        patch.object(
            investigation_report,
            "render_investigation_findings",
        ) as findings,
        patch.object(
            investigation_report,
            "render_resolution_recommendations",
        ) as recommendations,
        patch.object(
            investigation_report,
            "render_investigation_uncertainties",
        ) as uncertainties,
        patch.object(
            investigation_report,
            "render_execution_summary",
        ) as execution,
        patch.object(
            investigation_report,
            "st",
        ),
    ):

        investigation_report.render_investigation_report(
            investigation
        )

        financials.assert_called_once_with(report)

        findings.assert_called_once_with([])

        recommendations.assert_called_once_with([])

        uncertainties.assert_called_once_with([])

        execution.assert_called_once_with(None)

def test_failed_investigation_does_not_render_report():

    investigation = make_investigation(
        status="EXECUTION_FAILED",
    )

    with (
        patch.object(
            investigation_report,
            "render_investigation_metadata",
        ),
        patch.object(
            investigation_report,
            "render_investigation_financials",
        ) as financials,
        patch.object(
            investigation_report,
            "render_execution_summary",
        ) as execution,
        patch.object(
            investigation_report,
            "st",
        ) as streamlit,
    ):

        investigation_report.render_investigation_report(
            investigation
        )

        financials.assert_not_called()

        streamlit.error.assert_called_once_with(
            "Investigation execution failed."
        )

        execution.assert_called_once_with(None)

def test_completed_investigation_without_report():

    investigation = make_investigation()

    with (
        patch.object(
            investigation_report,
            "render_investigation_metadata",
        ),
        patch.object(
            investigation_report,
            "render_execution_summary",
        ),
        patch.object(
            investigation_report,
            "st",
        ) as streamlit,
    ):

        investigation_report.render_investigation_report(
            investigation
        )

        streamlit.error.assert_called_once_with(
            "The completed investigation "
            "does not contain a report."
        )

def test_metadata_uses_current_review_status():

    investigation = make_investigation(
        report=make_report(),
    )

    investigation["review_status"] = "APPROVED"

    with (
        patch.object(
            investigation_report,
            "st",
        ) as streamlit,
        patch.object(
            investigation_report,
            "render_status",
        ) as render_status,
    ):

        streamlit.columns.return_value = (
            streamlit.container(),
            streamlit.container(),
        )

        investigation_report.render_investigation_metadata(
            investigation
        )

        statuses = [
            call.args[0]
            for call in render_status.call_args_list
        ]

        assert statuses == [
            "COMPLETED",
            "APPROVED",
        ]

def test_unknown_financial_impact_is_preserved():

    report = make_report()

    with (
        patch.object(
            investigation_report,
            "render_metrics",
        ) as metrics,
        patch.object(
            investigation_report,
            "st",
        ) as streamlit,
    ):

        investigation_report.render_investigation_financials(
            report
        )

        rendered_metrics = metrics.call_args.args[0]

        disputed_metric = next(
            metric
            for metric in rendered_metrics
            if metric.label == "Disputed amount"
        )

        assert disputed_metric.value == "Unknown"

        streamlit.warning.assert_called_once()


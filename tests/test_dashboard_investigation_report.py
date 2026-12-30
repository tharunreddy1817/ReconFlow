from unittest.mock import patch

from dashboard.components import investigation_report

from contextlib import nullcontext
from unittest.mock import MagicMock

import pytest

from dashboard.components import evidence
from dashboard.exceptions import DashboardAPIError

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

def test_empty_evidence_references():

    with patch.object(evidence, "st") as streamlit:

        evidence.render_evidence_references([])

        streamlit.caption.assert_called_once_with(
            "No evidence references available."
        )

        streamlit.container.assert_not_called()


def test_populated_evidence_references():

    references = [
        {
            "call_id": "CALL-001",
            "description": "Purchase order evidence",
        },
        {
            "call_id": "CALL-002",
            "description": "Invoice evidence",
        },
    ]

    with patch.object(evidence, "st") as streamlit:

        streamlit.container.return_value = nullcontext()

        evidence.render_evidence_references(references)

        assert streamlit.container.call_count == 2

        streamlit.text.assert_any_call(
            "Tool call ID: CALL-001"
        )

        streamlit.text.assert_any_call(
            "Tool call ID: CALL-002"
        )

        streamlit.text.assert_any_call(
            "Purchase order evidence"
        )

        streamlit.text.assert_any_call(
            "Invoice evidence"
        )

@pytest.mark.parametrize(
    "renderer,message",
    [
        (
            investigation_report.render_investigation_findings,
            "No investigation findings available.",
        ),
        (
            investigation_report.render_resolution_recommendations,
            "No resolution recommendations available.",
        ),
    ],
)
def test_empty_report_sections(renderer, message):

    with patch.object(
        investigation_report,
        "st",
    ) as streamlit:

        renderer([])

        streamlit.info.assert_called_once_with(message)

        streamlit.expander.assert_not_called()

@pytest.mark.parametrize(
    "causes",
    [
        [],
        ["Supplier pricing error", "Outdated purchase order"],
    ],
)
def test_possible_causes_are_not_confirmed_facts(causes):

    references = [
        {
            "call_id": "CALL-001",
            "description": "Price discrepancy evidence",
        },
    ]

    finding = {
        "exception_type": "PRICE_MISMATCH",
        "exception_index": 0,
        "explanation": "Invoice price differs from PO price.",
        "possible_causes": causes,
        "evidence": references,
    }

    with (
        patch.object(
            investigation_report,
            "st",
        ) as streamlit,
        patch.object(
            investigation_report,
            "render_evidence_references",
        ) as renderer,
    ):

        streamlit.expander.return_value = nullcontext()

        investigation_report.render_investigation_findings(
            [finding]
        )

        streamlit.text.assert_any_call(
            finding["explanation"]
        )

        renderer.assert_called_once_with(references)

        captions = [
            call.args[0]
            for call in streamlit.caption.call_args_list
        ]

        disclaimer = (
            "Possible causes are hypotheses, "
            "not confirmed facts."
        )

        assert (disclaimer in captions) == bool(causes)

def test_recommendation_requires_human_approval():

    references = [
        {
            "call_id": "CALL-001",
            "description": "Invoice discrepancy",
        },
    ]

    recommendation = {
        "action": "REQUEST_CORRECTED_INVOICE",
        "exception_index": 0,
        "rationale": "Invoice price exceeds agreed price.",
        "evidence": references,
    }

    with (
        patch.object(
            investigation_report,
            "st",
        ) as streamlit,
        patch.object(
            investigation_report,
            "render_evidence_references",
        ) as renderer,
    ):

        streamlit.expander.return_value = nullcontext()

        investigation_report.render_resolution_recommendations(
            [recommendation]
        )

        streamlit.warning.assert_called_once_with(
            "Human approval is required "
            "before taking this action."
        )

        streamlit.text.assert_any_call(
            recommendation["rationale"]
        )

        renderer.assert_called_once_with(references)

def test_empty_investigation_uncertainties():

    with patch.object(
        investigation_report,
        "st",
    ) as streamlit:

        investigation_report.render_investigation_uncertainties(
            []
        )

        streamlit.caption.assert_called_once_with(
            "No additional uncertainties "
            "were reported by the agent."
        )

        streamlit.warning.assert_not_called()


def test_multiple_investigation_uncertainties():

    uncertainties = [
        "Receipt information is incomplete.",
        "Supplier intent cannot be determined.",
    ]

    with patch.object(
        investigation_report,
        "st",
    ) as streamlit:

        investigation_report.render_investigation_uncertainties(
            uncertainties
        )

        assert streamlit.warning.call_count == 2

        for uncertainty in uncertainties:

            streamlit.warning.assert_any_call(
                uncertainty
            )


def test_unavailable_execution_statistics():

    with (
        patch.object(
            investigation_report,
            "st",
        ) as streamlit,
        patch.object(
            investigation_report,
            "render_metrics",
        ) as metrics,
    ):

        investigation_report.render_execution_summary(None)

        streamlit.info.assert_called_once_with(
            "Execution statistics are unavailable."
        )

        metrics.assert_not_called()

def test_freshness_api_failure():

    client = MagicMock()
    client.get_reconciliation.side_effect = DashboardAPIError(
        "Reconciliation unavailable."
    )

    with patch.object(investigation_report, "st") as streamlit:

        investigation_report.render_investigation_freshness(
            client,
            make_investigation(),
        )

        streamlit.warning.assert_called_once_with(
            "Evidence freshness could not be verified."
        )
        streamlit.success.assert_not_called()


@pytest.mark.parametrize(
    "field",
    ["invoice_id", "reconciliation_result_id"],
)
def test_freshness_missing_identifier(field):

    client = MagicMock()
    investigation = make_investigation()
    investigation.pop(field)

    with patch.object(investigation_report, "st") as streamlit:

        investigation_report.render_investigation_freshness(
            client,
            investigation,
        )

        client.get_reconciliation.assert_not_called()
        streamlit.warning.assert_called_once_with(
            "Evidence freshness could not be verified."
        )
        streamlit.success.assert_not_called()


@pytest.mark.parametrize(
    "status",
    ["EXECUTION_FAILED", "EVIDENCE_UNAVAILABLE"],
)
def test_freshness_skips_incomplete_investigation(status):

    client = MagicMock()

    with patch.object(investigation_report, "st") as streamlit:

        investigation_report.render_investigation_freshness(
            client,
            make_investigation(status=status),
        )

        client.get_reconciliation.assert_not_called()
        streamlit.warning.assert_not_called()
        streamlit.success.assert_not_called()

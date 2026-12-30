from typing import Any

import streamlit as st

from dashboard.components.evidence import (
    render_evidence_references,
)

from dashboard.components.metrics import (
    Metric,
    render_metrics,
)

from dashboard.components.status import (
    render_status,
)

from dashboard.formatters import (
    format_currency,
    format_status,
    format_timestamp,
    format_duration,
)

from dashboard.api_client import ReconFlowAPIClient
from dashboard.exceptions import DashboardAPIError

def render_investigation_metadata(
    investigation: dict[str, Any],
) -> None:

    st.subheader("Investigation details")

    left, right = st.columns(2)

    with left:

        st.caption("Investigation status")

        render_status(
            investigation["status"]
        )

    with right:

        st.caption("Human review status")

        review_status = investigation.get(
            "review_status"
        )

        if review_status is None:

            st.info("Not applicable")

        else:

            render_status(review_status)

    st.text(
        "Investigation ID: "
        f"{investigation['investigation_id']}"
    )

    st.text(
        f"Invoice ID: {investigation['invoice_id']}"
    )

    st.text(
        "Reconciliation result ID: "
        f"{investigation.get('reconciliation_result_id') or '—'}"
    )

    st.text(
        "Created: "
        f"{format_timestamp(investigation['created_at'])}"
    )

    st.text(
        "Completed: "
        f"{format_timestamp(investigation['completed_at'])}"
    )

def render_investigation_financials(
    report: dict[str, Any],
) -> None:

    st.subheader("Financial context")

    render_metrics([
        Metric(
            "Invoice total",
            format_currency(
                report["invoice_total_cents"]
            ),
        ),
        Metric(
            "Disputed amount",
            format_currency(
                report["total_disputed_amount_cents"]
            ),
        ),
        Metric(
            "Reconciliation status",
            format_status(
                report["reconciliation_status"]
            ),
        ),
    ], columns=3)

    if report["total_disputed_amount_cents"] is None:

        st.warning(
            "The complete financial impact "
            "could not be determined."
        )

    st.caption(
        "Financial values originate from the "
        "reconciliation engine, not AI estimates."
    )

def render_investigation_findings(
    findings: list[dict[str, Any]],
) -> None:

    st.subheader("Investigation findings")

    if not findings:

        st.info("No investigation findings available.")

        return

    for index, finding in enumerate(
        findings,
        start=1,
    ):

        exception_type = format_status(
            finding["exception_type"]
        )

        exception_number = (
            finding["exception_index"] + 1
        )

        with st.expander(
            f"Finding {index}: {exception_type}",
            expanded=True,
        ):

            st.caption(
                f"Reconciliation exception "
                f"#{exception_number}"
            )

            st.write("**Explanation**")

            st.text(
                finding["explanation"]
            )

            possible_causes = finding.get(
                "possible_causes",
                [],
            )

            if possible_causes:

                st.write("**Possible causes**")

                for cause in possible_causes:

                    st.text(f"• {cause}")

                st.caption(
                    "Possible causes are hypotheses, "
                    "not confirmed facts."
                )

            st.write("**Supporting evidence**")

            render_evidence_references(
                finding["evidence"]
            )

def render_resolution_recommendations(
    recommendations: list[dict[str, Any]],
) -> None:

    st.subheader("Recommended resolutions")

    if not recommendations:

        st.info(
            "No resolution recommendations available."
        )

        return

    for index, recommendation in enumerate(
        recommendations,
        start=1,
    ):

        action = format_status(
            recommendation["action"]
        )

        exception_number = (
            recommendation["exception_index"] + 1
        )

        with st.expander(
            f"{index}. {action}",
            expanded=True,
        ):

            st.caption(
                f"Reconciliation exception "
                f"#{exception_number}"
            )

            st.write("**Rationale**")

            st.text(
                recommendation["rationale"]
            )

            st.warning(
                "Human approval is required "
                "before taking this action."
            )

            st.write("**Supporting evidence**")

            render_evidence_references(
                recommendation["evidence"]
            )

def render_investigation_uncertainties(
    uncertainties: list[str],
) -> None:

    st.subheader("Uncertainties and limitations")

    if not uncertainties:

        st.caption(
            "No additional uncertainties "
            "were reported by the agent."
        )

        return

    for uncertainty in uncertainties:

        st.warning(uncertainty)

def render_execution_summary(
    execution: dict[str, Any] | None,
) -> None:

    st.subheader("Agent execution statistics")

    if execution is None:

        st.info(
            "Execution statistics are unavailable."
        )

        return

    render_metrics([
        Metric(
            "Tool calls",
            execution["total_tool_calls"],
        ),
        Metric(
            "Total tokens",
            execution["total_tokens"],
        ),
        Metric(
            "Duration",
            format_duration(
                execution.get("duration_seconds")
            ),
        ),
    ], columns=3)

    with st.expander("Token usage details"):

        render_metrics([
            Metric(
                "Input tokens",
                execution["total_input_tokens"],
            ),
            Metric(
                "Output tokens",
                execution["total_output_tokens"],
            ),
        ], columns=2)

def render_investigation_freshness(
    client: ReconFlowAPIClient,
    investigation: dict[str, Any],
) -> None:

    if investigation.get("status") != "COMPLETED":
        return

    stored_id = investigation.get("reconciliation_result_id")
    invoice_id = investigation.get("invoice_id")

    if not stored_id or not invoice_id:
        st.warning("Evidence freshness could not be verified.")
        return

    try:
        latest = client.get_reconciliation(invoice_id)
    except DashboardAPIError:
        st.warning("Evidence freshness could not be verified.")
        return

    latest_id = latest.get("result_id")

    if not latest_id:
        st.warning("Evidence freshness could not be verified.")

    elif stored_id == latest_id:
        st.success("Evidence matches the latest reconciliation result.")

    else:
        st.warning(
            "Historical evidence: a newer reconciliation "
            "result exists. Investigation findings may be outdated."
        )

def render_investigation_report(
    investigation: dict[str, Any],
) -> None:

    render_investigation_metadata(
        investigation
    )

    st.divider()

    status = investigation["status"]

    report = investigation.get("report")

    if status != "COMPLETED":

        st.error(
            investigation.get("error_message")
            or "Investigation did not complete successfully."
        )

    elif not isinstance(report, dict) or not report:

        st.error(
            "The completed investigation "
            "does not contain a report."
        )

    else:

        render_investigation_financials(report)

        draft = report["draft"]

        st.divider()

        st.subheader("Investigation summary")

        st.text(draft["summary"])

        st.divider()

        render_investigation_findings(
            draft["findings"]
        )

        st.divider()

        render_resolution_recommendations(
            draft["recommendations"]
        )

        st.divider()

        render_investigation_uncertainties(
            draft["uncertainties"]
        )

        st.info(
            "AI recommendations are advisory. "
            "ReconFlow does not automatically "
            "approve or execute payments."
        )

    st.divider()

    render_execution_summary(
        investigation.get("execution_summary")
    )
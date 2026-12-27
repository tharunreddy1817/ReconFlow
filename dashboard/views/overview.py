from typing import Any

import pandas as pd
import streamlit as st

from dashboard.api_client import ReconFlowAPIClient

from dashboard.exceptions import DashboardAPIError

from dashboard.components.metrics import (
    Metric,
    render_metrics,
)

from dashboard.components.status import (
    render_api_error,
)

from dashboard.formatters import (
    format_currency,
    format_status,
    format_timestamp,
)

def calculate_reconciliation_coverage(
    total: int,
    reconciled: int,
) -> float | None:

    if total == 0:
        return None

    return reconciled / total * 100

def render_invoice_metrics(
    summary: dict[str, Any],
) -> None:

    st.subheader("Invoice overview")

    render_metrics([
        Metric(
            "Total invoices",
            summary["total_invoices"],
        ),
        Metric(
            "Matched invoices",
            summary["matched_invoices"],
        ),
        Metric(
            "Exception invoices",
            summary["exception_invoices"],
        ),
        Metric(
            "Review required",
            summary["review_required_invoices"],
        ),
    ], columns=4)

    coverage = calculate_reconciliation_coverage(
        summary["total_invoices"],
        summary["reconciled_invoices"],
    )

    render_metrics([
        Metric(
            "Reconciled invoices",
            summary["reconciled_invoices"],
        ),
        Metric(
            "Unreconciled invoices",
            summary["unreconciled_invoices"],
        ),
        Metric(
            "Reconciliation coverage",
            (
                f"{coverage:.2f}%"
                if coverage is not None
                else "—"
            ),
        ),
        Metric(
            "Detected exceptions",
            summary["total_exceptions"],
        ),
    ], columns=4)

def render_financial_metrics(
    summary: dict[str, Any],
) -> None:

    st.subheader("Financial overview")

    render_metrics([
        Metric(
            "Total invoice value",
            format_currency(
                summary["total_invoice_amount_cents"]
            ),
        ),
        Metric(
            "Known disputed amount",
            format_currency(
                summary["known_disputed_amount_cents"]
            ),
        ),
        Metric(
            "Unknown financial impact",
            summary["unknown_disputed_amount_invoices"],
            help="Invoices whose complete disputed "
                 "amount could not be determined.",
        ),
    ], columns=3)

    unknown = summary[
        "unknown_disputed_amount_invoices"
    ]

    if unknown > 0:

        st.warning(
            f"{unknown:,} invoice(s) have unknown "
            "financial impact. The known disputed "
            "amount may not represent the complete "
            "financial exposure."
        )

def render_status_distribution(
    summary: dict[str, Any],
) -> None:

    st.subheader("Reconciliation status")

    if summary["total_invoices"] == 0:

        st.info("No invoices available.")

        return

    distribution = pd.DataFrame({
        "Status": [
            "Matched",
            "Exception",
            "Review required",
            "Unreconciled",
        ],
        "Invoices": [
            summary["matched_invoices"],
            summary["exception_invoices"],
            summary["review_required_invoices"],
            summary["unreconciled_invoices"],
        ],
    })

    st.bar_chart(
        distribution,
        x="Status",
        y="Invoices",
    )

def render_exception_distribution(
    summary: dict[str, Any],
) -> None:

    st.subheader("Exception distribution")

    counts = summary["exception_counts"]

    if not counts or not any(counts.values()):

        st.info("No exceptions detected.")

        return

    distribution = pd.DataFrame([
        {
            "Exception": format_status(
                exception_type
            ),
            "Count": count,
        }
        for exception_type, count in counts.items()
    ])

    distribution = distribution.sort_values(
        "Count",
        ascending=False,
    )

    st.bar_chart(
        distribution,
        x="Exception",
        y="Count",
        horizontal=True,
    )

    st.caption(
        f"{summary['total_exceptions']:,} "
        "exceptions across the latest "
        "reconciliation results."
    )

def render_reconciliation_charts(
    summary: dict[str, Any],
) -> None:

    left, right = st.columns(2)

    with left:

        render_status_distribution(summary)

    with right:

        render_exception_distribution(summary)

def render_operational_metrics(
    client: ReconFlowAPIClient,
) -> None:

    st.subheader("Operational overview")

    metrics = []

    try:

        investigations = client.list_investigations(
            limit=1,
        )

        metrics.append(
            Metric(
                "AI investigations",
                investigations["total"],
            )
        )

    except DashboardAPIError:

        metrics.append(
            Metric("AI investigations", "Unavailable")
        )

    try:

        pending = client.list_investigations(
            review_status="PENDING",
            limit=1,
        )

        metrics.append(
            Metric(
                "Pending investigation reviews",
                pending["total"],
            )
        )

    except DashboardAPIError:

        metrics.append(
            Metric(
                "Pending investigation reviews",
                "Unavailable",
            )
        )

    try:

        ingestions = client.list_ingestions(
            limit=1,
        )

        metrics.append(
            Metric(
                "Document ingestion attempts",
                ingestions["total"],
            )
        )

    except DashboardAPIError:

        metrics.append(
            Metric(
                "Document ingestion attempts",
                "Unavailable",
            )
        )

    try:

        failed = client.list_ingestions(
            status="FAILED",
            limit=1,
        )

        metrics.append(
            Metric(
                "Failed ingestion attempts",
                failed["total"],
            )
        )

    except DashboardAPIError:

        metrics.append(
            Metric(
                "Failed ingestion attempts",
                "Unavailable",
            )
        )

    render_metrics(metrics, columns=4)

def render_recent_activity(
    client: ReconFlowAPIClient,
) -> None:

    st.subheader("Recent reconciliation activity")

    try:

        response = client.list_reconciliation_runs(
            limit=5,
            offset=0,
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return

    runs = response["items"]

    if not runs:

        st.info("No reconciliation runs available.")

        return

    rows = []

    for run in runs:

        rows.append({
            "Run ID": run["run_id"],
            "Type": format_status(
                run["run_type"]
            ),
            "Status": format_status(
                run["status"]
            ),
            "Total invoices": run[
                "total_invoices"
            ],
            "Successful": run[
                "successful_invoices"
            ],
            "Failed": run[
                "failed_invoices"
            ],
            "Started": format_timestamp(
                run.get("started_at")
            ),
        })

    st.dataframe(
        pd.DataFrame(rows),
        hide_index=True,
        width="stretch",
    )

def render(
    client: ReconFlowAPIClient,
) -> None:

    st.title("Overview")

    st.caption(
        "Monitor invoice reconciliation, "
        "financial discrepancies and "
        "accounts payable operations."
    )

    st.button(
        "Refresh overview",
        key="refresh_overview",
    )

    try:

        summary = client.get_reconciliation_summary()

    except DashboardAPIError as error:

        render_api_error(error)

        return

    render_invoice_metrics(summary)

    st.divider()

    render_financial_metrics(summary)

    st.divider()

    render_reconciliation_charts(summary)

    st.divider()

    render_operational_metrics(client)

    st.divider()

    render_recent_activity(client)


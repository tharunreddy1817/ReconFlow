from typing import Any

import streamlit as st

from dashboard.api_client import ReconFlowAPIClient

from dashboard.config import (
    INVESTIGABLE_RECONCILIATION_STATUSES,
    INVESTIGATION_STATUSES,
    INVESTIGATION_REVIEW_STATUSES,
    MAX_INVESTIGATION_QUESTION_LENGTH,
)

from dashboard.exceptions import (
    DashboardAPIError,
    APINotFoundError,
)

from dashboard.components.review import (
    is_review_eligible,
    is_reviewed_investigation,
)

from dashboard.navigation import (
    navigate_to_human_review,
)

from dashboard.components.status import (
    render_status,
    render_api_error,
)

from dashboard.components.metrics import (
    Metric,
    render_metrics,
)

from dashboard.components.pagination import (
    render_pagination,
)

from dashboard.components.investigation_report import (
    render_investigation_report,
)

from dashboard.formatters import (
    format_currency,
    format_status,
    format_timestamp,
)

def render_investigation_invoice_selector(
    client: ReconFlowAPIClient,
    *,
    offset_key: str,
    selection_key: str,
    key_prefix: str,
) -> str | None:

    limit = client.config.page_size

    offset = st.session_state[offset_key]

    try:

        response = client.list_invoices(
            limit=limit,
            offset=offset,
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return None

    invoices = response["items"]

    total = response["total"]

    labels = {
        invoice["invoice_id"]: (
            f"{invoice['invoice_id']} | "
            f"{invoice['supplier_id']} | "
            f"{format_currency(invoice['total_amount_cents'])} | "
            f"{format_status(invoice.get('reconciliation_status') or 'UNRECONCILED')}"
        )
        for invoice in invoices
    }

    options = [None, *labels.keys()]

    current_id = st.session_state.get(
        selection_key
    )

    default_index = (
        options.index(current_id)
        if current_id in options
        else 0
    )

    selected_id = None

    if invoices:

        selected_id = st.selectbox(
            "Select invoice",
            options=options,
            index=default_index,
            format_func=lambda value: (
                labels[value]
                if value is not None
                else "Select an invoice"
            ),
            key=f"{key_prefix}_selector_{offset}",
        )

    else:

        st.info("No invoices on this page.")

    st.session_state[selection_key] = selected_id

    render_pagination(
        total=total,
        returned=len(invoices),
        limit=limit,
        offset=offset,
        state_key=offset_key,
        key_prefix=key_prefix,
    )

    return selected_id

def load_reconciliation_context(
    client: ReconFlowAPIClient,
    invoice_id: str,
) -> dict[str, Any] | None:

    try:

        return client.get_reconciliation(
            invoice_id
        )

    except APINotFoundError:

        st.warning(
            "No reconciliation result is available. "
            "Reconcile this invoice before "
            "starting an investigation."
        )

    except DashboardAPIError as error:

        render_api_error(error)

    return None

def render_reconciliation_context(
    stored: dict[str, Any],
) -> None:

    result = stored["result"]

    st.subheader("Reconciliation context")

    render_status(result["status"])

    render_metrics([
        Metric(
            "Invoice total",
            format_currency(
                result["invoice_total_cents"]
            ),
        ),
        Metric(
            "Disputed amount",
            format_currency(
                result.get(
                    "total_disputed_amount_cents"
                )
            ),
        ),
        Metric(
            "Exceptions",
            len(result.get("exceptions", [])),
        ),
    ], columns=3)

    st.text(
        f"Result ID: {stored['result_id']}"
    )

    st.text(
        "Reconciled at: "
        f"{format_timestamp(result['reconciled_at'])}"
    )

    exceptions = result.get(
        "exceptions",
        [],
    )

    if exceptions:

        with st.expander(
            "Exceptions to investigate",
            expanded=True,
        ):

            for index, exception in enumerate(
                exceptions,
                start=1,
            ):

                st.write(
                    f"**{index}. "
                    f"{format_status(exception['exception_type'])}**"
                )

                st.text(exception["message"])

                st.divider()

def is_investigation_eligible(
    stored: dict[str, Any] | None,
) -> bool:

    if stored is None:

        return False

    status = stored["result"]["status"]

    return (
        status
        in INVESTIGABLE_RECONCILIATION_STATUSES
    )

def render_investigation_form(
    client: ReconFlowAPIClient,
    invoice_id: str,
    stored: dict[str, Any],
) -> None:

    st.subheader("Start AI investigation")

    if not is_investigation_eligible(stored):

        st.info(
            "This invoice does not require "
            "AI exception investigation."
        )

        return

    with st.form(
        key=f"investigation_form_{invoice_id}",
        clear_on_submit=False,
    ):

        question = st.text_area(
            "Investigation question (optional)",
            placeholder=(
                "Why is the invoice disputed, "
                "and what actions should be taken?"
            ),
            max_chars=MAX_INVESTIGATION_QUESTION_LENGTH,
            height=120,
        )

        st.caption(
            "The agent will investigate available "
            "reconciliation evidence and recommend "
            "resolutions for human approval."
        )

        st.warning(
            "AI investigation may take several minutes "
            "and may consume provider tokens."
        )

        execute = st.form_submit_button(
            "Run AI investigation",
            type="primary",
        )

    if not execute:

        return

    st.session_state.last_investigation_result = None

    question = question.strip() or None

    try:

        with st.spinner(
            "Investigating invoice discrepancies..."
        ):

            investigation = client.investigate_invoice(
                invoice_id,
                question=question,
            )

        st.session_state.last_investigation_result = (
            investigation
        )

    except DashboardAPIError as error:

        render_api_error(
            error,
            mutation=True,
        )

def render_latest_investigation_outcome(
    client: ReconFlowAPIClient,
    invoice_id: str,
    reconciliation_result_id: str | None,
) -> None:

    stored = st.session_state.get(
        "last_investigation_result"
    )

    if stored is None:

        return

    if stored["invoice_id"] != invoice_id:

        return

    st.divider()

    st.subheader("Latest investigation outcome")

    try:

        investigation = client.get_investigation(
            stored["investigation_id"]
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return

    st.session_state.last_investigation_result = (
        investigation
    )

    if (
        investigation["status"] == "COMPLETED"
        and investigation.get(
            "reconciliation_result_id"
        ) != reconciliation_result_id
    ):

        st.warning(
            "This investigation references an older "
            "or currently unavailable reconciliation "
            "result. Its findings may no longer "
            "reflect the latest evidence."
        )

    render_investigation_report(investigation)

    render_investigation_review_actions(investigation)

def render_new_investigation(
    client: ReconFlowAPIClient,
) -> None:

    st.subheader("New investigation")

    previous_invoice_id = st.session_state.get(
        "investigation_invoice_id"
    )

    invoice_id = resolve_investigation_invoice(
        client,

        navigation_key=(
            "investigation_navigation_invoice_id"
        ),

        offset_key="investigation_invoice_offset",

        selection_key="investigation_invoice_id",

        key_prefix="new_investigation",
    )

    if invoice_id != previous_invoice_id:

        st.session_state.last_investigation_result = (
            None
        )

    if invoice_id is None:

        st.info(
            "Select an invoice to begin."
        )

        return

    st.divider()

    stored = load_reconciliation_context(
        client,
        invoice_id,
    )

    reconciliation_result_id = None

    if stored is not None:

        reconciliation_result_id = stored["result_id"]

        render_reconciliation_context(stored)

        st.divider()

        render_investigation_form(
            client,
            invoice_id,
            stored,
        )

    render_latest_investigation_outcome(
        client,
        invoice_id,
        reconciliation_result_id,
    )

def reset_investigation_history_pagination():

    st.session_state[
        "investigation_history_offset"
    ] = 0

    st.session_state[
        "selected_investigation_id"
    ] = None

def render_investigation_table(
    investigations: list[dict[str, Any]],
):

    rows = []

    for investigation in investigations:

        execution = (
            investigation.get("execution_summary")
            or {}
        )

        rows.append(
            {
                "Investigation ID": (
                    investigation["investigation_id"]
                ),

                "Invoice ID": (
                    investigation["invoice_id"]
                ),

                "Status": format_status(
                    investigation["status"]
                ),

                "Review Status": (
                    format_status(
                        investigation["review_status"]
                    )
                    if investigation.get("review_status")
                    else "Not applicable"
                ),

                "Tool Calls": execution.get(
                    "total_tool_calls",
                    "—",
                ),

                "Total Tokens": execution.get(
                    "total_tokens",
                    "—",
                ),

                "Created At": format_timestamp(
                    investigation.get("created_at")
                ),

                "Completed At": format_timestamp(
                    investigation.get("completed_at")
                ),
            }
        )

    st.dataframe(
        rows,
        width="stretch",
        hide_index=True,
    )

def render_investigation_details(
    client: ReconFlowAPIClient,
    investigation_id: str,
):

    st.subheader("Investigation Details")

    try:

        investigation = client.get_investigation(
            investigation_id
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return

    render_investigation_report(investigation)

    render_investigation_review_actions(investigation)

def render_investigation_selector(
    investigations: list[dict[str, Any]],
    *,
    selection_key: str,
    widget_key: str,
) -> str | None:

    labels = {
        investigation["investigation_id"]: (
            f"{investigation['invoice_id']} | "
            f"{format_status(investigation['status'])} | "
            f"{investigation['investigation_id']}"
        )

        for investigation in investigations
    }

    options = [None, *labels.keys()]

    current_selection = st.session_state.get(
        selection_key
    )

    selected = st.selectbox(
        "Select investigation",
        options=options,

        index=(
            options.index(current_selection)
            if current_selection in options
            else 0
        ),

        format_func=lambda value: (
            labels[value]
            if value is not None
            else "Select an investigation"
        ),

        key=widget_key,
    )

    st.session_state[selection_key] = selected

    return selected

def render_investigation_history(
    client: ReconFlowAPIClient,
):

    st.subheader("Investigation History")

    st.caption(
        "Browse persisted investigations "
        "without executing the AI agent."
    )

    status_column, review_column = st.columns(2)

    with status_column:

        status = st.selectbox(
            "Execution status",

            options=[
                "All",
                *INVESTIGATION_STATUSES,
            ],

            format_func=format_status,

            key="investigation_status_filter",

            on_change=(
                reset_investigation_history_pagination
            ),
        )

    with review_column:

        review_status = st.selectbox(
            "Review status",

            options=[
                "All",
                *INVESTIGATION_REVIEW_STATUSES,
            ],

            format_func=format_status,

            key="investigation_review_filter",

            on_change=(
                reset_investigation_history_pagination
            ),
        )

    st.button(
        "Refresh investigations",
        key="refresh_investigation_history",
    )

    offset = st.session_state[
        "investigation_history_offset"
    ]

    limit = client.config.page_size

    try:

        page = client.list_investigations(
            status=(
                None if status == "All" else status
            ),

            review_status=(
                None
                if review_status == "All"
                else review_status
            ),

            limit=limit,

            offset=offset,
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return

    investigations = page["items"]

    if investigations:

        render_investigation_table(
            investigations
        )

    else:

        st.info(
            "No investigations found "
            "for the selected filters."
        )

    render_pagination(
        total=page["total"],

        returned=len(investigations),

        limit=limit,

        offset=offset,

        state_key="investigation_history_offset",

        key_prefix="investigation_history",
    )

    if not investigations:

        st.session_state[
            "selected_investigation_id"
        ] = None

        return

    selected = render_investigation_selector(
        investigations,

        selection_key=(
            "selected_investigation_id"
        ),

        widget_key=(
            f"investigation_history_selector_"
            f"{status}_{review_status}_{offset}"
        ),
    )

    if selected is not None:

        render_investigation_details(
            client,
            selected,
        )

def reset_invoice_investigation_history():

    st.session_state[
        "invoice_investigation_history_offset"
    ] = 0

    st.session_state[
        "selected_invoice_investigation_id"
    ] = None

def render_invoice_investigation_metrics(
    page: dict[str, Any],
):

    investigations = page["items"]

    completed = sum(
        investigation["status"] == "COMPLETED"

        for investigation in investigations
    )

    failed = sum(
        investigation["status"] != "COMPLETED"

        for investigation in investigations
    )

    pending_review = sum(
        investigation.get("review_status")
        == "PENDING"

        for investigation in investigations
    )

    render_metrics(
        [
            Metric(
                label="Total investigations",
                value=page["total"],
            ),

            Metric(
                label="Completed on page",
                value=completed,
            ),

            Metric(
                label="Failed on page",
                value=failed,
            ),

            Metric(
                label="Pending review on page",
                value=pending_review,
            ),
        ]
    )

def render_invoice_investigation_history(
    client: ReconFlowAPIClient,
    invoice_id: str,
):

    st.subheader("Invoice Investigation History")

    st.text(f"Invoice ID: {invoice_id}")

    st.button(
        "Refresh invoice investigations",

        key="refresh_invoice_investigations",
    )

    offset = st.session_state[
        "invoice_investigation_history_offset"
    ]

    limit = client.config.page_size

    try:

        page = client.list_invoice_investigations(
            invoice_id,

            limit=limit,

            offset=offset,
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return

    investigations = page["items"]

    render_invoice_investigation_metrics(page)

    if investigations:

        render_investigation_table(
            investigations
        )

    else:

        st.info(
            "No investigations found "
            "for the selected invoice."
        )

    render_pagination(
        total=page["total"],

        returned=len(investigations),

        limit=limit,

        offset=offset,

        state_key=(
            "invoice_investigation_history_offset"
        ),

        key_prefix="invoice_investigation_history",
    )

    if not investigations:

        st.session_state[
            "selected_invoice_investigation_id"
        ] = None

        return

    selected = render_investigation_selector(
        investigations,

        selection_key=(
            "selected_invoice_investigation_id"
        ),

        widget_key=(
            f"invoice_investigation_selector_"
            f"{invoice_id}_{offset}"
        ),
    )

    if selected is not None:

        render_investigation_details(
            client,
            selected,
        )

def render_invoice_investigations(
    client: ReconFlowAPIClient,
):

    st.subheader("Invoice Investigations")

    st.caption(
        "Browse the complete investigation "
        "history of a selected invoice."
    )

    previous_invoice_id = st.session_state.get(
        "invoice_investigation_invoice_id"
    )

    invoice_id = resolve_investigation_invoice(
        client,

        navigation_key=(
            "invoice_history_navigation_invoice_id"
        ),

        offset_key="invoice_investigation_offset",

        selection_key=(
            "invoice_investigation_invoice_id"
        ),

        key_prefix="invoice_investigation",
    )

    if invoice_id != previous_invoice_id:

        reset_invoice_investigation_history()

    if invoice_id is None:

        st.info(
            "Select an invoice to view "
            "its investigation history."
        )

        return

    st.divider()

    render_invoice_investigation_history(
        client,
        invoice_id,
    )

def render_navigation_invoice_context(
    invoice_id: str,
    *,
    navigation_key: str,
    selection_key: str,
) -> str | None:

    st.info(
        f"Invoice selected from reconciliation: "
        f"{invoice_id}"
    )

    st.button(
        "Choose a different invoice",

        key=f"clear_{navigation_key}",

        on_click=clear_navigation_invoice_context,

        args=(
            navigation_key,
            selection_key,
        ),
    )

    return invoice_id

def clear_navigation_invoice_context(
    navigation_key: str,
    selection_key: str,
) -> None:

    st.session_state[navigation_key] = None

    st.session_state[selection_key] = None

    if navigation_key == (
        "investigation_navigation_invoice_id"
    ):

        st.session_state[
            "last_investigation_result"
        ] = None

    elif navigation_key == (
        "invoice_history_navigation_invoice_id"
    ):

        reset_invoice_investigation_history()

def resolve_investigation_invoice(
    client: ReconFlowAPIClient,
    *,
    navigation_key: str,
    offset_key: str,
    selection_key: str,
    key_prefix: str,
) -> str | None:

    navigation_invoice_id = (
        st.session_state.get(navigation_key)
    )

    if navigation_invoice_id is not None:

        st.session_state[selection_key] = (
            navigation_invoice_id
        )

        return render_navigation_invoice_context(
            navigation_invoice_id,

            navigation_key=navigation_key,

            selection_key=selection_key,
        )

    return render_investigation_invoice_selector(
        client,

        offset_key=offset_key,

        selection_key=selection_key,

        key_prefix=key_prefix,
    )

def render_investigation_review_actions(
    investigation: dict[str, Any],
) -> None:

    investigation_id = investigation[
        "investigation_id"
    ]

    if is_review_eligible(investigation):

        st.button(
            "Review this investigation",

            key=f"review_investigation_{investigation_id}",

            on_click=navigate_to_human_review,

            args=(
                investigation_id,
                "PENDING",
            ),
        )

    elif is_reviewed_investigation(
        investigation
    ):

        st.button(
            "View review decision",

            key=f"view_review_{investigation_id}",

            on_click=navigate_to_human_review,

            args=(
                investigation_id,
                investigation["review_status"],
            ),
        )

def clear_investigation_detail_navigation() -> None:

    st.session_state[
        "investigation_detail_navigation_id"
    ] = None

def render_pinned_investigation_details(
    client: ReconFlowAPIClient,
) -> bool:

    investigation_id = st.session_state.get(
        "investigation_detail_navigation_id"
    )

    if investigation_id is None:

        return False

    st.subheader("Opened investigation")

    st.caption(
        "This investigation was opened directly "
        "from the Human Review workspace."
    )

    st.button(
        "Return to investigation workspace",

        key="clear_pinned_investigation",

        on_click=(
            clear_investigation_detail_navigation
        ),
    )

    render_investigation_details(
        client,
        investigation_id,
    )

    return True

def render(client: ReconFlowAPIClient):

    st.title("AI Investigations")

    st.caption(
        "Investigate reconciliation exceptions "
        "and review evidence-based recommendations."
    )

    if render_pinned_investigation_details(
        client
    ):

        return

    workspace = st.radio(
        "Investigation workspace",

        options=[
            "New investigation",
            "Investigation history",
            "Invoice investigations",
        ],

        horizontal=True,

        key="investigation_workspace",
    )

    st.divider()

    if workspace == "New investigation":

        render_new_investigation(client)

    elif workspace == "Investigation history":

        render_investigation_history(client)

    elif workspace == "Invoice investigations":

        render_invoice_investigations(client)
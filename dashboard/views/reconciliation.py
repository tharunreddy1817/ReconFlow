from typing import Any

import pandas as pd
import streamlit as st

from dashboard.api_client import ReconFlowAPIClient

from dashboard.exceptions import (
    DashboardAPIError,
    APINotFoundError,
)

INVESTIGABLE_STATUSES = frozenset(
    {
        "EXCEPTION",
        "REVIEW_REQUIRED",
    }
)

from dashboard.navigation import (
    navigate_to_investigation,
    navigate_to_invoice_investigations,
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

MAX_BATCH_SELECTION = 500

from dashboard.formatters import (
    format_currency,
    format_status,
    format_timestamp,
    format_confidence,
)

RECONCILIATION_STATUSES = (
    "MATCHED",
    "EXCEPTION",
    "REVIEW_REQUIRED",
)

FINANCIAL_EXCEPTION_TYPES = {
    "PRICE_MISMATCH",
}

def render_result_metrics(
    result: dict[str, Any],
) -> None:

    disputed_amount = result.get(
        "total_disputed_amount_cents"
    )

    render_metrics([
        Metric(
            "Invoice total",
            format_currency(
                result["invoice_total_cents"]
            ),
        ),
        Metric(
            "Disputed amount",
            (
                format_currency(disputed_amount)
                if disputed_amount is not None
                else "Unknown"
            ),
        ),
        Metric(
            "Exceptions",
            str(len(result.get("exceptions", []))),
        ),
    ], columns=3)

    if disputed_amount is None:

        st.warning(
            "The complete financial impact "
            "could not be determined."
        )

def format_exception_value(
    value: int | str | None,
    exception_type: str,
) -> str:

    if value is None:
        return "—"

    if (
        exception_type in FINANCIAL_EXCEPTION_TYPES
        and isinstance(value, int)
    ):

        return format_currency(value)

    return str(value)

def render_document_evidence(
    evidence: dict[str, Any],
) -> None:

    fields = {
        "Purchase order": evidence.get("po_id"),
        "Invoices": evidence.get("invoice_ids"),
        "Goods receipts": evidence.get("receipt_ids"),
        "PO line items": evidence.get("po_item_ids"),
        "Invoice line items": evidence.get(
            "invoice_item_ids"
        ),
        "Receipt line items": evidence.get(
            "receipt_item_ids"
        ),
    }

    has_evidence = False

    for label, value in fields.items():

        if not value:
            continue

        has_evidence = True

        if isinstance(value, list):

            value = ", ".join(
                str(item) for item in value
            )

        st.text(f"{label}: {value}")

    if not has_evidence:

        st.caption(
            "No document evidence available."
        )

def render_exceptions(
    exceptions: list[dict[str, Any]],
) -> None:

    st.subheader("Detected exceptions")

    if not exceptions:

        st.success("No exceptions detected.")

        return

    for index, exception in enumerate(
        exceptions,
        start=1,
    ):

        exception_type = exception[
            "exception_type"
        ]

        label = format_status(exception_type)

        with st.expander(
            f"{index}. {label}",
            expanded=True,
        ):

            st.text(exception["message"])

            render_metrics([
                Metric(
                    "Expected",
                    format_exception_value(
                        exception.get(
                            "expected_value"
                        ),
                        exception_type,
                    ),
                ),
                Metric(
                    "Actual",
                    format_exception_value(
                        exception.get(
                            "actual_value"
                        ),
                        exception_type,
                    ),
                ),
                Metric(
                    "Difference",
                    format_exception_value(
                        exception.get("difference"),
                        exception_type,
                    ),
                ),
            ], columns=3)

            st.text(
                "Product ID: "
                f"{exception.get('product_id') or '—'}"
            )

            st.text(
                "Invoice item: "
                f"{exception.get('invoice_item_id') or '—'}"
            )

            disputed_amount = exception.get(
                "disputed_amount_cents"
            )

            st.metric(
                "Disputed amount",
                (
                    format_currency(disputed_amount)
                    if disputed_amount is not None
                    else "Unknown"
                ),
            )

            financial_difference = exception.get(
                "financial_difference_cents"
            )

            if financial_difference is not None:

                st.metric(
                    "Financial difference",
                    format_currency(financial_difference),
                )

            action = exception.get(
                "recommended_action"
            )

            if action:

                st.write("**Recommended action**")

                st.text(action)

            st.write("**Supporting evidence**")

            render_document_evidence(
                exception.get("evidence") or {}
            )

def render_matched_items(
    items: list[dict[str, Any]],
) -> None:

    st.subheader("Line item reconciliation")

    if not items:

        st.info("No line item results available.")

        return

    rows = []

    for item in items:

        rows.append({
            "Invoice item": item["invoice_item_id"],
            "Product": item.get("product_id") or "—",
            "Status": format_status(
                item.get("matching_status")
            ),
            "Method": format_status(
                item.get("matching_method")
            ),
            "Confidence": format_confidence(
                item.get("matching_confidence")
            ),
            "Ordered": item.get("quantity_ordered"),
            "Received": item.get("quantity_received"),
            "Previously billed": item.get(
                "quantity_previously_billed"
            ),
            "Billed": item.get("quantity_billed"),
            "Supported": item.get(
                "supported_quantity"
            ),
            "Unsupported": item.get(
                "unsupported_quantity"
            ),
            "PO unit price": format_currency(
                item.get("po_unit_price_cents")
            ),
            "Invoice unit price": format_currency(
                item.get("invoice_unit_price_cents")
            ),
        })

    st.dataframe(
        pd.DataFrame(rows),
        hide_index=True,
        use_container_width=True,
    )

    with st.expander("Product matching details"):

        for item in items:

            st.text(
                f"Invoice item: {item['invoice_item_id']}"
            )

            st.text(
                item.get("matching_reason")
                or "No matching explanation available."
            )

            candidates = item.get(
                "matching_candidates",
                [],
            )

            if candidates:

                st.dataframe(
                    pd.DataFrame(candidates),
                    hide_index=True,
                    use_container_width=True,
                )

            st.divider()

def render_reconciliation_result(
    stored: dict[str, Any],
) -> None:

    result = stored["result"]

    st.subheader("Reconciliation result")

    render_status(result["status"])

    render_result_metrics(result)

    st.text(
        f"Invoice ID: {result['invoice_id']}"
    )

    st.text(
        f"Purchase order: {result['po_id']}"
    )

    st.text(
        f"Supplier: {result['supplier_id']}"
    )

    st.text(
        "Reconciled at: "
        f"{format_timestamp(result['reconciled_at'])}"
    )

    issues = result.get(
        "validation_issues",
        [],
    )

    if issues:

        st.subheader("Validation issues")

        for issue in issues:

            st.warning(issue)

    st.divider()

    render_exceptions(
        result.get("exceptions", [])
    )

    st.divider()

    render_matched_items(
        result.get("matched_items", [])
    )

    with st.expander("Reconciliation audit details"):

        st.text(
            f"Result ID: {stored['result_id']}"
        )

        st.text(
            f"Run ID: {stored['run_id']}"
        )

        render_document_evidence(
            result.get("evidence") or {}
        )

    st.divider()

    render_investigation_actions(stored)

def change_invoice_page(
    offset: int,
) -> None:

    st.session_state.invoice_list_offset = max(
        0,
        offset,
    )

def render_invoice_selector(
    client: ReconFlowAPIClient,
) -> str | None:

    limit = client.config.page_size

    offset = st.session_state.invoice_list_offset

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

    if not invoices:

        st.info("No invoices on this page.")

        if offset > 0:

            st.button(
                "Return to first page",
                key="reset_invoice_page",
                on_click=change_invoice_page,
                args=(0,),
            )

        return None

    labels = {
        invoice["invoice_id"]: (
            f"{invoice['invoice_id']} | "
            f"{invoice['supplier_id']} | "
            f"{format_currency(invoice['total_amount_cents'])}"
            f" | "
            f"{format_status(invoice.get('reconciliation_status') or 'UNRECONCILED')}"
        )
        for invoice in invoices
    }

    options = [None, *labels.keys()]

    current_id = st.session_state.selected_invoice_id

    default_index = (
        options.index(current_id)
        if current_id in options
        else 0
    )

    selected_id = st.selectbox(
        "Select invoice",
        options=options,
        index=default_index,
        format_func=lambda value: (
            labels[value]
            if value is not None
            else "Select an invoice"
        ),
        key=f"invoice_selector_{offset}",
    )

    if selected_id != current_id:

        st.session_state.invoice_history_offset = 0

        st.session_state.last_reconciliation_result = None

    st.session_state.selected_invoice_id = selected_id

    st.caption(
        f"Showing {offset + 1}–"
        f"{offset + len(invoices)} "
        f"of {total:,} invoices"
    )

    previous, next_page = st.columns(2)

    with previous:

        st.button(
            "Previous",
            key="previous_invoice_page",
            disabled=offset == 0,
            on_click=change_invoice_page,
            args=(offset - limit,),
        )

    with next_page:

        st.button(
            "Next",
            key="next_invoice_page",
            disabled=offset + limit >= total,
            on_click=change_invoice_page,
            args=(offset + limit,),
        )

    return selected_id

def render_single_reconciliation(
    client: ReconFlowAPIClient,
) -> None:

    st.subheader("Single invoice reconciliation")

    invoice_id = render_invoice_selector(client)

    if invoice_id is None:
        return

    execute_column, retrieve_column = st.columns(2)

    with execute_column:

        execute = st.button(
            "Reconcile invoice",
            type="primary",
            key="execute_single_reconciliation",
        )

    with retrieve_column:

        retrieve = st.button(
            "Load latest result",
            key="retrieve_latest_reconciliation",
        )

    if execute or retrieve:

        st.session_state.last_reconciliation_result = None

        try:

            if execute:

                with st.spinner(
                    "Reconciling invoice..."
                ):

                    stored = client.reconcile_invoice(
                        invoice_id
                    )

            else:

                stored = client.get_reconciliation(
                    invoice_id
                )

            st.session_state.last_reconciliation_result = (
                stored
            )

        except APINotFoundError as error:

            if retrieve:

                st.info(
                    "No reconciliation result "
                    "available for this invoice."
                )

            else:

                render_api_error(
                    error,
                    mutation=True,
                )

        except DashboardAPIError as error:

            render_api_error(
                error,
                mutation=execute,
            )

    stored = st.session_state.last_reconciliation_result

    if (
        stored is not None
        and stored["result"]["invoice_id"]
        == invoice_id
    ):

        st.divider()

        render_reconciliation_result(stored)

    st.divider()

    render_invoice_history(
        client,
        invoice_id,
    )

def render_reconciliation_run(
    run: dict[str, Any],
) -> None:

    st.subheader("Reconciliation run")

    render_status(run["status"])

    render_metrics([
        Metric(
            "Total invoices",
            run["total_invoices"],
        ),
        Metric(
            "Successful",
            run["successful_invoices"],
        ),
        Metric(
            "Failed",
            run["failed_invoices"],
        ),
    ], columns=3)

    total = run["total_invoices"]

    processed = (
        run["successful_invoices"]
        + run["failed_invoices"]
    )

    if total > 0:

        st.progress(
            min(processed / total, 1.0),
            text=f"{processed} of {total} processed",
        )

    st.text(f"Run ID: {run['run_id']}")

    st.text(
        f"Run type: {format_status(run['run_type'])}"
    )

    st.text(
        "Started: "
        f"{format_timestamp(run.get('started_at'))}"
    )

    st.text(
        "Completed: "
        f"{format_timestamp(run.get('completed_at'))}"
    )

    config = run.get("matching_config", {})

    st.text(
        "Matching strategy: "
        f"{format_status(config.get('strategy'))}"
    )

    if run["status"] == "PARTIAL":

        st.warning(
            "Some invoices could not be reconciled."
        )

    elif run["status"] == "FAILED":

        st.error(
            "The reconciliation run failed."
        )

    if run.get("error_message"):

        st.text(run["error_message"])

    with st.expander("Matching configuration"):

        st.json(config)

def reset_batch_confirmation() -> None:

    st.session_state.batch_confirmation = False


def update_batch_selection(
    page_ids: list[str],
    widget_key: str,
) -> None:

    existing = set(
        st.session_state.selected_batch_invoice_ids
    )

    current_page = set(page_ids)

    selected = set(
        st.session_state[widget_key]
    )

    updated = (
        existing - current_page
    ) | selected

    st.session_state.selected_batch_invoice_ids = (
        sorted(updated)
    )

    reset_batch_confirmation()


def clear_batch_selection() -> None:

    st.session_state.selected_batch_invoice_ids = []

    for key in list(st.session_state.keys()):

        if isinstance(key, str) and key.startswith("batch_selector_"):

            del st.session_state[key]

    reset_batch_confirmation()

def render_batch_invoice_selector(
    client: ReconFlowAPIClient,
) -> bool:

    limit = client.config.page_size

    offset = st.session_state.batch_invoice_offset

    try:

        response = client.list_invoices(
            limit=limit,
            offset=offset,
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return False

    invoices = response["items"]

    total = response["total"]

    labels = {
        invoice["invoice_id"]: (
            f"{invoice['invoice_id']} | "
            f"{invoice['supplier_id']} | "
            f"{format_currency(invoice['total_amount_cents'])}"
        )
        for invoice in invoices
    }

    page_ids = list(labels)

    widget_key = f"batch_selector_{offset}"

    selected_ids = set(
        st.session_state.selected_batch_invoice_ids
    )

    st.session_state[widget_key] = [
        invoice_id
        for invoice_id in page_ids
        if invoice_id in selected_ids
    ]

    st.multiselect(
        "Select invoices from this page",
        options=page_ids,
        format_func=lambda value: labels[value],
        key=widget_key,
        on_change=update_batch_selection,
        args=(page_ids, widget_key),
    )

    render_pagination(
        total=total,
        returned=len(invoices),
        limit=limit,
        offset=offset,
        state_key="batch_invoice_offset",
        key_prefix="batch_invoices",
    )

    selected = (
        st.session_state.selected_batch_invoice_ids
    )

    st.metric(
        "Selected invoices",
        len(selected),
    )

    if selected:

        with st.expander("Selected invoice IDs"):

            st.text("\n".join(selected))

    st.button(
        "Clear selection",
        key="clear_batch_selection",
        disabled=not selected,
        on_click=clear_batch_selection,
    )

    return True


def render_batch_reconciliation(
    client: ReconFlowAPIClient,
) -> None:

    if st.session_state.batch_confirmation_reset_pending:

        st.session_state.batch_confirmation = False

        st.session_state.batch_confirmation_reset_pending = False


    st.subheader("Batch reconciliation")

    mode = st.radio(
        "Execution mode",
        options=[
            "Selected invoices",
            "All invoices",
        ],
        key="batch_execution_mode",
        on_change=reset_batch_confirmation,
    )

    st.button(
        "Reset batch confirmation",
        key="reset_batch_confirmation",
        on_click=reset_batch_confirmation,
    )

    invoice_ids = None

    can_execute = False

    if mode == "Selected invoices":

        loaded = render_batch_invoice_selector(
            client
        )

        invoice_ids = list(
            st.session_state.selected_batch_invoice_ids
        )

        can_execute = (
            loaded
            and 1 <= len(invoice_ids)
            <= MAX_BATCH_SELECTION
        )

        if len(invoice_ids) > MAX_BATCH_SELECTION:

            st.error(
                "A selected batch cannot contain "
                "more than 500 invoices."
            )

        elif not invoice_ids:

            st.info(
                "Select at least one invoice."
            )

    else:

        try:

            response = client.list_invoices(
                limit=1,
                offset=0,
            )

            total = response["total"]

            st.warning(
                f"This operation will reconcile all "
                f"invoices in the database "
                f"(currently {total:,})."
            )

            can_execute = total > 0

        except DashboardAPIError as error:

            render_api_error(error)

    confirmed = st.checkbox(
        "Confirm batch reconciliation",
        key="batch_confirmation",
        disabled=not can_execute,
    )

    execute = st.button(
        "Execute batch reconciliation",
        type="primary",
        key="execute_batch_reconciliation",
        disabled=not (
            confirmed and can_execute
        ),
    )

    if execute and confirmed and can_execute:

        st.session_state.last_reconciliation_result = None
        st.session_state.last_batch_run = None

        try:

            with st.spinner(
                "Executing batch reconciliation..."
            ):

                run = client.reconcile_batch(
                    invoice_ids=invoice_ids,
                )

            st.session_state.last_batch_run = run

        except DashboardAPIError as error:

            render_api_error(
                error,
                mutation=True,
            )

        finally:

            st.session_state.batch_confirmation_reset_pending = True

            st.session_state.last_reconciliation_result = None

    run = st.session_state.last_batch_run

    if run is not None:

        st.divider()

        st.caption(
            "Most recent batch response "
            "from this dashboard session"
        )

        render_reconciliation_run(run)

def reset_latest_results_pagination() -> None:

    st.session_state.latest_results_offset = 0

    st.session_state.selected_reconciliation_result_id = (
        None
    )

def render_latest_results(
    client: ReconFlowAPIClient,
) -> None:

    st.subheader("Latest reconciliation results")

    selected_status = st.selectbox(
        "Filter by reconciliation status",
        options=[
            "All",
            *RECONCILIATION_STATUSES,
        ],
        key="reconciliation_status_filter",
        on_change=reset_latest_results_pagination,
        format_func=format_status,
    )

    status = (
        None
        if selected_status == "All"
        else selected_status
    )

    limit = client.config.page_size

    offset = st.session_state.latest_results_offset

    st.button(
        "Refresh results",
        key="refresh_latest_results",
    )

    try:

        response = client.list_reconciliation_results(
            status=status,
            limit=limit,
            offset=offset,
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return

    records = response["items"]

    total = response["total"]

    if not records:

        st.info(
            "No reconciliation results found."
        )

    else:

        rows = []

        for stored in records:

            result = stored["result"]

            rows.append({
                "Invoice": result["invoice_id"],
                "Supplier": result["supplier_id"],
                "Status": format_status(
                    result["status"]
                ),
                "Invoice total": format_currency(
                    result["invoice_total_cents"]
                ),
                "Disputed amount": format_currency(
                    result.get(
                        "total_disputed_amount_cents"
                    )
                ),
                "Exceptions": len(
                    result.get("exceptions", [])
                ),
                "Reconciled at": format_timestamp(
                    result["reconciled_at"]
                ),
            })

        st.dataframe(
            pd.DataFrame(rows),
            hide_index=True,
            use_container_width=True,
        )

    render_pagination(
        total=total,
        returned=len(records),
        limit=limit,
        offset=offset,
        state_key="latest_results_offset",
        key_prefix="latest_results",
    )

    if not records:
        return

    records_by_id = {
        stored["result_id"]: stored
        for stored in records
    }

    options = [
        None,
        *records_by_id.keys(),
    ]

    state_key = (
        "selected_reconciliation_result_id"
    )

    if st.session_state.get(state_key) not in options:

        st.session_state[state_key] = None

    selected_id = st.selectbox(
        "Inspect reconciliation result",
        options=options,
        key=state_key,
        format_func=lambda value: (
            records_by_id[value]["result"]["invoice_id"]
            if value is not None
            else "Select a result"
        ),
    )

    if selected_id is not None:

        stored = records_by_id[selected_id]

        st.divider()

        render_reconciliation_result(stored)

def render_run_history(
    client: ReconFlowAPIClient,
) -> None:

    st.subheader("Reconciliation run history")

    limit = client.config.page_size

    offset = st.session_state.reconciliation_run_offset

    st.button(
        "Refresh runs",
        key="refresh_reconciliation_runs",
    )

    try:

        response = client.list_reconciliation_runs(
            limit=limit,
            offset=offset,
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return

    runs = response["items"]

    total = response["total"]

    if not runs:

        st.info("No reconciliation runs found.")

    else:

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
                "Total": run["total_invoices"],
                "Successful": run[
                    "successful_invoices"
                ],
                "Failed": run["failed_invoices"],
                "Started": format_timestamp(
                    run.get("started_at")
                ),
                "Completed": format_timestamp(
                    run.get("completed_at")
                ),
            })

        st.dataframe(
            pd.DataFrame(rows),
            hide_index=True,
            use_container_width=True,
        )

    render_pagination(
        total=total,
        returned=len(runs),
        limit=limit,
        offset=offset,
        state_key="reconciliation_run_offset",
        key_prefix="reconciliation_runs",
    )

    if not runs:
        return

    runs_by_id = {
        run["run_id"]: run
        for run in runs
    }

    options = [
        None,
        *runs_by_id.keys(),
    ]

    state_key = (
        "selected_reconciliation_run_id"
    )

    if st.session_state.get(state_key) not in options:

        st.session_state[state_key] = None

    selected_id = st.selectbox(
        "Inspect reconciliation run",
        options=options,
        key=state_key,
        format_func=lambda value: (
            (
                f"{value[:8]} | "
                f"{format_status(runs_by_id[value]['run_type'])} | "
                f"{format_status(runs_by_id[value]['status'])}"
            )
            if value is not None
            else "Select a run"
        ),
    )

    if selected_id is not None:

        st.divider()

        render_reconciliation_run(
            runs_by_id[selected_id]
        )

def render_invoice_history(
    client: ReconFlowAPIClient,
    invoice_id: str,
) -> None:

    st.subheader("Invoice reconciliation history")

    limit = client.config.page_size

    offset = st.session_state.invoice_history_offset

    try:

        response = client.get_reconciliation_history(
            invoice_id,
            limit=limit,
            offset=offset,
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return

    records = response["items"]

    total = response["total"]

    if not records:

        st.info(
            "No reconciliation history available."
        )

    else:

        rows = []

        for stored in records:

            result = stored["result"]

            rows.append({
                "Result ID": stored["result_id"],
                "Status": format_status(
                    result["status"]
                ),
                "Disputed amount": format_currency(
                    result.get(
                        "total_disputed_amount_cents"
                    )
                ),
                "Exceptions": len(
                    result.get("exceptions", [])
                ),
                "Reconciled at": format_timestamp(
                    result["reconciled_at"]
                ),
            })

        st.dataframe(
            pd.DataFrame(rows),
            hide_index=True,
            use_container_width=True,
        )

    render_pagination(
        total=total,
        returned=len(records),
        limit=limit,
        offset=offset,
        state_key="invoice_history_offset",
        key_prefix="invoice_history",
    )

def render_investigation_actions(
    stored: dict[str, Any],
):

    result = stored["result"]

    invoice_id = result["invoice_id"]

    status = result["status"]

    result_id = stored["result_id"]

    st.subheader("Investigation Actions")

    investigation_column, history_column = (
        st.columns(2)
    )

    with investigation_column:

        st.button(
            "Investigate this invoice",

            key=f"investigate_{result_id}",

            disabled=(
                status not in INVESTIGABLE_STATUSES
            ),

            on_click=navigate_to_investigation,

            args=(invoice_id,),
        )

    with history_column:

        st.button(
            "View investigation history",

            key=f"investigation_history_{result_id}",

            on_click=(
                navigate_to_invoice_investigations
            ),

            args=(invoice_id,),
        )

    if status not in INVESTIGABLE_STATUSES:

        st.caption(
            "New investigations are available "
            "for invoices requiring exception review."
        )


def render(
    client: ReconFlowAPIClient,
) -> None:

    st.title("Reconciliation")

    st.caption(
        "Execute three-way matching and "
        "inspect invoice discrepancies."
    )

    section = st.radio(
        "Reconciliation workspace",
        options=[
            "Single invoice",
            "Batch reconciliation",
            "Latest results",
            "Run history",
        ],
        horizontal=True,
        key="reconciliation_workspace",
    )

    st.divider()

    if section == "Single invoice":

        render_single_reconciliation(client)

    elif section == "Batch reconciliation":

        render_batch_reconciliation(client)

    elif section == "Latest results":

        render_latest_results(client)

    elif section == "Run history":

        render_run_history(client)

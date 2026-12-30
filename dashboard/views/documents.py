from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from dashboard.api_client import ReconFlowAPIClient

from dashboard.config import (
    MAX_UPLOAD_SIZE,
    SUPPORTED_DOCUMENT_TYPES,
    INGESTION_STATUSES,
)

from dashboard.exceptions import (
    DashboardAPIError,
    APIResponseError,
)

from dashboard.components.status import (
    render_status,
    render_api_error,
)

from dashboard.components.metrics import (
    Metric,
    render_metrics,
)

from dashboard.formatters import (
    format_status,
    format_timestamp,
    format_confidence,
)


def validate_upload(
    file_name: str,
    file_size: int,
) -> str:

    if not file_name.strip():

        raise ValueError(
            "File name is required."
        )

    if len(file_name.encode("utf-8")) > 255:

        raise ValueError(
            "File name is too long."
        )

    extension = Path(file_name).suffix.lower()

    if extension not in SUPPORTED_DOCUMENT_TYPES:

        raise ValueError(
            "Unsupported document format."
        )

    if file_size <= 0:

        raise ValueError(
            "Uploaded file is empty."
        )

    if file_size > MAX_UPLOAD_SIZE:

        raise ValueError(
            "File exceeds the 20 MiB limit."
        )

    return SUPPORTED_DOCUMENT_TYPES[extension]

def render_ingestion_record(
    record: dict[str, Any],
) -> None:

    st.subheader("Ingestion details")

    status = record.get("status")

    render_status(status)

    render_metrics([
        Metric(
            "Document type",
            format_status(
                record.get("document_type")
            ),
        ),
        Metric(
            "Extraction method",
            format_status(
                record.get("extraction_method")
            ),
        ),
        Metric(
            "Extraction confidence",
            format_confidence(
                record.get("extraction_confidence")
            ),
        ),
    ], columns=3)

    file_size = record.get("file_size_bytes")

    metadata = {
        "Ingestion ID": record.get("ingestion_id"),
        "File name": record.get("file_name"),
        "Entity ID": record.get("entity_id"),
        "File size": (
            f"{file_size:,} bytes"
            if file_size is not None
            else None
        ),
        "Extraction stage": format_status(
            record.get("extraction_stage")
        ),
        "Started at": format_timestamp(
            record.get("started_at")
        ),
        "Completed at": format_timestamp(
            record.get("completed_at")
        ),
    }

    for label, value in metadata.items():

        st.text(
            f"{label}: "
            f"{value if value is not None else '—'}"
        )

    if status == "FAILED":

        st.error(
            "Document processing failed. "
            "Inspect the extraction stage."
        )

    elif status == "CONFLICT":

        st.error(
            "Document conflicts with an existing record."
        )

    with st.expander("File integrity information"):

        st.text(
            record.get("file_hash")
            or "Hash unavailable"
        )

def render_upload_form(
    client: ReconFlowAPIClient,
) -> None:

    st.subheader("Upload document")

    st.caption(
        "Supported formats: PDF, PNG, JPG, JPEG. "
        "Maximum file size: 20 MiB."
    )

    with st.form(
        "document_upload_form",
        clear_on_submit=False,
    ):

        uploaded_file = st.file_uploader(
            "Select a document",
            type=["pdf", "png", "jpg", "jpeg"],
            accept_multiple_files=False,
            max_upload_size=MAX_UPLOAD_SIZE // (1024 * 1024),
            key="document_upload_file",
        )

        submitted = st.form_submit_button(
            "Upload and process document",
            type="primary",
        )

    if submitted:

        st.session_state.last_ingestion_result = None

        if uploaded_file is None:

            st.warning(
                "Please select a document."
            )

            return

        try:

            content_type = validate_upload(
                uploaded_file.name,
                uploaded_file.size,
            )

        except ValueError as error:

            st.warning(str(error))

            return

        try:

            with st.spinner(
                "Processing document..."
            ):

                result = client.upload_document(
                    file_name=uploaded_file.name,
                    file_content=uploaded_file.getvalue(),
                    content_type=content_type,
                )

            record = result.get("record")

            if not isinstance(record, dict):

                raise APIResponseError(
                    "Invalid ingestion response."
                )

            st.session_state.last_ingestion_result = record

            st.session_state.ingestion_history_offset = 0

        except DashboardAPIError as error:

            if error.ingestion_record is not None:

                st.session_state.last_ingestion_result = (
                    error.ingestion_record
                )

                st.session_state.ingestion_history_offset = 0

            else:

                render_api_error(
                    error,
                    mutation=True,
                )

    record = st.session_state.last_ingestion_result

    if record is not None:

        st.divider()

        render_ingestion_record(record)

def reset_ingestion_pagination() -> None:

    st.session_state.ingestion_history_offset = 0

    st.session_state.selected_ingestion_id = None


def change_ingestion_page(
    offset: int,
) -> None:

    st.session_state.ingestion_history_offset = max(
        0,
        offset,
    )

    st.session_state.selected_ingestion_id = None


def render_ingestion_history(
    client: ReconFlowAPIClient,
) -> None:

    st.subheader("Ingestion history")

    selected_status = st.selectbox(
        "Filter by status",
        options=[
            "All",
            *INGESTION_STATUSES,
        ],
        format_func=format_status,
        key="ingestion_status_filter",
        on_change=reset_ingestion_pagination,
    )

    st.button(
        "Refresh history",
        key="refresh_ingestion_history",
    )

    limit = client.config.page_size

    offset = st.session_state.ingestion_history_offset

    try:

        response = client.list_ingestions(
            status=(
                None
                if selected_status == "All"
                else selected_status
            ),
            limit=limit,
            offset=offset,
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return

    records = response["items"]

    total = response["total"]

    if total == 0:

        st.info(
            "No ingestion records found."
        )

        return

    if not records and offset > 0:

        st.warning(
            "This history page is no longer available."
        )

        st.button(
            "Return to first page",
            key="reset_ingestion_page",
            on_click=change_ingestion_page,
            args=(0,),
        )

        return

    rows = []

    for record in records:

        rows.append({
            "Ingestion ID": record["ingestion_id"],
            "File": record["file_name"],
            "Status": format_status(
                record.get("status")
            ),
            "Document type": format_status(
                record.get("document_type")
            ),
            "Entity ID": (
                record.get("entity_id") or "—"
            ),
            "Confidence": format_confidence(
                record.get("extraction_confidence")
            ),
            "Started at": format_timestamp(
                record.get("started_at")
            ),
        })

    dataframe = pd.DataFrame(rows)

    st.dataframe(
        dataframe,
        hide_index=True,
        use_container_width=True,
    )

    st.caption(
        f"Showing {offset + 1}–"
        f"{offset + len(records)} "
        f"of {total:,} records"
    )

    previous_column, next_column = st.columns(2)

    with previous_column:

        st.button(
            "Previous",
            key="previous_ingestion_page",
            disabled=offset == 0,
            on_click=change_ingestion_page,
            args=(offset - limit,),
        )

    with next_column:

        st.button(
            "Next",
            key="next_ingestion_page",
            disabled=offset + limit >= total,
            on_click=change_ingestion_page,
            args=(offset + limit,),
        )

    render_history_details(client, records)

def render_history_details(
    client: ReconFlowAPIClient,
    records: list[dict[str, Any]],
) -> None:

    if not records:
        return

    st.divider()

    st.subheader("Inspect ingestion record")

    labels = {
        record["ingestion_id"]: (
            f"{record['file_name']} | "
            f"{format_status(record.get('status'))} | "
            f"{record['ingestion_id'][:8]}"
        )
        for record in records
    }

    options = [
        None,
        *labels.keys(),
    ]

    if (
        st.session_state.selected_ingestion_id
        not in options
    ):

        st.session_state.selected_ingestion_id = None

    selected_id = st.selectbox(
        "Select ingestion",
        options=options,
        format_func=lambda value: (
            "Select a record"
            if value is None
            else labels[value]
        ),
        key="selected_ingestion_id",
    )

    if selected_id is None:
        return

    try:

        record = client.get_ingestion(
            selected_id
        )

    except DashboardAPIError as error:

        render_api_error(error)

        return

    render_ingestion_record(record)

def render(
    client: ReconFlowAPIClient,
) -> None:

    st.title("Documents")

    st.caption(
        "Upload purchase orders, goods receipts "
        "and supplier invoices."
    )

    upload_tab, history_tab = st.tabs([
        "Upload document",
        "Ingestion history",
    ])

    with upload_tab:

        render_upload_form(client)

    with history_tab:

        render_ingestion_history(client)
from pathlib import Path
from unittest.mock import patch

import pytest

from streamlit.testing.v1 import AppTest

from dashboard.views.documents import (
    validate_upload,
)

from dashboard.config import MAX_UPLOAD_SIZE

from dashboard.exceptions import APIConnectionError

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

from dashboard.views import documents

from dashboard.exceptions import APITimeoutError

DASHBOARD_PATH = (
    Path(__file__).resolve().parents[1]
    / "dashboard"
    / "main.py"
)


@pytest.mark.parametrize(
    "file_name,expected",
    [
        ("invoice.pdf", "application/pdf"),
        ("invoice.PDF", "application/pdf"),
        ("receipt.png", "image/png"),
        ("receipt.jpg", "image/jpeg"),
        ("receipt.jpeg", "image/jpeg"),
    ],
)
def test_valid_upload(file_name, expected):

    assert validate_upload(
        file_name,
        1024,
    ) == expected


@pytest.mark.parametrize(
    "file_name,file_size",
    [
        ("", 100),
        (" ", 100),
        ("invoice.exe", 100),
        ("invoice.txt", 100),
        ("invoice.pdf", 0),
        ("invoice.pdf", -1),
        ("invoice.pdf", MAX_UPLOAD_SIZE + 1),
        ("a" * 252 + ".pdf", 100),
    ],
)
def test_invalid_upload(file_name, file_size):

    with pytest.raises(ValueError):

        validate_upload(
            file_name,
            file_size,
        )


def test_maximum_upload_size():

    assert validate_upload(
        "invoice.pdf",
        MAX_UPLOAD_SIZE,
    ) == "application/pdf"

@pytest.fixture
def document_app():

    with (
        patch(
            "dashboard.api_client."
            "ReconFlowAPIClient.get_health",
            return_value={
                "status": "healthy",
                "service": "ReconFlow",
            },
        ),
        patch(
            "dashboard.api_client."
            "ReconFlowAPIClient.list_ingestions",
            return_value={
                "items": [],
                "total": 0,
                "limit": 50,
                "offset": 0,
            },
        ) as history_mock,
        patch(
            "dashboard.api_client."
            "ReconFlowAPIClient.upload_document",
        ) as upload_mock,
    ):

        app = AppTest.from_file(
            str(DASHBOARD_PATH),
            default_timeout=15,
        ).run()

        app.sidebar.radio[0].set_value(
            "Documents"
        ).run()

        yield app, history_mock, upload_mock

def test_empty_ingestion_history(document_app):

    app, history_mock, upload_mock = document_app

    assert not app.exception

    messages = [
        item.value
        for item in app.info
    ]

    assert "No ingestion records found." in messages

    history_mock.assert_called()

    upload_mock.assert_not_called()

def test_ingestion_status_filter(document_app):

    app, history_mock, upload_mock = document_app

    app.selectbox(
        key="ingestion_status_filter"
    ).set_value(
        "FAILED"
    ).run()

    assert not app.exception

    history_mock.assert_called_with(
        status="FAILED",
        limit=50,
        offset=0,
    )

    upload_mock.assert_not_called()

def test_filter_resets_pagination(document_app):

    app, history_mock, upload_mock = document_app

    app.session_state[
        "ingestion_history_offset"
    ] = 100

    app.selectbox(
        key="ingestion_status_filter"
    ).set_value(
        "INGESTED"
    ).run()

    assert app.session_state[
        "ingestion_history_offset"
    ] == 0

    history_mock.assert_called_with(
        status="INGESTED",
        limit=50,
        offset=0,
    )

def test_ingestion_history_backend_failure(
    document_app,
):

    app, history_mock, upload_mock = document_app

    history_mock.side_effect = APIConnectionError(
        "Connection failed"
    )

    app.run()

    assert not app.exception

    assert any(
        "Unable to connect" in item.value
        for item in app.error
    )

    upload_mock.assert_not_called()

def test_rerun_does_not_upload(document_app):

    app, history_mock, upload_mock = document_app

    app.run()
    app.run()

    assert not app.exception

    upload_mock.assert_not_called()

def test_submit_without_file(document_app):

    app, history_mock, upload_mock = document_app

    submit_button = next(
        button
        for button in app.button
        if button.label
        == "Upload and process document"
    )

    submit_button.click().run()

    assert not app.exception

    assert any(
        "Please select a document" in item.value
        for item in app.warning
    )

    upload_mock.assert_not_called()

@pytest.fixture
def upload_form(monkeypatch):

    content = b"%PDF-1.4 test document"

    uploaded_file = SimpleNamespace(
        name="INV-001.pdf",
        size=len(content),
        getvalue=MagicMock(return_value=content),
    )

    state = SimpleNamespace(
        last_ingestion_result=None,
        ingestion_history_offset=100,
        selected_ingestion_id=None,
    )

    ui = MagicMock()

    ui.session_state = state
    ui.form.return_value = nullcontext()
    ui.spinner.return_value = nullcontext()
    ui.file_uploader.return_value = uploaded_file
    ui.form_submit_button.return_value = True

    client = MagicMock()

    render_record = MagicMock()
    render_error = MagicMock()

    monkeypatch.setattr(documents, "st", ui)

    monkeypatch.setattr(
        documents,
        "render_ingestion_record",
        render_record,
    )

    monkeypatch.setattr(
        documents,
        "render_api_error",
        render_error,
    )

    return SimpleNamespace(
        ui=ui,
        state=state,
        client=client,
        uploaded_file=uploaded_file,
        content=content,
        render_record=render_record,
        render_error=render_error,
    )


@pytest.fixture
def ingestion_record():

    return {
        "ingestion_id": "ING-001",
        "file_name": "INV-001.pdf",
        "status": "INGESTED",
        "document_type": "INVOICE",
        "entity_id": "INV-001",
        "file_size_bytes": 1024,
        "file_hash": "a" * 64,
        "extraction_method": "NATIVE_PDF",
        "extraction_confidence": 0.98,
        "extraction_stage": None,
        "started_at": "2026-12-27T10:00:00Z",
        "completed_at": "2026-12-27T10:00:01Z",
    }

@pytest.mark.parametrize(
    "status",
    [
        "INGESTED",
        "SKIPPED_DUPLICATE_FILE",
        "SKIPPED_EXISTING_ENTITY",
    ],
)
def test_upload_form_preserves_ingestion_status(
    upload_form,
    ingestion_record,
    status,
):

    record = {
        **ingestion_record,
        "status": status,
    }

    upload_form.client.upload_document.return_value = {
        "record": record,
    }

    documents.render_upload_form(upload_form.client)

    upload_form.client.upload_document.assert_called_once_with(
        file_name="INV-001.pdf",
        file_content=upload_form.content,
        content_type="application/pdf",
    )

    assert upload_form.state.last_ingestion_result == record
    assert upload_form.state.ingestion_history_offset == 0

    upload_form.render_record.assert_called_once_with(record)
    upload_form.render_error.assert_not_called()

@pytest.mark.parametrize(
    "file_name,file_size",
    [
        ("invoice.exe", 100),
        ("invoice.pdf", 0),
        ("invoice.pdf", MAX_UPLOAD_SIZE + 1),
        ("", 100),
    ],
)
def test_invalid_upload_clears_previous_result(
    upload_form,
    ingestion_record,
    file_name,
    file_size,
):

    upload_form.state.last_ingestion_result = ingestion_record

    upload_form.uploaded_file.name = file_name
    upload_form.uploaded_file.size = file_size

    documents.render_upload_form(upload_form.client)

    assert upload_form.state.last_ingestion_result is None

    upload_form.ui.warning.assert_called_once()

    upload_form.client.upload_document.assert_not_called()
    upload_form.uploaded_file.getvalue.assert_not_called()
    upload_form.render_record.assert_not_called()

@pytest.mark.parametrize(
    "response",
    [
        {},
        {"record": None},
        {"record": []},
        {"record": "invalid"},
    ],
)
def test_invalid_upload_response(
    upload_form,
    ingestion_record,
    response,
):

    upload_form.state.last_ingestion_result = ingestion_record

    upload_form.client.upload_document.return_value = response

    documents.render_upload_form(upload_form.client)

    assert upload_form.state.last_ingestion_result is None

    upload_form.client.upload_document.assert_called_once()
    upload_form.render_record.assert_not_called()

    upload_form.render_error.assert_called_once()

    args, kwargs = upload_form.render_error.call_args

    assert isinstance(args[0], documents.APIResponseError)
    assert kwargs["mutation"] is True

@pytest.mark.parametrize(
    "status",
    ["FAILED", "CONFLICT"],
)
def test_upload_error_preserves_ingestion_record(
    upload_form,
    ingestion_record,
    status,
):

    record = {
        **ingestion_record,
        "status": status,
    }

    error = APIConnectionError("Simulated upload failure")
    error.ingestion_record = record

    upload_form.client.upload_document.side_effect = error

    documents.render_upload_form(upload_form.client)

    assert upload_form.state.last_ingestion_result == record
    assert upload_form.state.ingestion_history_offset == 0

    upload_form.render_record.assert_called_once_with(record)
    upload_form.render_error.assert_not_called()

@pytest.mark.parametrize(
    "error_type",
    [
        APIConnectionError,
        APITimeoutError,
    ],
)
def test_upload_failure_does_not_retry(
    upload_form,
    ingestion_record,
    error_type,
):

    upload_form.state.last_ingestion_result = ingestion_record

    upload_form.client.upload_document.side_effect = (
        error_type("Simulated network failure")
    )

    documents.render_upload_form(upload_form.client)

    assert upload_form.state.last_ingestion_result is None

    upload_form.render_error.assert_called_once()
    upload_form.render_record.assert_not_called()

    upload_form.ui.form_submit_button.return_value = False

    documents.render_upload_form(upload_form.client)
    documents.render_upload_form(upload_form.client)

    upload_form.client.upload_document.assert_called_once()

def test_upload_result_survives_rerun_without_resubmission(
    upload_form,
    ingestion_record,
):

    upload_form.client.upload_document.return_value = {
        "record": ingestion_record,
    }

    documents.render_upload_form(upload_form.client)

    upload_form.ui.form_submit_button.return_value = False

    documents.render_upload_form(upload_form.client)
    documents.render_upload_form(upload_form.client)

    upload_form.client.upload_document.assert_called_once()

    assert upload_form.state.last_ingestion_result == (
        ingestion_record
    )

    assert upload_form.render_record.call_count == 3

@pytest.mark.parametrize(
    "status,expected_error",
    [
        ("INGESTED", None),
        ("SKIPPED_DUPLICATE_FILE", None),
        ("SKIPPED_EXISTING_ENTITY", None),
        ("FAILED", "Document processing failed"),
        ("CONFLICT", "Document conflicts"),
    ],
)
def test_render_ingestion_record_status(
    monkeypatch,
    ingestion_record,
    status,
    expected_error,
):

    ui = MagicMock()
    ui.expander.return_value = nullcontext()

    render_status = MagicMock()
    render_metrics = MagicMock()

    monkeypatch.setattr(documents, "st", ui)

    monkeypatch.setattr(
        documents,
        "render_status",
        render_status,
    )

    monkeypatch.setattr(
        documents,
        "render_metrics",
        render_metrics,
    )

    record = {
        **ingestion_record,
        "status": status,
    }

    documents.render_ingestion_record(record)

    render_status.assert_called_once_with(status)
    render_metrics.assert_called_once()

    if expected_error is None:

        ui.error.assert_not_called()

    else:

        ui.error.assert_called_once()

        assert expected_error in ui.error.call_args.args[0]

    rendered_text = [
        call.args[0]
        for call in ui.text.call_args_list
    ]

    assert "File size: 1,024 bytes" in rendered_text
    assert record["file_hash"] in rendered_text

def test_render_ingestion_record_missing_metadata(
    monkeypatch,
):

    ui = MagicMock()
    ui.expander.return_value = nullcontext()

    monkeypatch.setattr(documents, "st", ui)

    monkeypatch.setattr(
        documents,
        "render_status",
        MagicMock(),
    )

    monkeypatch.setattr(
        documents,
        "render_metrics",
        MagicMock(),
    )

    documents.render_ingestion_record({
        "status": "PROCESSING",
    })

    rendered_text = [
        call.args[0]
        for call in ui.text.call_args_list
    ]

    assert "Hash unavailable" in rendered_text

    assert any(
        text.startswith("File size:")
        for text in rendered_text
    )

    ui.error.assert_not_called()

def test_unavailable_history_page(document_app):

    app, history_mock, upload_mock = document_app

    history_mock.return_value = {
        "items": [],
        "total": 1,
        "limit": 50,
        "offset": 100,
    }

    app.session_state["ingestion_history_offset"] = 100

    app.run()

    assert not app.exception

    assert any(
        "This history page is no longer available" in item.value
        for item in app.warning
    )

    history_mock.return_value = {
        "items": [],
        "total": 0,
        "limit": 50,
        "offset": 0,
    }

    app.button(
        key="reset_ingestion_page"
    ).click().run()

    assert app.session_state["ingestion_history_offset"] == 0

    history_mock.assert_called_with(
        status=None,
        limit=50,
        offset=0,
    )

    upload_mock.assert_not_called()

@pytest.mark.parametrize(
    "offset,expected",
    [
        (-50, 0),
        (0, 0),
        (50, 50),
    ],
)
def test_change_ingestion_page(
    monkeypatch,
    offset,
    expected,
):

    ui = MagicMock()

    ui.session_state = SimpleNamespace(
        ingestion_history_offset=100,
        selected_ingestion_id="ING-001",
    )

    monkeypatch.setattr(documents, "st", ui)

    documents.change_ingestion_page(offset)

    assert ui.session_state.ingestion_history_offset == expected

    assert ui.session_state.selected_ingestion_id is None

@pytest.mark.parametrize(
    "backend_failure",
    [False, True],
)
def test_inspect_ingestion_record(
    document_app,
    ingestion_record,
    backend_failure,
):

    app, history_mock, upload_mock = document_app

    history_mock.return_value = {
        "items": [ingestion_record],
        "total": 1,
        "limit": 50,
        "offset": 0,
    }

    with patch(
        "dashboard.api_client."
        "ReconFlowAPIClient.get_ingestion",
        return_value=ingestion_record,
    ) as detail_mock:

        if backend_failure:

            detail_mock.side_effect = APIConnectionError(
                "Connection failed"
            )

        app.run()

        app.selectbox(
            key="selected_ingestion_id"
        ).set_value(
            "ING-001"
        ).run()

        assert not app.exception

        detail_mock.assert_called_with("ING-001")

        if backend_failure:

            assert any(
                "Unable to connect" in item.value
                for item in app.error
            )

        else:

            assert any(
                "Ingestion ID: ING-001" in item.value
                for item in app.text
            )

    upload_mock.assert_not_called()

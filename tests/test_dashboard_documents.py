from pathlib import Path
from unittest.mock import patch

import pytest

from streamlit.testing.v1 import AppTest

from dashboard.views.documents import (
    validate_upload,
)

from dashboard.config import MAX_UPLOAD_SIZE

from dashboard.exceptions import APIConnectionError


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
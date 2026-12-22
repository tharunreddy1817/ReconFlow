
from pathlib import Path
from unittest.mock import Mock

import pytest

from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.api.dependencies import get_ingestion_service
from app.main import create_app

from datetime import datetime, timezone

from app.schemas.ingestion import (
    IngestionRecord,
    IngestionResult,
    IngestionStatus,
    SUCCESSFUL_INGESTION_STATUSES,
)

UPLOAD_URL = "/api/v1/documents/upload"
PDF_BYTES = b"%PDF-1.4\nmock document\n%%EOF"

class MockIngestionResult(BaseModel):
    status: str


@pytest.fixture
def api_client(tmp_path):
    app = create_app(
        db_path=tmp_path / "test.db"
    )

    service = Mock()

    app.dependency_overrides[
        get_ingestion_service
    ] = lambda: service

    with TestClient(app) as client:
        yield client, service


@pytest.mark.parametrize(
    "status,expected_code",
    [
        ("INGESTED", 201),
        ("SKIPPED_DUPLICATE_FILE", 200),
        ("SKIPPED_EXISTING_ENTITY", 200),
        ("CONFLICT", 409),
        ("FAILED", 500),
    ],
)
def test_upload_ingestion_status(
    api_client,
    status,
    expected_code,
):
    client, service = api_client

    service.ingest_and_persist.return_value = (
        make_ingestion_result(status)
    )

    response = client.post(
        UPLOAD_URL,
        files={
            "file": (
                "invoice.pdf",
                PDF_BYTES,
                "application/pdf",
            )
        },
    )

    assert response.status_code == expected_code
    assert response.json()["record"]["status"] == status

    service.ingest_and_persist.assert_called_once()


def test_upload_file_cleanup(api_client):
    client, service = api_client

    uploaded_paths = []

    def mock_ingestion(file_path):
        path = Path(file_path)

        assert path.exists()
        assert path.read_bytes() == PDF_BYTES

        uploaded_paths.append(path)

        return make_ingestion_result("INGESTED")

    service.ingest_and_persist.side_effect = (
        mock_ingestion
    )

    response = client.post(
        UPLOAD_URL,
        files={
            "file": (
                "invoice.pdf",
                PDF_BYTES,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 201

    assert len(uploaded_paths) == 1

    assert not uploaded_paths[0].exists()

    assert not uploaded_paths[0].parent.exists()


def test_upload_unsupported_file(api_client):
    client, service = api_client

    response = client.post(
        UPLOAD_URL,
        files={
            "file": (
                "invoice.exe",
                b"invalid file",
                "application/octet-stream",
            )
        },
    )

    assert response.status_code == 415
    service.ingest_and_persist.assert_not_called()


def test_upload_empty_file(api_client):
    client, service = api_client

    response = client.post(
        UPLOAD_URL,
        files={
            "file": (
                "invoice.pdf",
                b"",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 400
    service.ingest_and_persist.assert_not_called()


def test_upload_missing_file(api_client):
    client, service = api_client

    response = client.post(UPLOAD_URL)

    assert response.status_code == 422
    service.ingest_and_persist.assert_not_called()


def test_upload_oversized_file(
    api_client,
    monkeypatch,
):
    client, service = api_client

    monkeypatch.setattr(
        "app.api.utils.uploads.MAX_UPLOAD_SIZE",
        10,
    )

    response = client.post(
        UPLOAD_URL,
        files={
            "file": (
                "invoice.pdf",
                b"x" * 11,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 413
    service.ingest_and_persist.assert_not_called()

def make_ingestion_result(
    status: str,
) -> IngestionResult:

    ingestion_status = IngestionStatus(status)

    now = datetime.now(timezone.utc)

    data = {
        "file_name": "invoice.pdf",
        "status": ingestion_status,
        "started_at": now,
        "completed_at": now,
    }

    if ingestion_status in SUCCESSFUL_INGESTION_STATUSES:

        data.update({
            "file_hash": "a" * 64,
            "file_size_bytes": 100,
            "document_type": "INVOICE",
            "entity_id": "INV-001",
        })

    elif ingestion_status in {
        IngestionStatus.FAILED,
        IngestionStatus.CONFLICT,
    }:

        data["error_message"] = "Test ingestion error"

    return IngestionResult(
        record=IngestionRecord(**data)
    )
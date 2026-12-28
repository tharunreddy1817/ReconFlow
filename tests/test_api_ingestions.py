
from datetime import datetime, timedelta, timezone

import pytest

from fastapi.testclient import TestClient

from app.main import create_app
from app.database.connection import get_connection

from app.database.ingestion_repository import (
    insert_ingestion_record,
    update_ingestion_record,
    count_ingestions,
)

from app.schemas.ingestion import (
    IngestionRecord,
    IngestionStatus,
)

from unittest.mock import Mock

from app.api.routes.ingestions import (
    sanitize_ingestion_record,
)

from app.schemas.ingestion import IngestionStatus

BASE_URL = "/api/v1/ingestions"


@pytest.fixture
def api_client(tmp_path):

    db_path = tmp_path / "test.db"

    app = create_app(db_path=db_path)

    with TestClient(app) as client:

        conn = get_connection(db_path)

        try:

            now = datetime.now(timezone.utc)

            for i in range(5):

                started_at = now + timedelta(
                    seconds=i
                )

                record = IngestionRecord(
                    ingestion_id=f"ING-{i + 1:03d}",
                    file_name=f"invoice_{i + 1}.pdf",
                    file_hash=f"{i + 1:064x}",
                    file_size_bytes=100,
                    started_at=started_at,
                )

                insert_ingestion_record(
                    conn,
                    record,
                )

                data = record.model_dump()

                data["completed_at"] = (
                    started_at + timedelta(seconds=1)
                )

                if i < 3:

                    data.update({
                        "status": IngestionStatus.INGESTED,
                        "document_type": "INVOICE",
                        "entity_id": f"INV-{i + 1:03d}",
                    })

                else:

                    data.update({
                        "status": IngestionStatus.FAILED,
                        "error_message": "Extraction failed",
                    })

                finished_record = (
                    IngestionRecord.model_validate(data)
                )

                update_ingestion_record(
                    conn,
                    finished_record,
                )

            conn.commit()

        finally:

            conn.close()

        yield client, db_path


def test_count_ingestions(api_client):

    _, db_path = api_client

    conn = get_connection(db_path)

    try:

        assert count_ingestions(conn) == 5

        assert count_ingestions(
            conn,
            IngestionStatus.INGESTED,
        ) == 3

        assert count_ingestions(
            conn,
            IngestionStatus.FAILED,
        ) == 2

    finally:

        conn.close()


def test_list_ingestions(api_client):

    client, _ = api_client

    response = client.get(BASE_URL)

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 5
    assert len(data["items"]) == 5
    assert data["limit"] == 50
    assert data["offset"] == 0


def test_ingestion_ordering(api_client):

    client, _ = api_client

    response = client.get(BASE_URL)

    items = response.json()["items"]

    assert items[0]["ingestion_id"] == "ING-005"
    assert items[-1]["ingestion_id"] == "ING-001"


def test_ingestion_pagination(api_client):

    client, _ = api_client

    response = client.get(
        BASE_URL,
        params={
            "limit": 2,
            "offset": 1,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 5
    assert data["limit"] == 2
    assert data["offset"] == 1
    assert len(data["items"]) == 2

    assert (
        data["items"][0]["ingestion_id"]
        == "ING-004"
    )

    assert (
        data["items"][1]["ingestion_id"]
        == "ING-003"
    )


@pytest.mark.parametrize(
    "status,expected_total",
    [
        ("INGESTED", 3),
        ("FAILED", 2),
        ("PROCESSING", 0),
    ],
)
def test_ingestion_status_filter(
    api_client,
    status,
    expected_total,
):

    client, _ = api_client

    response = client.get(
        BASE_URL,
        params={"status": status},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == expected_total

    assert len(data["items"]) == expected_total

    assert all(
        item["status"] == status
        for item in data["items"]
    )


def test_filtered_pagination(api_client):

    client, _ = api_client

    response = client.get(
        BASE_URL,
        params={
            "status": "INGESTED",
            "limit": 1,
            "offset": 1,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 3
    assert len(data["items"]) == 1

    assert (
        data["items"][0]["ingestion_id"]
        == "ING-002"
    )


def test_offset_beyond_total(api_client):

    client, _ = api_client

    response = client.get(
        BASE_URL,
        params={"offset": 100},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 5
    assert data["items"] == []


def test_get_ingestion_record(api_client):

    client, _ = api_client

    response = client.get(
        f"{BASE_URL}/ING-001"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["ingestion_id"] == "ING-001"
    assert data["status"] == "INGESTED"
    assert data["entity_id"] == "INV-001"


def test_ingestion_not_found(api_client):

    client, _ = api_client

    response = client.get(
        f"{BASE_URL}/NONEXISTENT"
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"status": "INVALID"},
        {"limit": "invalid"},
    ],
)
def test_invalid_query_parameters(
    api_client,
    params,
):

    client, _ = api_client

    response = client.get(
        BASE_URL,
        params=params,
    )

    assert response.status_code == 422


def test_empty_ingestion_history(tmp_path):

    app = create_app(
        db_path=tmp_path / "empty.db"
    )

    with TestClient(app) as client:

        response = client.get(BASE_URL)

        assert response.status_code == 200

        data = response.json()

        assert data["total"] == 0
        assert data["items"] == []

@pytest.mark.parametrize(
    "status, expected_message",
    [
        (
            IngestionStatus.FAILED,
            "Document processing failed.",
        ),
        (
            IngestionStatus.CONFLICT,
            "Document conflicts with an existing record.",
        ),
    ],
)
def test_ingestion_error_sanitization(
    status,
    expected_message,
):

    record = Mock()

    record.status = status

    record.error_message = (
        "Private internal diagnostic"
    )

    sanitized = sanitize_ingestion_record(record)

    record.model_copy.assert_called_once_with(
        update={
            "error_message": expected_message
        }
    )

    assert sanitized is record.model_copy.return_value

    assert record.error_message == (
        "Private internal diagnostic"
    )
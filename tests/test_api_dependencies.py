
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_db,
    get_ingestion_service,
    get_reconciliation_service,
)
from app.main import create_app
from app.services.ingestion_service import IngestionService
from app.services.reconciliation_service import ReconciliationService


def test_database_initialization(tmp_path):
    db_path = tmp_path / "test.db"

    assert not db_path.exists()

    with TestClient(create_app(db_path)) as client:
        assert db_path.exists()
        assert client.get("/health").status_code == 200


def test_database_dependency(tmp_path):
    db_path = tmp_path / "test.db"

    dependency = get_db(db_path)
    conn = next(dependency)

    try:
        assert isinstance(conn, sqlite3.Connection)

        result = conn.execute("SELECT 1").fetchone()

        assert result[0] == 1

        foreign_keys = conn.execute(
            "PRAGMA foreign_keys"
        ).fetchone()

        assert foreign_keys[0] == 1
    finally:
        dependency.close()


def test_database_connection_cleanup(tmp_path):
    db_path = tmp_path / "test.db"

    dependency = get_db(db_path)
    conn = next(dependency)

    dependency.close()

    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


def test_ingestion_service_dependency(tmp_path):
    db_path = tmp_path / "test.db"

    service = get_ingestion_service(db_path)

    assert isinstance(service, IngestionService)
    assert service.db_path == db_path


def test_reconciliation_service_dependency(tmp_path):
    db_path = tmp_path / "test.db"

    service = get_reconciliation_service(db_path)

    assert isinstance(service, ReconciliationService)
    assert service.db_path == db_path


def test_application_database_isolation(tmp_path):
    first_db = tmp_path / "first.db"
    second_db = tmp_path / "second.db"

    with TestClient(create_app(first_db)):
        assert first_db.exists()
        assert not second_db.exists()

    with TestClient(create_app(second_db)):
        assert second_db.exists()

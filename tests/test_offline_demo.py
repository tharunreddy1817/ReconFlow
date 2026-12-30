
import pytest

from fastapi.testclient import TestClient

from app.main import create_app
from app.database.connection import DB_PATH
from app.agent.providers.mock_provider import MockProvider
from app.services.investigation_service import InvestigationService

from scripts.initialize_demo import initialize_demo


@pytest.fixture(autouse=True)
def block_live_provider(monkeypatch):

    def forbidden(*args, **kwargs):
        pytest.fail("Live provider initialization attempted")

    monkeypatch.setattr(
        "app.agent.executor.create_provider",
        forbidden,
    )

    monkeypatch.setenv(
        "OPENAI_API_KEY",
        "disabled-for-testing",
    )


def test_primary_database_rejected():
    with pytest.raises(ValueError):
        create_app(
            db_path=DB_PATH,
            offline_demo=True,
        )


def test_external_provider_rejected(agent_integration_db):
    with pytest.raises(ValueError):
        InvestigationService(
            db_path=agent_integration_db,
            provider=MockProvider([]),
            offline_demo=True,
        )


def test_initializer_refuses_overwrite(tmp_path):

    path = tmp_path / "existing.db"
    path.write_bytes(b"existing database")

    with pytest.raises(FileExistsError):
        initialize_demo(path)

    assert path.read_bytes() == b"existing database"


def test_initializer_rejects_primary_database():
    with pytest.raises(ValueError):
        initialize_demo(DB_PATH)


@pytest.mark.parametrize(
    "invoice_id",
    ["INV-00002", "INV-00003", "INV-00004"],
)
def test_offline_investigation(
    agent_integration_db,
    invoice_id,
):

    app = create_app(
        db_path=agent_integration_db,
        offline_demo=True,
    )

    with TestClient(app) as client:

        # Repeated requests verify fresh provider creation.
        for _ in range(2):

            response = client.post(
                "/api/v1/investigations",
                json={
                    "invoice_id": invoice_id,
                    "question": "Investigate reconciliation exceptions.",
                },
            )

            assert response.status_code == 201

            data = response.json()

            assert data["status"] == "COMPLETED", data
            assert data["review_status"] == "PENDING"

            assert "Offline demo" in (
                data["report"]["draft"]["summary"]
            )

            assert data["report"]["requires_human_approval"]


def test_missing_reconciliation(
    agent_missing_evidence_db,
    tmp_path,
):
    from shutil import copy2

    db_path = tmp_path / "missing_evidence.db"
    copy2(agent_missing_evidence_db, db_path)

    app = create_app(
        db_path=db_path,
        offline_demo=True,
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/investigations",
            json={
                "invoice_id": "INV-00002",
                "question": "Investigate reconciliation exceptions.",
            },
        )

        assert response.status_code == 201

        data = response.json()

        assert data["status"] == "EVIDENCE_UNAVAILABLE"
        assert data["report"] is None
        assert data["review_status"] is None


def test_initializer_success(tmp_path):

    path = tmp_path / "demo.db"

    result = initialize_demo(path)

    assert result == path.resolve()
    assert path.is_file()
    assert path.stat().st_size > 0


def test_initializer_failure_cleanup(tmp_path, monkeypatch):

    path = tmp_path / "failed_demo.db"

    def fail_import(*args, **kwargs):
        raise RuntimeError("Simulated import failure")

    monkeypatch.setattr(
        "scripts.initialize_demo.import_data",
        fail_import,
    )

    with pytest.raises(RuntimeError, match="Simulated import failure"):
        initialize_demo(path)

    assert not path.exists()

def test_demo_entrypoint_missing_database(
    tmp_path, monkeypatch,
):
    import runpy

    monkeypatch.setattr(
        "app.database.connection.DB_PATH",
        tmp_path / "reconflow.db",
    )

    with pytest.raises(
        RuntimeError,
        match="Demo database missing",
    ):
        runpy.run_module("app.demo")


def test_demo_entrypoint_success(
    tmp_path, monkeypatch,
):
    import runpy
    from unittest.mock import MagicMock

    demo_path = tmp_path / "demo_day16.db"
    demo_path.touch()

    monkeypatch.setattr(
        "app.database.connection.DB_PATH",
        tmp_path / "reconflow.db",
    )

    factory = MagicMock()

    monkeypatch.setattr(
        "app.main.create_app",
        factory,
    )

    namespace = runpy.run_module("app.demo")

    factory.assert_called_once_with(
        db_path=demo_path,
        offline_demo=True,
    )

    assert namespace["app"] is factory.return_value
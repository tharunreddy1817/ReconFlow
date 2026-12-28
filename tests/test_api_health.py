
from fastapi.testclient import TestClient

from app.main import create_app


def test_health_endpoint(tmp_path):
    with TestClient(
        create_app(db_path=tmp_path / "health.db")
    ) as client:
        response = client.get("/health")

        assert response.status_code == 200
        assert response.json() == {
            "status": "healthy",
            "service": "ReconFlow",
        }


def test_openapi_schema(tmp_path):
    with TestClient(
        create_app(db_path=tmp_path / "health.db")
    ) as client:
        response = client.get("/openapi.json")

        assert response.status_code == 200

        schema = response.json()

        assert schema["info"]["title"] == "ReconFlow API"
        assert "/health" in schema["paths"]


def test_unknown_endpoint(tmp_path):
    with TestClient(
        create_app(db_path=tmp_path / "health.db")
    ) as client:
        response = client.get("/nonexistent")

        assert response.status_code == 404

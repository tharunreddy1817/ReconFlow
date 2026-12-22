
import pytest

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import create_app
from app.api.schemas import ErrorResponse


@pytest.fixture
def error_client(tmp_path):

    app = create_app(
        db_path=tmp_path / "errors.db"
    )

    @app.get("/test/unexpected-error")
    def unexpected_error():

        raise RuntimeError(
            "Sensitive internal database information"
        )

    @app.get("/test/service-error")
    def service_error():

        raise HTTPException(
            status_code=503,
            detail="Sensitive internal service details",
        )

    @app.get("/test/unauthorized")
    def unauthorized():

        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={
                "WWW-Authenticate": "Bearer"
            },
        )

    with TestClient(
        app,
        raise_server_exceptions=False,
    ) as client:

        yield client


def test_unknown_route(error_client):

    response = error_client.get(
        "/nonexistent"
    )

    assert response.status_code == 404

    data = response.json()

    assert data["error"]["code"] == "NOT_FOUND"


def test_missing_invoice(error_client):

    response = error_client.get(
        "/api/v1/invoices/NONEXISTENT"
    )

    assert response.status_code == 404

    error = response.json()["error"]

    assert error["code"] == "NOT_FOUND"
    assert "NONEXISTENT" in error["message"]


def test_method_not_allowed(error_client):

    response = error_client.post("/health")

    assert response.status_code == 405

    assert (
        response.json()["error"]["code"]
        == "METHOD_NOT_ALLOWED"
    )

    assert "GET" in response.headers["allow"]


def test_query_validation_error(error_client):

    response = error_client.get(
        "/api/v1/ingestions",
        params={"limit": 0},
    )

    assert response.status_code == 422

    error = response.json()["error"]

    assert error["code"] == "VALIDATION_ERROR"
    assert error["field"] == "query.limit"


def test_body_validation_error(error_client):

    response = error_client.post(
        "/api/v1/reconciliation/batch",
        json={"invoice_ids": []},
    )

    assert response.status_code == 422

    error = response.json()["error"]

    assert error["code"] == "VALIDATION_ERROR"
    assert "invoice_ids" in error["field"]


def test_missing_upload_file(error_client):

    response = error_client.post(
        "/api/v1/documents/upload"
    )

    assert response.status_code == 422

    error = response.json()["error"]

    assert error["code"] == "VALIDATION_ERROR"
    assert error["field"] == "body.file"


def test_unexpected_exception(error_client):

    response = error_client.get(
        "/test/unexpected-error"
    )

    assert response.status_code == 500

    error = response.json()["error"]

    assert (
        error["code"]
        == "INTERNAL_SERVER_ERROR"
    )


def test_internal_details_not_exposed(error_client):

    response = error_client.get(
        "/test/unexpected-error"
    )

    assert "Sensitive" not in response.text
    assert "RuntimeError" not in response.text
    assert "Traceback" not in response.text


def test_service_error_sanitization(error_client):

    response = error_client.get(
        "/test/service-error"
    )

    assert response.status_code == 503

    assert (
        response.json()["error"]["code"]
        == "SERVICE_UNAVAILABLE"
    )

    assert "Sensitive" not in response.text


def test_exception_headers_preserved(error_client):

    response = error_client.get(
        "/test/unauthorized"
    )

    assert response.status_code == 401

    assert (
        response.headers["www-authenticate"]
        == "Bearer"
    )


def test_error_response_schema(error_client):

    response = error_client.get(
        "/nonexistent"
    )

    error = ErrorResponse.model_validate(
        response.json()
    )

    assert error.error.code == "NOT_FOUND"


def test_success_response_unchanged(error_client):

    response = error_client.get("/health")

    assert response.status_code == 200

    assert response.json() == {
        "status": "healthy",
        "service": "ReconFlow",
    }

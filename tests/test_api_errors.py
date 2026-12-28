import pytest

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient

from app.api.exceptions import register_exception_handlers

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

@pytest.fixture
def defensive_error_client():

    app = FastAPI()

    register_exception_handlers(app)

    @app.get("/unknown-status")
    def unknown_status():

        raise HTTPException(
            status_code=418,
            detail="Unsupported operation",
        )

    @app.get("/structured-error")
    def structured_error():

        raise HTTPException(
            status_code=400,
            detail={
                "internal_context": "private diagnostic"
            },
        )

    @app.get("/empty-validation-errors")
    def empty_validation_errors():

        raise RequestValidationError([])

    @app.get("/service-unavailable")
    def service_unavailable():

        raise HTTPException(
            status_code=503,
            detail="Private database connection details",
            headers={"Retry-After": "30"},
        )

    with TestClient(
        app,
        raise_server_exceptions=False,
    ) as client:

        yield client

def test_unknown_http_error_code(
    defensive_error_client,
):

    response = defensive_error_client.get(
        "/unknown-status"
    )

    assert response.status_code == 418

    error = response.json()["error"]

    assert error["code"] == "HTTP_ERROR"

    assert error["message"] == (
        "Unsupported operation"
    )

def test_structured_error_details_hidden(
    defensive_error_client,
):

    response = defensive_error_client.get(
        "/structured-error"
    )

    assert response.status_code == 400

    error = response.json()["error"]

    assert error["code"] == "BAD_REQUEST"

    assert error["message"] == (
        "The request could not be completed."
    )

    assert "private diagnostic" not in response.text

    assert "internal_context" not in response.text

def test_empty_validation_error_collection(
    defensive_error_client,
):

    response = defensive_error_client.get(
        "/empty-validation-errors"
    )

    assert response.status_code == 422

    error = response.json()["error"]

    assert error["code"] == "VALIDATION_ERROR"

    assert error["message"] == (
        "Request validation failed."
    )

    assert error["field"] is None

def test_service_unavailable_preserves_retry_header(
    defensive_error_client,
):

    response = defensive_error_client.get(
        "/service-unavailable"
    )

    assert response.status_code == 503

    error = response.json()["error"]

    assert error["code"] == "SERVICE_UNAVAILABLE"

    assert error["message"] == (
        "An internal service error occurred."
    )

    assert response.headers["Retry-After"] == "30"

    assert "Private database" not in response.text

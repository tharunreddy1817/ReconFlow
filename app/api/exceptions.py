
import logging
from collections.abc import Mapping

from fastapi import FastAPI, Request

from fastapi.exceptions import (
    RequestValidationError,
)

from fastapi.responses import JSONResponse

from starlette.exceptions import (
    HTTPException as StarletteHTTPException,
)

from app.api.schemas import (
    ErrorDetail,
    ErrorResponse,
)


logger = logging.getLogger("reconflow.api")


ERROR_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE",
    422: "VALIDATION_ERROR",
    429: "TOO_MANY_REQUESTS",
    500: "INTERNAL_SERVER_ERROR",
    503: "SERVICE_UNAVAILABLE",
}


def create_error_response(
    status_code: int,
    code: str,
    message: str,
    field: str | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:

    response = ErrorResponse(
        error=ErrorDetail(
            code=code,
            message=message,
            field=field,
        )
    )

    return JSONResponse(
        status_code=status_code,
        content=response.model_dump(mode="json"),
        headers=headers,
    )


async def http_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:

    assert isinstance(exc, StarletteHTTPException)

    code = ERROR_CODES.get(
        exc.status_code,
        "HTTP_ERROR",
    )

    if exc.status_code >= 500:

        message = "An internal service error occurred."

        logger.error(
            "HTTP failure: method=%s path=%s status=%s",
            request.method,
            request.url.path,
            exc.status_code,
        )

    else:

        message = (
            exc.detail
            if isinstance(exc.detail, str)
            else "The request could not be completed."
        )

    return create_error_response(
        status_code=exc.status_code,
        code=code,
        message=message,
        headers=exc.headers,
    )


async def validation_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:

    assert isinstance(exc, RequestValidationError)

    errors = exc.errors()

    field = None

    if errors:

        location = errors[0].get("loc", ())

        field = ".".join(
            str(part)
            for part in location
        )

    return create_error_response(
        status_code=422,
        code="VALIDATION_ERROR",
        message="Request validation failed.",
        field=field,
    )


async def unexpected_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:

    logger.error(
        "Unexpected API failure: method=%s path=%s",
        request.method,
        request.url.path,
        exc_info=(
            type(exc),
            exc,
            exc.__traceback__,
        ),
    )

    return create_error_response(
        status_code=500,
        code="INTERNAL_SERVER_ERROR",
        message="An unexpected internal error occurred.",
    )


def register_exception_handlers(
    app: FastAPI,
) -> None:

    app.add_exception_handler(
        StarletteHTTPException,
        http_exception_handler,
    )

    app.add_exception_handler(
        RequestValidationError,
        validation_exception_handler,
    )

    app.add_exception_handler(
        Exception,
        unexpected_exception_handler,
    )


from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.exceptions import DataFlowException
from app.core.logging import logger


# ============================================================
# Public application error messages
# ============================================================


PUBLIC_APPLICATION_MESSAGES = {
    "APPLICATION_ERROR": "Application request failed",
    "RESOURCE_NOT_FOUND": "Resource not found",
    "DATA_VALIDATION_ERROR": "Invalid data provided",
}


# ============================================================
# Safe route identification
# ============================================================


def get_safe_route(request: Request) -> str:
    """
    Return the registered route template instead of
    user-controlled URL path values.
    """

    route = request.scope.get("route")
    path = getattr(route, "path", None)

    if isinstance(path, str):
        return path

    return "<unmatched-route>"


# ============================================================
# Standard error response
# ============================================================


def error_response(
    status_code: int,
    error_code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:

    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content={
            "success": False,
            "error": {
                "code": error_code,
                "message": message,
            },
        },
    )


# ============================================================
# Safe HTTP error messages
# ============================================================


def get_http_error_message(status_code: int) -> str:

    if status_code >= 500:
        return "An unexpected error occurred"

    try:
        return HTTPStatus(status_code).phrase

    except ValueError:
        return "Request failed"


# ============================================================
# Global exception handlers
# ============================================================


def register_exception_handlers(app: FastAPI) -> None:

    @app.exception_handler(DataFlowException)
    async def application_exception_handler(
        request: Request,
        exc: DataFlowException,
    ):

        error_code = exc.error_code

        if error_code not in PUBLIC_APPLICATION_MESSAGES:
            error_code = "APPLICATION_ERROR"

        message = PUBLIC_APPLICATION_MESSAGES[error_code]

        if exc.status_code >= 500:
            error_code = "INTERNAL_SERVER_ERROR"
            message = "An unexpected error occurred"

        logger.warning(
            "Application error | Route: %s | Code: %s",
            get_safe_route(request),
            error_code,
        )

        return error_response(
            status_code=exc.status_code,
            error_code=error_code,
            message=message,
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(
        request: Request,
        exc: HTTPException,
    ):

        return error_response(
            status_code=exc.status_code,
            error_code=f"HTTP_{exc.status_code}",
            message=get_http_error_message(
                exc.status_code
            ),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ):

        return error_response(
            status_code=422,
            error_code="VALIDATION_ERROR",
            message="Invalid request data",
        )

    @app.exception_handler(Exception)
    async def internal_exception_handler(
        request: Request,
        exc: Exception,
    ):

        logger.error(
            "Unexpected server error | Route: %s",
            get_safe_route(request),
        )

        return error_response(
            status_code=500,
            error_code="INTERNAL_SERVER_ERROR",
            message="An unexpected error occurred",
        )

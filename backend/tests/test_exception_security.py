
from unittest.mock import patch

import pytest

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.exceptions import (
    DataFlowException,
    DataValidationException,
    ResourceNotFoundException,
)

from app.core.exception_handlers import (
    register_exception_handlers,
)

from app.schemas.auth import LoginRequest


SECRET = "SYNTHETIC_PRIVATE_TEST_VALUE_123"


@pytest.fixture
def test_app():

    app = FastAPI(debug=False)

    register_exception_handlers(app)

    return app


# ============================================================
# HTTP exception security
# ============================================================


class TestHTTPExceptionSecurity:

    @pytest.mark.parametrize(
        "status_code",
        [400, 401, 403, 404, 409, 422, 429, 500, 503],
    )
    def test_sensitive_http_detail_not_exposed(
        self, test_app, status_code
    ):

        @test_app.get("/failure")
        async def failure():

            raise HTTPException(
                status_code=status_code,
                detail=SECRET,
            )

        client = TestClient(test_app)

        response = client.get("/failure")

        assert response.status_code == status_code
        assert SECRET not in response.text

        assert response.json()["success"] is False

        assert (
            response.json()["error"]["code"]
            == f"HTTP_{status_code}"
        )

    def test_structured_http_detail_not_exposed(
        self, test_app
    ):

        @test_app.get("/failure")
        async def failure():

            raise HTTPException(
                status_code=400,
                detail={
                    "password": SECRET,
                    "token": SECRET,
                },
            )

        response = TestClient(test_app).get(
            "/failure"
        )

        assert response.status_code == 400
        assert SECRET not in response.text

    def test_authentication_header_preserved(
        self, test_app
    ):

        @test_app.get("/protected")
        async def protected():

            raise HTTPException(
                status_code=401,
                detail=SECRET,
                headers={
                    "WWW-Authenticate": "Bearer",
                },
            )

        response = TestClient(test_app).get(
            "/protected"
        )

        assert response.status_code == 401

        assert (
            response.headers["WWW-Authenticate"]
            == "Bearer"
        )

        assert SECRET not in response.text

    def test_method_allow_header_preserved(
        self, test_app
    ):

        @test_app.get("/resource")
        async def resource():
            return {"success": True}

        response = TestClient(test_app).post(
            "/resource"
        )

        assert response.status_code == 405
        assert "GET" in response.headers["Allow"]


# ============================================================
# Custom application exception security
# ============================================================


class TestApplicationExceptionSecurity:

    @pytest.mark.parametrize(
        "exception_class, status_code, error_code",
        [
            (
                ResourceNotFoundException,
                404,
                "RESOURCE_NOT_FOUND",
            ),
            (
                DataValidationException,
                422,
                "DATA_VALIDATION_ERROR",
            ),
            (
                DataFlowException,
                400,
                "APPLICATION_ERROR",
            ),
        ],
    )
    def test_private_message_not_exposed(
        self,
        test_app,
        exception_class,
        status_code,
        error_code,
    ):

        @test_app.get("/failure")
        async def failure():
            raise exception_class(SECRET)

        response = TestClient(test_app).get(
            "/failure"
        )

        assert response.status_code == status_code
        assert SECRET not in response.text

        assert (
            response.json()["error"]["code"]
            == error_code
        )

    def test_unknown_error_code_not_exposed(
        self, test_app
    ):

        @test_app.get("/failure")
        async def failure():

            raise DataFlowException(
                message=SECRET,
                error_code=SECRET,
            )

        response = TestClient(test_app).get(
            "/failure"
        )

        assert response.status_code == 400
        assert SECRET not in response.text

        assert (
            response.json()["error"]["code"]
            == "APPLICATION_ERROR"
        )

    def test_application_server_error_sanitized(
        self, test_app
    ):

        @test_app.get("/failure")
        async def failure():

            raise DataFlowException(
                message=SECRET,
                status_code=500,
                error_code=SECRET,
            )

        response = TestClient(test_app).get(
            "/failure"
        )

        assert response.status_code == 500
        assert SECRET not in response.text

        assert (
            response.json()["error"]["code"]
            == "INTERNAL_SERVER_ERROR"
        )


# ============================================================
# Request validation security
# ============================================================


class TestRequestValidationSecurity:

    def test_invalid_credentials_not_exposed(
        self, test_app
    ):

        @test_app.post("/login")
        async def login(data: LoginRequest):
            return {"success": True}

        response = TestClient(test_app).post(
            "/login",
            json={
                "email": "invalid-email",
                "password": SECRET,
            },
        )

        assert response.status_code == 422
        assert SECRET not in response.text

        assert (
            response.json()["error"]["code"]
            == "VALIDATION_ERROR"
        )

    def test_unexpected_sensitive_field_not_exposed(
        self, test_app
    ):

        @test_app.post("/login")
        async def login(data: LoginRequest):
            return {"success": True}

        response = TestClient(test_app).post(
            "/login",
            json={
                "email": "test@example.com",
                "password": SECRET,
                "private_key": SECRET,
            },
        )

        assert response.status_code == 422
        assert SECRET not in response.text


# ============================================================
# Internal exception security
# ============================================================


class TestInternalExceptionSecurity:

    def test_internal_error_not_exposed(
        self, test_app
    ):

        @test_app.get("/failure")
        async def failure():
            raise RuntimeError(SECRET)

        client = TestClient(
            test_app,
            raise_server_exceptions=False,
        )

        response = client.get("/failure")

        assert response.status_code == 500
        assert SECRET not in response.text

        assert (
            response.json()["error"]["code"]
            == "INTERNAL_SERVER_ERROR"
        )

    def test_internal_exception_logging_is_safe(
        self, test_app
    ):

        @test_app.get("/failure/{identifier}")
        async def failure(identifier: str):
            raise RuntimeError(SECRET)

        client = TestClient(
            test_app,
            raise_server_exceptions=False,
        )

        with patch(
            "app.core.exception_handlers.logger.error"
        ) as mocked_logger:

            response = client.get(
                f"/failure/{SECRET}"
            )

            assert response.status_code == 500

            mocked_logger.assert_called_once()

            args, kwargs = mocked_logger.call_args

            assert SECRET not in str(args)
            assert SECRET not in str(kwargs)

            assert not kwargs.get("exc_info")

            assert (
                "/failure/{identifier}" in args
            )


# ============================================================
# Safe route logging
# ============================================================


class TestSafeRouteLogging:

    def test_application_error_logs_route_template(
        self, test_app
    ):

        @test_app.get("/resource/{identifier}")
        async def resource(identifier: str):
            raise ResourceNotFoundException(SECRET)

        with patch(
            "app.core.exception_handlers.logger.warning"
        ) as mocked_logger:

            response = TestClient(test_app).get(
                f"/resource/{SECRET}"
            )

            assert response.status_code == 404

            mocked_logger.assert_called_once()

            args, kwargs = mocked_logger.call_args

            assert SECRET not in str(args)
            assert SECRET not in str(kwargs)

            assert (
                "/resource/{identifier}" in args
            )

    def test_unmatched_route_logging_is_safe(self):

        from app.main import app

        with patch(
            "app.main.logger.info"
        ) as mocked_logger:

            response = TestClient(app).get(
                f"/unknown/{SECRET}"
            )

            assert response.status_code == 404

            mocked_logger.assert_called()

            assert SECRET not in str(
                mocked_logger.call_args_list
            )

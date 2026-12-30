
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import app
from app.core.exceptions import ResourceNotFoundException
from app.core.exception_handlers import register_exception_handlers


def test_not_found_error():
    client = TestClient(app)

    response = client.get("/nonexistent")

    assert response.status_code == 404
    assert response.json()["success"] is False
    assert response.json()["error"]["code"] == "HTTP_404"


def test_method_not_allowed():
    client = TestClient(app)

    response = client.post("/api/v1/health")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "HTTP_405"


def test_validation_error():
    test_app = FastAPI()
    register_exception_handlers(test_app)

    @test_app.get("/items/{item_id}")
    async def get_item(item_id: int):
        return {"item_id": item_id}

    client = TestClient(test_app)

    response = client.get("/items/invalid")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_custom_exception():
    test_app = FastAPI()
    register_exception_handlers(test_app)

    @test_app.get("/resource")
    async def get_resource():
        raise ResourceNotFoundException()

    client = TestClient(test_app)

    response = client.get("/resource")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_internal_server_error():
    test_app = FastAPI(debug=False)
    register_exception_handlers(test_app)

    @test_app.get("/failure")
    async def failure():
        raise RuntimeError("Simulated server failure")

    client = TestClient(
        test_app,
        raise_server_exceptions=False
    )

    response = client.get("/failure")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_SERVER_ERROR"
    assert "Simulated server failure" not in response.text

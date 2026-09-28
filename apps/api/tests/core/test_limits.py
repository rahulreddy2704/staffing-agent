"""Request body limits apply before anything (authentication included) reads the body."""

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.core.limits import BodySizeLimitMiddleware
from tests.support import API


def make_client() -> TestClient:
    app = FastAPI()
    app.add_middleware(BodySizeLimitMiddleware, routes=[("/upload", 100)], default=10)

    @app.post("/upload")
    async def upload(request: Request) -> dict[str, int]:
        return {"size": len(await request.body())}

    @app.post("/json")
    async def json_body(request: Request) -> dict[str, int]:
        return {"size": len(await request.body())}

    return TestClient(app)


def test_bodies_within_the_route_limit_pass():
    client = make_client()
    assert client.post("/upload", content=b"x" * 100).json() == {"size": 100}
    assert client.post("/json", content=b"x" * 10).json() == {"size": 10}


def test_oversized_bodies_are_refused_by_content_length():
    client = make_client()
    response = client.post("/upload", content=b"x" * 101)
    assert response.status_code == 413
    assert "too large" in response.json()["detail"]
    assert client.post("/json", content=b"x" * 11).status_code == 413


def test_chunked_bodies_are_counted_while_streaming():
    client = make_client()

    def chunks():
        for _ in range(20):
            yield b"x" * 10

    assert client.post("/upload", content=chunks()).status_code == 413


def test_the_app_refuses_large_bodies_before_authentication(client):
    response = client.post(f"{API}/auth/login", content=b"x" * (2 * 1024 * 1024))
    assert response.status_code == 413

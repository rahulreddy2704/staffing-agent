"""Writes from another site are refused; the app's own origin and non-browser clients are not."""

import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.core.config import get_settings
from app.core.csrf import OriginCheckMiddleware


def ok(request):
    return PlainTextResponse("done")


@pytest.fixture
def client():
    app = Starlette(routes=[Route("/", ok, methods=["GET", "POST"])])
    app.add_middleware(OriginCheckMiddleware)
    return TestClient(app)


def test_a_write_from_another_site_is_refused(client):
    response = client.post("/", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403


def test_a_write_from_the_app_itself_goes_through(client):
    response = client.post("/", headers={"Origin": get_settings().web_app_url})
    assert response.status_code == 200


def test_a_write_without_an_origin_goes_through(client):
    assert client.post("/").status_code == 200


def test_a_bearer_token_write_goes_through_from_any_origin(client):
    response = client.post(
        "/", headers={"Origin": "https://evil.example", "Authorization": "Bearer x"}
    )
    assert response.status_code == 200


def test_reads_from_another_site_go_through(client):
    assert client.get("/", headers={"Origin": "https://evil.example"}).status_code == 200

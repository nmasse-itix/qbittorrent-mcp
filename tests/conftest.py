"""Shared fixtures: a fake qBittorrent WebUI, mocked at the httpx level by respx."""

from urllib.parse import parse_qs

import httpx
import pytest
import respx

HOST = "http://qbt.test"
USERNAME = "admin"
PASSWORD = "secret"
CREDENTIALS = {"host": HOST, "username": USERNAME, "password": PASSWORD}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def qbt():
    """A respx router for the fake WebUI. Every request must match a route."""
    with respx.mock(base_url=HOST, assert_all_called=False) as router:
        yield router


# qBittorrent v4 answers a successful login with 200, v5 with 204
@pytest.fixture(params=[200, 204], ids=["v4", "v5"])
def login(qbt, request):
    """A login route that succeeds and sets the SID cookie."""
    return qbt.post("/api/v2/auth/login").mock(
        return_value=httpx.Response(request.param, headers={"Set-Cookie": "SID=abc123; path=/"})
    )


def form(call):
    """Decode the url-encoded form body of a recorded call."""
    return {k: v[0] for k, v in parse_qs(call.request.content.decode(), keep_blank_values=True).items()}

import json

import httpx
import pytest
import respx

import api
from conftest import CREDENTIALS, HOST, PASSWORD, USERNAME, form

pytestmark = pytest.mark.anyio


async def test_client_is_logged_in_and_sends_credentials(login):
    async with api.qbittorrent_client(HOST, USERNAME, PASSWORD) as client:
        assert client is not None
        assert client.cookies["SID"] == "abc123"

    assert form(login.calls.last) == {"username": USERNAME, "password": PASSWORD}


# Python's cookie jar treats IP addresses and dotless host names specially:
# check that the SID still goes back to the WebUI
@pytest.mark.parametrize("host", ["http://qbt.test", "http://127.0.0.1:8080", "http://localhost:8080"])
async def test_sid_is_sent_with_the_next_request(host):
    with respx.mock(base_url=host) as router:
        router.post("/api/v2/auth/login").mock(
            return_value=httpx.Response(200, text="Ok.", headers={"Set-Cookie": "SID=abc123; HttpOnly; path=/; SameSite=Strict"}))
        version = router.get("/api/v2/app/version").mock(return_value=httpx.Response(200, text="v5.1.2"))

        assert await api.get_application_version_api(host=host, username=USERNAME, password=PASSWORD) == "v5.1.2"
        assert version.calls.last.request.headers["Cookie"] == "SID=abc123"


async def test_login_rejected_with_403(qbt):
    qbt.post("/api/v2/auth/login").mock(return_value=httpx.Response(403))

    async with api.qbittorrent_client(HOST, USERNAME, PASSWORD) as client:
        assert client is None


async def test_login_wrong_password_on_v4_has_no_cookie(qbt):
    # qBittorrent v4 answers a wrong password with 200 "Fails." and no cookie
    qbt.post("/api/v2/auth/login").mock(return_value=httpx.Response(200, text="Fails."))

    async with api.qbittorrent_client(HOST, USERNAME, PASSWORD) as client:
        assert client is None


@pytest.mark.parametrize("call", [
    lambda: api.delete_torrent_api("h1", **CREDENTIALS),
    lambda: api.pause_torrent_api("h1", **CREDENTIALS),
    lambda: api.get_torrent_list_api(**CREDENTIALS),
    lambda: api.add_torrent_api("/tmp/x.torrent", **CREDENTIALS),
    lambda: api.search_torrents_api("ubuntu", **CREDENTIALS),
], ids=["delete", "pause", "list", "add", "search"])
async def test_failed_login_stops_before_any_other_request(qbt, call):
    login = qbt.post("/api/v2/auth/login").mock(return_value=httpx.Response(403))

    result = await call()

    assert "Login failed" in result
    # Only the login was sent: any other request would fail on an unmatched route
    assert len(qbt.calls) == 1 and login.called


async def test_login_happens_once_per_call(qbt, login):
    qbt.post("/api/v2/torrents/stop").mock(return_value=httpx.Response(200))

    await api.pause_torrent_api("h1", **CREDENTIALS)

    assert login.call_count == 1


async def test_network_error_during_login_is_reported(qbt):
    qbt.post("/api/v2/auth/login").mock(side_effect=httpx.ConnectError("connection refused"))

    assert await api.pause_torrent_api("h1", **CREDENTIALS) == "Error: connection refused"
    assert json.loads(await api.search_torrents_api("ubuntu", **CREDENTIALS)) == {"error": "Error: connection refused"}

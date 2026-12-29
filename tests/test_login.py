import httpx
import pytest

import api
from conftest import CREDENTIALS, HOST, PASSWORD, USERNAME, form

pytestmark = pytest.mark.anyio


async def test_login_returns_cookies_and_sends_credentials(login):
    cookies = await api.login_to_qbittorrent(USERNAME, PASSWORD, HOST)

    assert cookies["SID"] == "abc123"
    assert form(login.calls.last) == {"username": USERNAME, "password": PASSWORD}


async def test_login_rejected_with_403(qbt):
    qbt.post("/api/v2/auth/login").mock(return_value=httpx.Response(403))

    assert await api.login_to_qbittorrent(USERNAME, PASSWORD, HOST) is None


async def test_login_wrong_password_on_v4_has_no_cookie(qbt):
    # qBittorrent v4 answers a wrong password with 200 "Fails." and no cookie
    qbt.post("/api/v2/auth/login").mock(return_value=httpx.Response(200, text="Fails."))

    assert not await api.login_to_qbittorrent(USERNAME, PASSWORD, HOST)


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

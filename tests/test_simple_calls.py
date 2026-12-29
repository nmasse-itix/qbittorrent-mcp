"""Functions that send one request and turn the status code into a message."""

import httpx
import pytest

import api
from conftest import CREDENTIALS, form

pytestmark = pytest.mark.anyio

# (function, arguments, endpoint, expected form, success message, failure message prefix)
CASES = [
    (api.delete_torrent_api, {"hashes": "h1|h2"}, "/api/v2/torrents/delete",
     {"hashes": "h1|h2", "deleteFiles": "false"},
     "Successfully deleted specified torrent: h1|h2", "Failed to delete torrent, HTTP status code: 500"),
    (api.delete_torrent_api, {"hashes": "all", "delete_files": True}, "/api/v2/torrents/delete",
     {"hashes": "all", "deleteFiles": "true"},
     "Successfully deleted all torrents", "Failed to delete torrent, HTTP status code: 500"),
    (api.pause_torrent_api, {"hashes": "h1"}, "/api/v2/torrents/stop", {"hashes": "h1"},
     "Successfully paused specified torrent: h1", "Failed to pause torrent: status code 500"),
    (api.pause_torrent_api, {"hashes": "all"}, "/api/v2/torrents/stop", {"hashes": "all"},
     "Successfully paused all torrents", "Failed to pause torrent: status code 500"),
    (api.resume_torrent_api, {"hashes": "h1"}, "/api/v2/torrents/start", {"hashes": "h1"},
     "Successfully resumed specified torrent: h1", "Failed to resume torrent: status code 500"),
    (api.resume_torrent_api, {"hashes": "all"}, "/api/v2/torrents/start", {"hashes": "all"},
     "Successfully resumed all torrents", "Failed to resume torrent: status code 500"),
    (api.set_global_download_limit_api, {"limit": 1024}, "/api/v2/transfer/setDownloadLimit", {"limit": "1024"},
     "Successfully set speed limit: 1024", "Failed to set speed limit: status code 500"),
    (api.set_global_upload_limit_api, {"limit": 2048}, "/api/v2/transfer/setUploadLimit", {"limit": "2048"},
     "Successfully set speed limit: 2048", "Failed to set speed limit: status code 500"),
    (api.set_file_priority_api, {"hash": "h1", "id": "0|2", "priority": 7}, "/api/v2/torrents/filePrio",
     {"hash": "h1", "id": "0|2", "priority": "7"},
     "Successfully set file priority: h1:0|2:7", "Failed to set file priority: status code 500"),
    (api.set_torrent_download_limit_api, {"hash": "h1", "limit": 100}, "/api/v2/torrents/setDownloadLimit",
     {"hashes": "h1", "limit": "100"},
     "Successfully set torrent download speed limit: h1:100",
     "Failed to set torrent download speed limit: status code 500"),
    (api.set_torrent_upload_limit_api, {"hash": "h1", "limit": 200}, "/api/v2/torrents/setUploadLimit",
     {"hashes": "h1", "limit": "200"},
     "Successfully set torrent upload speed limit: h1:200",
     "Failed to set torrent upload speed limit: status code 500"),
    (api.add_trackers_to_torrent_api, {"hash": "h1", "trackers": "udp://a:1\nhttp://b/announce"},
     "/api/v2/torrents/addTrackers", {"hash": "h1", "urls": "udp://a:1\nhttp://b/announce"},
     "Successfully added trackers: h1:udp://a:1\nhttp://b/announce", "Failed to add trackers: status code 500"),
    (api.add_torrent_tags_api, {"hash": "h1|h2", "tags": "tv,hd"}, "/api/v2/torrents/addTags",
     {"hashes": "h1|h2", "tags": "tv,hd"},
     "Successfully added torrent tags: h1|h2:tv,hd", "Failed to add torrent tags: status code 500"),
]
IDS = [f"{c[0].__name__}-{i}" for i, c in enumerate(CASES)]


@pytest.mark.parametrize("function,kwargs,endpoint,expected_form,ok,_", CASES, ids=IDS)
async def test_success(qbt, login, function, kwargs, endpoint, expected_form, ok, _):
    route = qbt.post(endpoint).mock(return_value=httpx.Response(200))

    assert await function(**kwargs, **CREDENTIALS) == ok
    assert form(route.calls.last) == expected_form
    assert route.calls.last.request.headers["Cookie"] == "SID=abc123"


@pytest.mark.parametrize("function,kwargs,endpoint,_f,_o,failure", CASES, ids=IDS)
async def test_failure(qbt, login, function, kwargs, endpoint, _f, _o, failure):
    qbt.post(endpoint).mock(return_value=httpx.Response(500, text="boom"))

    assert (await function(**kwargs, **CREDENTIALS)).startswith(failure)


@pytest.mark.parametrize("function,kwargs,endpoint", [c[:3] for c in CASES], ids=IDS)
async def test_network_error(qbt, login, function, kwargs, endpoint):
    qbt.post(endpoint).mock(side_effect=httpx.ConnectError("connection refused"))

    assert await function(**kwargs, **CREDENTIALS) == "Error: connection refused"


async def test_delete_failure_relays_json_body(qbt, login):
    qbt.post("/api/v2/torrents/delete").mock(return_value=httpx.Response(400, json={"reason": "bad"}))

    result = await api.delete_torrent_api("h1", **CREDENTIALS)

    assert result == "Failed to delete torrent, HTTP status code: 400, response body: {'reason': 'bad'}"


async def test_application_version(qbt, login):
    qbt.get("/api/v2/app/version").mock(return_value=httpx.Response(200, text="v5.1.2\n"))

    assert await api.get_application_version_api(**CREDENTIALS) == "v5.1.2"


async def test_application_version_failure(qbt, login):
    qbt.get("/api/v2/app/version").mock(return_value=httpx.Response(403))

    assert await api.get_application_version_api(**CREDENTIALS) == \
        "Failed to get qBittorrent version: status code 403"


async def test_trackers_exclude_dht_pex_and_lsd(qbt, login):
    route = qbt.get("/api/v2/torrents/trackers").mock(return_value=httpx.Response(200, json=[
        {"url": "** [DHT] **", "status": 2}, {"url": "** [PeX] **", "status": 2},
        {"url": "** [LSD] **", "status": 2},
        {"url": "udp://tracker.test:1337/announce", "status": 2},
        {"url": "https://other.test/announce", "status": 4},
    ]))

    result = await api.get_torrent_trackers_urls("h1", **CREDENTIALS)

    assert result == "udp://tracker.test:1337/announce,https://other.test/announce"
    assert route.calls.last.request.url.params["hash"] == "h1"


@pytest.mark.parametrize("trackers,message", [
    ([], "This torrent has no trackers"),
    ([{"url": "** [DHT] **"}], "This torrent has no valid tracker URLs"),
])
async def test_trackers_empty(qbt, login, trackers, message):
    qbt.get("/api/v2/torrents/trackers").mock(return_value=httpx.Response(200, json=trackers))

    assert await api.get_torrent_trackers_urls("h1", **CREDENTIALS) == message


async def test_trackers_unknown_torrent(qbt, login):
    qbt.get("/api/v2/torrents/trackers").mock(return_value=httpx.Response(404))

    assert await api.get_torrent_trackers_urls("nope", **CREDENTIALS) == \
        "Failed to get torrent trackers: status code 404"

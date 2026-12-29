import json

import httpx
import pytest

import api
from conftest import CREDENTIALS, form

pytestmark = pytest.mark.anyio

GB = 1024**3


@pytest.fixture(autouse=True)
def no_delay(monkeypatch):
    monkeypatch.setattr(api, "SEARCH_RETRY_DELAY_SECONDS", 0)


@pytest.fixture
def start(qbt, login):
    return qbt.post("/api/v2/search/start").mock(return_value=httpx.Response(200, json={"id": 42}))


def results(status, torrents):
    return httpx.Response(200, json={"status": status, "results": torrents, "total": len(torrents)})


def torrent(name, seeders, size_gb=1):
    return {"fileName": name, "nbSeeders": seeders, "fileSize": int(size_gb * GB)}


async def test_start_sends_pattern_category_and_plugins(qbt, start):
    qbt.post("/api/v2/search/results").mock(return_value=results("Stopped", []))

    await api.search_torrents_api("ubuntu", category="software", plugins="piratebay", **CREDENTIALS)

    assert form(start.calls.last) == {"pattern": "ubuntu", "category": "software", "plugins": "piratebay"}


async def test_finished_search_is_filtered_sorted_and_capped(qbt, start):
    found = [torrent(f"small-{i}", seeders=i) for i in range(15)] + [torrent("huge", 999, size_gb=50)]
    route = qbt.post("/api/v2/search/results").mock(return_value=results("Stopped", found))

    result = json.loads(await api.search_torrents_api("ubuntu", max_size_gb=5, **CREDENTIALS))

    assert route.call_count == 1
    assert form(route.calls.last)["id"] == "42"
    assert result["search_id"] == 42
    assert result["total_results"] == 16
    assert result["filtered_results"] == 15
    assert [t["nbSeeders"] for t in result["results"]] == list(range(14, 4, -1))


async def test_running_search_returns_after_three_attempts_with_results(qbt, start):
    route = qbt.post("/api/v2/search/results").mock(side_effect=[
        results("Running", []),
        results("Running", [torrent("a", 1)]),
        results("Running", [torrent("a", 1), torrent("b", 2)]),
    ])

    result = json.loads(await api.search_torrents_api("ubuntu", **CREDENTIALS))

    assert route.call_count == 3
    assert [t["fileName"] for t in result["results"]] == ["b", "a"]


async def test_search_times_out_without_results(qbt, start):
    route = qbt.post("/api/v2/search/results").mock(return_value=results("Running", []))

    result = json.loads(await api.search_torrents_api("ubuntu", **CREDENTIALS))

    assert route.call_count == api.SEARCH_MAX_RETRIES
    assert result == {"error": "Search timed out, no results obtained", "search_id": 42, "status": "Running"}


async def test_finished_search_without_results(qbt, start):
    qbt.post("/api/v2/search/results").mock(return_value=results("Stopped", []))

    result = json.loads(await api.search_torrents_api("nothing", **CREDENTIALS))

    assert result["results"] == [] and result["total_results"] == 0


async def test_start_failure(qbt, login):
    qbt.post("/api/v2/search/start").mock(return_value=httpx.Response(409, text="Too many searches"))

    result = json.loads(await api.search_torrents_api("ubuntu", **CREDENTIALS))

    assert result == {"error": "Failed to start search: status code 409", "response": "Too many searches"}


async def test_start_without_search_id(qbt, login):
    qbt.post("/api/v2/search/start").mock(return_value=httpx.Response(200, json={}))

    result = json.loads(await api.search_torrents_api("ubuntu", **CREDENTIALS))

    assert result["error"] == "Could not obtain search ID"


async def test_results_failure(qbt, start):
    qbt.post("/api/v2/search/results").mock(return_value=httpx.Response(404, text="Not found"))

    result = json.loads(await api.search_torrents_api("ubuntu", **CREDENTIALS))

    assert result["error"] == "Failed to get search results: status code 404"


async def test_network_error_is_reported(qbt, login):
    qbt.post("/api/v2/search/start").mock(side_effect=httpx.ConnectError("connection refused"))

    result = json.loads(await api.search_torrents_api("ubuntu", **CREDENTIALS))

    assert result == {"error": "Error: connection refused"}

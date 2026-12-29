from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

import api
from conftest import CREDENTIALS

pytestmark = pytest.mark.anyio


def torrents(n):
    return [
        {"name": f"torrent-{i}", "state": "uploading", "progress": 1, "dlspeed": 0,
         "upspeed": 2048, "size": 2 * 1024**3, "hash": f"hash{i}"}
        for i in range(n)
    ]


@pytest.fixture
def info(qbt, login):
    return qbt.get("/api/v2/torrents/info").mock(return_value=httpx.Response(200, json=torrents(30)))


def query(route):
    return {k: v[0] for k, v in parse_qs(urlsplit(str(route.calls.last.request.url)).query, keep_blank_values=True).items()}


async def test_unknown_filter_is_rejected_without_any_request(qbt):
    result = await api.get_torrent_list_api(filter="pausd", **CREDENTIALS)

    assert result.startswith("Invalid filter 'pausd'")
    assert "stalled_downloading" in result
    assert not qbt.calls


@pytest.mark.parametrize("given,sent", [
    ("paused", "stopped"), ("resumed", "running"), (" Seeding ", "seeding"), ("", "all"),
])
async def test_filter_is_normalized(info, given, sent):
    await api.get_torrent_list_api(filter=given, **CREDENTIALS)

    assert query(info)["filter"] == sent


async def test_empty_category_and_tag_are_not_sent(info):
    await api.get_torrent_list_api(**CREDENTIALS)

    # An empty value would mean "uncategorized" / "untagged" to qBittorrent
    assert query(info) == {"filter": "all", "sort": "added_on", "reverse": "true"}


async def test_category_tag_and_sort_are_sent(info):
    result = await api.get_torrent_list_api(
        filter="seeding", category="tv", tag="hd", sort="name", reverse=False, **CREDENTIALS)

    assert query(info) == {"filter": "seeding", "category": "tv", "tag": "hd",
                           "sort": "name", "reverse": "false"}
    assert "(filter=seeding, category=tv, tag=hd, sort=name asc)" in result


async def test_default_page_and_summary(info):
    result = await api.get_torrent_list_api(**CREDENTIALS)

    assert result.startswith("Showing 1-20 of 30 torrents (filter=all, sort=added_on desc)")
    assert "torrent-19" in result and "torrent-20" not in result


async def test_torrent_block_format(info):
    result = await api.get_torrent_list_api(limit=1, **CREDENTIALS)

    assert result.split("\n\n")[1] == (
        "[uploading] torrent-0\n"
        "  Progress: 100.0% | Size: 2.00 GB\n"
        "  DL: 0.0 KB/s | UP: 2.0 KB/s\n"
        "  Hash: hash0"
    )


async def test_offset_paginates(info):
    result = await api.get_torrent_list_api(limit=5, offset=25, **CREDENTIALS)

    assert result.startswith("Showing 26-30 of 30 torrents")
    assert "torrent-25" in result and "torrent-24" not in result


@pytest.mark.parametrize("limit,shown", [(0, 1), (-5, 1), (1000, api.TORRENT_LIST_MAX_LIMIT)])
async def test_limit_is_clamped(qbt, login, limit, shown):
    qbt.get("/api/v2/torrents/info").mock(return_value=httpx.Response(200, json=torrents(150)))

    result = await api.get_torrent_list_api(limit=limit, **CREDENTIALS)

    assert result.startswith(f"Showing 1-{shown} of 150 torrents")


async def test_negative_offset_starts_at_first_torrent(info):
    result = await api.get_torrent_list_api(limit=1, offset=-3, **CREDENTIALS)

    assert result.startswith("Showing 1-1 of 30 torrents")


async def test_offset_past_the_end(info):
    result = await api.get_torrent_list_api(offset=30, **CREDENTIALS)

    assert result == "No torrents at offset 30, only 30 matched (filter=all, sort=added_on desc)"


async def test_no_torrent(qbt, login):
    qbt.get("/api/v2/torrents/info").mock(return_value=httpx.Response(200, json=[]))

    result = await api.get_torrent_list_api(filter="errored", **CREDENTIALS)

    assert result == "No torrents found (filter=errored, sort=added_on desc)"


async def test_api_error_message_is_relayed(qbt, login):
    qbt.get("/api/v2/torrents/info").mock(return_value=httpx.Response(400, text="Invalid sort field\n"))

    result = await api.get_torrent_list_api(sort="bogus", **CREDENTIALS)

    assert result == "Failed to get torrent list: status code 400: Invalid sort field"

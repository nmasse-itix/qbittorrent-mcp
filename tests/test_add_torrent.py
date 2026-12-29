import json

import httpx
import pytest

import api
from conftest import CREDENTIALS

pytestmark = pytest.mark.anyio


@pytest.fixture
def add(qbt, login):
    return qbt.post("/api/v2/torrents/add").mock(return_value=httpx.Response(200, text="Ok."))


@pytest.fixture
def torrent_file(tmp_path):
    path = tmp_path / "ubuntu.torrent"
    path.write_bytes(b"d8:announce0:e")
    return path


@pytest.mark.parametrize("make_query", [
    lambda p: str(p),
    lambda p: f"  {p}\n",
    lambda p: json.dumps([str(p)]),
    lambda p: json.dumps({"file_paths": [str(p)]}),
], ids=["plain-path", "padded-path", "json-list", "json-object"])
async def test_query_formats(add, torrent_file, make_query):
    result = await api.add_torrent_api(make_query(torrent_file), **CREDENTIALS)

    assert result == "Successfully added torrent file: ubuntu.torrent"
    request = add.calls.last.request
    assert b'name="torrents"; filename="ubuntu.torrent"' in request.content
    assert b"d8:announce0:e" in request.content
    assert request.headers["Cookie"] == "SID=abc123"


async def test_several_files_and_a_missing_one(add, tmp_path, torrent_file):
    other = tmp_path / "debian.torrent"
    other.write_bytes(b"d8:announce0:e")
    missing = tmp_path / "missing.torrent"

    result = await api.add_torrent_api(json.dumps([str(torrent_file), str(missing), str(other)]), **CREDENTIALS)

    assert result.splitlines() == [
        "Successfully added torrent file: ubuntu.torrent",
        f"File does not exist: {missing}",
        "Successfully added torrent file: debian.torrent",
    ]
    assert add.call_count == 2


@pytest.mark.parametrize("query", [json.dumps({"path": "x"}), json.dumps(42)])
async def test_unrecognized_json(qbt, login, query):
    result = await api.add_torrent_api(query, **CREDENTIALS)

    assert result == "Error: JSON format not recognized, please provide required format"


@pytest.mark.parametrize("query", ["[]", json.dumps({"file_paths": []})])
async def test_no_file(qbt, login, query):
    assert await api.add_torrent_api(query, **CREDENTIALS) == "Error: No torrent file path provided"


@pytest.mark.parametrize("status,message", [
    (415, "Invalid torrent file: ubuntu.torrent"),
    (500, "Failed to add torrent file ubuntu.torrent: status code 500"),
])
async def test_add_failures(qbt, login, torrent_file, status, message):
    qbt.post("/api/v2/torrents/add").mock(return_value=httpx.Response(status))

    assert await api.add_torrent_api(str(torrent_file), **CREDENTIALS) == message


async def test_query_is_logged_at_debug_level(add, torrent_file, caplog, monkeypatch):
    # The logger does not propagate to the root logger: let caplog see it
    monkeypatch.setattr(api.logger, "propagate", True)
    caplog.set_level("DEBUG", logger="qbittorrent_mcp")

    await api.add_torrent_api(str(torrent_file), **CREDENTIALS)

    assert f"Received query: {torrent_file}" in caplog.text

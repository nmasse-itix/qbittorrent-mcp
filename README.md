# qBittorrent MCP Service

qBittorrent MCP is a service based on FastMCP that provides functional interfaces for interacting with the qBittorrent WebUI API.

## Feature List

This service provides the following features:

### Torrent Management
- `add_torrent`: Add torrent files to qBittorrent
- `delete_torrent`: Delete specified torrents (optionally delete files)
- `pause_torrent`: Pause torrent downloads
- `resume_torrent`: Resume torrent downloads
- `get_torrent_list`: Get list of all torrents
- `search_torrents`: Search torrents

### Trackers and Tags
- `get_torrent_trackers`: Get tracker list for a torrent
- `add_trackers_to_torrent`: Add new trackers to a torrent
- `add_torrent_tags`: Add tags to a torrent

### Speed and Priority Control
- `set_global_download_limit`: Set global download speed limit
- `set_global_upload_limit`: Set global upload speed limit
- `set_torrent_download_limit`: Set download speed limit for a specific torrent
- `set_torrent_upload_limit`: Set upload speed limit for a specific torrent
- `set_file_priority`: Set download priority for a specific file

### System Information
- `get_application_version`: Get qBittorrent application version

## Configuration

The service is configured through environment variables:

| Variable | Default | Description |
|---|---|---|
| `QBITTORRENT_HOST` | `http://127.0.0.1:8080` | qBittorrent WebUI URL |
| `QBITTORRENT_USERNAME` | `admin` | qBittorrent WebUI username |
| `QBITTORRENT_PASSWORD` | `adminadmin` | qBittorrent WebUI password |
| `QBITTORRENT_DEBUG` | unset | Set to `1`, `true`, `yes` or `on` to log debug messages, such as the queries received by `add_torrent` |
| `MCP_TRANSPORT` | `stdio` | MCP transport: `stdio` or `streamable-http` |
| `MCP_HOST` | `127.0.0.1` | Listening address, with `streamable-http` only |
| `MCP_PORT` | `8000` | Listening port, with `streamable-http` only |

Logs are written to stderr, since stdout carries the MCP stdio transport.
Warnings are always logged; debug messages only when `QBITTORRENT_DEBUG` is set.

## Usage

1. Ensure required dependencies are installed:
   ```
   pip install httpx mcp
   ```

2. Run the MCP service over stdio:
   ```
   python main.py
   ```

   Or over Streamable HTTP, served at `http://127.0.0.1:8000/mcp`:
   ```
   MCP_TRANSPORT=streamable-http python main.py
   ```

   The HTTP transport is stateless and has no authentication. On a
   loopback address, the MCP SDK rejects requests whose `Host` header is
   not a loopback name; on any other address, that check is off.

## Development

The service is divided into two main files:
- `main.py`: Defines MCP service interface and configuration parameters
- `api.py`: Implements interaction logic with qBittorrent WebUI

### Tests

The unit tests in `tests/` cover `api.py`. They mock the qBittorrent WebUI
at the httpx level with [respx](https://lundberg.github.io/respx/), so no
qBittorrent instance is needed:

```
uv run pytest
```

They check the requests sent and the messages returned, not that the
mocked answers match a real qBittorrent.
```json
   "mcp_servers": [
        {
            "command": "uv",
            "args": [
                "--directory",
                "/workspace/PC-Canary/apps/qBittorrent/qbittorrent_mcp",
                "run",
                "qbittorrent.py"
            ]
        }
    ]
```

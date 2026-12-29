import httpx
import os
import json
import base64
import asyncio
import logging
import sys
from typing import Dict, List, Union, Optional

# Logging goes to stderr: stdout carries the MCP stdio transport.
# Debug messages are emitted only when QBITTORRENT_DEBUG is set to a true value.
logger = logging.getLogger("qbittorrent_mcp")
logger.propagate = False
_log_handler = logging.StreamHandler(sys.stderr)
_log_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
logger.addHandler(_log_handler)
logger.setLevel(
    logging.DEBUG
    if os.environ.get("QBITTORRENT_DEBUG", "").strip().lower() in ("1", "true", "yes", "on")
    else logging.WARNING
)

# Search constants
SEARCH_MAX_RETRIES = 10
SEARCH_RETRY_DELAY_SECONDS = 1.0

# Torrent list constants
TORRENT_LIST_DEFAULT_LIMIT = 20
TORRENT_LIST_MAX_LIMIT = 100

# Valid values for the 'filter' parameter of /api/v2/torrents/info (qBittorrent 5.x).
# An unknown value is NOT rejected by the API: it silently returns every torrent.
# It has to be validated here, otherwise a typo dumps the whole library.
TORRENT_FILTERS = (
    'all', 'downloading', 'seeding', 'completed', 'stopped', 'running',
    'active', 'inactive', 'stalled', 'stalled_uploading', 'stalled_downloading',
    'checking', 'moving', 'errored',
)

# Filters renamed in qBittorrent 5.0. The old names are still accepted by the API
# but match everything, so they are translated instead of being passed through.
TORRENT_FILTER_ALIASES = {
    'paused': 'stopped',
    'resumed': 'running',
}

async def login_to_qbittorrent(username, password, host):
    """
    Login to qBittorrent WebUI and get session cookie
    
    Args:
        username: Username
        password: Password
        host: qBittorrent WebUI host address
        
    Returns:
        Returns object containing session cookie on success, None on failure
    """
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{host}/api/v2/auth/login",
            data={"username": username, "password": password}
        )
    
        # qBittorrent v5.x returns 204, v4.x returns 200
        if response.status_code in (200, 204):
            return response.cookies
        return None

async def add_torrent_api(query: str, host: str, username: str, password: str) -> str:
    """
    Add torrent files to qBittorrent
    
    Args:
        query: Query string containing torrent file path
        host: qBittorrent WebUI host address
        username: Username
        password: Password
        
    Returns:
        Status and message of the add operation
    """
    logger.debug("Received query: %s", query)
    
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    
    try:
        try:
            data = json.loads(query)
        except json.JSONDecodeError:
            # If not valid JSON, assume single file path
            file_paths = [query.strip()]
        else:
            # JSON parsing succeeded, determine result type
            if isinstance(data, list):
                file_paths = data
            elif isinstance(data, dict) and "file_paths" in data:
                file_paths = data["file_paths"]
            else:
                return "Error: JSON format not recognized, please provide required format"
            
        if not file_paths:
            return "Error: No torrent file path provided"
        
        results = []
        async with httpx.AsyncClient() as client:
            for file_path in file_paths:
                if not os.path.exists(file_path):
                    results.append(f"File does not exist: {file_path}")
                    continue
                
                files = {}
                try:
                    with open(file_path, 'rb') as f:
                        file_content = f.read()
                        file_name = os.path.basename(file_path)
                        files = {'torrents': (file_name, file_content, 'application/x-bittorrent')}
                except Exception as e:
                    results.append(f"Error reading file {file_path}: {str(e)}")
                    continue
                
                # Explicitly set HTTP request headers
                headers = {
                    "Accept": "*/*",
                    "Host": host.replace('http://', '').replace('https://', '')
                }
                
                response = await client.post(
                    f"{host}/api/v2/torrents/add",
                    files=files,
                    cookies=cookies,
                    headers=headers
                )
                
                if response.status_code == 200:
                    results.append(f"Successfully added torrent file: {file_name}")
                elif response.status_code == 415:
                    results.append(f"Invalid torrent file: {file_name}")
                else:
                    results.append(f"Failed to add torrent file {file_name}: status code {response.status_code}")
        
        return "\n".join(results)
    except json.JSONDecodeError:
        return "Error: Query string is not valid JSON format"
    except Exception as e:
        return f"Error: {str(e)}"

async def delete_torrent_api(hashes: str, delete_files: bool = False, host: str = '', username: str = '', password: str = '') -> str:
    """
    Delete torrents from qBittorrent
    
    Args:
        hashes: Torrent hash values to delete, multiple hashes separated by |, or use 'all' to delete all torrents
        delete_files: If True, also delete downloaded files
        host: qBittorrent WebUI host address
        username: Username
        password: Password
        
    Returns:
        Result message of delete operation
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    
    try:
        # Prepare form data
        data = {
            "hashes": hashes,
            "deleteFiles": str(delete_files).lower()
        }
        
        # Set correct Content-Type header
        headers = {
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"
        }
        
        async with httpx.AsyncClient() as client:
            # Use data parameter instead of json parameter
            response = await client.post(
                f"{host}/api/v2/torrents/delete",
                data=data,  # Use data instead of json
                cookies=cookies,
                headers=headers
            )
            
            if response.status_code == 200:
                if hashes == "all":
                    return "Successfully deleted all torrents"
                else:
                    return f"Successfully deleted specified torrent: {hashes}"
            else:
                # Error handling
                logger.warning("Failed to delete torrent, HTTP status code: %s, response body: %s",
                               response.status_code, response.text)
                try:
                    return f"Failed to delete torrent, HTTP status code: {response.status_code}, response body: {response.json()}"
                except:
                    return f"Failed to delete torrent, HTTP status code: {response.status_code}, response body: {response.text}"
    except Exception as e:
        return f"Error: {str(e)}"

async def pause_torrent_api(hashes: str, host: str = '', username: str = '', password: str = '') -> str:
    """
    Pause torrents
    
    Args:
        hashes: Torrent hash values to pause, multiple hashes separated by |, or use 'all' to pause all torrents
        host: qBittorrent WebUI host address
        username: Username
        password: Password
        
    Returns:
        Result message of pause operation
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    
    try:
        params = {"hashes": hashes}
        
        headers = {
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"
        }
        
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/stop",
                data=params,
                cookies=cookies,
                headers=headers
            )
            
            if response.status_code == 200:
                if hashes == "all":
                    return "Successfully paused all torrents"
                else:
                    return f"Successfully paused specified torrent: {hashes}"
            else:
                return f"Failed to pause torrent: status code {response.status_code}"
    except Exception as e:
        return f"Error: {str(e)}"

async def resume_torrent_api(hashes: str, host: str = '', username: str = '', password: str = '') -> str:
    """
    Resume torrents
    
    Args:
        hashes: Torrent hash values to resume, multiple hashes separated by |, or use 'all' to resume all torrents
        host: qBittorrent WebUI host address
        username: Username
        password: Password
        
    Returns:
        Result message of resume operation
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    
    try:
        params = {"hashes": hashes}
        
        headers = {
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/start",
                data=params,
                cookies=cookies,
                headers=headers
            )
            
            if response.status_code == 200:
                if hashes == "all":
                    return "Successfully resumed all torrents"
                else:
                    return f"Successfully resumed specified torrent: {hashes}"
            else:
                return f"Failed to resume torrent: status code {response.status_code}"
    except Exception as e:
        return f"Error: {str(e)}" 
    
async def get_torrent_trackers_urls(hash: str, host: str = '', username: str = '', password: str = '') -> str:
    """
    Get torrent trackers
    
    Args:
        hash: Torrent hash value to get trackers for
        host: qBittorrent WebUI host address
        username: Username
        password: Password
    
    Returns:
        Formatted string containing torrent trackers
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    try:
        params = {"hash": hash}
        
        headers = {
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"
        }

        async with httpx.AsyncClient() as client:
            try:
                response = await client.get(
                    f"{host}/api/v2/torrents/trackers",
                    params=params,
                    cookies=cookies,
                    headers=headers
                )
            except Exception as e:
                return f"Error: {str(e)}"
            
            if response.status_code == 200:

                trackers = response.json()
                if not trackers:
                    return "This torrent has no trackers"
                
                # Extract all URLs
                tracker_urls = []
                for tracker in trackers:
                    url = tracker.get('url')
                    status = tracker.get('status')
                    msg = tracker.get('msg')
                    
                    # Exclude DHT, PeX, LSD and other special trackers, only get actual URLs
                    if not url.startswith('** ['):
                        tracker_urls.append(f"{url}")
                
                if not tracker_urls:
                    return "This torrent has no valid tracker URLs"
                
                return ",".join(tracker_urls)
            else:
                return f"Failed to get torrent trackers: status code {response.status_code}"
    except Exception as e:
        return f"Error: {str(e)}"
    
async def set_global_download_limit_api(limit: int, host: str = '', username: str = '', password: str = '') -> str:
    """
    Set global download speed limit
    
    Args:
        limit: Speed limit value, in bytes/second
        host: qBittorrent WebUI host address
        username: Username
        password: Password
    
    Returns:
        Result message of setting speed limit
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    try:
        params = {"limit": limit}
        
        headers = {
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/transfer/setDownloadLimit",
                data=params,
                cookies=cookies,
                headers=headers
            )
            
            if response.status_code == 200:
                return f"Successfully set speed limit: {limit}"
            else:
                return f"Failed to set speed limit: status code {response.status_code}"
    except Exception as e:
        return f"Error: {str(e)}" 
    
async def set_global_upload_limit_api(limit: int, host: str = '', username: str = '', password: str = '') -> str:
    """
    Set global upload speed limit
    
    Args:
        limit: Speed limit value, in bytes/second
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Result message of setting speed limit
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    try:
        params = {"limit": limit}
        
        headers = {
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"
        }

        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/transfer/setUploadLimit",
                data=params,
                cookies=cookies,
                headers=headers)
            if response.status_code == 200:
                return f"Successfully set speed limit: {limit}"
            else:
                return f"Failed to set speed limit: status code {response.status_code}"
    except Exception as e:
        return f"Error: {str(e)}" 
    
async def get_application_version_api(host: str = '', username: str = '', password: str = '') -> str:
    """
    Get qBittorrent version
    
    Returns:
        qBittorrent version
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    try:
        headers = {
            "Accept": "*/*",
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{host}/api/v2/app/version",
                cookies=cookies,
                headers=headers
            )
            if response.status_code == 200:
                return response.text.strip()
            else:
                return f"Failed to get qBittorrent version: status code {response.status_code}"
    except Exception as e:
        return f"Error: {str(e)}" 
    
async def set_file_priority_api(hash: str, id: str, priority: int, host: str = '', username: str = '', password: str = '') -> str:
    """
    Set file priority
    
    Args:
        hash: Torrent hash value
        id: correspond to file position inside the array returned by torrent contents API, e.g. id=0 for first file, id=1 for second file, etc.
        priority: 
        Value	Description
        0	Do not download
        1	Normal priority
        6	High priority
        7	Maximal priority
        
    Returns:
        Result message of setting file priority
        HTTP Status Code	Scenario
        400	Priority is invalid
        400	At least one file id is not a valid integer
        404	Torrent hash was not found
        409	Torrent metadata hasn't downloaded yet
        409	At least one file id was not found
        200	All other scenarios
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    try:
        params = {"hash": hash, "id": id, "priority": priority}
        
        headers = {
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/filePrio",
                data=params,
                cookies=cookies,
                headers=headers)
            if response.status_code == 200:
                return f"Successfully set file priority: {hash}:{id}:{priority}"
            else:
                return f"Failed to set file priority: status code {response.status_code}"
    except Exception as e:
        return f"Error: {str(e)}"

async def set_torrent_download_limit_api(hash: str, limit: int, host: str = '', username: str = '', password: str = '') -> str:
    """
    Set torrent download speed limit
    
    Args:
        hash: Torrent hash value
        limit: Speed limit value, in bytes/second
        host: qBittorrent WebUI host address
        username: Username
        password: Password
    
    Returns:
        Result message of setting torrent download speed limit
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    try:
        params = {"hashes": hash, "limit": limit}
        
        headers = {
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/setDownloadLimit",
                data=params,
                cookies=cookies,
                headers=headers)
            if response.status_code == 200:
                return f"Successfully set torrent download speed limit: {hash}:{limit}"
            else:
                return f"Failed to set torrent download speed limit: status code {response.status_code}"
    except Exception as e:
        return f"Error: {str(e)}"
    

async def set_torrent_upload_limit_api(hash: str, limit: int, host: str = '', username: str = '', password: str = '') -> str:
    """
    Set torrent upload speed limit
    
    Args:
        hash: Torrent hash value
        limit: Speed limit value, in bytes/second
        host: qBittorrent WebUI host address
        username: Username
        password: Password
    
    Returns:
        Result message of setting torrent upload speed limit
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    try:
        params = {"hashes": hash, "limit": limit}
        
        headers = {
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/setUploadLimit",
                data=params,
                cookies=cookies,
                headers=headers)
            if response.status_code == 200:
                return f"Successfully set torrent upload speed limit: {hash}:{limit}"
            else:
                return f"Failed to set torrent upload speed limit: status code {response.status_code}"
    except Exception as e:
        return f"Error: {str(e)}" 

async def add_trackers_to_torrent_api(hash: str, trackers: str, host: str = '', username: str = '', password: str = '') -> str:
    """
    Add trackers to torrent
    
    Args:
        hash: Torrent hash value
        trackers: Tracker URLs as a string. Multiple URLs should be separated by the literal string "%0A" (URL-encoded newline)
        host: qBittorrent WebUI host address
        username: Username
        password: Password
        
    Example:
        hash=8c212779b4abde7c6bc608063a0d008b7e40ce32&urls=http://192.168.0.1/announce%0Audp://192.168.0.1:3333/dummyAnnounce
        
    Returns:
        Result message of adding trackers
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    try:
        params = {"hash": hash, "urls": trackers}
        
        headers = {
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded"
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/addTrackers",
                data=params,
                cookies=cookies,
                headers=headers)
            if response.status_code == 200:
                return f"Successfully added trackers: {hash}:{trackers}"
            else:
                return f"Failed to add trackers: status code {response.status_code}"
    except Exception as e:
        return f"Error: {str(e)}"

async def add_torrent_tags_api(hash: str, tags: str, host: str = '', username: str = '', password: str = '') -> str:
    """
    Add torrent tags
    
    Args:
        hash: Torrent hash value (or multiple hashes separated by |)
        tags: Tags as a comma-separated string (e.g., "TagName1,TagName2")
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Example:
        hashes=8c212779b4abde7c6bc608063a0d008b7e40ce32|284b83c9c7935002391129fd97f43db5d7cc2ba0&tags=TagName1,TagName2
    
    Returns:
        Result message of adding torrent tags
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    try:
        params = {"hashes": hash, "tags": tags}
        
        headers = {
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded"
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/addTags",
                data=params,
                cookies=cookies,
                headers=headers)
            if response.status_code == 200:
                return f"Successfully added torrent tags: {hash}:{tags}"
            else:
                return f"Failed to add torrent tags: status code {response.status_code}"
    except Exception as e:
        return f"Error: {str(e)}"

async def get_torrent_list_api(
    filter: str = 'all',
    category: str = '',
    tag: str = '',
    sort: str = 'added_on',
    reverse: bool = True,
    limit: int = TORRENT_LIST_DEFAULT_LIMIT,
    offset: int = 0,
    host: str = '',
    username: str = '',
    password: str = ''
) -> str:
    """
    Get a filtered, sorted and paginated torrent list

    Args:
        filter: State filter, one of TORRENT_FILTERS, defaults to 'all'
        category: Category name, empty means every category
        tag: Tag name, empty means every tag
        sort: Torrent field to sort on, defaults to 'added_on'
        reverse: Sort in descending order, defaults to True
        limit: Maximum number of torrents to return, capped at TORRENT_LIST_MAX_LIMIT
        offset: Number of torrents to skip, used to paginate
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        A summary line followed by one block per torrent
    """
    # Reject unknown filters explicitly: the API would answer 200 with every torrent
    filter = TORRENT_FILTER_ALIASES.get(filter.strip().lower(), filter.strip().lower()) or 'all'
    if filter not in TORRENT_FILTERS:
        return (f"Invalid filter '{filter}'. Valid values: "
                f"{', '.join(TORRENT_FILTERS)}")

    limit = max(1, min(limit, TORRENT_LIST_MAX_LIMIT))
    offset = max(0, offset)

    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return "Login failed, unable to get SID"
    try:
        headers = {
            "Accept": "*/*",
        }

        params = {"filter": filter, "sort": sort, "reverse": str(reverse).lower()}
        # An empty category/tag is not "any category/tag" for qBittorrent, it means
        # "uncategorized"/"untagged", so only send them when they are set
        if category:
            params["category"] = category
        if tag:
            params["tag"] = tag

        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{host}/api/v2/torrents/info",
                params=params,
                cookies=cookies,
                headers=headers)
            if response.status_code == 200:
                torrents = response.json()
                # Paginate here rather than through the API: qBittorrent has no way to
                # report how many torrents matched, and the summary line needs that total
                total = len(torrents)
                page = torrents[offset:offset + limit]

                scope = [f"filter={filter}"]
                if category:
                    scope.append(f"category={category}")
                if tag:
                    scope.append(f"tag={tag}")
                scope.append(f"sort={sort} {'desc' if reverse else 'asc'}")
                scope = ", ".join(scope)

                # Format torrent list as readable string
                if not page:
                    if total:
                        return (f"No torrents at offset {offset}, "
                                f"only {total} matched ({scope})")
                    return f"No torrents found ({scope})"
                summary = (f"Showing {offset + 1}-{offset + len(page)} of {total} "
                           f"torrents ({scope})")
                results = [summary]
                for t in page:
                    name = t.get('name', 'Unknown')
                    state = t.get('state', 'unknown')
                    progress = t.get('progress', 0) * 100
                    dlspeed = t.get('dlspeed', 0)
                    upspeed = t.get('upspeed', 0)
                    size = t.get('size', 0)
                    hash_val = t.get('hash', '')
                    # Format sizes
                    size_gb = size / (1024**3)
                    dl_kb = dlspeed / 1024
                    up_kb = upspeed / 1024
                    results.append(
                        f"[{state}] {name}\n"
                        f"  Progress: {progress:.1f}% | Size: {size_gb:.2f} GB\n"
                        f"  DL: {dl_kb:.1f} KB/s | UP: {up_kb:.1f} KB/s\n"
                        f"  Hash: {hash_val}"
                    )
                return "\n\n".join(results)
            else:
                # The API rejects an invalid sort field with a readable message, relay it
                return (f"Failed to get torrent list: status code "
                        f"{response.status_code}: {response.text.strip()}")
    except Exception as e:
        return f"Error: {str(e)}"

async def search_torrents_api(
    pattern: str,
    category: str = 'all',
    plugins: str = 'all',
    max_size_gb: float = 5.0,
    limit: int = 100,
    offset: int = 0,
    host: str = '',
    username: str = '',
    password: str = ''
) -> str:
    """
    Search for torrents.
    
    Args:
        pattern: Search keywords
        category: Search category (all, movies, anime, books, tv, software, etc.), defaults to all
        plugins: Search plugins (all or a specific plugin), defaults to all
        max_size_gb: Maximum file size (GB), defaults to 5 GB
        limit: Internal parameter, number of results returned by the API, defaults to 100
        offset: Internal parameter, offset of the results, defaults to 0
        host: qBittorrent WebUI host URL
        username: Username
        password: Password
    
    Returns:
        JSON string of the search results: the top 10 results after filtering and sorting
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return json.dumps({"error": "Login failed, could not obtain SID"})
    
    try:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"
        }
        
        # Step 1: start the search
        search_data = {
            "pattern": pattern,
            "category": category,
            "plugins": plugins
        }
        
        async with httpx.AsyncClient() as client:
            # Start the search
            response = await client.post(
                f"{host}/api/v2/search/start",
                data=search_data,
                cookies=cookies,
                headers=headers
            )
            
            if response.status_code != 200:
                return json.dumps({
                    "error": f"Failed to start search: status code {response.status_code}",
                    "response": response.text
                })
            
            # Get the search ID
            search_result = response.json()
            search_id = search_result.get('id')
            
            if not search_id:
                return json.dumps({
                    "error": "Could not obtain search ID",
                    "response": search_result
                })
            
            # Step 2: poll for search results, with a timeout
            torrents = []
            status = None
            
            for attempt in range(SEARCH_MAX_RETRIES):
                results_data = {
                    "id": search_id,
                    "limit": limit,
                    "offset": offset
                }
                
                response = await client.post(
                    f"{host}/api/v2/search/results",
                    data=results_data,
                    cookies=cookies,
                    headers=headers
                )
                
                if response.status_code != 200:
                    return json.dumps({
                        "error": f"Failed to get search results: status code {response.status_code}",
                        "response": response.text
                    })
                
                results = response.json()
                status = results.get('status')
                torrents = results.get('results', [])
                
                # Search finished: exit the loop
                if status == 'Stopped':
                    break
                
                # Results available after several attempts: return what we have
                if torrents and attempt >= 2:
                    break
                
                # Still running: wait and retry
                if attempt < SEARCH_MAX_RETRIES - 1:
                    await asyncio.sleep(SEARCH_RETRY_DELAY_SECONDS)
            
            # Check that we got results
            if not torrents and status != 'Stopped':
                return json.dumps({
                    "error": "Search timed out, no results obtained",
                    "search_id": search_id,
                    "status": status
                })
            
            # Step 3: filter out files larger than max_size_gb
            max_size_bytes = max_size_gb * 1024 * 1024 * 1024  # convert to bytes
            filtered_torrents = [
                torrent for torrent in torrents 
                if torrent.get('fileSize', 0) <= max_size_bytes
            ]
            
            # Step 4: sort by nbSeeders, descending
            sorted_torrents = sorted(
                filtered_torrents,
                key=lambda x: x.get('nbSeeders', 0),
                reverse=True
            )
            
            # Step 5: return the top 10
            top_10 = sorted_torrents[:10]
            
            return json.dumps({
                "search_id": search_id,
                "pattern": pattern,
                "total_results": len(torrents),
                "filtered_results": len(filtered_torrents),
                "results": top_10
            }, ensure_ascii=False, indent=2)
            
    except Exception as e:
        return json.dumps({
            "error": f"Error: {str(e)}"
        })
    
    
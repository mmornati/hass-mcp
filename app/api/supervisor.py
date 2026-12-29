"""Supervisor API module for hass-mcp: add-ons, host, operating system.

The Supervisor is reached through Home Assistant's ``supervisor/api`` WebSocket command.
It only exists on Home Assistant OS and Supervised installations.
"""

import asyncio
import logging
import re
from typing import Any

from app.config import HA_URL, get_ha_headers
from app.core import get_client
from app.core.decorators import handle_api_errors
from app.core.redact import is_enabled, redact_text
from app.core.timeutil import parse_time
from app.core.websocket import HassWebSocketError, ws_command

logger = logging.getLogger(__name__)

NOT_AVAILABLE = (
    "The Supervisor is not available: this needs Home Assistant OS or a Supervised install."
)
INFO_ENDPOINTS = {
    "supervisor": "/supervisor/info",
    "host": "/host/info",
    "core": "/core/info",
    "os": "/os/info",
    "resolution": "/resolution/info",
    "network": "/network/info",
}
ADDON_ACTIONS = ("start", "stop", "restart", "update")
_SLUG = re.compile(r"^[a-z0-9_-]+$")
_SECRET = re.compile(r"pass|secret|token|key|credential|auth", re.IGNORECASE)
_NAME_KEYS = ("name", "key", "variable", "env")
_VALUE_KEYS = ("value", "val", "content", "data")
_ASSIGNMENT = re.compile(
    r"^[A-Za-z0-9_.-]*(pass|secret|token|key|credential|auth)[A-Za-z0-9_.-]*=.+", re.IGNORECASE
)
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
MAX_LOG_LINES = 1000
# Lines read when searching or reading a period, before they are filtered here.
MAX_SCANNED_LINES = 20_000
MAX_LINE_LENGTH = 500
ADDON_LIST_FIELDS = (
    "slug",
    "name",
    "description",
    "state",
    "version",
    "version_latest",
    "update_available",
    "repository",
)


async def supervisor_request(
    endpoint: str, method: str = "get", data: dict[str, Any] | None = None, timeout: float = 30.0
) -> Any:
    """Send a request to the Supervisor.

    Raises:
        HassWebSocketError: If the Supervisor refuses or does not exist.
    """
    try:
        return await ws_command(
            "supervisor/api", timeout=timeout, endpoint=endpoint, method=method, data=data
        )
    except HassWebSocketError as e:
        if e.code == "unknown_command":
            raise HassWebSocketError(NOT_AVAILABLE, code="unknown_command") from e
        raise


def _redact(value: Any, key: str = "", sensitive: bool = False) -> Any:
    """Hide option values that look like credentials: they must not reach the model.

    Once a key looks like a credential, everything under it is hidden. In a list of
    name/value pairs (environment variables), the value is hidden when the name does.
    """
    sensitive = sensitive or bool(_SECRET.search(key))
    if isinstance(value, dict):
        named = next((str(value[k]) for k in _NAME_KEYS if isinstance(value.get(k), str)), "")
        named_secret = bool(_SECRET.search(named))
        return {
            k: _redact(v, str(k), sensitive or (named_secret and str(k) in _VALUE_KEYS))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact(item, key, sensitive) for item in value]
    if sensitive and value not in (None, "", False, True):
        return "<redacted>"
    if isinstance(value, str) and _ASSIGNMENT.match(value):
        # "API_TOKEN=abc" style entries outside a credential key: keep the name.
        return f"{value.split('=', 1)[0]}=<redacted>"
    return value


def _check_slug(slug: str) -> str | None:
    """Return an error message unless the slug is a plain add-on slug."""
    if not slug or not _SLUG.match(slug):
        return f"Invalid add-on slug '{slug}'. List the add-ons to find it."
    return None


@handle_api_errors
async def list_addons(search_query: str | None = None) -> list[dict[str, Any]]:
    """List the installed add-ons with their state and version."""
    result = await supervisor_request("/addons")
    addons = [
        {field: addon.get(field) for field in ADDON_LIST_FIELDS}
        for addon in (result or {}).get("addons", [])
    ]
    if search_query:
        needle = search_query.lower()
        addons = [
            a for a in addons if needle in f"{a['slug']} {a['name']} {a['description']}".lower()
        ]
    return sorted(addons, key=lambda a: str(a["name"]).lower())


@handle_api_errors
async def get_addon_info(slug: str) -> dict[str, Any]:
    """Get the details of an installed add-on: state, version, options, ports, resources."""
    error = _check_slug(slug)
    if error:
        return {"error": error}
    info = await supervisor_request(f"/addons/{slug}/info")
    # Images are flags here, and the long description is rarely what was asked.
    for key in ("long_description", "icon", "logo", "translations", "schema"):
        info.pop(key, None)
    info["options"] = _redact(info.get("options"))
    return info


def _log_range(lines: int, start_time: str | None, end_time: str | None, searching: bool) -> str:
    """Build the Range header that selects log entries.

    Without it the Supervisor answers with the last 100 lines, whatever was asked.

    Raises:
        ValueError: If the times cannot be read or do not form a range.
    """
    if start_time:
        start = parse_time(start_time)
        end = parse_time(end_time)
        if start >= end:
            raise ValueError("start_time must be before end_time.")
        return f"realtime={int(start.timestamp())}:{int(end.timestamp())}:{MAX_SCANNED_LINES}"
    if end_time:
        raise ValueError("end_time needs a start_time.")
    count = MAX_SCANNED_LINES if searching else lines
    return f"entries=:-{count}:{count}"


def _select_lines(text: str, lines: int, search: str | None) -> dict[str, Any]:
    """Clean a log, then keep the last ``lines`` lines that match ``search``."""
    # Before the search and the cut: a hidden credential must neither be found by
    # searching for it, nor be shortened into something the redaction does not recognise.
    text = _ANSI.sub("", text)
    if is_enabled():
        text = redact_text(text)
    found = text.splitlines()
    result: dict[str, Any] = {"scanned_lines": len(found)}
    terms = [term.strip().lower() for term in (search or "").split("|") if term.strip()]
    if terms:
        found = [line for line in found if any(term in line.lower() for term in terms)]
        result["matching_lines"] = len(found)
    kept = [
        line if len(line) <= MAX_LINE_LENGTH else f"{line[:MAX_LINE_LENGTH]}... [cut]"
        for line in found[-lines:]
    ]
    return {**result, "lines": len(kept), "log": "\n".join(kept)}


@handle_api_errors
async def get_addon_logs(
    slug: str,
    lines: int = 100,
    search: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
) -> dict[str, Any]:
    """Get log lines of an add-on.

    Args:
        slug: The add-on slug, e.g. "core_mosquitto".
        lines: Number of lines returned from the end (default 100, at most 1000).
        search: Keep the lines containing this text, ignoring case; "a|b" means a or b.
        start_time: ISO date or look-back ("2h", "3d"). Default: the most recent lines.
        end_time: ISO date or look-back, with start_time. Default: now.
    """
    error = _check_slug(slug)
    if error:
        return {"error": error}
    lines = max(1, min(int(lines), MAX_LOG_LINES))
    try:
        log_range = _log_range(lines, start_time, end_time, bool(search))
    except ValueError as e:
        return {"error": str(e)}
    client = await get_client()
    response = await client.get(
        f"{HA_URL}/api/hassio/addons/{slug}/logs",
        headers={**get_ha_headers(), "Accept": "text/plain", "Range": log_range},
        timeout=25.0,
    )
    if response.status_code in (401, 403, 404):
        return {"error": f"Logs of add-on '{slug}' are not available ({response.status_code})."}
    response.raise_for_status()
    # A full scan can be tens of megabytes: keep the event loop free.
    result = await asyncio.to_thread(_select_lines, response.text, lines, search)
    if result["scanned_lines"] >= MAX_SCANNED_LINES:
        result["note"] = (
            f"Only the first {MAX_SCANNED_LINES} lines after start_time were read: newer ones "
            "are missing. Use a later start_time or an earlier end_time."
            if start_time
            else f"Only the last {MAX_SCANNED_LINES} lines were read. Use start_time and "
            "end_time to search further back."
        )
    return {"slug": slug, **result}


@handle_api_errors
async def get_supervisor_info(info_type: str) -> dict[str, Any]:
    """Get information from the Supervisor.

    Args:
        info_type: "supervisor", "host", "core", "os", "resolution" or "network".
    """
    if info_type not in INFO_ENDPOINTS:
        return {"error": f"Invalid info_type. Valid: {', '.join(INFO_ENDPOINTS)}"}
    return await supervisor_request(INFO_ENDPOINTS[info_type])


@handle_api_errors
async def addon_action(slug: str, action: str) -> dict[str, Any]:
    """Start, stop, restart or update an add-on."""
    error = _check_slug(slug)
    if error:
        return {"error": error}
    if action not in ADDON_ACTIONS:
        return {"error": f"Invalid action. Valid: {', '.join(ADDON_ACTIONS)}"}
    endpoint = f"/store/addons/{slug}/update" if action == "update" else f"/addons/{slug}/{action}"
    await supervisor_request(endpoint, method="post", timeout=300.0)
    return {"status": "ok", "slug": slug, "action": action}

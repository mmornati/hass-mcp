"""HACS and Marketplace API module for hass-mcp.

Since Home Assistant 2026.11, HACS (Home Assistant Community Store) is built in as the
Marketplace, with its own WebSocket commands. Older versions have HACS as a custom
integration, whose commands exist only when it is installed.
"""

import logging
import re
from typing import Any

from app.core.decorators import handle_api_errors
from app.core.websocket import HassWebSocketError, ws_command

logger = logging.getLogger(__name__)

_REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
NOT_INSTALLED = "Neither the Marketplace nor HACS is installed on this Home Assistant."
# Marketplace command -> the HACS command that does the same.
COMMANDS = {
    "marketplace/info": "hacs/info",
    "marketplace/repositories/list": "hacs/repositories/list",
    "marketplace/repositories/add": "hacs/repositories/add",
    "marketplace/repository/info": "hacs/repository/info",
    "marketplace/repository/install": "hacs/repository/download",
    "marketplace/repository/uninstall": "hacs/repository/remove",
}
CATEGORIES = ("integration", "plugin", "theme", "template", "appdaemon", "python_script")
LIST_FIELDS = (
    "id",
    "full_name",
    "name",
    "category",
    "installed",
    "installed_version",
    "available_version",
    "pending_upgrade",
    "description",
    "stars",
)


async def _store(command: str, **payload: Any) -> Any:
    """Send a Marketplace command, or its HACS equivalent before Home Assistant 2026.11.

    An unknown command did nothing, so trying the other one is safe for writes too.
    """
    for name in (command, COMMANDS[command]):
        try:
            return await ws_command(name, **payload)
        except HassWebSocketError as e:
            if e.code != "unknown_command":
                raise
    raise HassWebSocketError(NOT_INSTALLED, code="unknown_command")


@handle_api_errors
async def get_hacs_info() -> dict[str, Any]:
    """Get the state of the Marketplace or HACS: version, stage, disabled reason, enabled categories."""
    return await _store("marketplace/info")


@handle_api_errors
async def list_repositories(
    category: str | None = None,
    installed_only: bool = True,
    search_query: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """List Marketplace or HACS repositories.

    Args:
        category: "integration", "plugin", "theme"...
        installed_only: Only what is installed (default). False searches the whole store.
        search_query: Text searched in the name and the description.
        limit: Maximum number of repositories returned.
    """
    if category and category not in CATEGORIES:
        return {"error": f"category must be one of {', '.join(CATEGORIES)}"}
    repositories = await _store(
        "marketplace/repositories/list", categories=[category] if category else None
    )
    result = []
    for repo in repositories or []:
        if installed_only and not repo.get("installed"):
            continue
        text = f"{repo.get('full_name')} {repo.get('name')} {repo.get('description')}".lower()
        if search_query and search_query.lower() not in text:
            continue
        result.append({field: repo.get(field) for field in LIST_FIELDS})
    result.sort(key=lambda r: (not r["pending_upgrade"], str(r["name"]).lower()))
    return {
        "total": len(result),
        "pending_upgrades": sum(1 for r in result if r["pending_upgrade"]),
        "repositories": result[: max(1, limit)],
    }


@handle_api_errors
async def get_repository(repository_id: str) -> dict[str, Any]:
    """Get the details of a repository by its numeric ID."""
    return await _store("marketplace/repository/info", repository_id=str(repository_id))


@handle_api_errors
async def download_repository(repository_id: str, version: str | None = None) -> dict[str, Any]:
    """Install or update a repository. Integrations need a restart afterwards."""
    await _store("marketplace/repository/install", repository=str(repository_id), version=version)
    return {"status": "downloaded", "repository_id": str(repository_id), "version": version}


@handle_api_errors
async def add_repository(repository: str, category: str) -> dict[str, Any]:
    """Add a custom repository to the Marketplace or HACS.

    Args:
        repository: "owner/name" on GitHub, or its URL.
        category: "integration", "plugin", "theme"...
    """
    if category not in CATEGORIES:
        return {"error": f"category must be one of {', '.join(CATEGORIES)}"}
    name = repository.removeprefix("https://github.com/").removesuffix(".git").strip("/")
    if not _REPOSITORY.match(name):
        return {"error": "repository must be 'owner/name' on GitHub"}
    await _store("marketplace/repositories/add", repository=name, category=category)
    return {"status": "added", "repository": name, "category": category}


@handle_api_errors
async def remove_repository(repository_id: str) -> dict[str, Any]:
    """Uninstall a repository, removing what it installed."""
    await _store("marketplace/repository/uninstall", repository=str(repository_id))
    return {"status": "removed", "repository_id": str(repository_id)}

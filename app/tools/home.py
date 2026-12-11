"""Home structure and search index MCP tools for hass-mcp."""

import logging
from typing import Any

from app.core.homegraph import describe_structure, get_home_graph
from app.core.vectordb.indexing import get_entity_index, index_entities

logger = logging.getLogger(__name__)


async def get_home_structure(
    area: str | None = None, floor: str | None = None, refresh: bool = False
) -> dict[str, Any]:
    """
    Describe how the home is organised: floors, the areas on each floor, and what
    each area contains.

    Call this first to get oriented in an unfamiliar home, or to answer "what is in
    this room". An entity's area usually comes from its device, which entity states do
    not show; this tool joins Home Assistant's registries so the answer is complete.

    Args:
        area: An area ID, name or alias. Returns that area in full: its devices, with
            the entities of each device.
        floor: A floor ID, name or alias. Returns only the areas of that floor.
        refresh: Read the registries again instead of using the copy from the last
            few minutes (use after renaming or moving things).

    Returns:
        Without arguments: every floor with its areas (entity counts by domain), the
        areas that have no floor, and totals.
        With area: the area's floor, devices and entities.

    Examples:
        get_home_structure() - overview of the home
        get_home_structure(floor="Etage") - areas of one floor
        get_home_structure(area="Salon") - everything in the living room
    """
    graph = await get_home_graph(refresh=refresh)
    area_id = floor_id = None
    if area:
        area_id = graph.find_area(area)
        if area_id is None:
            names = sorted(str(a.get("name")) for a in graph.areas.values() if a.get("name"))
            return {"error": f"Unknown area '{area}'. Areas: {', '.join(names)}"}
    if floor:
        floor_id = graph.find_floor(floor)
        if floor_id is None:
            names = sorted(str(f.get("name")) for f in graph.floors.values() if f.get("name"))
            return {"error": f"Unknown floor '{floor}'. Floors: {', '.join(names)}"}
    return describe_structure(graph, area_id=area_id, floor_id=floor_id)


async def manage_search_index(action: str = "status") -> dict[str, Any]:
    """
    Inspect or update the vector index used by natural-language entity search.

    The index is optional (it needs the server's ``vectordb`` extra) and is local to
    this server: nothing here changes Home Assistant. It is kept up to date
    automatically; these actions are for checking it or forcing a refresh.

    Args:
        action: One of
            - "status": whether vector search is available and how far it is built
            - "sync": index new and changed entities now, and wait until done
            - "rebuild": delete the index and build it again (after changing the
              embedding model, or if results look wrong)

    Returns:
        The index status. When vector search is not available, the reason: entity
        search then works from words only.
    """
    if action == "status":
        return get_entity_index().status()
    if action == "sync":
        return await index_entities()
    if action == "rebuild":
        return await get_entity_index().rebuild()
    return {"error": f"Invalid action '{action}'. Valid: status, sync, rebuild"}

"""Entity suggestions tools for hass-mcp.

This module provides MCP tools for context-aware entity suggestions.
"""

from typing import Annotated, Any

from app.api.entity_suggestions import get_entity_suggestions


async def get_entity_suggestions_tool(
    entity_id: Annotated[str, "The entity ID to get suggestions for"],
    relationship_types: Annotated[
        list[str] | None,
        "Types of relationships to consider (same_device, same_area, same_kind, same_domain, "
        "similar_name, similar_capabilities). If not specified, all but same_domain are used.",
    ] = None,
    limit: Annotated[int, "Maximum number of suggestions to return"] = 10,
) -> list[dict[str, Any]]:
    """
    Find entities related to an entity, and say why.

    Relations come from Home Assistant's registries (device, area, floor), so they are
    available even though entity states carry no area or device:
    - same_device: other entities of the same physical device
    - same_area: entities in the same area/room (same kind first)
    - same_kind: the same kind of entity in other areas, same floor first
    - similar_name: entities whose names share words
    - similar_capabilities: entities with a similar description (needs the vector index)
    - same_domain: any entity of the same domain (only on request, or as a last resort)

    Examples:
        entity_id="light.salon_spot_01" - the other spots of the room, then its device
        entity_id="sensor.temperature_salon", relationship_types=["same_kind"] -
            temperature sensors of the other rooms

    Args:
        entity_id: The entity ID to get suggestions for
        relationship_types: Types of relationships to consider. Defaults to all but
            same_domain.
        limit: Maximum number of suggestions to return (default: 10)

    Returns:
        Related entities, strongest relation first, each with its name, area, floor,
        device, relationship_type, relationship_score (0.0-1.0) and explanation.
    """
    return await get_entity_suggestions(entity_id, relationship_types, limit)

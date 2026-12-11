"""Entity suggestions: what is related to an entity, and why.

Relations come from the home graph (``app.core.homegraph``): entities of the same
device, of the same area, of the same kind elsewhere in the home. When the vector
index is ready, entities with a similar description are added.
"""

import logging
from typing import Any

from app.core.decorators import handle_api_errors
from app.core.homegraph import EntityNode, HomeGraph, get_home_graph
from app.core.vectordb.indexing import get_entity_index
from app.core.vectordb.lexical import LexicalIndex, concepts_of, describe_entity

logger = logging.getLogger(__name__)

# Relationship types
RELATIONSHIP_TYPES = {
    "same_device": "Entities of the same physical device",
    "same_area": "Entities in the same area/room",
    "same_kind": "Entities of the same kind on the same floor or elsewhere in the home",
    "same_domain": "Entities of the same domain",
    "similar_name": "Entities with a similar name",
    "similar_capabilities": "Entities with a similar description (uses the vector index)",
}


def _suggestion(
    entity: EntityNode, relationship: str, score: float, explanation: str
) -> dict[str, Any]:
    return {
        **entity.summary(),
        "relationship_type": relationship,
        "relationship_score": round(score, 3),
        "explanation": explanation,
    }


def _usable(entity: EntityNode) -> bool:
    """Configuration and diagnostic entities are rarely what a person wants next."""
    return entity.category is None and not entity.hidden


def _same_device(graph: HomeGraph, source: EntityNode) -> list[dict[str, Any]]:
    if not source.device_id:
        return []
    return [
        _suggestion(
            other,
            "same_device",
            1.0 if _usable(other) else 0.5,
            f"Part of the same device ({source.device_name or source.device_id})",
        )
        for other in graph.on_device(source.device_id)
        if other.entity_id != source.entity_id
    ]


def _same_area(graph: HomeGraph, source: EntityNode) -> list[dict[str, Any]]:
    if not source.area_id:
        return []
    kinds = concepts_of(source)
    found = []
    for other in graph.in_area(source.area_id):
        if other.entity_id == source.entity_id or not _usable(other):
            continue
        alike = other.domain == source.domain or bool(kinds & concepts_of(other))
        found.append(
            _suggestion(
                other,
                "same_area",
                0.9 if alike else 0.7,
                f"In the same area ({source.area_name})"
                + (", same kind of entity" if alike else ""),
            )
        )
    return found


def _same_kind(graph: HomeGraph, source: EntityNode) -> list[dict[str, Any]]:
    """Same domain and device class in other areas, nearest floor first."""
    found = []
    for other in graph.entities.values():
        if (
            other.entity_id == source.entity_id
            or not _usable(other)
            or other.domain != source.domain
            or other.device_class != source.device_class
            or (source.area_id and other.area_id == source.area_id)
        ):
            continue
        same_floor = bool(source.floor_id) and other.floor_id == source.floor_id
        where = other.area_name or "no area"
        found.append(
            _suggestion(
                other,
                "same_kind",
                0.6 if same_floor else 0.45,
                f"Same kind of entity in {where}"
                + (f" (same floor: {source.floor_name})" if same_floor else ""),
            )
        )
    return found


def _same_domain(graph: HomeGraph, source: EntityNode) -> list[dict[str, Any]]:
    return [
        _suggestion(other, "same_domain", 0.3, f"Also a {source.domain} entity")
        for other in graph.entities.values()
        if other.entity_id != source.entity_id and other.domain == source.domain and _usable(other)
    ]


def _similar_name(graph: HomeGraph, source: EntityNode) -> list[dict[str, Any]]:
    hits = LexicalIndex(graph).search(source.name, limit=25)
    return [
        _suggestion(
            hit.entity,
            "similar_name",
            0.8 * hit.score,
            f"Similar name (shares: {', '.join(sorted(hit.matched))})",
        )
        for hit in hits
        if hit.entity.entity_id != source.entity_id and _usable(hit.entity)
    ]


async def _similar_description(graph: HomeGraph, source: EntityNode) -> list[dict[str, Any]]:
    index = get_entity_index()
    index.ensure_started(graph)
    if not index.queryable():
        return []
    try:
        neighbours = await index.query(describe_entity(source), limit=25)
    except Exception as e:
        logger.debug(f"Vector similarity unavailable: {e}")
        return []
    found = []
    for entity_id, similarity in neighbours:
        other = graph.entities.get(entity_id)
        if other is None or entity_id == source.entity_id:
            continue
        found.append(
            _suggestion(
                other,
                "similar_capabilities",
                0.85 * similarity,
                f"Similar description ({similarity:.0%} similarity)",
            )
        )
    return found


@handle_api_errors
async def get_entity_suggestions(
    entity_id: str,
    relationship_types: list[str] | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """
    Get entities related to an entity.

    Args:
        entity_id: The entity to get suggestions for
        relationship_types: Types of relationships to consider. If None, uses all types
            except ``same_domain`` (which is only a fallback when nothing closer exists).
            Supported: same_device, same_area, same_kind, same_domain, similar_name,
            similar_capabilities
        limit: Maximum number of suggestions to return

    Returns:
        Suggested entities, strongest relation first. Each has the entity's name, area,
        floor and device, the relationship_type, a relationship_score (0.0-1.0) and an
        explanation.
    """
    graph = await get_home_graph()
    source = graph.entities.get(entity_id)
    if source is None:
        return [{"error": f"Entity {entity_id} not found"}]

    if relationship_types is None:
        wanted = [name for name in RELATIONSHIP_TYPES if name != "same_domain"]
    else:
        unknown = [name for name in relationship_types if name not in RELATIONSHIP_TYPES]
        if unknown:
            return [
                {
                    "error": f"Unknown relationship type(s): {', '.join(unknown)}. "
                    f"Valid: {', '.join(RELATIONSHIP_TYPES)}"
                }
            ]
        wanted = list(relationship_types)

    suggestions: list[dict[str, Any]] = []
    if "same_device" in wanted:
        suggestions += _same_device(graph, source)
    if "same_area" in wanted:
        suggestions += _same_area(graph, source)
    if "same_kind" in wanted:
        suggestions += _same_kind(graph, source)
    if "similar_name" in wanted:
        suggestions += _similar_name(graph, source)
    if "similar_capabilities" in wanted:
        suggestions += await _similar_description(graph, source)
    if "same_domain" in wanted or (relationship_types is None and not suggestions):
        suggestions += _same_domain(graph, source)

    # Keep the strongest relation of each entity.
    best: dict[str, dict[str, Any]] = {}
    for suggestion in suggestions:
        current = best.get(suggestion["entity_id"])
        if current is None or suggestion["relationship_score"] > current["relationship_score"]:
            best[suggestion["entity_id"]] = suggestion
    ranked = sorted(best.values(), key=lambda s: (-s["relationship_score"], s["entity_id"]))
    return ranked[: max(1, limit)]

"""Entity search for hass-mcp.

A query is answered from two rankings:

- words (``app.core.vectordb.lexical``): always available, understands names, areas,
  floors, devices, labels, and the kind of entity a word designates, in French,
  English and Italian;
- meaning (``app.core.vectordb.indexing``): optional, uses an embedding model to find
  entities that are described with different words than the query.

Both work on the home graph, so "lumière du salon" finds the lights of the area named
Salon even when their names do not contain the word.
"""

import logging
from typing import Any

from app.core.homegraph import PRIMARY_DOMAINS, EntityNode, HomeGraph, get_home_graph
from app.core.vectordb.config import get_vectordb_config
from app.core.vectordb.indexing import get_entity_index
from app.core.vectordb.lexical import LexicalIndex, query_terms

logger = logging.getLogger(__name__)

SEARCH_MODES = ("hybrid", "semantic", "words")

# How many candidates each ranking contributes before they are merged.
_CANDIDATES = 50

# Below this, a result shares too little with the query to be worth returning.
_MIN_SCORE = 0.1

_lexical: LexicalIndex | None = None


def _lexical_index(graph: HomeGraph) -> LexicalIndex:
    """Return the word index of a graph, rebuilding it when the graph changed."""
    global _lexical
    if _lexical is None or _lexical.graph is not graph:
        _lexical = LexicalIndex(graph)
    return _lexical


def _resolve(graph: HomeGraph, area: str | None, floor: str | None) -> tuple[Any, Any, str | None]:
    """Turn area and floor names into IDs. Returns (area_id, floor_id, error)."""
    area_id = floor_id = None
    if area:
        area_id = graph.find_area(area)
        if area_id is None:
            names = sorted(str(a.get("name")) for a in graph.areas.values() if a.get("name"))
            return None, None, f"Unknown area '{area}'. Areas: {', '.join(names)}"
    if floor:
        floor_id = graph.find_floor(floor)
        if floor_id is None:
            names = sorted(str(f.get("name")) for f in graph.floors.values() if f.get("name"))
            return None, None, f"Unknown floor '{floor}'. Floors: {', '.join(names)}"
    return area_id, floor_id, None


def _prior(entity: EntityNode) -> float:
    """How likely an entity is to be what a person asks for, whatever the query."""
    weight = 1.0
    if entity.category in ("config", "diagnostic"):
        weight *= 0.6
    if entity.hidden:
        weight *= 0.5
    if entity.domain not in PRIMARY_DOMAINS:
        weight *= 0.85
    return weight


async def _current_states(entity_ids: list[str]) -> dict[str, str]:
    """Current state of each entity (best effort: search works without it)."""
    if not entity_ids:
        return {}
    try:
        from app.api.entities import get_entities  # noqa: PLC0415

        states = await get_entities(limit=0, fields=["state"])
        if isinstance(states, list):
            wanted = set(entity_ids)
            return {
                s["entity_id"]: str(s.get("state"))
                for s in states
                if isinstance(s, dict) and s.get("entity_id") in wanted
            }
    except Exception as e:
        logger.debug(f"Could not read states for search results: {e}")
    return {}


def _rank(
    scored: dict[str, dict[str, Any]], mode: str, threshold: float, vectors_used: bool
) -> list[tuple[float, dict[str, Any]]]:
    """Merge the word score and the similarity of each candidate into one ranking."""
    ranked: list[tuple[float, dict[str, Any]]] = []
    for item in scored.values():
        words = item["words"]
        meaning = item.get("meaning")
        if vectors_used and mode == "semantic":
            if meaning is None or meaning < threshold:
                continue
            score = meaning * _prior(item["entity"])
        elif meaning is None:
            score = words
        elif words > 0:
            # Both agree: meaning closes part of the gap to a perfect score.
            score = words + (1.0 - words) * 0.5 * meaning
        elif meaning >= threshold:
            # Found by meaning only: plausible, but below a result the words confirm.
            score = 0.7 * meaning * _prior(item["entity"])
        else:
            continue
        if score >= _MIN_SCORE:
            ranked.append((score, item))
    ranked.sort(key=lambda r: (-r[0], len(r[1]["entity"].name), r[1]["entity"].entity_id))
    return ranked


async def search_home(
    query: str,
    domain: str | None = None,
    area: str | None = None,
    floor: str | None = None,
    limit: int = 20,
    mode: str = "hybrid",
    state: str | None = None,
    similarity_threshold: float | None = None,
    include_hidden: bool = False,
) -> dict[str, Any]:
    """Find entities from a free-text query.

    Args:
        query: What to look for, in natural language ("lumière du salon",
            "upstairs bathroom temperature").
        domain: Keep only this domain (``light``, ``sensor``, ...).
        area: Keep only this area (ID, name or alias).
        floor: Keep only this floor (ID, name or alias).
        limit: Maximum number of results.
        mode: ``hybrid`` (words and meaning), ``semantic`` (meaning only, when the
            vector index is ready) or ``words``.
        state: Keep only entities currently in this state ("on", "open", ...).
        similarity_threshold: Minimum cosine similarity for a result found by meaning
            only. Defaults to the configured value.
        include_hidden: Also return entities hidden in Home Assistant.

    Returns:
        A dictionary with ``results`` (best first, each with its area, floor, device,
        current state, score and what matched), ``count``, the ``engine`` actually
        used (``words``, ``vectors`` or ``words+vectors``) and the vector index status.
    """
    if mode not in SEARCH_MODES:
        return {"error": f"Invalid mode '{mode}'. Valid: {', '.join(SEARCH_MODES)}"}
    limit = max(1, int(limit))
    graph = await get_home_graph()
    area_id, floor_id, error = _resolve(graph, area, floor)
    if error:
        return {"error": error, "count": 0, "results": []}

    config = get_vectordb_config()
    threshold = (
        config.get_search_similarity_threshold()
        if similarity_threshold is None
        else similarity_threshold
    )

    index = get_entity_index()
    if mode != "words" and config.get_indexing_auto_index():
        index.ensure_started(graph)
    use_vectors = mode != "words" and index.queryable() and bool(query.strip())

    lexical = _lexical_index(graph)
    hits = (
        lexical.search(
            query,
            domain=domain,
            area_id=area_id,
            floor_id=floor_id,
            limit=_CANDIDATES,
            include_hidden=include_hidden,
        )
        if query.strip()
        else []
    )
    scored: dict[str, dict[str, Any]] = {
        hit.entity.entity_id: {"entity": hit.entity, "words": hit.score, "matched": hit.matched}
        for hit in hits
    }

    vectors_used = False
    if use_vectors:
        where = {
            k: v for k, v in (("domain", domain), ("area_id", area_id), ("floor_id", floor_id)) if v
        }
        try:
            for entity_id, similarity in await index.query(query, _CANDIDATES, where):
                node = graph.entities.get(entity_id)
                if node is None or (node.hidden and not include_hidden):
                    continue
                scored.setdefault(entity_id, {"entity": node, "words": 0.0, "matched": {}})[
                    "meaning"
                ] = similarity
            vectors_used = True
        except Exception as e:
            logger.warning(f"Vector search failed, using words only: {e}")

    ranked = _rank(scored, mode, threshold, vectors_used)

    states = await _current_states([item["entity"].entity_id for _, item in ranked])
    results: list[dict[str, Any]] = []
    for score, item in ranked:
        entity: EntityNode = item["entity"]
        current = states.get(entity.entity_id)
        if state and (current or "").lower() != state.lower():
            continue
        result = {**entity.summary(), "state": current, "score": round(min(score, 1.0), 3)}
        if item["matched"]:
            result["matched"] = item["matched"]
        if item.get("meaning") is not None:
            result["similarity"] = round(item["meaning"], 3)
        results.append(result)
        if len(results) >= limit:
            break

    engine = "words"
    if vectors_used:
        engine = "vectors" if mode == "semantic" else "words+vectors"
    answer: dict[str, Any] = {
        "query": query,
        "count": len(results),
        "results": results,
        "search_mode": mode,
        "engine": engine,
        "query_terms": query_terms(query),
    }
    if mode != "words":
        answer["vector_index"] = index.status()
    return answer


async def semantic_search(
    query: str,
    domain: str | None = None,
    area_id: str | None = None,
    limit: int = 10,
    similarity_threshold: float | None = None,
    entity_state: str | None = None,
    hybrid_search: bool | None = None,
    **_: Any,
) -> list[dict[str, Any]]:
    """Search entities and return the list of results (older entry point).

    New code should call ``search_home``, which also reports the engine used.
    """
    answer = await search_home(
        query,
        domain=domain,
        area=area_id,
        limit=limit,
        mode="semantic" if hybrid_search is False else "hybrid",
        state=entity_state,
        similarity_threshold=similarity_threshold,
    )
    return list(answer.get("results", []))

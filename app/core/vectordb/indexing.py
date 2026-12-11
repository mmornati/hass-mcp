"""Vector index of the home's entities.

The index is built from the home graph (``app.core.homegraph``): each entity is
described by what it is and where it is, never by its current state. It is kept in
step with Home Assistant by comparing a fingerprint of each description with the one
stored next to its vector, so only new or changed entities are embedded again.

Building the index is optional: it needs the ``vectordb`` extra (a vector database and
an embedding model). Without it, search uses words only (``app.core.vectordb.lexical``).

The first build embeds every entity and can take a minute or more. It runs in the
background: searches made meanwhile are answered from words, and say so.
"""

import asyncio
import hashlib
import importlib.util
import logging
from typing import Any

from app.core.homegraph import EntityNode, HomeGraph, get_home_graph
from app.core.vectordb.config import get_vectordb_config
from app.core.vectordb.lexical import describe_entity
from app.core.vectordb.manager import VectorDBManager, get_vectordb_manager

logger = logging.getLogger(__name__)

# Collection name for entity embeddings
ENTITY_COLLECTION = "entities"

_PROVIDER_MODULES = {
    "sentence-transformers": "sentence_transformers",
    "openai": "openai",
    "cohere": "cohere",
}

_EMBED_BATCH = 64


def vector_search_unavailable_reason() -> str | None:
    """Return why vector search cannot run, or None when it can.

    Vector search is optional. This looks only at the configuration and at which
    packages are installed; it does not load a model.
    """
    config = get_vectordb_config()
    if not config.is_enabled():
        return "vector search is disabled (HASS_MCP_VECTOR_DB_ENABLED=false)"
    if config.get_backend() != "chroma":
        return f"vector backend '{config.get_backend()}' is not implemented; use 'chroma'"
    if importlib.util.find_spec("chromadb") is None:
        return "the 'chromadb' package is not installed (install the 'vectordb' extra)"
    provider = config.get_embedding_model()
    module = _PROVIDER_MODULES.get(provider)
    if module is None:
        return f"unknown embedding provider '{provider}'"
    if importlib.util.find_spec(module) is None:
        return f"the '{module}' package is not installed (install the 'vectordb' extra)"
    if provider == "openai" and not config.get_openai_api_key():
        return "HASS_MCP_OPENAI_API_KEY is not set"
    if provider == "cohere" and not config.get_cohere_api_key():
        return "HASS_MCP_COHERE_API_KEY is not set"
    return None


def is_indexed(entity: EntityNode) -> bool:
    """Whether an entity belongs in the vector index.

    Configuration and diagnostic entities (signal strength, firmware switches, ...)
    are several times more numerous than the ones people ask for, and would crowd
    them out of similarity results. They remain findable by words.
    """
    return entity.category is None and not entity.hidden


def _fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _metadata(entity: EntityNode, fingerprint: str) -> dict[str, Any]:
    metadata = {
        "entity_id": entity.entity_id,
        "domain": entity.domain,
        "area_id": entity.area_id,
        "floor_id": entity.floor_id,
        "device_class": entity.device_class,
        "fingerprint": fingerprint,
    }
    return {k: v for k, v in metadata.items() if v is not None}


class EntityIndex:
    """Keeps the vector index in step with the home graph."""

    def __init__(self, manager: VectorDBManager | None = None):
        self._manager = manager
        self.state = "idle"  # idle | building | ready | failed
        self.indexed = 0
        self.total = 0
        self.pending = 0
        self.error: str | None = None
        self._task: asyncio.Task[None] | None = None
        self._synced_graph_at: float | None = None

    @property
    def manager(self) -> VectorDBManager:
        """The vector DB manager (the global one unless another was given)."""
        return self._manager or get_vectordb_manager()

    def status(self) -> dict[str, Any]:
        """Describe the index for the caller of a search."""
        reason = vector_search_unavailable_reason()
        if reason:
            return {"available": False, "reason": reason}
        status: dict[str, Any] = {
            "available": True,
            "state": self.state,
            "indexed": self.indexed,
            "total": self.total,
        }
        if self.state == "building":
            status["pending"] = self.pending
        if self.error:
            status["error"] = self.error
        return status

    async def _collection(self) -> None:
        """Make sure the collection exists and was built with the current model."""
        manager = self.manager
        await manager.initialize()
        if manager.backend is None or manager.embedding_model is None:
            raise RuntimeError("Vector search is not initialised")
        model = manager.embedding_model.identity()
        if await manager.backend.collection_exists(ENTITY_COLLECTION):
            stored = await manager.backend.get_collection_metadata(ENTITY_COLLECTION)
            if stored.get("embedding_model") == model:
                return
            # Vectors from another model cannot be compared with new ones.
            logger.info("Embedding model changed: rebuilding the entity index")
            await manager.backend.delete_collection(ENTITY_COLLECTION)
        await manager.backend.create_collection(ENTITY_COLLECTION, {"embedding_model": model})

    async def sync(self, graph: HomeGraph) -> dict[str, int]:
        """Bring the index in step with the graph. Returns what changed.

        Only entities whose description changed are embedded again; entities that no
        longer exist are removed.
        """
        await self._collection()
        manager = self.manager
        backend = manager.backend
        if backend is None:
            raise RuntimeError("Vector search is not initialised")

        wanted: dict[str, tuple[EntityNode, str, str]] = {}
        for entity in graph.entities.values():
            if is_indexed(entity):
                text = describe_entity(entity)
                wanted[entity.entity_id] = (entity, text, _fingerprint(text))

        stored = await backend.list_metadata(ENTITY_COLLECTION)
        stale = [entity_id for entity_id in stored if entity_id not in wanted]
        changed = [
            entity_id
            for entity_id, (_, _, fingerprint) in wanted.items()
            if (stored.get(entity_id) or {}).get("fingerprint") != fingerprint
        ]

        self.total = len(wanted)
        self.indexed = len(wanted) - len(changed)
        self.pending = len(changed)

        if stale:
            await backend.delete_vectors(ENTITY_COLLECTION, stale)
        for start in range(0, len(changed), _EMBED_BATCH):
            batch = changed[start : start + _EMBED_BATCH]
            vectors = await manager.embed_texts([wanted[i][1] for i in batch])
            await backend.upsert_vectors(
                ENTITY_COLLECTION,
                vectors,
                batch,
                [_metadata(wanted[i][0], wanted[i][2]) for i in batch],
            )
            self.indexed += len(batch)
            self.pending -= len(batch)

        self._synced_graph_at = graph.built_at
        return {"added_or_updated": len(changed), "removed": len(stale), "total": len(wanted)}

    async def _run(self, graph: HomeGraph) -> None:
        try:
            result = await self.sync(graph)
            self.state = "ready"
            self.error = None
            if result["added_or_updated"] or result["removed"]:
                logger.info(f"Entity index in step with Home Assistant: {result}")
        except Exception as e:
            self.state = "failed"
            self.error = str(e)
            self._synced_graph_at = graph.built_at
            logger.error(f"Entity index build failed: {e}")

    def ensure_started(self, graph: HomeGraph) -> None:
        """Start a background sync when the index is missing or the graph is newer.

        Returns at once; ``state`` tells whether the index can be queried.
        """
        if vector_search_unavailable_reason():
            return
        if self._task and not self._task.done():
            return
        if self._synced_graph_at == graph.built_at and self.state in ("ready", "failed"):
            # Already in step with this graph, or it failed on it: wait for a newer one.
            return
        if self.state != "ready":
            self.state = "building"
        self._task = asyncio.get_running_loop().create_task(self._run(graph))

    async def wait(self, timeout: float | None = None) -> None:
        """Wait for the running sync, if any."""
        if self._task and not self._task.done():
            await asyncio.wait_for(asyncio.shield(self._task), timeout)

    def queryable(self) -> bool:
        """True when a first build has completed (later syncs do not block queries)."""
        return self.state == "ready"

    async def query(
        self, text: str, limit: int = 20, where: dict[str, Any] | None = None
    ) -> list[tuple[str, float]]:
        """Return (entity_id, cosine similarity) for the entities closest to a text."""
        results = await self.manager.search_vectors(
            collection_name=ENTITY_COLLECTION,
            query_text=text,
            limit=limit,
            filter_metadata=where or None,
        )
        found: list[tuple[str, float]] = []
        for result in results:
            entity_id = result.get("id")
            distance = result.get("distance")
            # A distance of 0.0 is a perfect match, not a missing value.
            if not entity_id or distance is None:
                continue
            found.append((str(entity_id), max(0.0, min(1.0, 1.0 - float(distance)))))
        return found

    async def rebuild(self) -> dict[str, Any]:
        """Delete the index and build it again from the current registries."""
        reason = vector_search_unavailable_reason()
        if reason:
            return {"available": False, "reason": reason}
        await self.wait()
        graph = await get_home_graph(refresh=True)
        manager = self.manager
        await manager.initialize()
        if manager.backend and await manager.backend.collection_exists(ENTITY_COLLECTION):
            await manager.backend.delete_collection(ENTITY_COLLECTION)
        self.state = "building"
        await self._run(graph)
        return self.status()


_index: EntityIndex | None = None


def get_entity_index() -> EntityIndex:
    """Return the process-wide entity index."""
    global _index
    if _index is None:
        _index = EntityIndex()
    return _index


def reset_entity_index() -> None:
    """Forget the process-wide index object (used by tests)."""
    global _index
    _index = None


async def get_indexing_status() -> dict[str, Any]:
    """Describe the vector index: whether it can be used, and how far it is built."""
    return get_entity_index().status()


async def index_entities() -> dict[str, Any]:
    """Bring the vector index in step with Home Assistant and wait for it.

    Returns:
        The index status, with what was added, updated or removed.
    """
    index = get_entity_index()
    reason = vector_search_unavailable_reason()
    if reason:
        return {"available": False, "reason": reason}
    await index.wait()
    graph = await get_home_graph(refresh=True)
    try:
        changes = await index.sync(graph)
    except Exception as e:
        index.state, index.error = "failed", str(e)
        return index.status()
    index.state, index.error = "ready", None
    return {**index.status(), **changes}

"""Unit tests for the entity vector index (app.core.vectordb.indexing).

The index runs here against an in-memory store. ``test_vectordb_chroma_real.py`` runs
the same index against a real Chroma database.
"""

import asyncio
from typing import Any
from unittest.mock import patch

import pytest

from app.core.vectordb import indexing
from app.core.vectordb.indexing import ENTITY_COLLECTION, EntityIndex, is_indexed
from tests.home_fixture import WordVectors, make_home


class MemoryBackend:
    """The part of a vector store the index uses, in memory."""

    def __init__(self) -> None:
        self.collections: dict[str, dict[str, Any]] = {}
        self.upserts = 0

    async def collection_exists(self, name):
        return name in self.collections

    async def create_collection(self, name, metadata=None):
        self.collections[name] = {"metadata": dict(metadata or {}), "rows": {}}

    async def delete_collection(self, name):
        self.collections.pop(name, None)

    async def get_collection_metadata(self, name):
        return self.collections[name]["metadata"]

    async def list_metadata(self, name):
        return {i: row["metadata"] for i, row in self.collections[name]["rows"].items()}

    async def upsert_vectors(self, name, vectors, ids, metadata=None):
        self.upserts += len(ids)
        for item_id, vector, meta in zip(ids, vectors, metadata or [{}] * len(ids), strict=True):
            self.collections[name]["rows"][item_id] = {"vector": vector, "metadata": meta}

    async def delete_vectors(self, name, ids):
        for item_id in ids:
            self.collections[name]["rows"].pop(item_id, None)

    async def search(self, name, vector, limit, where):
        rows = []
        for item_id, row in self.collections[name]["rows"].items():
            if where and any(row["metadata"].get(k) != v for k, v in where.items()):
                continue
            similarity = sum(a * b for a, b in zip(vector, row["vector"], strict=True))
            rows.append({"id": item_id, "distance": 1.0 - similarity})
        return sorted(rows, key=lambda r: r["distance"])[:limit]


class MemoryManager:
    """Stands for VectorDBManager, with the store and the model above."""

    def __init__(self) -> None:
        self.backend = MemoryBackend()
        self.embedding_model = WordVectors()

    async def initialize(self):
        return None

    async def embed_texts(self, texts, kind="document"):
        return await self.embedding_model.embed(texts, kind)

    async def search_vectors(self, collection_name, query_text, limit=10, filter_metadata=None):
        vector = (await self.embed_texts([query_text], "query"))[0]
        return await self.backend.search(collection_name, vector, limit, filter_metadata)


@pytest.fixture
def available():
    with patch.object(indexing, "vector_search_unavailable_reason", return_value=None):
        yield


@pytest.fixture
def index(available):
    return EntityIndex(MemoryManager())


def rows(index: EntityIndex) -> dict[str, Any]:
    return index.manager.backend.collections[ENTITY_COLLECTION]["rows"]


class TestWhatIsIndexed:
    def test_main_entities_only(self):
        graph = make_home()
        assert is_indexed(graph.entities["light.salon_spot_01"])
        assert not is_indexed(graph.entities["sensor.capteur_salon_battery"])  # diagnostic
        assert not is_indexed(graph.entities["light.cachee_salon"])  # hidden


class TestSync:
    @pytest.mark.asyncio
    async def test_first_sync_indexes_every_main_entity(self, index):
        graph = make_home()
        result = await index.sync(graph)
        expected = {e.entity_id for e in graph.entities.values() if is_indexed(e)}
        assert set(rows(index)) == expected
        assert result == {"added_or_updated": len(expected), "removed": 0, "total": len(expected)}
        assert index.indexed == index.total == len(expected)

    @pytest.mark.asyncio
    async def test_metadata_carries_the_filters(self, index):
        await index.sync(make_home())
        meta = rows(index)["sensor.capteur_salon_temperature"]["metadata"]
        assert meta["domain"] == "sensor"
        assert meta["area_id"] == "salon"
        assert meta["floor_id"] == "rdc"
        assert meta["fingerprint"]

    @pytest.mark.asyncio
    async def test_second_sync_embeds_nothing(self, index):
        await index.sync(make_home())
        model = index.manager.embedding_model
        model.calls.clear()
        result = await index.sync(make_home())
        assert result["added_or_updated"] == 0
        assert model.calls == []

    @pytest.mark.asyncio
    async def test_only_what_changed_is_embedded_again(self, index):
        await index.sync(make_home())
        model = index.manager.embedding_model
        model.calls.clear()

        graph = make_home()
        graph.entities["light.cuisine_01"].name = "Plafonnier cuisine"
        result = await index.sync(graph)

        assert result["added_or_updated"] == 1
        assert len(model.calls) == 1
        assert "Plafonnier cuisine" in model.calls[0][0]

    @pytest.mark.asyncio
    async def test_moving_an_entity_to_another_area_updates_it(self, index):
        await index.sync(make_home())
        graph = make_home()
        moved = graph.entities["light.cuisine_01"]
        moved.area_id, moved.area_name = "salon", "Salon"
        assert (await index.sync(graph))["added_or_updated"] == 1
        assert rows(index)["light.cuisine_01"]["metadata"]["area_id"] == "salon"

    @pytest.mark.asyncio
    async def test_entities_that_no_longer_exist_are_removed(self, index):
        await index.sync(make_home())
        graph = make_home()
        del graph.entities["camera.reolink_jardin"]
        result = await index.sync(graph)
        assert result["removed"] == 1
        assert "camera.reolink_jardin" not in rows(index)

    @pytest.mark.asyncio
    async def test_changing_the_embedding_model_rebuilds_the_index(self, index):
        await index.sync(make_home())
        index.manager.embedding_model.name = "another-model"
        result = await index.sync(make_home())
        assert result["added_or_updated"] == result["total"]
        metadata = index.manager.backend.collections[ENTITY_COLLECTION]["metadata"]
        assert metadata["embedding_model"] == "another-model"

    @pytest.mark.asyncio
    async def test_embeds_in_batches(self, index):
        with patch.object(indexing, "_EMBED_BATCH", 4):
            await index.sync(make_home())
        assert max(len(call) for call in index.manager.embedding_model.calls) == 4


class TestQuery:
    @pytest.mark.asyncio
    async def test_closest_entities_first(self, index):
        await index.sync(make_home())
        found = await index.query("Reolink Jardin camera", limit=3)
        assert found[0][0] == "camera.reolink_jardin"
        assert all(0.0 <= similarity <= 1.0 for _, similarity in found)

    @pytest.mark.asyncio
    async def test_filter(self, index):
        await index.sync(make_home())
        found = await index.query("temperature", limit=10, where={"area_id": "gaia"})
        assert [entity_id for entity_id, _ in found] == [
            "sensor.temperature_sensor_chambre_gaia",
            "cover.velux_gaia",
        ]

    @pytest.mark.asyncio
    async def test_a_perfect_match_is_kept(self, index):
        """A distance of 0.0 used to be read as "no distance" and dropped."""

        async def exact(**_):
            return [{"id": "light.salon_spot_01", "distance": 0.0}, {"id": "x", "distance": None}]

        index.manager.search_vectors = exact
        assert await index.query("anything") == [("light.salon_spot_01", 1.0)]


class TestBackgroundBuild:
    @pytest.mark.asyncio
    async def test_starts_in_the_background_and_becomes_ready(self, index):
        graph = make_home()
        assert not index.queryable()
        index.ensure_started(graph)
        assert index.state == "building"
        await index.wait(5)
        assert index.queryable()
        assert index.status()["state"] == "ready"
        assert index.status()["indexed"] == index.status()["total"] > 0

    @pytest.mark.asyncio
    async def test_same_graph_is_not_indexed_twice(self, index):
        graph = make_home()
        index.ensure_started(graph)
        await index.wait(5)
        task = index._task
        index.ensure_started(graph)
        assert index._task is task

    @pytest.mark.asyncio
    async def test_a_newer_graph_is_synced_while_queries_keep_working(self, index):
        index.ensure_started(make_home())
        await index.wait(5)
        gate = asyncio.Event()
        original = index.manager.embed_texts

        async def slow(texts, kind="document"):
            await gate.wait()
            return await original(texts, kind)

        index.manager.embed_texts = slow
        newer = make_home()
        newer.entities["light.cuisine_01"].name = "Plafonnier"
        index.ensure_started(newer)
        await asyncio.sleep(0)
        assert index.queryable()  # the previous index still answers
        gate.set()
        await index.wait(5)
        assert index.state == "ready"

    @pytest.mark.asyncio
    async def test_failure_is_reported_and_not_retried_on_the_same_graph(self, index):
        async def broken(texts, kind="document"):
            raise RuntimeError("model unavailable")

        index.manager.embed_texts = broken
        graph = make_home()
        index.ensure_started(graph)
        await index.wait(5)
        assert index.state == "failed"
        assert index.status()["error"] == "model unavailable"
        assert not index.queryable()
        task = index._task
        index.ensure_started(graph)
        assert index._task is task

    @pytest.mark.asyncio
    async def test_nothing_starts_when_vector_search_is_unavailable(self):
        index = EntityIndex(MemoryManager())
        with patch.object(
            indexing, "vector_search_unavailable_reason", return_value="not installed"
        ):
            index.ensure_started(make_home())
            assert index._task is None
            assert index.status() == {"available": False, "reason": "not installed"}
            assert await index.rebuild() == {"available": False, "reason": "not installed"}

    @pytest.mark.asyncio
    async def test_rebuild_starts_from_nothing(self, index):
        graph = make_home()
        await index.sync(graph)
        rows(index)["ghost.entity"] = {"vector": [0.0] * 96, "metadata": {}}
        with patch.object(indexing, "get_home_graph", return_value=graph):
            status = await index.rebuild()
        assert status["state"] == "ready"
        assert "ghost.entity" not in rows(index)


class TestAvailability:
    def test_disabled(self, monkeypatch):
        monkeypatch.setenv("HASS_MCP_VECTOR_DB_ENABLED", "false")
        from app.core.vectordb.config import VectorDBConfig

        with patch.object(indexing, "get_vectordb_config", return_value=VectorDBConfig()):
            assert "disabled" in indexing.vector_search_unavailable_reason()

    def _config(self, **values):
        from unittest.mock import MagicMock

        config = MagicMock()
        config.is_enabled.return_value = True
        config.get_backend.return_value = values.get("backend", "chroma")
        config.get_embedding_model.return_value = values.get("provider", "sentence-transformers")
        config.get_openai_api_key.return_value = values.get("key")
        return patch.object(indexing, "get_vectordb_config", return_value=config)

    def test_missing_package_is_named(self):
        with (
            self._config(),
            patch.object(indexing.importlib.util, "find_spec", return_value=None),
        ):
            assert "'chromadb' package is not installed" in (
                indexing.vector_search_unavailable_reason()
            )

    def test_unimplemented_backend(self):
        with self._config(backend="qdrant"):
            assert "not implemented" in indexing.vector_search_unavailable_reason()

    def test_missing_api_key(self):
        with (
            self._config(provider="openai"),
            patch.object(indexing.importlib.util, "find_spec", return_value=object()),
        ):
            assert "HASS_MCP_OPENAI_API_KEY" in indexing.vector_search_unavailable_reason()

    def test_available(self):
        with (
            self._config(),
            patch.object(indexing.importlib.util, "find_spec", return_value=object()),
        ):
            assert indexing.vector_search_unavailable_reason() is None

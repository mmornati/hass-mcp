"""The entity index against a real Chroma database.

The other vector tests replace Chroma with a mock, which is how a store that could not
create a collection, rejected the metadata and ignored re-indexing went unnoticed. These
run the real library on a temporary directory. They are skipped when ``chromadb`` is not
installed (it is an optional extra): run them with ``uv run --with chromadb pytest``.
"""

import stat
from unittest.mock import patch

import pytest

pytest.importorskip("chromadb")

from app.core.vectordb import indexing  # noqa: E402
from app.core.vectordb.chroma_backend import ChromaBackend  # noqa: E402
from app.core.vectordb.config import VectorDBConfig  # noqa: E402
from app.core.vectordb.indexing import ENTITY_COLLECTION, EntityIndex, is_indexed  # noqa: E402
from app.core.vectordb.lexical import describe_entity  # noqa: E402
from app.core.vectordb.manager import VectorDBManager  # noqa: E402
from tests.home_fixture import WordVectors, make_home  # noqa: E402


async def make_manager(path) -> VectorDBManager:
    config = VectorDBConfig()
    with patch.object(config, "get_chroma_path", return_value=str(path)):
        manager = VectorDBManager(config)
        manager.embedding_model = WordVectors()
        manager.backend = ChromaBackend(config)
        await manager.backend.initialize()
    manager._initialized = True
    return manager


@pytest.fixture
def available():
    with patch.object(indexing, "vector_search_unavailable_reason", return_value=None):
        yield


@pytest.mark.usefixtures("available")
class TestRealChroma:
    @pytest.mark.asyncio
    async def test_index_then_query(self, tmp_path):
        index = EntityIndex(await make_manager(tmp_path / "db"))
        graph = make_home()
        result = await index.sync(graph)
        expected = sum(1 for e in graph.entities.values() if is_indexed(e))
        assert result == {"added_or_updated": expected, "removed": 0, "total": expected}

        found = await index.query("Reolink Jardin camera", limit=3)
        assert found[0][0] == "camera.reolink_jardin"
        # Cosine space: similarities are real proportions, best first.
        similarities = [s for _, s in found]
        assert similarities == sorted(similarities, reverse=True)
        assert 0.5 < similarities[0] <= 1.0

    @pytest.mark.asyncio
    async def test_entities_without_area_or_device_are_accepted(self, tmp_path):
        """Chroma refuses None in metadata: such entities used to fail the whole batch."""
        index = EntityIndex(await make_manager(tmp_path / "db"))
        await index.sync(make_home())
        stored = await index.manager.backend.list_metadata(ENTITY_COLLECTION)
        assert "sun.sun" in stored
        assert "area_id" not in stored["sun.sun"]

    @pytest.mark.asyncio
    async def test_filters(self, tmp_path):
        index = EntityIndex(await make_manager(tmp_path / "db"))
        await index.sync(make_home())
        one = await index.query("temperature", limit=10, where={"area_id": "gaia"})
        assert {e for e, _ in one} == {"sensor.temperature_sensor_chambre_gaia", "cover.velux_gaia"}
        two = await index.query(
            "temperature", limit=10, where={"domain": "sensor", "floor_id": "etage"}
        )
        assert {e for e, _ in two} == {
            "sensor.temperature_sensor_chambre_gaia",
            "sensor.radiateur_temperature",
        }

    @pytest.mark.asyncio
    async def test_reindexing_replaces_instead_of_being_ignored(self, tmp_path):
        index = EntityIndex(await make_manager(tmp_path / "db"))
        await index.sync(make_home())

        graph = make_home()
        graph.entities["light.cuisine_01"].name = "Plafonnier atelier"
        del graph.entities["camera.reolink_jardin"]
        result = await index.sync(graph)
        assert result["added_or_updated"] == 1
        assert result["removed"] == 1

        stored = await index.manager.backend.list_metadata(ENTITY_COLLECTION)
        assert "camera.reolink_jardin" not in stored
        # The stored vector is the one of the new description, not of the old one.
        found = await index.query(describe_entity(graph.entities["light.cuisine_01"]), limit=1)
        assert found[0][0] == "light.cuisine_01"
        assert found[0][1] == pytest.approx(1.0, abs=1e-3)

    @pytest.mark.asyncio
    async def test_index_survives_a_restart_and_is_not_rebuilt(self, tmp_path):
        first = EntityIndex(await make_manager(tmp_path / "db"))
        await first.sync(make_home())
        await first.manager.backend.close()

        second = EntityIndex(await make_manager(tmp_path / "db"))
        result = await second.sync(make_home())
        assert result["added_or_updated"] == 0
        assert second.manager.embedding_model.calls == []
        text = describe_entity(make_home().entities["cover.velux_gaia"])
        assert (await second.query(text, limit=1))[0][0] == "cover.velux_gaia"

    @pytest.mark.asyncio
    async def test_another_embedding_model_rebuilds(self, tmp_path):
        first = EntityIndex(await make_manager(tmp_path / "db"))
        await first.sync(make_home())
        await first.manager.backend.close()

        second = EntityIndex(await make_manager(tmp_path / "db"))
        second.manager.embedding_model.name = "another-model"
        result = await second.sync(make_home())
        assert result["added_or_updated"] == result["total"]

    @pytest.mark.asyncio
    async def test_database_directory_is_private(self, tmp_path):
        path = tmp_path / "db"
        await make_manager(path)
        assert stat.S_IMODE(path.stat().st_mode) == 0o700

    @pytest.mark.asyncio
    async def test_search_end_to_end(self, tmp_path, small_home):
        """search_home with the real store: words and vectors together."""
        from app.core.vectordb import search

        index = EntityIndex(await make_manager(tmp_path / "db"))
        await index.sync(small_home)
        index.state = "ready"
        index._synced_graph_at = small_home.built_at

        async def no_states(entity_ids):
            return {}

        with (
            patch.object(search, "get_entity_index", return_value=index),
            patch.object(search, "_current_states", side_effect=no_states),
        ):
            answer = await search.search_home("lumière du salon")
        assert answer["engine"] == "words+vectors"
        assert answer["results"][0]["entity_id"] == "light.salon_spot_01"
        assert "similarity" in answer["results"][0]

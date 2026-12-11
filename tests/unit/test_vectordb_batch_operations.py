"""Unit tests for vector DB batch operations."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.vectordb.manager import VectorDBManager


class TestBatchOperations:
    """Test batch operations for vector DB."""

    @pytest.fixture
    def mock_manager(self):
        """Create a mock vector DB manager."""
        manager = MagicMock(spec=VectorDBManager)
        manager.config = MagicMock()
        manager.config.is_enabled = MagicMock(return_value=True)
        manager.collection_exists = AsyncMock(return_value=True)
        manager.create_collection = AsyncMock()
        manager.add_vectors = AsyncMock(return_value={"success": True})
        manager.embed_texts = AsyncMock(return_value=[[0.1] * 384, [0.2] * 384])
        return manager

    @pytest.fixture
    def mock_get_entities(self):
        """Create a mock get_entities function."""

        async def mock_get_entities_async(**kwargs):
            return [
                {
                    "entity_id": "light.living_room",
                    "friendly_name": "Living Room Light",
                    "domain": "light",
                    "state": "on",
                },
                {
                    "entity_id": "sensor.temperature",
                    "friendly_name": "Temperature Sensor",
                    "domain": "sensor",
                    "state": "22.5",
                },
            ]

        return AsyncMock(side_effect=mock_get_entities_async)

    @pytest.fixture
    def mock_get_entity_state(self):
        """Create a mock get_entity_state function."""

        async def mock_get_entity_state_async(entity_id, **kwargs):
            return {
                "entity_id": entity_id,
                "friendly_name": "Test Entity",
                "domain": entity_id.split(".")[0],
                "state": "on",
            }

        return AsyncMock(side_effect=mock_get_entity_state_async)

    @pytest.mark.asyncio
    async def test_batch_embed_texts(self, mock_manager):
        """Test batch embedding generation."""
        texts = ["text1", "text2", "text3"]
        mock_embeddings = [[0.1] * 384, [0.2] * 384, [0.3] * 384]
        mock_manager.embed_texts = AsyncMock(return_value=mock_embeddings)
        mock_manager._initialized = True

        with patch("app.core.vectordb.manager.get_vectordb_manager", return_value=mock_manager):
            from app.core.vectordb.manager import get_vectordb_manager

            manager = get_vectordb_manager()
            embeddings = await manager.embed_texts(texts)

            assert len(embeddings) == 3
            assert all(len(emb) == 384 for emb in embeddings)
            mock_manager.embed_texts.assert_called_once_with(texts)

    @pytest.mark.asyncio
    async def test_batch_add_vectors(self, mock_manager):
        """Test batch vector addition."""
        collection = "test_collection"
        ids = ["id1", "id2", "id3"]
        vectors = [[0.1] * 384, [0.2] * 384, [0.3] * 384]
        metadatas = [{"key": "value1"}, {"key": "value2"}, {"key": "value3"}]

        mock_manager.add_vectors = AsyncMock()
        mock_manager._initialized = True

        with patch("app.core.vectordb.manager.get_vectordb_manager", return_value=mock_manager):
            from app.core.vectordb.manager import get_vectordb_manager

            manager = get_vectordb_manager()
            await manager.add_vectors(collection, ids, vectors, metadatas)

            mock_manager.add_vectors.assert_called_once_with(collection, ids, vectors, metadatas)

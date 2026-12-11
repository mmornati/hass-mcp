"""Integration tests for the labels API against a real Home Assistant.

Reads run against any instance. Writes only run against a throwaway one, started for
the tests: see scripts/ci/throwaway.py.
"""

import os
import secrets
import sys

import pytest

from app.api.labels import create_label, delete_label, get_label, get_labels, update_label

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "ci"))
from throwaway import writes_allowed  # noqa: E402

needs_throwaway = pytest.mark.skipif(
    writes_allowed() is not None, reason=f"writes are not allowed: {writes_allowed()}"
)


@pytest.mark.integration
class TestLabelsAPIIntegration:
    """Test the labels API with a real Home Assistant instance."""

    async def test_get_labels_real(self):
        """Labels come from the registry, over the WebSocket API."""
        labels = await get_labels()

        assert isinstance(labels, list)
        for label in labels:
            assert "label_id" in label
            assert "name" in label

    @needs_throwaway
    async def test_label_lifecycle_real(self):
        """Create, change and delete a label of our own; no existing label is touched."""
        name = f"integration-{secrets.token_hex(3)}"

        created = await create_label(name, color="indigo", icon="mdi:tag")
        assert "error" not in created, created
        label_id = created["label_id"]
        try:
            assert created["name"] == name
            assert created["color"] == "indigo"

            updated = await update_label(label_id, {"description": "set by the tests"})
            assert updated["description"] == "set by the tests"
            assert updated["color"] == "indigo"

            found = await get_label(label_id)
            assert found is not None
            assert found["name"] == name
        finally:
            deleted = await delete_label(label_id)

        assert "error" not in deleted, deleted
        assert await get_label(label_id) is None

"""Integration tests for the areas API against a real Home Assistant.

Reads run against any instance. Writes only run against a throwaway one, started for
the tests: see scripts/ci/throwaway.py.
"""

import os
import secrets
import sys

import pytest

from app.api.areas import (
    create_area,
    delete_area,
    get_area_entities,
    get_area_summary,
    get_areas,
    update_area,
)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "ci"))
from throwaway import writes_allowed  # noqa: E402

needs_throwaway = pytest.mark.skipif(
    writes_allowed() is not None, reason=f"writes are not allowed: {writes_allowed()}"
)


@pytest.mark.integration
class TestAreasAPIIntegration:
    """Test the areas API with a real Home Assistant instance."""

    async def test_get_areas_real(self):
        """Areas come from the registry, over the WebSocket API."""
        areas = await get_areas()

        assert isinstance(areas, list)
        for area in areas:
            assert "area_id" in area
            assert "name" in area
            assert "aliases" in area

    async def test_get_area_entities_real(self):
        """The entities of an area are a list, possibly empty."""
        areas = await get_areas()
        if not areas:
            pytest.skip("No areas on this instance")

        entities = await get_area_entities(areas[0]["area_id"])

        assert isinstance(entities, list)

    async def test_get_area_summary_real(self):
        """The summary counts every area."""
        summary = await get_area_summary()

        assert isinstance(summary["total_areas"], int)
        assert isinstance(summary["areas"], dict)
        for area in summary["areas"].values():
            assert "name" in area
            assert "entity_count" in area
            assert "domain_counts" in area

    @needs_throwaway
    async def test_area_lifecycle_real(self):
        """Create, rename and delete an area of our own; no existing area is touched."""
        name = f"Integration test {secrets.token_hex(3)}"

        created = await create_area(name, icon="mdi:test-tube")
        assert "error" not in created, created
        area_id = created["area_id"]
        try:
            assert created["name"] == name

            updated = await update_area(area_id, name=f"{name} renamed")
            assert updated["name"] == f"{name} renamed"
            assert updated["icon"] == "mdi:test-tube"

            assert any(a["area_id"] == area_id for a in await get_areas())
        finally:
            deleted = await delete_area(area_id)

        assert deleted == {"status": "deleted", "area_id": area_id}
        assert all(a["area_id"] != area_id for a in await get_areas())

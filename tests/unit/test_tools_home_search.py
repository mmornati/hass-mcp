"""Unit tests for the tools built on the home graph and the home search."""

from unittest.mock import AsyncMock, patch

import pytest

from app.api.entity_suggestions import get_entity_suggestions
from app.core.vectordb import indexing, search
from app.core.vectordb.description import generate_entity_description_enhanced
from app.tools import home, query_processing, unified


@pytest.fixture(autouse=True)
def token():
    with patch("app.core.decorators.HA_TOKEN", "test-token"):
        yield


@pytest.fixture
def no_vectors():
    """Vector search not installed, states not readable: the default situation."""
    with (
        patch.object(indexing, "vector_search_unavailable_reason", return_value="not installed"),
        patch.object(search, "_current_states", AsyncMock(return_value={})),
    ):
        yield


@pytest.mark.usefixtures("small_home", "no_vectors")
class TestSearchEntitiesTool:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("mode", ["hybrid", "semantic"])
    async def test_natural_language_modes_work_without_the_vector_extra(self, mode):
        """These modes used to raise a TypeError and silently list by keyword."""
        answer = await unified.search_entities(query="lumière du salon", search_mode=mode)
        assert answer["results"][0]["entity_id"] == "light.salon_spot_01"
        assert answer["engine"] == "words"
        assert answer["vector_index"] == {"available": False, "reason": "not installed"}

    @pytest.mark.asyncio
    async def test_area_floor_and_domain_filters(self):
        answer = await unified.search_entities(
            query="temperature", search_mode="hybrid", floor="Etage", domain="sensor", limit=5
        )
        assert {r["entity_id"] for r in answer["results"]} == {
            "sensor.temperature_sensor_chambre_gaia",
            "sensor.radiateur_temperature",
        }
        answer = await unified.search_entities(
            query="temperature", search_mode="hybrid", area_id="Chambre Gaia"
        )
        assert [r["entity_id"] for r in answer["results"]] == [
            "sensor.temperature_sensor_chambre_gaia"
        ]

    @pytest.mark.asyncio
    async def test_natural_language_modes_need_a_query(self):
        answer = await unified.search_entities(search_mode="hybrid")
        assert "query is required" in answer["error"]

    @pytest.mark.asyncio
    async def test_invalid_mode(self):
        answer = await unified.search_entities(query="x", search_mode="fuzzy")
        assert "Invalid search_mode" in answer["error"]

    @pytest.mark.asyncio
    async def test_keyword_mode_still_lists_exact_matches(self):
        entities = [
            {"entity_id": "light.salon_spot_01", "state": "on", "attributes": {}},
        ]
        with patch("app.tools.unified.get_entities", AsyncMock(return_value=entities)):
            answer = await unified.search_entities(query="salon")
        assert answer["count"] == 1
        assert "note" not in answer

    @pytest.mark.asyncio
    async def test_keyword_mode_with_no_exact_match_looks_for_the_words(self):
        with patch("app.tools.unified.get_entities", AsyncMock(return_value=[])):
            answer = await unified.search_entities(query="lumière du salon")
        assert answer["results"][0]["entity_id"] == "light.salon_spot_01"
        assert answer["search_mode"] == "keyword"
        assert "word-by-word" in answer["note"]

    @pytest.mark.asyncio
    async def test_keyword_mode_with_nothing_at_all_stays_empty(self):
        with patch("app.tools.unified.get_entities", AsyncMock(return_value=[])):
            answer = await unified.search_entities(query="xyzzy")
        assert answer["count"] == 0


@pytest.mark.usefixtures("small_home", "no_vectors")
class TestHomeStructureTool:
    @pytest.mark.asyncio
    async def test_overview(self):
        answer = await home.get_home_structure()
        assert [f["name"] for f in answer["floors"]] == ["Rez-de-chaussée", "Etage"]
        assert answer["totals"]["areas"] == 5

    @pytest.mark.asyncio
    async def test_area_by_name(self):
        answer = await home.get_home_structure(area="cuisine")
        assert answer["area"]["name"] == "Cuisine"
        assert {d["name"] for d in answer["area"]["devices"]} == {"plug_cuisine_01"}
        assert [e["entity_id"] for e in answer["area"]["entities_without_device"]] == [
            "light.cuisine_01"
        ]

    @pytest.mark.asyncio
    async def test_floor_by_name_without_accent(self):
        answer = await home.get_home_structure(floor="étage")
        assert [f["name"] for f in answer["floors"]] == ["Etage"]

    @pytest.mark.asyncio
    async def test_unknown_names_list_the_valid_ones(self):
        assert "Areas: " in (await home.get_home_structure(area="grenier"))["error"]
        assert "Floors: " in (await home.get_home_structure(floor="attic"))["error"]


@pytest.mark.usefixtures("small_home")
class TestSearchIndexTool:
    @pytest.mark.asyncio
    async def test_status_when_not_installed(self, no_vectors):
        assert await home.manage_search_index() == {
            "available": False,
            "reason": "not installed",
        }

    @pytest.mark.asyncio
    async def test_sync_and_rebuild_when_not_installed(self, no_vectors):
        assert (await home.manage_search_index("sync"))["available"] is False
        assert (await home.manage_search_index("rebuild"))["available"] is False

    @pytest.mark.asyncio
    async def test_invalid_action(self):
        assert "Invalid action" in (await home.manage_search_index("drop"))["error"]


@pytest.mark.usefixtures("small_home", "no_vectors")
class TestEntitySuggestions:
    @pytest.mark.asyncio
    async def test_same_device_first_then_same_area(self):
        found = await get_entity_suggestions("sensor.capteur_salon_temperature")
        by_id = {s["entity_id"]: s for s in found}
        assert found[0]["entity_id"] == "binary_sensor.capteur_salon_motion"
        assert found[0]["relationship_type"] == "same_device"
        assert "Capteur Salon" in found[0]["explanation"]
        assert by_id["light.salon_spot_01"]["relationship_type"] == "same_area"
        assert by_id["light.salon_spot_01"]["area"] == "Salon"

    @pytest.mark.asyncio
    async def test_same_kind_in_other_rooms_same_floor_first(self):
        found = await get_entity_suggestions(
            "sensor.temperature_sensor_chambre_gaia", relationship_types=["same_kind"]
        )
        assert [s["entity_id"] for s in found] == [
            "sensor.radiateur_temperature",
            "sensor.capteur_salon_temperature",
        ]
        assert "same floor" in found[0]["explanation"]

    @pytest.mark.asyncio
    async def test_diagnostic_entities_of_the_device_are_listed_last(self):
        found = await get_entity_suggestions(
            "sensor.capteur_salon_temperature", relationship_types=["same_device"]
        )
        assert [s["entity_id"] for s in found] == [
            "binary_sensor.capteur_salon_motion",
            "sensor.capteur_salon_battery",
        ]

    @pytest.mark.asyncio
    async def test_each_entity_appears_once_with_its_strongest_relation(self):
        found = await get_entity_suggestions("light.salon_spot_01", limit=50)
        entity_ids = [s["entity_id"] for s in found]
        assert len(entity_ids) == len(set(entity_ids))
        assert "light.salon_spot_01" not in entity_ids
        scores = [s["relationship_score"] for s in found]
        assert scores == sorted(scores, reverse=True)

    @pytest.mark.asyncio
    async def test_limit(self):
        assert len(await get_entity_suggestions("light.salon_spot_01", limit=2)) == 2

    @pytest.mark.asyncio
    async def test_same_domain_only_on_request(self):
        found = await get_entity_suggestions(
            "light.salon_spot_01", relationship_types=["same_domain"]
        )
        assert [s["entity_id"] for s in found] == ["light.cuisine_01"]

    @pytest.mark.asyncio
    async def test_unknown_entity_and_unknown_relationship(self):
        assert "not found" in (await get_entity_suggestions("light.nope"))[0]["error"]
        answer = await get_entity_suggestions("light.salon_spot_01", relationship_types=["x"])
        assert "Unknown relationship type" in answer[0]["error"]

    @pytest.mark.asyncio
    async def test_similar_descriptions_come_from_the_vector_index(self):
        class Index:
            def ensure_started(self, graph):
                pass

            def queryable(self):
                return True

            async def query(self, text, limit=20, where=None):
                return [("light.salon_spot_01", 1.0), ("camera.reolink_jardin", 0.8)]

        with patch("app.api.entity_suggestions.get_entity_index", return_value=Index()):
            found = await get_entity_suggestions(
                "light.salon_spot_01", relationship_types=["similar_capabilities"]
            )
        assert [s["entity_id"] for s in found] == ["camera.reolink_jardin"]
        assert found[0]["relationship_score"] == pytest.approx(0.68)


@pytest.mark.usefixtures("small_home", "no_vectors")
class TestQueryResolution:
    @pytest.mark.asyncio
    async def test_french_command_resolves_to_the_entity(self):
        answer = await query_processing.process_natural_language_query(
            "Allume la lumière de la cuisine"
        )
        assert answer["intent"] == "CONTROL"
        assert answer["action"] == "on"
        assert answer["entities"][0]["entity_id"] == "light.cuisine_01"
        assert answer["entities"][0]["area"] == "Cuisine"

    @pytest.mark.asyncio
    async def test_a_command_keeps_only_confident_matches(self):
        found = await query_processing._resolve_entities("lumière du salon", intent="CONTROL")
        assert [e["entity_id"] for e in found] == ["light.salon_spot_01"]
        loose = await query_processing._resolve_entities("lumière du salon", intent="SEARCH")
        assert len(loose) > len(found)

    @pytest.mark.asyncio
    async def test_resolution_failure_gives_no_entity(self):
        with patch.object(
            query_processing, "search_home", AsyncMock(side_effect=RuntimeError("x"))
        ):
            assert await query_processing._resolve_entities("lumière") == []


@pytest.mark.usefixtures("small_home")
class TestEntityDescription:
    @pytest.mark.asyncio
    async def test_area_and_device_come_from_the_graph(self):
        """A state has no area or device: the description used to say "an area"."""
        state = {
            "entity_id": "light.salon_spot_01",
            "state": "off",
            "attributes": {"friendly_name": "salon_spot_01"},
        }
        text = await generate_entity_description_enhanced(state)
        assert "Salon" in text
        assert "Philips" in text
        assert "unknown" not in text
        assert "an area" not in text

    @pytest.mark.asyncio
    async def test_entity_without_area_has_no_placeholder(self):
        state = {"entity_id": "sun.sun", "state": "above_horizon", "attributes": {}}
        text = await generate_entity_description_enhanced(state)
        assert "unknown" not in text
        assert "an area" not in text

"""Unit tests for the home graph (app.core.homegraph)."""

from unittest.mock import AsyncMock, patch

import pytest

from app.core import homegraph
from app.core.homegraph import describe_structure, get_home_graph
from tests import home_fixture
from tests.home_fixture import make_home


class TestBuildGraph:
    def test_area_comes_from_the_device_when_the_entity_has_none(self):
        entity = make_home().entities["sensor.capteur_salon_temperature"]
        assert entity.area_name == "Salon"
        assert entity.floor_name == "Rez-de-chaussée"
        assert entity.device_name == "Capteur Salon"
        assert entity.manufacturer == "Aqara"

    def test_area_set_on_the_entity_is_used(self):
        entity = make_home().entities["light.cuisine_01"]
        assert entity.area_id == "cuisine"
        assert entity.device_id is None

    def test_name_device_class_and_unit_come_from_the_state(self):
        entity = make_home().entities["sensor.plug_cuisine_01_power"]
        assert entity.name == "plug_cuisine_01 Power"
        assert entity.device_class == "power"
        assert entity.unit == "W"

    def test_labels_of_the_entity_and_of_its_device_are_named(self):
        graph = make_home()
        assert graph.entities["light.salon_spot_01"].labels == ["Lampe"]
        assert graph.entities["switch.plug_cuisine_01"].labels == ["Prise"]

    def test_device_name_chosen_by_the_user_wins(self):
        assert make_home().entities["sensor.lave_linge_power"].device_name == "Machine à laver"

    def test_disabled_entities_are_left_out_and_hidden_ones_marked(self):
        graph = make_home()
        assert "light.ancienne_lampe" not in graph.entities
        assert graph.entities["light.cachee_salon"].hidden is True

    def test_entity_without_registry_entry_is_kept(self):
        entity = make_home().entities["sun.sun"]
        assert entity.name == "Sun"
        assert entity.area_id is None

    def test_category_is_recorded(self):
        assert make_home().entities["sensor.capteur_salon_battery"].category == "diagnostic"

    def test_summary_leaves_out_what_is_unknown(self):
        summary = make_home().entities["sun.sun"].summary()
        assert summary == {"entity_id": "sun.sun", "name": "Sun", "domain": "sun"}

    def test_lookup_by_area_and_device(self):
        graph = make_home()
        assert {e.entity_id for e in graph.on_device("dev_plug")} == {
            "switch.plug_cuisine_01",
            "sensor.plug_cuisine_01_power",
        }
        assert "light.salon_spot_01" in {e.entity_id for e in graph.in_area("salon")}

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("salon", "salon"),
            ("Salon", "salon"),
            ("SALLE DE BAIN ETAGE", "sdb"),
            ("bathroom", "sdb"),
            ("sdb", "sdb"),
            ("nowhere", None),
        ],
    )
    def test_find_area_by_id_name_or_alias_without_accents(self, text, expected):
        assert make_home().find_area(text) == expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [("étage", "etage"), ("ground floor", "rdc"), ("Rez-de-chaussee", "rdc"), ("attic", None)],
    )
    def test_find_floor(self, text, expected):
        assert make_home().find_floor(text) == expected


class TestDescribeStructure:
    def test_overview_groups_areas_by_floor(self):
        overview = describe_structure(make_home())
        floors = {f["name"]: [a["name"] for a in f["areas"]] for f in overview["floors"]}
        assert floors["Etage"] == ["Chambre Gaia", "Salle de Bain étage"]
        assert set(floors["Rez-de-chaussée"]) == {"Salon", "Cuisine"}
        assert [a["name"] for a in overview["areas_without_floor"]] == ["Jardin"]
        assert overview["totals"]["floors"] == 2
        assert overview["totals"]["areas"] == 5

    def test_overview_counts_entities_by_domain(self):
        overview = describe_structure(make_home())
        salon = next(a for f in overview["floors"] for a in f["areas"] if a["name"] == "Salon")
        # Diagnostic and hidden entities are not counted.
        assert salon["domains"] == {"binary_sensor": 1, "light": 1, "sensor": 1}

    def test_one_area_lists_devices_with_their_entities(self):
        detail = describe_structure(make_home(), area_id="salon")
        area = detail["area"]
        assert detail["floor"] == "Rez-de-chaussée"
        devices = {d["name"]: d for d in area["devices"]}
        assert {e["entity_id"] for e in devices["Capteur Salon"]["entities"]} == {
            "binary_sensor.capteur_salon_motion",
            "sensor.capteur_salon_temperature",
        }
        assert area["configuration_and_diagnostic_entities"] == 2

    def test_one_floor(self):
        detail = describe_structure(make_home(), floor_id="etage")
        assert [f["name"] for f in detail["floors"]] == ["Etage"]


class TestGetHomeGraph:
    @pytest.fixture(autouse=True)
    def _reset(self):
        homegraph.reset_home_graph()
        yield
        homegraph.reset_home_graph()

    def _sources(self, **overrides):
        values = {
            "app.api.floors.get_floors": home_fixture.FLOORS,
            "app.api.areas.get_areas": home_fixture.AREAS,
            "app.api.labels.get_labels": home_fixture.LABELS,
            "app.api.entity_registry.list_device_registry": home_fixture.DEVICES,
            "app.api.entity_registry.list_entity_registry": home_fixture.REGISTRY,
            "app.api.entities.get_entities": home_fixture.STATES,
        }
        values.update(overrides)
        return {
            target: AsyncMock(side_effect=value)
            if isinstance(value, Exception)
            else AsyncMock(return_value=value)
            for target, value in values.items()
        }

    async def _build(self, sources, **kwargs):
        patches = [patch(target, mock) for target, mock in sources.items()]
        for item in patches:
            item.start()
        try:
            return await get_home_graph(**kwargs)
        finally:
            for item in patches:
                item.stop()

    @pytest.mark.asyncio
    async def test_built_from_the_registries_and_kept(self):
        sources = self._sources()
        graph = await self._build(sources)
        assert graph.entities["cover.velux_gaia"].area_name == "Chambre Gaia"
        assert await self._build(sources) is graph
        assert sources["app.api.areas.get_areas"].await_count == 1

    @pytest.mark.asyncio
    async def test_refresh_reads_again(self):
        sources = self._sources()
        first = await self._build(sources)
        second = await self._build(sources, refresh=True)
        assert second is not first
        assert sources["app.api.areas.get_areas"].await_count == 2

    @pytest.mark.asyncio
    async def test_a_registry_that_fails_does_not_prevent_the_graph(self):
        sources = self._sources(**{"app.api.floors.get_floors": RuntimeError("no floors")})
        graph = await self._build(sources)
        entity = graph.entities["light.salon_spot_01"]
        assert entity.area_name == "Salon"
        assert entity.floor_name is None

    @pytest.mark.asyncio
    async def test_error_dictionaries_are_treated_as_empty(self):
        sources = self._sources(**{"app.api.labels.get_labels": {"error": "refused"}})
        graph = await self._build(sources)
        assert graph.entities["light.salon_spot_01"].labels == ["lampe"]

    @pytest.mark.asyncio
    async def test_unreachable_home_assistant_is_an_error(self):
        down = RuntimeError("connection refused")
        sources = self._sources(
            **{
                "app.api.entity_registry.list_entity_registry": down,
                "app.api.entities.get_entities": down,
            }
        )
        with pytest.raises(RuntimeError, match="connection refused"):
            await self._build(sources)

    @pytest.mark.asyncio
    async def test_previous_graph_is_kept_when_home_assistant_goes_away(self):
        first = await self._build(self._sources())
        down = RuntimeError("connection refused")
        sources = self._sources(
            **{
                "app.api.entity_registry.list_entity_registry": down,
                "app.api.entities.get_entities": down,
            }
        )
        assert await self._build(sources, refresh=True) is first

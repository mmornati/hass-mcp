"""Unit tests for the home search (app.core.vectordb.search)."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.vectordb import search
from app.core.vectordb.search import search_home, semantic_search


class FakeIndex:
    """An entity index whose answers are set by the test."""

    def __init__(self, ready: bool = True, neighbours=None, fails: bool = False):
        self.ready = ready
        self.neighbours = neighbours or []
        self.fails = fails
        self.started = 0
        self.queries: list[tuple] = []

    def ensure_started(self, graph):
        self.started += 1

    def queryable(self):
        return self.ready

    def status(self):
        return {"available": True, "state": "ready" if self.ready else "building"}

    async def query(self, text, limit=20, where=None):
        self.queries.append((text, limit, where))
        if self.fails:
            raise RuntimeError("store unavailable")
        return self.neighbours


@pytest.fixture
def states():
    values = {"light.salon_spot_01": "on", "light.cuisine_01": "off"}

    async def current(entity_ids):
        return {e: values.get(e, "unknown") for e in entity_ids}

    with patch.object(search, "_current_states", side_effect=current):
        yield values


def use(index: FakeIndex):
    return patch.object(search, "get_entity_index", return_value=index)


def ids(answer) -> list[str]:
    return [r["entity_id"] for r in answer["results"]]


@pytest.mark.usefixtures("small_home", "states")
class TestWordsOnly:
    @pytest.mark.asyncio
    async def test_words_mode_does_not_touch_the_vector_index(self):
        index = FakeIndex()
        with use(index):
            answer = await search_home("lumière du salon", mode="words")
        assert ids(answer)[0] == "light.salon_spot_01"
        assert answer["engine"] == "words"
        assert "vector_index" not in answer
        assert index.started == 0
        assert index.queries == []

    @pytest.mark.asyncio
    async def test_hybrid_uses_words_while_the_index_is_not_ready(self):
        index = FakeIndex(ready=False)
        with use(index):
            answer = await search_home("lumière du salon")
        assert ids(answer)[0] == "light.salon_spot_01"
        assert answer["engine"] == "words"
        assert answer["vector_index"]["state"] == "building"
        assert index.started == 1  # the build was started in the background

    @pytest.mark.asyncio
    async def test_semantic_falls_back_to_words_too(self):
        with use(FakeIndex(ready=False)):
            answer = await search_home("lumière du salon", mode="semantic")
        assert ids(answer)[0] == "light.salon_spot_01"
        assert answer["engine"] == "words"

    @pytest.mark.asyncio
    async def test_result_carries_context_state_and_reason(self):
        with use(FakeIndex(ready=False)):
            result = (await search_home("lumière du salon"))["results"][0]
        assert result["area"] == "Salon"
        assert result["floor"] == "Rez-de-chaussée"
        assert result["device"] == "salon_spot_01"
        assert result["state"] == "on"
        assert result["matched"] == {"lumiere": "concept", "salon": "name"}
        assert 0 < result["score"] <= 1

    @pytest.mark.asyncio
    async def test_weak_matches_are_not_returned(self):
        with use(FakeIndex(ready=False)):
            answer = await search_home("lumière du salon", limit=20)
        assert all(r["score"] >= 0.1 for r in answer["results"])
        assert "camera.reolink_jardin" not in ids(answer)

    @pytest.mark.asyncio
    async def test_filters_by_area_and_floor_names(self):
        with use(FakeIndex(ready=False)):
            by_area = await search_home("temperature", area="Chambre Gaia")
            by_floor = await search_home("temperature", floor="étage")
        assert ids(by_area) == ["sensor.temperature_sensor_chambre_gaia"]
        assert set(ids(by_floor)) == {
            "sensor.temperature_sensor_chambre_gaia",
            "sensor.radiateur_temperature",
        }

    @pytest.mark.asyncio
    async def test_unknown_area_lists_the_areas(self):
        with use(FakeIndex(ready=False)):
            answer = await search_home("temperature", area="grenier")
        assert "Unknown area 'grenier'" in answer["error"]
        assert "Salon" in answer["error"]
        assert answer["results"] == []

    @pytest.mark.asyncio
    async def test_unknown_floor(self):
        with use(FakeIndex(ready=False)):
            assert "Unknown floor" in (await search_home("x", floor="attic"))["error"]

    @pytest.mark.asyncio
    async def test_state_filter(self):
        with use(FakeIndex(ready=False)):
            on = await search_home("lumière", state="on")
            off = await search_home("lumière", state="OFF")
        assert ids(on) == ["light.salon_spot_01"]
        assert ids(off) == ["light.cuisine_01"]

    @pytest.mark.asyncio
    async def test_limit(self):
        with use(FakeIndex(ready=False)):
            assert len((await search_home("salon", limit=2))["results"]) == 2

    @pytest.mark.asyncio
    async def test_invalid_mode(self):
        assert "Invalid mode" in (await search_home("x", mode="keyword"))["error"]


@pytest.mark.usefixtures("small_home", "states")
class TestWithVectors:
    @pytest.mark.asyncio
    async def test_hybrid_adds_what_only_the_meaning_finds(self):
        # "arroser les plantes" shares no word with the garden camera.
        index = FakeIndex(neighbours=[("camera.reolink_jardin", 0.8)])
        with use(index):
            answer = await search_home("arroser les plantes")
        assert ids(answer) == ["camera.reolink_jardin"]
        assert answer["engine"] == "words+vectors"
        result = answer["results"][0]
        assert result["similarity"] == 0.8
        assert "matched" not in result
        assert result["score"] == pytest.approx(0.7 * 0.8, abs=0.001)

    @pytest.mark.asyncio
    async def test_meaning_below_the_threshold_is_ignored(self):
        with use(FakeIndex(neighbours=[("camera.reolink_jardin", 0.2)])):
            assert (await search_home("arroser les plantes"))["results"] == []
        with use(FakeIndex(neighbours=[("camera.reolink_jardin", 0.2)])):
            answer = await search_home("arroser les plantes", similarity_threshold=0.1)
        assert ids(answer) == ["camera.reolink_jardin"]

    @pytest.mark.asyncio
    async def test_agreement_raises_the_score_but_words_keep_the_lead(self):
        with use(FakeIndex(ready=False)):
            words_only = await search_home("lumière salon", mode="words")
        base = {r["entity_id"]: r["score"] for r in words_only["results"]}
        index = FakeIndex(neighbours=[("light.salon_spot_01", 0.6), ("camera.reolink_jardin", 0.9)])
        with use(index):
            answer = await search_home("lumière salon")
        scores = {r["entity_id"]: r["score"] for r in answer["results"]}
        assert scores["light.salon_spot_01"] > base["light.salon_spot_01"]
        assert ids(answer)[0] == "light.salon_spot_01"
        # Found by meaning only: present, below the result the words confirm.
        assert scores["camera.reolink_jardin"] < scores["light.salon_spot_01"]

    @pytest.mark.asyncio
    async def test_semantic_mode_ranks_by_meaning_only(self):
        index = FakeIndex(neighbours=[("camera.reolink_jardin", 0.9), ("light.salon_spot_01", 0.5)])
        with use(index):
            answer = await search_home("lumière salon", mode="semantic")
        assert ids(answer) == ["camera.reolink_jardin", "light.salon_spot_01"]
        assert answer["engine"] == "vectors"

    @pytest.mark.asyncio
    async def test_filters_are_passed_to_the_vector_query(self):
        index = FakeIndex()
        with use(index):
            await search_home("temperature", domain="sensor", area="salon", floor="rdc")
        assert index.queries[0][2] == {"domain": "sensor", "area_id": "salon", "floor_id": "rdc"}

    @pytest.mark.asyncio
    async def test_vector_failure_falls_back_to_words(self):
        with use(FakeIndex(fails=True)):
            answer = await search_home("lumière du salon")
        assert ids(answer)[0] == "light.salon_spot_01"
        assert answer["engine"] == "words"

    @pytest.mark.asyncio
    async def test_unknown_and_hidden_neighbours_are_skipped(self):
        index = FakeIndex(neighbours=[("light.gone", 0.9), ("light.cachee_salon", 0.9)])
        with use(index):
            assert (await search_home("arroser les plantes"))["results"] == []
        with use(index):
            answer = await search_home("arroser les plantes", include_hidden=True)
        assert ids(answer) == ["light.cachee_salon"]

    @pytest.mark.asyncio
    async def test_auto_index_can_be_turned_off(self):
        config = MagicMock()
        config.get_search_similarity_threshold.return_value = 0.35
        config.get_indexing_auto_index.return_value = False
        index = FakeIndex(ready=False)
        with use(index), patch.object(search, "get_vectordb_config", return_value=config):
            await search_home("lumière du salon")
        assert index.started == 0


@pytest.mark.usefixtures("small_home")
class TestStatesAndLegacy:
    @pytest.mark.asyncio
    async def test_search_works_when_states_cannot_be_read(self):
        with (
            use(FakeIndex(ready=False)),
            patch("app.api.entities.get_entities", AsyncMock(side_effect=RuntimeError("down"))),
        ):
            answer = await search_home("lumière du salon")
        assert ids(answer)[0] == "light.salon_spot_01"
        assert answer["results"][0]["state"] is None

    @pytest.mark.asyncio
    async def test_states_are_read_once_for_the_results(self):
        states = [{"entity_id": "light.salon_spot_01", "state": "on"}]
        with (
            use(FakeIndex(ready=False)),
            patch("app.api.entities.get_entities", AsyncMock(return_value=states)) as get,
        ):
            answer = await search_home("lumière du salon", limit=1)
        assert answer["results"][0]["state"] == "on"
        assert get.await_count == 1

    @pytest.mark.asyncio
    async def test_legacy_function_returns_a_list(self):
        with (
            use(FakeIndex(ready=False)),
            patch.object(search, "_current_states", AsyncMock(return_value={})),
        ):
            found = await semantic_search("lumière du salon", limit=2, hybrid_search=True)
        assert isinstance(found, list)
        assert found[0]["entity_id"] == "light.salon_spot_01"

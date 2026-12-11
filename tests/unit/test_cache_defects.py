"""Regression tests for defects found while checking the caching pages against the code."""

from unittest.mock import AsyncMock, patch

import pytest

from app.core.cache.config import CacheConfig, get_cache_config
from app.core.cache.decorator import _build_cache_key, cached, invalidate_cache
from app.core.cache.manager import CacheManager, get_cache_manager
from app.core.cache.memory import MemoryCacheBackend
from app.core.cache.ttl import TTL_DISABLED, TTL_SHORT


class TestKeyPrefix:
    """The prefix is removed as a prefix, not as a set of characters."""

    def test_function_name_is_kept_whole(self):
        from app.api.entities import summarize_domain
        from app.api.helpers import list_helpers

        key = _build_cache_key(list_helpers.__wrapped__, (), {}, key_prefix="helpers")
        assert key.startswith("helpers:list_helpers:")

        key = _build_cache_key(summarize_domain.__wrapped__, ("light",), {}, key_prefix="entities")
        assert key.startswith("entities:summarize_domain:")

    def test_prefix_that_is_not_the_module(self):
        async def get_thing(thing_id: str) -> dict:
            return {}

        get_thing.__module__ = "app.api.things"
        key = _build_cache_key(get_thing, ("a",), {}, key_prefix="things:one")
        assert key == "things:one:things:get_thing:thing_id=a"


class TestZeroTTL:
    """A TTL of zero means "do not cache", not "keep for ever"."""

    @pytest.mark.asyncio
    async def test_ttl_disabled_stores_nothing(self):
        cache = await get_cache_manager()
        await cache.clear()
        calls = 0

        @cached(ttl=TTL_DISABLED, key_prefix="zero")
        async def read() -> dict:
            nonlocal calls
            calls += 1
            return {"n": calls}

        assert (await read())["n"] == 1
        assert (await read())["n"] == 2
        assert await cache.keys("zero:*") == []

    @pytest.mark.asyncio
    async def test_callable_ttl_returning_zero(self):
        cache = await get_cache_manager()
        await cache.clear()

        @cached(ttl=lambda args, kwargs, result: 0, key_prefix="zero2")
        async def read() -> dict:
            return {"ok": True}

        await read()
        assert await cache.keys("zero2:*") == []


class TestEndpointTTL:
    """A TTL set for an endpoint in the configuration applies to built-in functions."""

    def test_nested_and_flat_shapes_are_read(self):
        config = CacheConfig()
        config._config_data["endpoints"] = {
            "entities": {"ttl": 30, "get_entity_state": {"ttl": 5}, "get_entities": 10},
            "automations": 120,
            "automations.get_automations": {"ttl": 7},
            "broken": "soon",
            "flag": True,
        }
        config._endpoint_ttls = {}
        config._build_endpoint_ttls()

        assert config.get_endpoint_ttl("entities", "get_entity_state") == 5
        assert config.get_endpoint_ttl("entities", "get_entities") == 10
        assert config.get_endpoint_ttl("entities", "summarize_domain") == 30
        assert config.get_endpoint_ttl("automations", "get_automations") == 7
        assert config.get_endpoint_ttl("automations", "other") == 120
        assert config.get_endpoint_ttl("broken") is None
        assert config.get_endpoint_ttl("flag") is None

    def test_update_keeps_function_settings(self):
        config = CacheConfig()
        config._config_data["endpoints"] = {}
        config._endpoint_ttls = {}
        config.update_endpoint_ttl("entities", 5, "get_entity_state")
        config.update_endpoint_ttl("entities", 30)

        assert config.get_endpoint_ttl("entities", "get_entity_state") == 5
        assert config.get_endpoint_ttl("entities", "anything") == 30
        # What update wrote is read back the same way after a rebuild.
        config._endpoint_ttls = {}
        config._build_endpoint_ttls()
        assert config.get_endpoint_ttl("entities", "get_entity_state") == 5
        assert config.get_endpoint_ttl("entities", "anything") == 30

    @pytest.mark.asyncio
    async def test_configured_ttl_wins_over_the_decorator(self):
        cache = await get_cache_manager()
        await cache.clear()
        config = get_cache_config()

        @cached(ttl=TTL_SHORT, key_prefix="cfg")
        async def read_cfg() -> dict:
            return {"ok": True}

        module = read_cfg.__module__.split(".")[-1]
        with patch.object(config, "_endpoint_ttls", {f"{module}.read_cfg": 777}):
            with patch.object(cache, "set", wraps=cache.set) as spy:
                await read_cfg()
        assert spy.call_args.kwargs["ttl"] == 777

        # And a configured zero turns caching off for that function.
        await cache.clear()
        with patch.object(config, "_endpoint_ttls", {f"{module}.read_cfg": 0}):
            await read_cfg()
        assert await cache.keys("cfg:*") == []


class TestStatesInLists:
    """Entity lists carry states: they live as long as a state, and a write clears them."""

    def test_entity_lists_are_short_lived(self):
        import inspect

        from app.api import entities

        source = inspect.getsource(entities)
        assert '@cached(ttl=TTL_SHORT, key_prefix="entities", condition=should_cache_entities)' in (
            source
        )

    @pytest.mark.asyncio
    async def test_service_call_clears_lists_and_summaries(self):
        cache = await get_cache_manager()
        await cache.clear()
        state_key = "entities:state:entities:get_entity_state:entity_id=light.a:fields=None"
        list_key = "entities:get_entities:domain=light:fields=None:lean=True:limit=100"
        summary_key = "entities:summarize_domain:domain=light:example_limit=3"
        for key in (state_key, list_key, summary_key, "automations:get_automations:"):
            await cache.set(key, {"cached": True}, ttl=60)

        @invalidate_cache(chain="entity_action")
        async def act() -> dict:
            return {"ok": True}

        await act()

        for key in (state_key, list_key, summary_key):
            assert await cache.get(key) is None
        assert await cache.get("automations:get_automations:") == {"cached": True}

    def test_any_successful_service_call_invalidates(self):
        from app.api.services import should_invalidate_entity_cache

        # A call that targets an area names no entity in its data.
        assert should_invalidate_entity_cache(("light", "turn_on", {"area_id": "salon"}), {}, [])
        assert should_invalidate_entity_cache(("scene", "turn_on"), {}, {"result": "ok"})
        assert not should_invalidate_entity_cache(("light", "turn_on"), {}, {"error": "refused"})

    @pytest.mark.asyncio
    async def test_registry_write_clears_devices(self):
        cache = await get_cache_manager()
        await cache.clear()
        await cache.set("devices:get_devices:domain=None", ["d"], ttl=60)
        await cache.set("registry:entity_registry:list_device_registry:", ["r"], ttl=60)
        await cache.set("zones:list_zones:", ["z"], ttl=60)

        result = await cache.invalidate("registry:*")

        assert "devices:*" in result["expanded_patterns"]
        assert await cache.get("devices:get_devices:domain=None") is None
        assert await cache.get("zones:list_zones:") == ["z"]

    def test_blueprint_import_clears_blueprints(self):
        import inspect

        from app.api import blueprints

        assert '@invalidate_cache(chain="blueprint_import")\nasync def import_blueprint' in (
            inspect.getsource(blueprints)
        )


class TestRedisFallback:
    """An unreachable Redis server gives the memory backend, and the statistics say so."""

    @pytest.mark.asyncio
    async def test_unreachable_redis_falls_back_to_memory(self):
        manager = CacheManager()
        manager._enabled = True

        class Unreachable:
            def __init__(self, url: str):
                self.url = url

            async def connect(self) -> None:
                raise ConnectionError("refused")

        with (
            patch.object(manager._config, "get_backend", return_value="redis"),
            patch.object(
                manager._config, "get_redis_url", return_value="redis://user:pw@nowhere:6379/0"
            ),
            patch("app.core.cache.redis.RedisCacheBackend", Unreachable),
        ):
            backend = await manager._get_backend()
            assert isinstance(backend, MemoryCacheBackend)
            assert manager.backend_name() == "memory"
            assert manager.get_statistics()["backend"] == "memory"

    @pytest.mark.asyncio
    async def test_redis_url_is_not_logged(self, caplog):
        manager = CacheManager()
        manager._enabled = True

        class Reachable:
            def __init__(self, url: str):
                self.url = url

            connect = AsyncMock()

        with (
            patch.object(manager._config, "get_backend", return_value="redis"),
            patch.object(
                manager._config, "get_redis_url", return_value="redis://user:s3cret@host:6379/0"
            ),
            patch("app.core.cache.redis.RedisCacheBackend", Reachable),
            caplog.at_level("INFO"),
        ):
            await manager._get_backend()
        assert "s3cret" not in caplog.text


class TestHealth:
    """The health block of the cache statistics."""

    @pytest.fixture(autouse=True)
    def _token(self):
        with patch("app.core.decorators.HA_TOKEN", "test_token"):
            yield

    @pytest.mark.asyncio
    async def test_no_low_hit_rate_warning_before_any_request(self):
        from app.api.system import get_cache_statistics
        from app.core.cache.metrics import get_cache_metrics

        cache = await get_cache_manager()
        await cache.clear()
        get_cache_metrics().reset()

        stats = await get_cache_statistics()

        assert stats["health"]["status"] == "healthy"
        assert "warning" not in stats["health"]

    @pytest.mark.asyncio
    async def test_almost_full_is_critical(self):
        from app.api.system import get_cache_statistics

        cache = await get_cache_manager()
        await cache.clear()
        backend = await cache._get_backend()
        with (
            patch.object(backend, "size", return_value=96),
            patch.object(cache._config, "get_max_size", return_value=100),
        ):
            stats = await get_cache_statistics()

        assert stats["health"]["status"] == "critical"
        assert stats["health"]["size_usage_percent"] == 96.0

    @pytest.mark.asyncio
    async def test_backend_without_a_size_reports_none(self):
        from app.api.system import get_cache_statistics

        cache = await get_cache_manager()
        backend = await cache._get_backend()
        with patch.object(backend, "size", return_value=-1):
            stats = await get_cache_statistics()

        assert stats["health"]["size_usage_percent"] is None
        assert stats["health"]["current_size"] is None


class TestIntegerSettings:
    """A setting that is not a number does not stop the server from starting."""

    def test_bad_value_falls_back(self, monkeypatch):
        from app.config import _int_env

        monkeypatch.setenv("HASS_MCP_CACHE_MAX_SIZE", "many")
        assert _int_env("HASS_MCP_CACHE_MAX_SIZE", 1000) == 1000
        monkeypatch.setenv("HASS_MCP_CACHE_MAX_SIZE", "50")
        assert _int_env("HASS_MCP_CACHE_MAX_SIZE", 1000) == 50

# Cache Developer Guide

## Overview

This guide explains how to cache a new read function, how to invalidate entries from a write function, and what the decorators do with keys, errors and TTLs. The decorators live in `app/core/cache/decorator.py`.

## Adding Caching to Endpoints

### Basic Caching

`@cached` wraps an async function in `app/api/`. Give it a TTL preset and a key prefix:

```python
from typing import Any

from app.core.cache.decorator import cached
from app.core.cache.ttl import TTL_LONG
from app.core.decorators import handle_api_errors


@handle_api_errors
@cached(ttl=TTL_LONG, key_prefix="my_domain")
async def get_items() -> list[dict[str, Any]]:
    """Return the items of my domain."""
    ...
```

Put `@handle_api_errors` outside `@cached`, as the existing modules do. An exception raised by the function is then turned into an error answer after the cache, and is never stored.

### Using TTL Presets

```python
from app.core.cache.ttl import TTL_VERY_LONG, TTL_LONG, TTL_MEDIUM, TTL_SHORT
```

| Preset | Seconds | Existing use |
|--------|---------|--------------|
| `TTL_VERY_LONG` | 3600 | Areas, floors, labels, zones, blueprints, core configuration |
| `TTL_LONG` | 1800 | Automations, scripts, scenes, devices, helpers, tags |
| `TTL_MEDIUM` | 300 | Integrations, registries, dashboard list |
| `TTL_SHORT` | 60 | Entity states, domain summaries |

`TTL_DISABLED` (0) also exists. Do not pass it to `@cached`: the backends treat a TTL of 0 as "no expiry". To leave a function uncached, do not decorate it.

### Custom TTL

Any number of seconds works:

```python
@cached(ttl=120, key_prefix="my_domain")
async def get_custom_data() -> dict[str, Any]:
    ...
```

Without `ttl`, the decorator looks for an [endpoint TTL in the configuration](configuration.md#per-endpoint-ttl-endpoints), then uses `HASS_MCP_CACHE_DEFAULT_TTL`.

### Dynamic TTL

`ttl` can be a function. It receives `(args, kwargs, result)` after the call and returns seconds. This is how `app/api/entities.py` gives lean entity lists a longer life:

```python
def get_entities_ttl(args: tuple[Any, ...], kwargs: dict[str, Any], result: Any) -> int:
    lean = kwargs.get("lean", True)
    fields = kwargs.get("fields")
    if fields or not lean:
        return TTL_SHORT
    return TTL_LONG


@cached(ttl=get_entities_ttl, key_prefix="entities", condition=should_cache_entities)
async def get_entities(domain=None, search_query=None, limit=100, fields=None, lean=True):
    ...
```

The function sees the arguments as the caller passed them. An argument passed by position is in `args`, not in `kwargs`.

### Key Prefix

The cache key is `{key_prefix}:{module}:{function_name}:{sorted param=value pairs}`, where `{module}` is the last part of the module path (`entity_registry` for `app.api.entity_registry`). When the module name is the same as the prefix, the module part is left out: `app/api/automations.py` with `key_prefix="automations"` gives `automations:get_automations:`.

Invalidation patterns match on the prefix, so choose one prefix per kind of data and reuse it for every read function of that kind:

```python
@cached(ttl=TTL_LONG, key_prefix="automations")
async def get_automations(): ...

@cached(ttl=TTL_LONG, key_prefix="automations")
async def get_automation_config(automation_id: str): ...
```

Without `key_prefix` the key starts with `api:{module path}:`.

Do not build key strings by hand to look entries up. When the module part is removed, leading letters of the function name that also occur in the prefix are removed with it (`helpers.list_helpers` is stored under `helpers:ist_helpers:...`). Match keys with a prefix pattern, or list them with `manager.keys("my_domain:*")`.

### Parameter Filtering

By default every parameter, including defaults, is part of the key. To restrict the key:

```python
# Only these parameters make the key
@cached(ttl=TTL_LONG, key_prefix="my_domain", include_params=["domain"])
async def get_items(domain: str, verbose: bool = False): ...

# Every parameter except these
@cached(ttl=TTL_LONG, key_prefix="my_domain", exclude_params=["verbose"])
async def get_other_items(domain: str, verbose: bool = False): ...
```

Only exclude a parameter that does not change the result.

### Conditional Caching

Without a `condition`, the decorator skips results that look like errors: a dict with an `error` key, or a one-item list holding such a dict.

A `condition` function replaces that rule. It receives `(args, kwargs, result)` and returns `True` to store the result. It must check for errors itself:

```python
def should_cache_entity_state(args: tuple[Any, ...], kwargs: dict[str, Any], result: Any) -> bool:
    if isinstance(result, dict):
        if "error" in result:
            return False
        if result.get("state", "").lower() in ("unknown", "unavailable"):
            return False
    return True


@cached(ttl=TTL_SHORT, key_prefix="entities:state", condition=should_cache_entity_state)
async def get_entity_state(entity_id: str, fields: list[str] | None = None, lean: bool = False):
    ...
```

If the condition raises, the result is not stored.

A result of `None` is stored but read back as a miss, so a function that returns `None` is called every time.

## Cache Invalidation

### Basic Invalidation

`@invalidate_cache` goes on write functions. After the function returns, it deletes the entries that match the pattern:

```python
from app.core.cache.decorator import invalidate_cache


@handle_api_errors
@invalidate_cache(pattern="my_domain:*")
async def create_item(config: dict[str, Any]) -> dict[str, Any]:
    ...
```

If the function raises, nothing is invalidated. If it returns an error dict, the entries are still deleted, unless a `condition` says otherwise.

### Patterns

Use the key prefix followed by `*`. This is the only form used in `app/api/`:

| Pattern | Used by |
|---------|---------|
| `automations:*`, `scenes:*`, `scripts:*` | create, update and delete of automations, scenes, scripts |
| `areas:*`, `floors:*`, `labels:*`, `zones:*`, `tags:*`, `helpers:*`, `dashboards:*` | the write functions of each module |
| `registry:*` | entity and device registry updates and removals |
| `integrations:*` | reload, enable or disable, delete |
| `entities:state:*` | `call_service` and the `entity_action` tool |

The memory and file backends support one `*`, at the end (`prefix*`), at the start (`*suffix`) or at both ends (`*middle*`). Redis uses its own glob matching.

### Multiple Patterns

```python
@invalidate_cache(patterns=["my_domain:*", "areas:*"])
async def move_item(item_id: str, area_id: str) -> dict[str, Any]:
    ...
```

### Template Variables

A pattern can contain placeholders. The decorator fills `{entity_id}`, `{domain}` (taken from the entity ID), `{automation_id}`, `{scene_id}`, `{area_id}`, `{device_id}` and `{script_id}` from the arguments with those names. For another argument name, pass `template_vars={"placeholder": "argument_name"}`.

Because parameters are sorted by name in the key, a pattern that targets one item must match in the middle of the key:

```python
@invalidate_cache(pattern="*automation_id={automation_id}*")
async def touch_automation(automation_id: str) -> dict[str, Any]:
    ...
```

The existing modules do not do this. They clear the whole prefix, which is simpler and safe.

### Invalidation Chains and Hierarchy

`@invalidate_cache(chain="entity_update")` reads a named list of patterns from `InvalidationStrategy.INVALIDATION_CHAINS` in `app/core/cache/invalidation.py`. The names are `entity_update`, `entity_action`, `automation_update`, `automation_create`, `automation_delete`, `area_update`, `scene_create`, `scene_update` and `device_update`.

The patterns in these chains, and the child patterns in `InvalidationStrategy.HIERARCHY`, describe keys such as `entities:list:*` or `automations:config:id=...`. `@cached` does not produce keys in that form, so a chain deletes nothing today. No function in `app/` uses one. Use prefix patterns.

`hierarchical=True` (the default) only adds those child patterns to the one you gave. It does no harm and can be left as is.

### Conditional Invalidation

`condition` receives `(args, kwargs, result)`. Return `True` to invalidate:

```python
def only_on_success(args: tuple[Any, ...], kwargs: dict[str, Any], result: Any) -> bool:
    return not (isinstance(result, dict) and "error" in result)


@invalidate_cache(pattern="my_domain:*", condition=only_on_success)
async def update_item(item_id: str, config: dict[str, Any]) -> dict[str, Any]:
    ...
```

If the condition raises, the entries are invalidated anyway.

## Best Practices

1. **Pick the TTL from how the data changes**, and remember that changes made outside Hass-MCP are only seen when the TTL ends.
2. **One prefix per kind of data.** Every write function of that kind invalidates `prefix:*`.
3. **Do not cache time-based data**: logs, history, statistics, traces. Leave the decorator off and add a comment saying so, as `app/api/logbook.py` does.
4. **Do not cache a function whose result depends on something that is not an argument.**
5. **Keep results serialisable.** The Redis and file backends store JSON when they can and `pickle` otherwise.
6. **Reads through the WebSocket API** (`ws_command`) are cached the same way as REST reads. A new read command must also be added to the read-only allowlist in `app/core/readonly.py`; that is separate from caching.
7. **Document the TTL** of a new cached function in the [User Guide](user-guide.md#what-is-cached).

## Testing Cache Code

The unit tests in `tests/unit/test_cache_*.py` are the reference. The pattern is: clear the cache, call twice, check that Home Assistant was asked once.

```python
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.api.entities import get_entity_state
from app.core.cache.manager import get_cache_manager


@pytest.mark.asyncio
async def test_entity_state_is_cached():
    manager = await get_cache_manager()
    await manager.clear()

    response = MagicMock()
    response.json.return_value = {"entity_id": "light.living_room", "state": "on"}
    response.raise_for_status = MagicMock()
    client = AsyncMock()
    client.get = AsyncMock(return_value=response)

    with (
        patch("app.api.entities.get_client", return_value=client),
        patch("app.core.decorators.HA_TOKEN", "test-token"),
    ):
        first = await get_entity_state("light.living_room")
        second = await get_entity_state("light.living_room")

    assert first == second
    assert client.get.call_count == 1
```

To check invalidation, look for keys by prefix instead of guessing the exact key:

```python
from app.core.cache.manager import get_cache_manager


async def cached_state_keys() -> list[str]:
    manager = await get_cache_manager()
    return await manager.keys("entities:state:*")
```

Call the helper before and after the write function and compare.

The hit and miss counters of `manager.get_statistics()` belong to the shared manager and are not reset by `clear()`. Compare them before and after instead of asserting absolute values.

## Troubleshooting

### A function is never served from the cache

1. Check `HASS_MCP_CACHE_ENABLED`.
2. Check that the arguments are identical between calls. Every parameter is part of the key.
3. Check that the result is not `None`, not an error, and accepted by the `condition`.
4. List the keys with `await manager.keys("my_domain:*")`.

### Entries are not invalidated

1. Compare the pattern with the real keys from `manager.keys()`.
2. Check that the write function returned instead of raising.
3. Check the `condition`.

## Additional Resources

- [Architecture Documentation](architecture.md)
- [Configuration Guide](configuration.md)
- [User Guide](user-guide.md)
- [Performance Guide](performance.md)
- [Troubleshooting Guide](troubleshooting.md)

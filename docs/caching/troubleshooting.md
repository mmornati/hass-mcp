# Cache Troubleshooting Guide

## Overview

This page lists cache problems, how to recognise them and what to do. Start with the statistics: from an MCP client, call `get_system_data(data_type="cache_statistics")`.

The Python snippets on this page run inside the server process (a test or a debugging script). There is no MCP tool to clear the cache or change its configuration.

## Common Issues

### Cache Not Working

**Symptoms**: the statistics show no hits; every call reaches Home Assistant.

**Checks**:

1. **Is the cache enabled?** `cache_enabled` in the statistics must be `true`. `HASS_MCP_CACHE_ENABLED` accepts `true`, `1` or `yes`; any other value disables the cache. A configuration file can also contain `"enabled": false`.

2. **Did the backend start?** Look at the server log (standard error) at the first cached call. It contains `Initialized memory cache backend`, `Initialized Redis cache backend` or `Initialized file cache backend`, or a warning ending in `Falling back to memory backend`.

3. **Is the same call repeated?** A hit needs the same function, the same arguments and less time than the TTL between two calls. Two different searches are two entries.

4. **Is the result stored at all?** Errors are not stored. Entity states `unknown` and `unavailable` are not stored. Data outside the [cached list](user-guide.md#what-is-cached) is never stored.

5. **Redis unreachable?** With the Redis backend and a server that does not answer, every lookup logs `Redis get error` and counts as a miss.

From Python:

```python
from app.core.cache.config import get_cache_config
from app.core.cache.manager import get_cache_manager

print(get_cache_config().get_all_config())

manager = await get_cache_manager()
backend = await manager._get_backend()
print(type(backend).__name__ if backend else "cache disabled")
print(await manager.keys())
```

### Stale Data

**Symptoms**: an answer does not show a recent change.

**Causes and actions**:

1. **The change was made outside Hass-MCP.** Changes in the Home Assistant UI, by automations or by other clients do not invalidate anything. The answer is refreshed when the TTL ends: up to 1 hour for areas, floors, labels, zones, blueprints and core configuration, 30 minutes for automations, scripts, scenes, devices, helpers and tags, 5 minutes for integrations and registries.

2. **The state comes from an entity list.** Lean entity lists (used by `search_entities` keyword search) hold a `state` field and are cached for 30 minutes. A service call does not clear them. Read the entity with `get_entity` for a state that is at most 1 minute old.

3. **The data has no invalidation.** Device entries, blueprint entries and system entries are never cleared by a write. Importing a blueprint, for example, does not refresh the blueprint list before its TTL ends.

4. **Several server processes with the memory backend.** Each process has its own cache. A write through one process does not clear the cache of another. Use the Redis backend to share one cache.

To clear the cache:

- **Memory backend**: restart the server.
- **File backend**: stop the server and empty the cache directory.
- **Redis backend**: flush the cache database.
- **From Python**:

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
await manager.invalidate("entities:*")   # one kind of data
await manager.clear()                    # everything
```

If stale answers are not acceptable, set `HASS_MCP_CACHE_ENABLED=false`.

### Low Hit Rate

**Symptoms**: `statistics.hit_rate` is low; `health.warning` says `Low cache hit rate`.

The warning appears under 0.5, and also right after start when there is no hit yet. A low rate is not an error. It means calls are rarely repeated within their TTL.

Look at `per_endpoint` to see where the misses are:

```python
from app.api.system import get_cache_statistics

stats = await get_cache_statistics()
for name, endpoint in stats["per_endpoint"].items():
    print(name, endpoint["hits"], endpoint["misses"], endpoint["hit_rate"])
```

Usual reasons:

- arguments differ between calls (every parameter is part of the key);
- `entities:get_entity_state` is cleared by every service call that targets an entity;
- the session is short.

### High Memory Usage

**Symptoms**: the server process uses a lot of memory with the memory backend.

The memory backend limits the number of entries, not their size. Large entries are full entity lists.

- Read `health.current_size` and `health.size_usage_percent` in the statistics.
- Lower `HASS_MCP_CACHE_MAX_SIZE`.
- Or use the Redis or file backend, which keep entries outside the process.

### Cache Full Warning

`health.warning` says `Cache is nearly full` when the memory backend holds 90 % or more of `HASS_MCP_CACHE_MAX_SIZE`. The cache keeps working: each new entry removes the one that was inserted first. Raise `HASS_MCP_CACHE_MAX_SIZE` if useful entries are being removed.

## Backend-Specific Issues

### Redis

**The server uses memory instead of Redis.** The log says `Redis package not installed`. Install it with `uv sync --extra redis` or `uv pip install redis`. The published Docker images do not contain it.

**Lookups fail.** The log shows `Failed to connect to Redis` or `Redis get error`. The backend does not fall back to memory in this case. Check:

```bash
echo $HASS_MCP_CACHE_REDIS_URL
redis-cli -u "$HASS_MCP_CACHE_REDIS_URL" ping
```

- If the variable is empty, the server uses `redis://localhost:6379/0`. `REDIS_URL` is not read.
- For a password, use `redis://user:password@host:port/db`. For TLS, use `rediss://`.

**Other data disappeared from Redis.** Clearing the cache runs `FLUSHDB` on the configured database. Give the cache its own database number.

**The statistics show `size: -1`.** The Redis backend does not report its size through the statistics. Use `redis-cli -n <db> DBSIZE`.

### File Backend

**The server uses memory instead of files.** The log says `File backend package not installed` (install with `uv sync --extra file` or `uv pip install aiofiles`) or `Failed to initialize file backend` (the directory could not be created or its mode could not be set).

Check the directory:

```bash
echo $HASS_MCP_CACHE_DIR     # empty means .cache in the working directory
ls -ld "${HASS_MCP_CACHE_DIR:-.cache}"
```

The server must own the directory: it sets the mode to 700 at start. Do not open the permissions; cached entries hold Home Assistant data and are read back with `pickle`.

**The directory grows.** Expired entries are deleted only when they are read again. Stop the server and empty the directory, or call `cleanup_expired()`:

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
removed = await manager.cleanup_expired()
print(removed)
```

**The statistics show `size: -1`.** The file backend does not report its size through the statistics. Count the entries with `len(await manager.keys())`.

### Memory Backend

**The cache is empty after a restart.** This is how the memory backend works. Use the file or Redis backend to keep entries across restarts.

**Entries disappear before their TTL.** The limit was reached and the oldest entries were removed. Raise `HASS_MCP_CACHE_MAX_SIZE`.

## Configuration Issues

**`ValueError` at start.** `HASS_MCP_CACHE_DEFAULT_TTL` and `HASS_MCP_CACHE_MAX_SIZE` must be integers.

**`Cache config file not found`.** The path in `HASS_MCP_CACHE_CONFIG_FILE` does not exist.

**A YAML configuration file is ignored.** The log says `YAML file detected but PyYAML not installed`. Install PyYAML or use JSON.

**A TTL setting has no effect.** `HASS_MCP_CACHE_DEFAULT_TTL` and the `endpoints` key do not change built-in TTLs. See [Per-Endpoint TTL](configuration.md#per-endpoint-ttl-endpoints).

**A setting in the file has no effect.** An environment variable with the same meaning overrides it.

## Debugging Tips

### Logs

The server logs to standard error at level `INFO`. At that level the cache logs the backend it starts, each invalidation that deleted something (`Cache invalidated: N entries matching pattern ...`), and warnings.

Hits and misses are logged at `DEBUG`. To see them, raise the level of the cache loggers from Python:

```python
import logging

logging.getLogger("app.core.cache").setLevel(logging.DEBUG)
```

### Inspect Keys

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
print(await manager.keys("entities:*"))
print(await manager.keys("automations:*"))
```

### Test Cache Operations

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()

await manager.set("test:key", "value", ttl=60)
print(await manager.get("test:key"))   # value

await manager.delete("test:key")
print(await manager.get("test:key"))   # None
```

## Getting Help

1. Read the cache statistics and the server log.
2. Check the [Configuration Guide](configuration.md) and the [FAQ](faq.md).
3. Open an issue on GitHub with the statistics output and the relevant log lines. Remove tokens and passwords first.

## Additional Resources

- [Architecture Documentation](architecture.md)
- [Configuration Guide](configuration.md)
- [User Guide](user-guide.md)
- [Performance Guide](performance.md)
- [Examples](examples.md)
- [FAQ](faq.md)

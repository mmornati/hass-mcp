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

4. **Is the result stored at all?** Errors are not stored. Entity states `unknown` and `unavailable` are not stored. Data outside the [cached list](user-guide.md#what-is-cached) is never stored. A function whose TTL is 0 or less, for example from an `endpoints` entry in the configuration file, is not stored either.

5. **Redis unreachable?** If the Redis server does not answer when the cache is first used, the server falls back to memory and the statistics show `backend: memory`. If it stops answering later, the server waits at most 2 seconds for it, logs `Redis does not answer`, and skips the cache for 30 seconds: calls go straight to Home Assistant. It then tries Redis again, and caching resumes by itself when the server is back.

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

1. **The change was made outside Hass-MCP.** Changes in the Home Assistant UI, by automations or by other clients do not invalidate anything. The answer is refreshed when the TTL ends: up to 1 hour for areas, floors, labels, zones, blueprints and core configuration, 30 minutes for automations, scripts, scenes, devices, helpers and tags, 5 minutes for integrations and registries, 1 minute for entity states and entity lists. An `endpoints` entry in the configuration file changes these lifetimes.

2. **The data has no invalidation.** System entries (version, core configuration, loaded components) are never cleared by a write.

3. **Several server processes with the memory backend.** Each process has its own cache. A write through one process does not clear the cache of another. Use the Redis backend to share one cache.

To clear the cache:

- **Memory backend**: restart the server.
- **File backend**: stop the server and empty the cache directory.
- **Redis backend**: `redis-cli --scan --pattern 'hass-mcp:*' | xargs redis-cli del`. `FLUSHDB` is not needed.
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

The warning appears when the rate is under 0.5 and at least 20 lookups have been counted. A low rate is not an error. It means calls are rarely repeated within their TTL.

Look at `per_endpoint` to see where the misses are:

```python
from app.api.system import get_cache_statistics

stats = await get_cache_statistics()
for name, endpoint in stats["per_endpoint"].items():
    print(name, endpoint["hits"], endpoint["misses"], endpoint["hit_rate"])
```

Usual reasons:

- arguments differ between calls (every parameter is part of the key);
- the entity entries (`entities:get_entity_state`, `entities:get_entities`, `entities:summarize_domain`) are cleared by every service call that did not return an error;
- the session is short.

### High Memory Usage

**Symptoms**: the server process uses a lot of memory with the memory backend.

The memory backend limits the number of entries, not their size. Large entries are full entity lists.

- Read `health.current_size` and `health.size_usage_percent` in the statistics.
- Lower `HASS_MCP_CACHE_MAX_SIZE`.
- Or use the Redis or file backend, which keep entries outside the process.

### Cache Full Warning

`health.warning` says `Cache is nearly full` when the memory backend holds 90 % or more of `HASS_MCP_CACHE_MAX_SIZE` (`health.status` is `warning`), and `Cache is almost full` at 95 % or more (`critical`). The cache keeps working: each new entry removes the one that was inserted first. Raise `HASS_MCP_CACHE_MAX_SIZE` if useful entries are being removed.

## Backend-Specific Issues

### Redis

**The server uses memory instead of Redis.** The statistics show `backend: memory`. The log gives one of two reasons:

- `Redis package not installed`: install it with `uv sync --extra redis` or `uv pip install redis`. The published Docker images do not contain it.
- `Redis cache backend unavailable (...). Falling back to memory backend.`: the Redis server could not be reached when the cache was first used. Fix the connection and restart the server; it does not try Redis again by itself.

**The cache is skipped.** The log shows `Redis does not answer (...): cache skipped for 30 s`. The Redis server was reached at first and stopped answering later. The backend does not fall back to memory in this case: it tries Redis again every 30 seconds, and no restart is needed once the server is back.

For both connection problems, check:

```bash
echo $HASS_MCP_CACHE_REDIS_URL
redis-cli -u "$HASS_MCP_CACHE_REDIS_URL" ping
```

- If the variable is empty, the server uses `redis://localhost:6379/0`. `REDIS_URL` is not read.
- For a password, use `redis://user:password@host:port/db`. For TLS, use `rediss://`.

**The statistics show `size: -1`.** The Redis backend does not report its size through the statistics, and the `health` size fields are `null`. Count the entries with `len(await manager.keys())`, or with `redis-cli --scan --pattern 'hass-mcp:*' | wc -l`.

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

**The statistics show `size: -1`.** The file backend does not report its size through the statistics, and the `health` size fields are `null`. Count the entries with `len(await manager.keys())`.

### Memory Backend

**The cache is empty after a restart.** This is how the memory backend works. Use the file or Redis backend to keep entries across restarts.

**Entries disappear before their TTL.** The limit was reached and the oldest entries were removed. Raise `HASS_MCP_CACHE_MAX_SIZE`.

## Configuration Issues

**`HASS_MCP_CACHE_DEFAULT_TTL` or `HASS_MCP_CACHE_MAX_SIZE` is ignored.** A value that is not an integer is replaced by the default (`300` or `1000`).

**`Cache config file not found`.** The path in `HASS_MCP_CACHE_CONFIG_FILE` does not exist.

**A YAML configuration file is ignored.** The log says `YAML file detected but PyYAML not installed`. Install PyYAML or use JSON.

**A TTL setting has no effect.** `HASS_MCP_CACHE_DEFAULT_TTL` does not change built-in TTLs; the `endpoints` key of the configuration file does. An `endpoints` entry is ignored when its name is not a module of `app/api/` (`entities`) or a module and a function (`entities.get_entity_state`), or when its value is not an integer. Entries stored before the change keep their old lifetime. See [Per-Endpoint TTL](configuration.md#per-endpoint-ttl-endpoints).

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

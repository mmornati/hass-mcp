# Cache Migration Guide

## Overview

This page explains how to switch cache backend and how to move settings between environment variables and a configuration file. Caching is on by default, so there is nothing to migrate to start using it.

Cached data is never worth migrating. It is a copy of what Home Assistant holds, and the longest lifetime is one hour. Every switch below starts with an empty cache, which fills again as calls are made.

## Switching Backend

The backend is chosen once, when the server starts. Every switch follows the same steps:

1. Install the Python package of the new backend, if it needs one.
2. Change the settings.
3. Restart the server.
4. Check the result.

### To Redis

```bash
uv sync --extra redis

export HASS_MCP_CACHE_BACKEND=redis
export HASS_MCP_CACHE_REDIS_URL=redis://localhost:6379/1
```

Use a Redis database that holds nothing else.

### To File

```bash
uv sync --extra file

export HASS_MCP_CACHE_BACKEND=file
export HASS_MCP_CACHE_DIR=/var/cache/hass-mcp
```

The directory is created by the server with mode 700.

### Back to Memory

```bash
export HASS_MCP_CACHE_BACKEND=memory
```

Or remove `HASS_MCP_CACHE_BACKEND`: memory is the default.

### Check the Result

The server log at start names the backend: `Initialized memory cache backend`, `Initialized Redis cache backend` or `Initialized file cache backend`. A warning that mentions `Falling back to memory backend` means the new backend could not be created; the usual cause is the missing package.

The `backend` field of `get_system_data(data_type="cache_statistics")` shows the configured name, even after a fallback. Rely on the log, or check the class from Python:

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
backend = await manager._get_backend()
print(type(backend).__name__)   # MemoryCacheBackend, RedisCacheBackend or FileCacheBackend
```

### Clean Up the Old Backend

- **File**: delete the old cache directory.
- **Redis**: flush the database the cache used (`redis-cli -n 1 FLUSHDB`), if nothing else uses it.
- **Memory**: nothing to do.

## Moving Settings

### From Environment Variables to a File

Write the same values in `~/.hass-mcp/cache_config.json`:

```json
{
  "enabled": true,
  "backend": "redis",
  "redis_url": "redis://localhost:6379/1",
  "max_size": 1000
}
```

Then remove the matching `HASS_MCP_CACHE_*` variables. A variable that is still set overrides the file.

### From a File to Environment Variables

| File key | Variable |
|----------|----------|
| `enabled` | `HASS_MCP_CACHE_ENABLED` |
| `backend` | `HASS_MCP_CACHE_BACKEND` |
| `default_ttl` | `HASS_MCP_CACHE_DEFAULT_TTL` |
| `max_size` | `HASS_MCP_CACHE_MAX_SIZE` |
| `redis_url` | `HASS_MCP_CACHE_REDIS_URL` |
| `cache_dir` | `HASS_MCP_CACHE_DIR` |

The `endpoints` key has no variable. Delete the file, or it is still read for the keys that no variable overrides.

## Turning the Cache Off

```bash
export HASS_MCP_CACHE_ENABLED=false
```

Restart the server. `cache_enabled` in the cache statistics is then `false`.

## Additional Resources

- [Configuration Guide](configuration.md)
- [Troubleshooting Guide](troubleshooting.md)
- [Examples](examples.md)

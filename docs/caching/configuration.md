# Cache Configuration Guide

## Overview

The cache is configured with environment variables, with an optional JSON or YAML file, or with both. It works without any configuration: the default is an in-memory cache, enabled.

## Configuration Priority

1. **Environment variables** (highest priority)
2. **Configuration file** (JSON or YAML)
3. **Default values** (lowest priority)

The configuration is read once, the first time the cache is used. Restart the server after changing it.

## Environment Variables

| Variable | Default | Meaning |
|----------|---------|---------|
| `HASS_MCP_CACHE_ENABLED` | `true` | `true`, `1` or `yes` (any case) enables the cache. Any other value disables it. |
| `HASS_MCP_CACHE_BACKEND` | `memory` | `memory`, `redis` or `file`. An unknown value falls back to `memory` with a warning. |
| `HASS_MCP_CACHE_DEFAULT_TTL` | `300` | TTL in seconds for a `@cached` function that sets no TTL. A value that is not an integer is ignored and `300` is used. See the note below. |
| `HASS_MCP_CACHE_MAX_SIZE` | `1000` | Maximum number of entries in the memory backend. A value that is not an integer is ignored and `1000` is used. Not used by the Redis and file backends. |
| `HASS_MCP_CACHE_REDIS_URL` | not set | Redis URL. If the backend is `redis` and no URL is set, `redis://localhost:6379/0` is used. |
| `HASS_MCP_CACHE_DIR` | `.cache` | Directory of the file backend. A relative path is resolved from the directory the server runs in. |
| `HASS_MCP_CACHE_CONFIG_FILE` | not set | Path of a configuration file. |

`REDIS_URL` is not read. Use `HASS_MCP_CACHE_REDIS_URL`.

!!! note "Default TTL"
    Every cached function shipped with Hass-MCP sets its own TTL in code. `HASS_MCP_CACHE_DEFAULT_TTL` therefore changes nothing for the built-in data. It only applies to a function you decorate with `@cached` and no `ttl`. To change a built-in TTL, use the [`endpoints` key](#per-endpoint-ttl-endpoints) of the configuration file.

### Memory Backend

```bash
export HASS_MCP_CACHE_BACKEND=memory
export HASS_MCP_CACHE_MAX_SIZE=1000
```

### Redis Backend

```bash
export HASS_MCP_CACHE_BACKEND=redis
export HASS_MCP_CACHE_REDIS_URL=redis://localhost:6379/1
```

The URL is passed to the `redis` Python client, which accepts:

- `redis://host:port/db`
- `redis://user:password@host:port/db`
- `rediss://host:port/db` (TLS)
- `unix:///path/to/redis.sock`

The `redis` package is an optional dependency:

```bash
uv sync --extra redis
# or, in an existing environment
uv pip install redis
```

Every key is stored under the prefix `hass-mcp:`. Clearing the cache deletes only those keys, so the database can hold other data.

If the Redis server cannot be reached when the cache is first used, the server logs one warning and uses the memory backend until it is restarted.

### File Backend

```bash
export HASS_MCP_CACHE_BACKEND=file
export HASS_MCP_CACHE_DIR=/var/cache/hass-mcp
```

The `aiofiles` package is an optional dependency:

```bash
uv sync --extra file
# or, in an existing environment
uv pip install aiofiles
```

The server creates the directory if it is missing and sets its mode to 700 (owner only). You do not need to create it or set permissions yourself.

### Docker Image

The published images install Hass-MCP without the `redis` and `file` extras. With `HASS_MCP_CACHE_BACKEND=redis` or `file` the server logs a warning and uses the memory backend. To use those backends in a container, build an image that also installs `redis` or `aiofiles`.

## Configuration File

### Location

The file named by `HASS_MCP_CACHE_CONFIG_FILE` is used if the variable is set. Otherwise the first of these that exists is used:

1. `~/.hass-mcp/cache_config.json`
2. `~/.hass-mcp/cache_config.yaml`
3. `.cache_config.json` in the working directory
4. `.cache_config.yaml` in the working directory

A file ending in `.yaml` or `.yml` is read as YAML. This needs the PyYAML package, which Hass-MCP does not declare as a dependency. If PyYAML is missing, the file is skipped with a warning. Any other file is read as JSON.

### Keys

```json
{
  "enabled": true,
  "backend": "memory",
  "default_ttl": 300,
  "max_size": 1000,
  "redis_url": "redis://localhost:6379/1",
  "cache_dir": ".cache"
}
```

The same in YAML:

```yaml
enabled: true
backend: memory
default_ttl: 300
max_size: 1000
redis_url: redis://localhost:6379/1
cache_dir: .cache
```

Every key is optional. An environment variable with a non-empty value overrides the matching key.

### Per-Endpoint TTL (`endpoints`)

The `endpoints` key of the file sets the TTL, in seconds, of cached functions. It wins over the TTL written in the code. The order is:

1. the `endpoints` entry for the function, then the one for its module;
2. the `ttl` of the `@cached` decorator (the [built-in values](#built-in-ttl-values));
3. `HASS_MCP_CACHE_DEFAULT_TTL`, for a function whose decorator sets none.

The name of an endpoint is the module name in `app/api/` (`entities` for every cached function of `app/api/entities.py`), optionally followed by a dot and the function name (`entities.get_entity_state`). The functions are listed in the [User Guide](user-guide.md#what-is-cached).

```json
{
  "endpoints": {
    "automations": 600,
    "areas": { "ttl": 900 },
    "entities.get_entity_state": { "ttl": 5 },
    "devices": {
      "get_devices": { "ttl": 300 },
      "get_device_statistics": 60
    }
  }
}
```

The accepted forms are the ones shown: a number or `{"ttl": n}` for a whole module, `"module.function": {"ttl": n}` for one function, and a module object that maps function names to a number or to `{"ttl": n}`. The values are examples. A value that is not an integer is ignored.

A TTL of 0 or less means the function is not cached.

A new TTL applies to results stored after the change. Entries already in the cache keep the lifetime they were stored with.

## Built-in TTL Values

| Data | TTL |
|------|-----|
| State of one entity | 60 s |
| Entity lists, domain summaries | 60 s |
| Automations, scripts, scenes, devices, helpers, tags | 1800 s |
| Integrations, entity and device registries, dashboard list, entities of an area | 300 s |
| Areas, floors, labels, zones, blueprints, core configuration, version | 3600 s |

These are the values set in code. An [`endpoints` entry](#per-endpoint-ttl-endpoints) replaces them. The full list is in the [User Guide](user-guide.md#what-is-cached).

## Backend Selection Guide

- **Memory**: one server process, nothing to install. The cache is empty after each restart. This is the right choice for an MCP server started by a desktop client.
- **Redis**: several server processes that should share one cache, or a cache that must survive restarts. Needs a Redis server.
- **File**: one server process, and a cache that must survive restarts without running Redis.

The file and Redis backends store Home Assistant data outside the server process, before redaction is applied. See [Security Considerations](#security-considerations).

## Reading and Changing Configuration from Python

There is no MCP tool to read or change the cache configuration. From Python code running in the server process:

```python
from app.core.cache.config import get_cache_config

config = get_cache_config()
print(config.get_all_config())

# Set the TTL of one function; it wins over the ttl of its decorator
config.update_endpoint_ttl("entities", 5, "get_entity_state")

# Read the file and the environment again
config.reload()
```

`reload()` refreshes the values held by the configuration object. The cache manager has already chosen its backend and its enabled state, so a backend change still needs a restart. `reload()` also drops the TTLs set with `update_endpoint_ttl()`; only those in the file remain.

`app.api.system` wraps the same calls as async functions: `get_cache_configuration()`, `update_cache_endpoint_ttl(domain, ttl, operation)` and `reload_cache_config()`.

## Invalid Values

- **Unknown backend**: memory backend, with a warning.
- **`redis` package missing, or `aiofiles` missing**: memory backend, with a warning.
- **Cache directory cannot be created**: memory backend, with a warning.
- **Redis server unreachable at first use**: memory backend, with a warning. If the Redis server stops answering later, the server waits at most 2 seconds for it, logs `Redis does not answer`, and skips the cache for 30 seconds: calls go straight to Home Assistant. It then tries Redis again, and caching resumes by itself when the server is back.
- **`HASS_MCP_CACHE_DEFAULT_TTL` or `HASS_MCP_CACHE_MAX_SIZE` not an integer**: the default (`300` or `1000`) is used.
- **Configuration file missing or unreadable**: a warning, then environment variables and defaults are used.

## Configuration Examples

### Default

No variable set: memory backend, 1000 entries.

### Shared Cache with Redis

```bash
export HASS_MCP_CACHE_BACKEND=redis
export HASS_MCP_CACHE_REDIS_URL=redis://redis.example.com:6379/1
```

### Persistent Cache on Disk

```bash
export HASS_MCP_CACHE_BACKEND=file
export HASS_MCP_CACHE_DIR=/var/cache/hass-mcp
```

### Cache Off

```bash
export HASS_MCP_CACHE_ENABLED=false
```

## Checking the Configuration

From an MCP client, call `get_system_data(data_type="cache_statistics")`. The answer contains `cache_enabled`, `backend` and `health.backend_available`. `backend` is the backend in use: after a fallback it says `memory`, not the configured name.

The reason for a fallback is in the server log. When the cache is first used the log contains `Initialized memory cache backend`, `Initialized Redis cache backend` or `Initialized file cache backend`, or a warning that explains the fallback.

## Security Considerations

- **Unredacted data**: the cache stores what Home Assistant returned. Credentials are removed later, when a tool result leaves the server. Treat the cache directory and the Redis database as sensitive.
- **File backend**: the directory is created with mode 700. Entries are read back with `pickle` when they are not plain JSON, so no other user may be able to write in it. Do not relax the permissions and do not point `HASS_MCP_CACHE_DIR` at a shared directory.
- **Redis backend**: use a password and, across a network, TLS (`rediss://`). Entries can also be read back with `pickle`, so anyone who can write to that Redis database can make the server load data of their choice.
- **Redis URL with a password**: pass it through your secret store, as for `HA_TOKEN`.

See [Security](../security.md) for the rest of the server.

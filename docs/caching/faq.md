# Cache FAQ

## General Questions

#### Q: What does the cache do?

**A:** It keeps the answers to some Home Assistant reads (areas, automations, entity states, and others) for a fixed time. A repeated question within that time is answered without a new request to Home Assistant. How much this saves depends on how often the same data is asked for; the [statistics](user-guide.md#monitoring-cache-performance) show it for your instance.

#### Q: Is caching enabled by default?

**A:** Yes. The default is an in-memory cache of at most 1000 entries. Nothing has to be configured.

#### Q: Can I disable caching?

**A:** Yes:

```bash
export HASS_MCP_CACHE_ENABLED=false
```

#### Q: Will a cache failure break my calls?

**A:** No. Cache errors are caught and logged as warnings. The call then goes to Home Assistant as if there were no cache.

## Configuration Questions

#### Q: Which backend should I use?

**A:**

- **Memory** (default): one server process. The cache is empty after each restart.
- **Redis**: several server processes sharing one cache, or a cache that survives restarts.
- **File**: one server process and a cache that survives restarts, without Redis.

See the [Configuration Guide](configuration.md#backend-selection-guide).

#### Q: How do I configure the Redis backend?

**A:**

1. Install the optional package: `uv sync --extra redis`
2. Run a Redis server
3. `export HASS_MCP_CACHE_BACKEND=redis`
4. `export HASS_MCP_CACHE_REDIS_URL=redis://localhost:6379/1`

Without a URL, `redis://localhost:6379/0` is used. `REDIS_URL` is not read.

#### Q: How do I configure the file backend?

**A:**

1. Install the optional package: `uv sync --extra file`
2. `export HASS_MCP_CACHE_BACKEND=file`
3. `export HASS_MCP_CACHE_DIR=/var/cache/hass-mcp` (default: `.cache` in the working directory)

The server creates the directory with mode 700.

#### Q: Can I use a configuration file instead of environment variables?

**A:** Yes, JSON or YAML. See [Configuration File](configuration.md#configuration-file) for the locations and keys. Environment variables override the file.

## TTL Questions

#### Q: What is TTL?

**A:** Time-To-Live: the number of seconds an entry stays valid. After that, the next call reads from Home Assistant again.

#### Q: How long is each kind of data cached?

**A:**

- **1 hour**: version, core configuration, areas, floors, labels, zones, blueprints
- **30 minutes**: automations, scripts, scenes, devices, helpers, tags
- **5 minutes**: integrations, entity and device registries, dashboard list, entities of an area, device statistics
- **1 minute**: the state of one entity, entity lists, domain summaries

The [User Guide](user-guide.md#what-is-cached) has the full list.

#### Q: Can I change the TTL of built-in data?

**A:** Yes, with the `endpoints` key of the [configuration file](configuration.md#per-endpoint-ttl-endpoints). It takes a module name (`entities`) or a module and a function (`entities.get_entity_state`), and wins over the TTL written in the code. A TTL of 0 turns caching off for that endpoint. For example:

```json
{
  "endpoints": {
    "entities.get_entity_state": { "ttl": 5 }
  }
}
```

`HASS_MCP_CACHE_DEFAULT_TTL` does not do this: it only applies to a function decorated with `@cached` and no `ttl`, and no built-in function is written that way.

#### Q: Can an entity state be out of date?

**A:** Yes, by up to 1 minute. Single states, entity lists and domain summaries are all cached for 1 minute, and all cleared after a service call made through Hass-MCP. A change made outside Hass-MCP is seen when the minute ends.

## Performance Questions

#### Q: What hit rate should I expect?

**A:** There is no reference figure. The hit rate depends on how often the same function is called with the same arguments within its TTL. A short session that asks many different questions has a low hit rate, and that is normal. The health block reports a warning under 50 %, once at least 20 lookups have been counted.

#### Q: How much memory does caching use?

**A:** The memory backend limits the number of entries (`HASS_MCP_CACHE_MAX_SIZE`, default 1000), not their size. An entry holds a whole function result: a full entity list is one entry and can be large on an instance with many entities.

#### Q: How do I monitor the cache?

**A:** From an MCP client:

```
get_system_data(data_type="cache_statistics")
```

From Python in the server process:

```python
from app.api.system import get_cache_statistics

stats = await get_cache_statistics()
print(f"Hit rate: {stats['statistics']['hit_rate']:.2%}")
```

## Invalidation Questions

#### Q: When is the cache invalidated?

**A:** When a change is made through Hass-MCP:

- **Entity states, entity lists, domain summaries**: after `entity_action` or any service call that did not return an error
- **Automations, scenes, scripts**: after create, update or delete
- **Areas, floors, labels, zones, tags, helpers, dashboards**: after their write operations
- **Blueprints**: after an import
- **Registries and integrations**: after their write operations
- **Devices**: after a registry, area or integration write

See [What Clears the Cache](user-guide.md#what-clears-the-cache).

#### Q: What about changes made in the Home Assistant UI?

**A:** Hass-MCP does not see them. The cached answer stays until its TTL ends.

#### Q: Can I clear the cache from the MCP client?

**A:** No. There is no tool for it. Restart the server (memory backend), delete the cache directory content (file backend) or delete the keys that start with `hass-mcp:` (Redis backend, see the [User Guide](user-guide.md#without-python)). From Python in the server process:

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
await manager.invalidate("entities:*")   # one kind of data
await manager.clear()                    # everything
```

#### Q: What are invalidation patterns?

**A:** A key prefix followed by `*`:

- `entities:*`: every entity entry (single states, lists, domain summaries)
- `entities:state:*`: the cached state of every single entity
- `automations:*`: every automation entry

## Troubleshooting Questions

#### Q: The cache does not seem to work. What should I check?

**A:**

1. `cache_enabled` in the cache statistics
2. The server log at start, for a warning about the backend
3. Whether the same call is really repeated with the same arguments within the TTL

See the [Troubleshooting Guide](troubleshooting.md).

#### Q: I see stale data. What can I do?

**A:** Find the TTL of that data in the [User Guide](user-guide.md#what-is-cached). If the change was made outside Hass-MCP, wait for the TTL or clear the cache. If stale data is not acceptable for your use, disable the cache.

#### Q: The Redis connection fails. What happens?

**A:** If the `redis` package is missing, the server uses the memory backend. If the Redis server cannot be reached when the cache is first used, the server logs one warning and also uses the memory backend; the statistics then show `backend: memory`. If Redis stops answering later, the server waits at most 2 seconds for it, logs `Redis does not answer`, and skips the cache for 30 seconds: calls go straight to Home Assistant. It then tries Redis again, and caching resumes by itself when the server is back. Check the URL and `redis-cli ping`; a restart is only needed after a fallback to memory.

## Development Questions

#### Q: How do I add caching to a new function?

**A:**

```python
from app.core.cache.decorator import cached
from app.core.cache.ttl import TTL_LONG

@cached(ttl=TTL_LONG, key_prefix="my_domain")
async def get_items():
    ...
```

#### Q: How do I invalidate on a write?

**A:**

```python
from app.core.cache.decorator import invalidate_cache

@invalidate_cache(pattern="my_domain:*")
async def create_item(config: dict):
    ...
```

See the [Developer Guide](developer-guide.md) for both, and for testing.

## Backend Questions

#### Q: Can I use several backends at once?

**A:** No. One backend is active. Switching is described in the [Migration Guide](migration.md).

#### Q: What happens if the file backend cannot start?

**A:** If `aiofiles` is missing or the directory cannot be created, the server logs a warning and uses the memory backend.

#### Q: Can the cache share a Redis database with other applications?

**A:** Yes. Every key is stored under the prefix `hass-mcp:`, and clearing the cache deletes only those keys.

#### Q: Can several server processes share a cache?

**A:** Yes, with the Redis backend. The memory backend belongs to one process. The hit and miss counters are always per process.

## Data and Security Questions

#### Q: What is not cached?

**A:** Everything that has no `@cached` decorator, including logbook, history, statistics, traces, error and system logs, the system overview, dashboard configuration, calendars, to-do lists, backups and updates.

#### Q: Does the cache contain secrets?

**A:** It contains what Home Assistant returned, before [redaction](../security.md). Redaction is applied when a tool result leaves the server. With the file or Redis backend, protect the directory or the database. The file directory is created with mode 700.

#### Q: Does read-only mode change caching?

**A:** No. Reads are cached the same way. Since write tools are not available in [read-only mode](../read-only.md), entries only end with their TTL.

## Additional Resources

- [Architecture Documentation](architecture.md)
- [Configuration Guide](configuration.md)
- [User Guide](user-guide.md)
- [Developer Guide](developer-guide.md)
- [Performance Guide](performance.md)
- [Troubleshooting Guide](troubleshooting.md)
- [Examples](examples.md)

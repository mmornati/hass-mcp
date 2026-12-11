# Cache Architecture

## Overview

Hass-MCP caches the results of some read functions in its API layer so that repeated questions do not hit Home Assistant every time. Each cached function has a lifetime (TTL). Write functions clear the related entries. If the cache fails, the call goes to Home Assistant as if there were no cache.

The cache sits at function level, in `app/api/`. The HTTP client and the WebSocket client do not cache anything themselves.

## Architecture Diagram

```mermaid
flowchart TD
    fn["API function in app/api<br/>decorated with @cached or @invalidate_cache"]
    dec["Decorators<br/>build the key, choose the TTL, apply the conditions"]
    mgr["Cache manager, one per process<br/>get, set, delete, invalidate, statistics"]
    backend{{"Backend interface"}}
    mem[("Memory<br/>default")]
    redis[("Redis<br/>optional")]
    file[("File<br/>optional")]
    ha(["Home Assistant"])
    fn --> dec
    dec --> mgr
    mgr --> backend
    backend --> mem
    backend --> redis
    backend --> file
    dec -. "on a miss, the function runs" .-> ha
```

## Components

### 1. Cache Decorator (`@cached`)

`@cached` (in `app/core/cache/decorator.py`) wraps an async function:

- It builds a cache key from the function name and its arguments.
- On a hit it returns the stored value without calling the function.
- On a miss it calls the function, then stores the result with a TTL.
- It does not store error results (a dict with an `error` key, or a one-item list holding such a dict). A `condition` function can replace this rule.
- It records hits, misses and call times per function.

### 2. Cache Manager

`CacheManager` (in `app/core/cache/manager.py`) is a single shared object. It:

- creates the backend on first use, and falls back to the memory backend if the configured one cannot be created or, for Redis, cannot be reached;
- exposes `get`, `set`, `delete`, `invalidate`, `clear`, `keys` and `cleanup_expired`;
- counts hits and misses;
- catches every backend error, logs it as a warning, and returns a default value.

### 3. Cache Backends

One backend is active at a time. It is chosen with `HASS_MCP_CACHE_BACKEND`.

#### Memory Backend (Default)
- **Storage**: a dictionary in the server process
- **Persistence**: lost on restart
- **Limit**: `HASS_MCP_CACHE_MAX_SIZE` entries. When the limit is reached, the entry that was inserted first is removed.

#### Redis Backend (Optional)
- **Storage**: a Redis database
- **Persistence**: survives a server restart
- **Requires**: the `redis` Python package (extra `redis`) and a Redis server
- **Keys**: every key is stored under the prefix `hass-mcp:`. Listing, counting and clearing the cache only touch those keys, so the Redis database can hold other data.

#### File Backend (Optional)
- **Storage**: files under `HASS_MCP_CACHE_DIR`, one sub-directory per key prefix, two files per entry (the value and a `.meta.json` file with the key and the expiry time)
- **Persistence**: survives a server restart
- **Requires**: the `aiofiles` Python package (extra `file`)
- **Permissions**: the cache directory is created with mode 700 (owner only). See [Security](../security.md).

## Cache Key Structure

Keys are built from the key prefix given to the decorator, the module name, the function name and the arguments:

```
{key_prefix}:{module}:{function_name}:{param=value:param=value...}
```

The module part is left out when it is the same as the prefix, which is the case for most modules in `app/api/`.

Examples of real keys:

- `areas:get_areas:`: area list
- `automations:get_automation_config:automation_id=morning_lights`: one automation
- `entities:get_entities:domain=light:fields=None:lean=True:limit=100:search_query=None`: an entity list
- `entities:state:entities:get_entity_state:entity_id=light.living_room:fields=None:lean=False`: one entity state
- `registry:entity_registry:list_entity_registry:`: the entity registry

Rules:

1. Parameters are sorted by name. Default values are included.
2. `None` is written as `None`. Lists and dictionaries are replaced by an MD5 hash of their JSON form.
3. A function decorated without `key_prefix` gets a key that starts with `api:{module path}:`.

Two calls share a cache entry only if every argument is the same.

## TTL Strategy

The presets are defined in `app/core/cache/ttl.py`:

| TTL Preset | Duration | Used for |
|------------|----------|----------|
| `TTL_VERY_LONG` | 3600 s (1 hour) | Home Assistant version, core configuration, component list, areas, floors, labels, zones, blueprints |
| `TTL_LONG` | 1800 s (30 minutes) | Automations, scripts, scenes, devices, helpers, tags |
| `TTL_MEDIUM` | 300 s (5 minutes) | Integrations, device statistics, entities of an area, entity registry, device registry, dashboard list |
| `TTL_SHORT` | 60 s (1 minute) | State of one entity, entity lists, domain summaries |
| `TTL_DISABLED` | 0 | Not used by any built-in function: data that must not be cached has no `@cached` decorator. Given to `@cached`, it means "do not store". |

The TTL of a result is chosen in this order:

1. the TTL set for the endpoint in the [configuration](configuration.md#per-endpoint-ttl-endpoints);
2. the `ttl` of the `@cached` decorator, which is the preset in the table above for the built-in functions;
3. `HASS_MCP_CACHE_DEFAULT_TTL`.

A TTL of 0 or less, from any of the three, means the result is returned and not stored.

The [User Guide](user-guide.md#what-is-cached) lists every cached function.

## Invalidation Strategy

Write functions carry `@invalidate_cache`. After the function returns, the decorator deletes the entries whose key matches a pattern.

### 1. Pattern-Based Invalidation

Every pattern used in the code is the start of a key followed by `*`:

- `automations:*`: all automation entries
- `entities:*`: single entity states, entity lists and domain summaries
- `areas:get_area_entities:*`: the entities of each area
- `registry:*`: the entity registry and device registry lists

The memory and file backends understand `prefix*`, `*suffix` and `*middle*`. The Redis backend passes the pattern to `SCAN`, so Redis glob syntax applies.

### 2. Hierarchical Invalidation

A prefix pattern already covers everything cached under its prefix. `InvalidationStrategy.HIERARCHY` (in `app/core/cache/invalidation.py`) adds the prefixes that are built from the same data. Before matching, the manager expands a pattern with them:

| Pattern | Also cleared |
|---------|--------------|
| `registry:*` | `devices:*`, `areas:*` |
| `areas:*` | `devices:*` |
| `integrations:*` | `devices:*`, `registry:*`, `entities:*`, and through `registry:*` also `areas:*` |

Only these exact patterns are widened. A narrower one, such as `entities:state:*` or `areas:get_area_entities:*`, clears what it matches and nothing more.

### 3. Invalidation Chains

`@invalidate_cache(chain="...")` reads a named list of patterns from `InvalidationStrategy.INVALIDATION_CHAINS`:

| Chain | Patterns |
|-------|----------|
| `entity_update`, `entity_action` | `entities:*`, `areas:get_area_entities:*` |
| `automation_create`, `automation_update`, `automation_delete` | `automations:*` |
| `area_update` | `areas:*` |
| `scene_create`, `scene_update` | `scenes:*` |
| `device_update` | `devices:*`, `registry:*` |
| `blueprint_import` | `blueprints:*` |

Three functions use a chain: `call_service` and the `entity_action` tool use `entity_action`, and `import_blueprint` uses `blueprint_import`. The other write functions give their prefix pattern directly.

### 4. Template-Based Invalidation

A pattern can contain `{entity_id}`, `{domain}`, `{automation_id}`, `{scene_id}`, `{area_id}`, `{device_id}` or `{script_id}`. The decorator fills them from the function arguments with the same names. `template_vars` maps other argument names.

### 5. Conditional Invalidation

`condition` receives `(args, kwargs, result)` and returns whether to invalidate. `app/api/services.py` uses it: a service call clears the entity entries unless it returned an error. A service can change states without naming an entity (it can target an area, a device or a label, or be a scene or a script), so every call that went through clears them.

```python
@invalidate_cache(
    chain="entity_action",
    condition=should_invalidate_entity_cache,
)
async def call_service(domain, service, data=None, return_response=False):
    ...
```

### What invalidation does not cover

- Changes made outside this server (in the Home Assistant UI, by an automation, by another client) do not clear anything. The entry stays until its TTL ends.
- Nothing clears the `system:*` entries (version, core configuration, components). They end with their TTL.
- No device function invalidates anything itself. The `devices:*` entries are cleared by registry, area and integration writes.

## Graceful Degradation

- A backend error during `get`, `set`, `delete` or `invalidate` is logged as a warning. The call continues without the cache.
- If the configured backend cannot be created (package missing, cache directory not writable, unknown backend name), the memory backend is used and a warning is logged.
- If the Redis server cannot be reached when the cache is first used, the memory backend is used and one warning is logged (`Redis cache backend unavailable (...). Falling back to memory backend.`). The server does not try Redis again until it is restarted.
- If the Redis server stops answering later, the Redis backend stays selected: the server waits at most 2 seconds for it, logs `Redis does not answer`, and skips the cache for 30 seconds: calls go straight to Home Assistant. It then tries Redis again, and caching resumes by itself when the server is back.
- With `HASS_MCP_CACHE_ENABLED=false`, every cache operation does nothing.

## Interaction with Other Features

- **WebSocket API**: several cached functions read through the WebSocket client (areas, floors, labels, zones, tags, blueprint list, dashboard list, entity and device registries). They are cached like the REST ones, with the TTL shown above. Traces, dashboard configuration, backups, repairs and the other WebSocket reads are not cached.
- **Read-only mode**: reads are cached the same way. Write tools are not registered, so nothing is invalidated from this server and entries end with their TTL.
- **Redaction**: credentials are removed from tool results after the cache, when the result leaves the server. The cache holds the data as Home Assistant returned it. This matters for the file and Redis backends, which store it outside the process.

## Metrics and Monitoring

`CacheMetrics` (in `app/core/cache/metrics.py`) keeps, in memory and since the server started:

- totals: hits, misses, sets, deletes, invalidations, hit rate, uptime;
- per function (named `module:function`, for example `entities:get_entities`): hits, misses, hit rate, average time of the real call, average time of a cache read;
- a health block: backend available, size against the limit for the memory backend, `warning` when the cache is 90 % full, `critical` at 95 %, and `warning` when the hit rate is under 50 % after at least 20 lookups.

An MCP client reads them with `get_system_data(data_type="cache_statistics")`.

## Data Flow

![Animated diagram: a first read misses the cache and asks Home Assistant, the answer is stored, the same read is then answered from the cache, and a service call clears the stored states](../assets/flows/cache.svg){ .flow }

The figure plays five scenes in a loop: a miss, the answer being stored, a hit, a write
that clears what it changed, and a cache failure.
[Open it as a player](../assets/flows/cache.html){ target=_blank } to go through them one
at a time. The entity and its values are an illustration.

### Cache Hit and Miss Flow

```mermaid
flowchart TD
    call(["A cached function is called"]) --> key["@cached builds the key<br/>from the prefix, the function and its arguments"]
    key --> look{"Entry found<br/>and not expired?"}
    look -- "yes: hit" --> ret(["Return the stored value"])
    look -- "no: miss" --> run["Run the function<br/>it asks Home Assistant"]
    look -. "cache error: logged" .-> run
    run --> ok{"An error result,<br/>the condition says no,<br/>or a TTL of 0 or less?"}
    ok -- yes --> fresh(["Return the result, store nothing"])
    ok -- no --> store["Store the result with its TTL"]
    store --> fresh2(["Return the result"])
```

Hits and misses are counted per function.

### Invalidation Flow

```mermaid
flowchart TD
    w(["A write function returns<br/>create, update, delete, service call"]) --> cond{"@invalidate_cache:<br/>condition, if it has one"}
    cond -- no --> done(["Nothing is cleared"])
    cond -- "yes, or the check itself fails" --> fill["Fill the pattern from the arguments"]
    fill --> expand["The manager expands the pattern<br/>with its hierarchy table"]
    expand --> list["The backend lists the matching keys"]
    list --> del["The entries are deleted, and the invalidation is counted"]
```

If the write function raises an exception, nothing is invalidated.

## Backend Comparison

| Feature | Memory | Redis | File |
|---------|--------|-------|------|
| **Persistence** | No | Yes | Yes |
| **Shared between server processes** | No | Yes | Only if they use the same directory |
| **Python package** | None | `redis` (extra `redis`) | `aiofiles` (extra `file`) |
| **External service** | None | Redis server | None |
| **Entry limit** | `HASS_MCP_CACHE_MAX_SIZE` | None in Hass-MCP | None in Hass-MCP |
| **Size in statistics** | Number of entries | `-1` (not reported) | `-1` (not reported) |

## Design Principles

1. **Transparency**: callers of an API function do not know whether the answer came from the cache.
2. **Reliability**: a cache failure never makes an API call fail.
3. **One lifetime per function**: each function has one TTL, chosen from how often the data changes. The configuration can replace it.
4. **Observability**: hit, miss and timing counters are available through one tool call.

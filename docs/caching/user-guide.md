# Cache User Guide

## Overview

Hass-MCP keeps the answers to some Home Assistant reads for a short time, so that repeated questions do not cause repeated requests. This guide explains what is cached, for how long, what clears it, and how to read the cache statistics.

## How Caching Works

Caching needs no action from the user or the AI assistant:

1. **First call**: the function reads from Home Assistant and stores the answer.
2. **Later calls with the same arguments**: the stored answer is returned, until its TTL ends.
3. **After the TTL**: the next call reads from Home Assistant again.
4. **On a change made through Hass-MCP**: the related entries are deleted at once.

### Example Flow

```mermaid
sequenceDiagram
    actor U as You
    participant M as Hass-MCP
    participant C as Cache
    participant H as Home Assistant
    U->>M: What's the state of the living room light?
    M->>C: look up
    C-->>M: miss
    M->>H: read the state
    H-->>M: on
    M->>C: store for 1 minute
    M-->>U: on
    U->>M: Same question, within the minute
    M->>C: look up
    C-->>M: hit
    M-->>U: on (no request to Home Assistant)
    U->>M: Turn off the living room light
    M->>H: call light.turn_off
    M->>C: clear the cached entity states
    U->>M: What's its state now?
    M->>C: look up
    C-->>M: miss
    M->>H: read the state
    H-->>M: off
    M-->>U: off
```

## What is Cached

Only the functions listed here are cached. The name in the last column is the Python function in `app/api/`. The lifetimes are the built-in ones; the [`endpoints` key](configuration.md#per-endpoint-ttl-endpoints) of the configuration file can change them.

### Very Long TTL (1 hour)

| Data | Function |
|------|----------|
| Home Assistant version | `system.get_hass_version` |
| Core configuration | `system.get_core_config` |
| Loaded components | `system.get_components` |
| Area list | `areas.get_areas` |
| Floors | `floors.get_floors`, `floors.get_floor` |
| Labels | `labels.get_labels`, `labels.get_label` |
| Zones | `zones.list_zones` |
| Blueprints | `blueprints.list_blueprints`, `blueprints.get_blueprint` |

### Long TTL (30 minutes)

| Data | Function |
|------|----------|
| Automation list and configuration | `automations.get_automations`, `automations.get_automation_config` |
| Script list and configuration | `scripts.get_scripts`, `scripts.get_script_config` |
| Scene list and configuration | `scenes.get_scenes`, `scenes.get_scene_config` |
| Device list and details | `devices.get_devices`, `devices.get_device_details` |
| Helper list | `helpers.list_helpers` |
| Tag list | `tags.list_tags` |

### Medium TTL (5 minutes)

| Data | Function |
|------|----------|
| Integration list and one config entry | `integrations.get_integrations`, `integrations.get_integration_config` |
| Device statistics | `devices.get_device_statistics` |
| Entities of an area | `areas.get_area_entities` |
| Entity registry and device registry | `entity_registry.list_entity_registry`, `entity_registry.list_device_registry` |
| Dashboard list | `dashboards.list_dashboards` |

### Short TTL (1 minute)

| Data | Function |
|------|----------|
| State of one entity | `entities.get_entity_state` |
| Entity lists, lean or with full attributes | `entities.get_entities` |
| Domain summary | `entities.summarize_domain` |

### Entity states

A state is cached for 1 minute, whether it is read alone, in an entity list or in a domain summary. The state of one entity is not cached at all while the entity is `unknown` or `unavailable`.

### Not Cached

Everything else is read from Home Assistant on every call. This includes:

- logbook, history, long-term statistics and metrics;
- automation and script traces, automation execution log;
- error log, system log, system overview, system health;
- dashboard configuration;
- calendars, to-do lists, templates, services list;
- backups, repairs, updates, add-ons;
- camera snapshots.

Error answers are never stored: a failed read is retried on the next call.

## What Clears the Cache

A change made through Hass-MCP deletes the related entries:

| Action | Entries deleted |
|--------|-----------------|
| `entity_action`, or any service call that did not return an error | Every entity entry (single states, entity lists, domain summaries) and the entities of each area |
| Create, update or delete an automation | All automation entries |
| Create, save or delete a scene | All scene entries |
| Save or delete a script | All script entries |
| Create, update or delete an area | All area entries and all device entries |
| Create, update or delete a floor, label, zone, helper or dashboard | All entries of that kind |
| Create or delete a tag | The tag list |
| Import a blueprint | All blueprint entries |
| Update or remove an entity or a device in the registry | The entity registry and device registry lists, all device entries and all area entries |
| Reload, enable, disable or delete an integration | All integration, device, registry, area and entity entries |

Two limits:

- System entries (version, core configuration, loaded components) are never cleared. They end with their TTL.
- A change made outside Hass-MCP (in the Home Assistant UI, by an automation, by another tool) clears nothing. The old answer stays until its TTL ends.

In [read-only mode](../read-only.md) the write tools are not available, so entries only end with their TTL.

## Enabling/Disabling Caching

Caching is on by default. To turn it off:

```bash
export HASS_MCP_CACHE_ENABLED=false
```

Or in a [configuration file](configuration.md#configuration-file):

```json
{
  "enabled": false
}
```

Restart the server after the change.

## Monitoring Cache Performance

### Cache Statistics

From an MCP client, call the tool:

```
get_system_data(data_type="cache_statistics")
```

From Python code in the server process:

```python
from app.api.system import get_cache_statistics

stats = await get_cache_statistics()
print(stats["cache_enabled"], stats["backend"])
```

### Statistics Output

The numbers below are an example of the format, not a measurement.

```json
{
  "cache_enabled": true,
  "backend": "memory",
  "size": 42,
  "statistics": {
    "total_hits": 120,
    "total_misses": 40,
    "total_sets": 38,
    "total_deletes": 0,
    "total_invalidations": 2,
    "total_requests": 160,
    "hit_rate": 0.75,
    "uptime_seconds": 3600.0,
    "performance": {
      "avg_api_time_ms": 45.2,
      "avg_cache_time_ms": 0.02,
      "time_saved_ms": 45.18,
      "total_api_calls": 40,
      "total_cache_calls": 120
    },
    "endpoint_count": 6
  },
  "per_endpoint": {
    "entities:get_entity_state": {
      "hits": 50,
      "misses": 10,
      "sets": 10,
      "deletes": 0,
      "hit_rate": 0.833,
      "avg_api_time_ms": 30.0,
      "avg_cache_time_ms": 0.02,
      "time_saved_ms": 29.98,
      "api_call_count": 10,
      "cache_call_count": 50
    }
  },
  "top_endpoints": {
    "by_hits": [],
    "by_time_saved": [],
    "by_hit_rate": []
  },
  "health": {
    "status": "healthy",
    "backend_available": true,
    "size_limit": 1000,
    "current_size": 42,
    "size_usage_percent": 4.2
  }
}
```

### Key Fields

- **`statistics.hit_rate`**: hits divided by hits plus misses, between 0 and 1.
- **`statistics.performance.avg_api_time_ms`**: average duration of the real calls to Home Assistant.
- **`statistics.performance.avg_cache_time_ms`**: average duration of a cache read.
- **`time_saved_ms`**: the difference between those two averages. It is a per-call figure, not a total.
- **`per_endpoint`**: the same counters for each cached function, named `module:function`.
- **`top_endpoints`**: the ten functions with the most hits, the most time saved and the highest hit rate.
- **`backend`**: the backend in use. After a fallback it says `memory`, not the configured name.
- **`size`**: number of entries for the memory backend. The Redis and file backends report `-1`.
- **`health.status`**: `healthy`, `warning` or `critical`. With the memory backend it is `warning` at 90 % of `HASS_MCP_CACHE_MAX_SIZE` or more and `critical` at 95 % or more. A hit rate under 0.5 also gives `warning`, once at least 20 lookups have been counted.
- **`health.size_limit`**, **`health.current_size`**, **`health.size_usage_percent`**: numbers for the memory backend, `null` for the Redis and file backends.

Counters live in the server process and restart from zero with it.

## Common Operations

There is no MCP tool to clear or invalidate the cache. The operations below are Python calls for code that runs inside the server process (a test, a debugging session).

### Read the Counters

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
stats = manager.get_statistics()
print(f"Cache enabled: {stats['enabled']}")
print(f"Hit rate: {stats['hit_rate']:.2%}")
```

### Clear the Cache

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
await manager.clear()
```

With the Redis backend this deletes the keys that start with `hass-mcp:` and nothing else.

### Invalidate Some Entries

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
result = await manager.invalidate("entities:*")
print(result["total_invalidated"])
```

### List Keys and Count Entries

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
keys = await manager.keys("automations:*")
print(len(keys), keys[:5])
```

### Without Python

- **Memory backend**: restart the server.
- **File backend**: stop the server and delete the content of the cache directory.
- **Redis backend**: delete the keys of the cache. `FLUSHDB` is not needed:

    ```bash
    redis-cli --scan --pattern 'hass-mcp:*' | xargs redis-cli del
    ```

## Troubleshooting Common Issues

Short answers are below. The [Troubleshooting Guide](troubleshooting.md) has the details.

### An answer is out of date

Check which TTL applies in [What is Cached](#what-is-cached). If the change was made outside Hass-MCP, the entry stays until the TTL ends.

### The statistics show no hits

Check `cache_enabled` in the statistics. Hits only happen when the same function is called again with the same arguments within the TTL.

### The cache is full

Only the memory backend has a limit. When it is reached, the oldest entry is removed for each new one. Raise `HASS_MCP_CACHE_MAX_SIZE` if `health.size_usage_percent` stays near 100.

## Getting Help

- **Documentation**: see [Architecture](architecture.md) and [Configuration](configuration.md)
- **Troubleshooting**: see [Troubleshooting Guide](troubleshooting.md)
- **Examples**: see [Examples](examples.md)
- **FAQ**: see [FAQ](faq.md)

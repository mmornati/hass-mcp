# Cache Performance Guide

## Overview

This page explains what the cache saves, how to measure it on your own instance, and what each backend costs. The repository contains no cache benchmark, so this page gives no measured latency or hit rate. The server measures both while it runs; read them from the statistics.

## What the Cache Saves

A cache hit replaces one or more requests to Home Assistant with a lookup in the backend. The gain depends on:

- **The cost of the real call.** Listing all entities on a large instance costs more than reading one state.
- **How often a call is repeated** with the same arguments within its TTL.
- **The backend.** The memory backend reads from a dictionary in the process. The Redis backend makes a network round trip and deserialises the value. The file backend reads two files and deserialises the value.

Several API functions call other cached functions. For example, the automation list is built from the entity list. A miss on the outer function can still hit on the inner one.

### Worked Example

This is arithmetic to show how the hit rate acts on total time. The figures are assumptions, not measurements.

```
Assume a real call takes 100 ms and a cache read 1 ms.

Without cache:
- 1000 calls x 100 ms = 100 s

With a 70% hit rate:
- 300 misses x 100 ms = 30 s
- 700 hits x 1 ms = 0.7 s
- Total: 30.7 s
```

Replace the two durations with `avg_api_time_ms` and `avg_cache_time_ms` from your statistics.

## Measuring

### From an MCP Client

```
get_system_data(data_type="cache_statistics")
```

### From Python

```python
from app.api.system import get_cache_statistics

stats = await get_cache_statistics()
overall = stats["statistics"]
perf = overall["performance"]

print(f"Hit rate: {overall['hit_rate']:.2%}")
print(f"Average real call: {perf['avg_api_time_ms']} ms over {perf['total_api_calls']} calls")
print(f"Average cache read: {perf['avg_cache_time_ms']} ms over {perf['total_cache_calls']} hits")

for name, endpoint in stats["per_endpoint"].items():
    print(name, endpoint["hits"], endpoint["misses"], endpoint["avg_api_time_ms"])
```

### Reading the Figures

- **`hit_rate`** is hits divided by lookups, since the server started.
- **`avg_api_time_ms`** is the average duration of the wrapped function on a miss. It includes any nested calls.
- **`avg_cache_time_ms`** is the average duration of a successful cache read.
- **`time_saved_ms`** is the difference between the two averages: the time one hit saves on average. To estimate a total, multiply it by the number of hits.
- **`top_endpoints.by_time_saved`** ranks functions by that per-hit saving, not by total saving.

## Hit Rate

There is no target value that fits every use. The hit rate is high when an assistant asks about the same things repeatedly in one session, and low in a short session with varied questions.

The only threshold in the code is in the health block: `health.status` becomes `warning` when the overall hit rate is under 0.5 and at least 20 lookups have been counted.

Things that lower the hit rate:

- **Different arguments.** Every parameter is part of the key. `limit=50` and `limit=100` are two entries.
- **Short TTL.** Entity states, entity lists and domain summaries live 1 minute.
- **Invalidation.** Any service call that did not return an error deletes every entity entry (single states, lists and domain summaries), not only those of the entity that was targeted.
- **Results that are not stored**: errors, and entity states that are `unknown` or `unavailable`.

## Memory and Disk Usage

The repository has no size measurements. What the code guarantees:

### Memory Backend

- At most `HASS_MCP_CACHE_MAX_SIZE` entries (default 1000). The limit counts entries, not bytes.
- One entry is one function result. A full entity list is a single entry whose size grows with the number of entities.
- When the limit is reached, the entry inserted first is removed. Recent use does not protect an entry.
- Expired entries are removed when they are read, and when keys are listed (which every invalidation does).

`health.size_usage_percent` in the statistics shows how full the cache is.

### Redis Backend

- No entry limit in Hass-MCP. `HASS_MCP_CACHE_MAX_SIZE` is not used. Limit memory in Redis itself (`maxmemory`).
- Redis removes expired entries on its own.
- Keys are stored under the prefix `hass-mcp:`. Invalidation and clearing look for them with `SCAN`, which walks the whole database. In a database that holds a lot of other data the scan takes longer.

### File Backend

- No entry limit in Hass-MCP. `HASS_MCP_CACHE_MAX_SIZE` is not used.
- Two files per entry: the value and a metadata file.
- An expired entry is deleted when it is read. Entries that are never read again stay on disk until `cleanup_expired()` is called or the directory is emptied. Nothing calls `cleanup_expired()` on a schedule.
- Invalidation reads the metadata file of every entry to find matching keys. Its cost grows with the number of entries.

## Backend Selection

| Situation | Backend |
|-----------|---------|
| MCP server started by a desktop client, or development | Memory |
| One long-running server, cache should survive restarts, no Redis | File |
| Several server processes that should share a cache | Redis |

See the [Configuration Guide](configuration.md#backend-selection-guide) for the settings.

## Tips

1. **Ask for the same thing the same way.** Identical arguments reuse an entry.
2. **Use lean lists.** `search_entities` uses the lean form, which is smaller.
3. **Use a domain filter** when you only need one domain. The result, and so the entry, is smaller.
4. **Raise `HASS_MCP_CACHE_MAX_SIZE`** if `health.size_usage_percent` stays near 100 with the memory backend.
5. **Keep Redis close.** Each lookup is a round trip; a distant Redis can cost more than it saves on cheap calls.

## Performance Troubleshooting

### Low Hit Rate

Look at `per_endpoint` to see which functions miss. Compare with the list in [Hit Rate](#hit-rate). A low rate on `entities:get_entity_state`, `entities:get_entities` and `entities:summarize_domain` is expected when services are called often.

### High Memory Usage

Lower `HASS_MCP_CACHE_MAX_SIZE`, or move to the Redis or file backend so that the entries are not in the server process.

### Slow Cache Reads

Check `avg_cache_time_ms`. With Redis, check the network path to the server. With the file backend, check the disk and the number of files in the cache directory.

## Additional Resources

- [Architecture Documentation](architecture.md)
- [Configuration Guide](configuration.md)
- [User Guide](user-guide.md)
- [Troubleshooting Guide](troubleshooting.md)

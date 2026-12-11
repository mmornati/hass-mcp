# Cache Examples

## Overview

Examples for configuring the cache and for reading its state. Settings are explained in the [Configuration Guide](configuration.md).

## Configuration Examples

### Default (Memory Backend)

No variable is needed. The server uses the memory backend with at most 1000 entries. The TTL of each kind of data is set in code.

### Larger Memory Cache

```bash
export HASS_MCP_CACHE_MAX_SIZE=5000
```

### Redis Backend

```bash
# Install the optional package
uv sync --extra redis

# A local Redis server, for example with Docker
docker run -d -p 6379:6379 redis:latest

export HASS_MCP_CACHE_BACKEND=redis
export HASS_MCP_CACHE_REDIS_URL=redis://localhost:6379/1
```

Keys are stored under the prefix `hass-mcp:`, and clearing the cache deletes only those keys.

### File Backend

```bash
# Install the optional package
uv sync --extra file

export HASS_MCP_CACHE_BACKEND=file
export HASS_MCP_CACHE_DIR=/var/cache/hass-mcp
```

The server creates the directory with mode 700. If you create it yourself, keep it private to the user that runs the server.

### Cache Off

```bash
export HASS_MCP_CACHE_ENABLED=false
```

## Configuration File Examples

### JSON

`~/.hass-mcp/cache_config.json`:

```json
{
  "enabled": true,
  "backend": "memory",
  "max_size": 2000
}
```

### YAML

`~/.hass-mcp/cache_config.yaml` (needs the PyYAML package):

```yaml
enabled: true
backend: file
cache_dir: /var/cache/hass-mcp
```

### File in Another Place

```bash
export HASS_MCP_CACHE_CONFIG_FILE=/etc/hass-mcp/cache.json
```

### Change a Built-in TTL

The `endpoints` key wins over the TTL written in the code. The values are examples:

```json
{
  "endpoints": {
    "automations": 600,
    "entities.get_entity_state": { "ttl": 5 }
  }
}
```

The first line gives every cached function of `app/api/automations.py` 10 minutes; the second gives single entity states 5 seconds. A TTL of 0 turns caching off for that endpoint.

### Redis from a File

```json
{
  "backend": "redis",
  "redis_url": "redis://redis.example.com:6379/1"
}
```

## MCP Client Examples

### Claude Desktop

Cache variables go in the `env` block of the server entry, next to `HA_URL` and `HA_TOKEN`:

```json
{
  "mcpServers": {
    "hass-mcp": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/hass-mcp", "-m", "app"],
      "env": {
        "HA_URL": "http://homeassistant.local:8123",
        "HA_TOKEN": "YOUR_LONG_LIVED_TOKEN",
        "HASS_MCP_CACHE_MAX_SIZE": "2000"
      }
    }
  }
}
```

### Docker

The published images do not install the `redis` and `file` extras, so they run the memory backend. Pass cache variables like the others:

```bash
docker run -i --rm \
  -e HA_URL=http://homeassistant.local:8123 \
  -e HA_TOKEN=YOUR_LONG_LIVED_TOKEN \
  -e HASS_MCP_CACHE_MAX_SIZE=2000 \
  mmornati/hass-mcp:latest
```

Each `docker run` starts a new process with an empty cache. The Redis and file backends need an image that also installs the `redis` or `aiofiles` package; with the published image the server logs a warning and uses memory.

## Usage Examples

### Read the Statistics from an MCP Client

```
get_system_data(data_type="cache_statistics")
```

### Read the Statistics from Python

The Python examples below run inside the server process: in a test, or in a script that imports `app`.

```python
from app.api.system import get_cache_statistics

stats = await get_cache_statistics()
print(f"Cache enabled: {stats['cache_enabled']}")
print(f"Backend: {stats['backend']}")
print(f"Hit rate: {stats['statistics']['hit_rate']:.2%}")
print(f"Health: {stats['health']['status']}")
```

### List Functions with a Low Hit Rate

```python
from app.api.system import get_cache_statistics

stats = await get_cache_statistics()
for endpoint, endpoint_stats in stats["per_endpoint"].items():
    if endpoint_stats["hit_rate"] < 0.5:
        print(f"{endpoint}: {endpoint_stats['hit_rate']:.2%}")
```

### Compare Real Calls and Cache Reads

```python
from app.api.system import get_cache_statistics

stats = await get_cache_statistics()
perf = stats["statistics"]["performance"]
print(f"Average call to Home Assistant: {perf['avg_api_time_ms']} ms")
print(f"Average cache read: {perf['avg_cache_time_ms']} ms")
```

### Clear the Cache

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
await manager.clear()
```

### Invalidate One Kind of Data

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
result = await manager.invalidate("automations:*")
print(f"Invalidated {result['total_invalidated']} entries")
```

### Count Entries

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
keys = await manager.keys()
print(f"{len(keys)} entries")
```

### See Which Backend Is in Use

The `backend` field of the statistics is the backend in use: `memory` after a fallback. From Python:

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
await manager._get_backend()   # creates the backend if no call has done it yet
print(manager.backend_name())  # memory, redis or file
```

## Development Examples

### Clear the Cache Around Each Test

```python
import pytest_asyncio

from app.core.cache.manager import get_cache_manager


@pytest_asyncio.fixture(autouse=True)
async def clear_cache():
    manager = await get_cache_manager()
    await manager.clear()
    yield
    await manager.clear()
```

### Check the Cache by Hand

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()

await manager.set("test:key", "value", ttl=60)
print(await manager.get("test:key"))   # value

await manager.delete("test:key")
print(await manager.get("test:key"))   # None
```

### Inspect Keys

```python
from app.core.cache.manager import get_cache_manager

manager = await get_cache_manager()
print(await manager.keys("entities:*"))
```

## Additional Resources

- [Architecture Documentation](architecture.md)
- [Configuration Guide](configuration.md)
- [User Guide](user-guide.md)
- [Developer Guide](developer-guide.md)
- [Performance Guide](performance.md)
- [Troubleshooting Guide](troubleshooting.md)
- [FAQ](faq.md)

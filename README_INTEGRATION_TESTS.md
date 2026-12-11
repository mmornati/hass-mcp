# Integration Testing with Real Home Assistant

This document describes how to set up and run integration tests against a real Home Assistant instance.

## Overview

Integration tests validate that the hass-mcp server correctly communicates with a real Home Assistant API. Unlike unit tests that use mocks, these tests verify actual API behavior against your live Home Assistant instance.

## Quick Start

### Using Your Existing Home Assistant Instance (Recommended)

The easiest way to run integration tests is to use your existing Home Assistant instance:

```bash
# Set environment variables
export HA_URL="http://localhost:8123"  # Or your HA IP/hostname
export HA_TOKEN="your_long_lived_token"

# Run tests
uv run pytest tests/integration/ -v

# Or with markers
uv run pytest tests/integration/ -m integration -v
```

### Using a throwaway Home Assistant (what the CI does)

A fresh container needs no manual step: `scripts/ci/bootstrap_ha.py` answers the onboarding
through the API and returns a long-lived token.

```bash
docker compose -f docker-compose.test.yml up -d

export HA_URL="http://localhost:18123"
export HA_TOKEN="$(uv run python scripts/ci/bootstrap_ha.py --url "$HA_URL")"

uv run python scripts/live_read_check.py     # every read path, REST and WebSocket
uv run python scripts/ci/mcp_smoke.py        # the MCP protocol over stdio

# Writes: only against an instance started to be thrown away, on this machine.
export HA_LIVE_WRITES=throwaway
uv run python scripts/ci/live_write_check.py
uv run pytest tests/integration -m integration --no-cov -v

docker compose -f docker-compose.test.yml down -v
```

The same steps run in `.github/workflows/ha-live.yml`: on pull requests against the stable
release, every night against `stable`, `beta` and `dev`, and for each new Home Assistant
release reported by Angelia.

**Writes never run against a real instance.** The write checks and the write tests refuse to
start unless `HA_LIVE_WRITES=throwaway` *and* `HA_URL` points at this machine
(`scripts/ci/throwaway.py`). With your own Home Assistant in `HA_URL`, only reads run.

## Test Structure

Integration tests are located in `tests/integration/` and are marked with `@pytest.mark.integration`:

- `test_areas_real.py` - Tests areas API against real HA (reads anywhere, writes on a throwaway instance)
- More integration test files can be added for other APIs

## Running Tests

### All Integration Tests

```bash
uv run pytest tests/integration/ -v
```

### Specific Test Files

```bash
# Test areas API
uv run pytest tests/integration/test_areas_real.py -v

# Run only a specific test
uv run pytest tests/integration/test_areas_real.py::TestAreasAPIIntegration::test_get_areas_real -v
```

### With Coverage

```bash
uv run pytest tests/integration/ --cov=app --cov-report=html
```

## Test Markers

Integration tests use the `integration` marker:

```python
@pytest.mark.integration
class TestAreasAPIIntegration:
    """Test areas API with real Home Assistant instance."""

    @pytest.mark.asyncio
    async def test_get_areas_real(self):
        """Test getting areas from real HA instance."""
        areas = await get_areas()
        assert isinstance(areas, list)
```

## Configuration

Integration tests are configured in `tests/integration/conftest.py`:

- Skips tests if HA is not available
- Uses real environment variables (not mocks)
- Provides fixtures for HA client setup

## Best Practices

1. **Don't modify HA state**: Tests should be read-only or cleanup after themselves
2. **Handle missing HA gracefully**: Tests skip if HA is not available
3. **Use real data**: Tests should handle whatever data exists in your HA instance
4. **Test both success and error paths**: Verify error handling works correctly
5. **Mark as integration**: Always use `@pytest.mark.integration`

## Example Test

```python
@pytest.mark.integration
class TestAreasAPIIntegration:
    """Test areas API with real Home Assistant instance."""

    @pytest.fixture(autouse=True, scope="class")
    def check_ha_available(self):
        """Check if HA is available before running tests."""
        ha_url = os.environ.get("HA_URL")
        ha_token = os.environ.get("HA_TOKEN")

        if not ha_url or not ha_token:
            pytest.skip("HA_URL and HA_TOKEN must be set for integration tests")

    @pytest.mark.asyncio
    async def test_get_areas_real(self):
        """Test getting areas from real HA instance."""
        areas = await get_areas()

        assert isinstance(areas, list)
        if areas:
            assert "area_id" in areas[0]
            assert "name" in areas[0]
```

## Continuous Integration

Integration tests can be added to CI pipelines, but currently require manual HA setup:

**Note**: Automated HA onboarding in Docker is not fully supported due to Home Assistant's authentication requirements. Integration tests are best run locally against your existing HA instance or with a pre-provisioned Docker HA instance.

To run in CI, you would need to:
1. Set up CI environment variables:
   - `HA_URL`: Your Home Assistant URL
   - `HA_TOKEN`: Long-lived access token
2. Provide a pre-configured HA instance or snapshot
3. Or complete onboarding manually before CI runs

## Troubleshooting

### Tests Skip with "Home Assistant not available"

Set the `HA_URL` and `HA_TOKEN` environment variables:

```bash
export HA_URL="http://your-ha-ip:8123"
export HA_TOKEN="your_token_here"
```

### Connection Refused

Check that Home Assistant is running and accessible:

```bash
curl http://your-ha-ip:8123/api/
```

### Authentication Failures

Generate a new long-lived access token in Home Assistant:
1. Go to Profile → Long-lived access tokens
2. Create a new token
3. Use it in `HA_TOKEN` environment variable

### Tests Interfere with Each Other

Ensure tests are independent and don't modify persistent state:
- Use read-only operations where possible
- Clean up any created resources
- Use unique names for test data

## See Also

- `tests/integration/`: Integration test files
- `tests/integration/conftest.py`: Integration test configuration
- `docker-compose.test.yml`: Docker setup for testing
- `README.md`: General project documentation

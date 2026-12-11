<div align="center">

<img src="docs/assets/logo.svg" width="88" alt="">

# Hass-MCP

**Ask your home why, not only what.**

An MCP server that connects Claude, Cursor and any MCP client to Home Assistant:
52 tools to question, control, debug and configure your home,
and a read-only mode that cannot change anything.

[Website](https://mmornati.github.io/hass-mcp/) ·
[Get started](https://mmornati.github.io/hass-mcp/getting-started/) ·
[Tool reference](https://mmornati.github.io/hass-mcp/tools/) ·
[Read-only mode](https://mmornati.github.io/hass-mcp/read-only/)

[![Tests](https://github.com/mmornati/hass-mcp/actions/workflows/test.yml/badge.svg)](https://github.com/mmornati/hass-mcp/actions/workflows/test.yml)
[![Docker](https://img.shields.io/docker/pulls/mmornati/hass-mcp)](https://hub.docker.com/r/mmornati/hass-mcp)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

</div>

## What you can ask

| You ask | It uses |
|---------|---------|
| "Is anything wrong at home?" | `get_system_info`, `diagnose`, `get_system_data` |
| "Why did the heating start at 3 am?" | `get_traces`, `get_logbook` |
| "Compare this winter's consumption with last year's." | `get_history`, `get_metrics` |
| "Create an automation for the porch light." | `search_entities`, `validate_automation_config_tool`, `manage_item` |
| "Which Zigbee devices keep dropping off?" | `get_radio_info` |
| "Add a temperature card to the kitchen view." | `get_dashboard`, `manage_dashboard` |

It covers entities, automations and their traces, scripts, scenes, the registries (areas,
floors, labels, devices, zones), history over years, diagnostics, dashboards, add-ons,
updates, HACS, radios, helpers, calendars, to-do lists, cameras, backups and Assist
pipelines, over Home Assistant's REST and WebSocket APIs. The full list is in the
[tool reference](https://mmornati.github.io/hass-mcp/tools/).

## How a call travels

<img src="docs/assets/flows/request.svg" alt="Animated diagram: a tool call goes from the MCP client through the tools, the API layer and the request guards to Home Assistant, and comes back through redaction">

Every request is checked before it leaves, and credentials are removed from every answer.
[How it works](https://mmornati.github.io/hass-mcp/architecture/) goes through each scene.

## Quick start

Create a long-lived access token in your Home Assistant profile, then add the server to
your MCP client:

```json
{
  "mcpServers": {
    "hass-mcp": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "-e", "HA_URL", "-e", "HA_TOKEN",
               "-e", "HASS_MCP_READ_ONLY", "mmornati/hass-mcp:latest"],
      "env": {
        "HA_URL": "http://homeassistant.local:8123",
        "HA_TOKEN": "YOUR_LONG_LIVED_TOKEN",
        "HASS_MCP_READ_ONLY": "true"
      }
    }
  }
}
```

Without Docker, replace `command` and `args` with
`"command": "uvx", "args": ["--from", "git+https://github.com/mmornati/hass-mcp", "hass-mcp"]`.
The `hass-mcp` package on PyPI is the original project, not this fork.

This starts read-only: the write tools are hidden and every write is refused before it
leaves the server. Remove `HASS_MCP_READ_ONLY` when you want the assistant to act.

> The rest of this README is for developers and contributors. User documentation is on
> [the website](https://mmornati.github.io/hass-mcp). For AI coding agents, see [AGENTS.md](AGENTS.md).

## About This Fork

This project is a fork of [@voska/hass-mcp](https://github.com/voska/hass-mcp). The original repository was created by Matt Voska and provided the initial MCP server implementation for Home Assistant.

### Major Changes from Original

This fork includes significant improvements:

- **Modular Architecture**: Complete refactoring from monolithic files into a modular architecture with clear separation of concerns
- **Comprehensive Testing**: Unit and integration tests with >80% coverage
- **Enhanced Toolset**: 52 tools (consolidated from 92 specialized ones) across 20+ categories including entities, automations, devices, areas, scenes, scripts, integrations, helpers, calendars, notifications, webhooks, backups, blueprints, zones, tags, diagnostics, statistics, and more
- **CI/CD Pipeline**: Automated testing, validation, and deployment
- **Developer Tooling**: Pre-commit hooks, linting, type checking, and security scanning
- **Documentation**: Comprehensive documentation site built with MkDocs
- **Additional Features**: VectorDB for semantic entity search, blueprints, calendars, helpers, tags, webhooks, backups, cache backends (memory, Redis, file), and more

### Original Repository

- **Source**: [@voska/hass-mcp](https://github.com/voska/hass-mcp)
- **Author**: Matt Voska
- **License**: MIT License

## Project Overview

Hass-MCP provides a Model Context Protocol server that enables AI assistants to interact with Home Assistant instances. The project is organized into three main layers:

1. **Core Layer** (`app/core/`): Shared infrastructure (HTTP client, decorators, error handling, types, caching)
2. **API Layer** (`app/api/`): Business logic for interacting with Home Assistant (entities, automations, system, etc.)
3. **Tools Layer** (`app/tools/`): Thin MCP tool wrappers that register with the MCP server

## Read-Only Mode

To connect an assistant to a production Home Assistant without letting it change anything:

```bash
export HASS_MCP_READ_ONLY=true
```

Tools that write are hidden, and every write is refused before it leaves the server. See
[Read-Only Mode](docs/read-only.md).

## Long-Term Data

`get_history` reads the past values of an entity from the right source for the range: raw
history for the last days, then the recorder's long-term statistics, or VictoriaMetrics
when Home Assistant exports to it:

```bash
export VM_URL=http://homeassistant.local:8428
```

See [History & Long-Term Data](docs/history-metrics.md).

## Caching System

Hass-MCP keeps the answers to some reads for a fixed time, so that repeated questions do
not cause repeated requests: one minute for entity states and lists, thirty minutes for
automations, scripts and devices, an hour for areas, zones and the system configuration.
A tool that changes something clears the related entries. Logs, history, statistics and
other live data are never cached. If the cache fails, the call goes to Home Assistant.

<img src="docs/assets/flows/cache.svg" alt="Animated diagram: a first read misses the cache and asks Home Assistant, the answer is stored, the same read is then answered from the cache, and a service call clears the stored states">

It is on by default, in memory, and needs no setting:

```bash
export HASS_MCP_CACHE_ENABLED=true     # false turns the cache off
export HASS_MCP_CACHE_BACKEND=memory   # memory, redis or file
export HASS_MCP_CACHE_MAX_SIZE=1000    # entries, memory backend only
```

The Redis and file backends need an extra (`uv sync --extra redis` or `--extra file`).
Ask your assistant for the cache statistics, or call
`get_system_data(data_type="cache_statistics")`.

Documentation: [architecture](https://mmornati.github.io/hass-mcp/caching/architecture/) ·
[configuration](https://mmornati.github.io/hass-mcp/caching/configuration/) ·
[user guide](https://mmornati.github.io/hass-mcp/caching/user-guide/) ·
[developer guide](https://mmornati.github.io/hass-mcp/caching/developer-guide/) ·
[troubleshooting](https://mmornati.github.io/hass-mcp/caching/troubleshooting/)

## Development Setup

### Prerequisites

- Python 3.13+
- [uv](https://github.com/astral-sh/uv) package manager
- Git
- Home Assistant instance (for testing)

### Quick Start

1. **Clone the repository:**
   ```bash
   git clone https://github.com/mmornati/hass-mcp.git
   cd hass-mcp
   ```

2. **Install dependencies:**
   ```bash
   uv sync --extra dev
   ```

3. **Install pre-commit hooks:**
   ```bash
   uv run pre-commit install
   ```

   Or use the setup script:
   ```bash
   ./scripts/setup-dev.sh
   ```

   Or use Make:
   ```bash
   make setup
   ```

4. **Configure environment variables:**
   ```bash
   export HA_URL="http://localhost:8123"
   export HA_TOKEN="your_long_lived_token"

   # Optional: Configure SSL/TLS verification
   # For system CA certificates (default):
   export HA_SSL_VERIFY=true
   # For self-signed certificates:
   export HA_SSL_VERIFY=false
   # For custom CA certificate:
   export HA_SSL_VERIFY=/path/to/ca.pem
   ```

   See [docs/configuration.md](docs/configuration.md) for full SSL/TLS configuration options and security considerations.

## Development Tools

The project uses several tools to ensure code quality:

- **Ruff**: Fast Python linter and formatter
- **MyPy**: Static type checker
- **Bandit**: Security vulnerability scanner
- **Pytest**: Testing framework with coverage
- **Pre-commit**: Git hooks for quality checks

### Quick Commands

**Using Make (recommended):**
```bash
make setup          # Setup development environment
make test           # Run tests
make test-cov       # Run tests with coverage
make lint           # Check linting
make lint-fix       # Fix linting issues
make format         # Format code
make type-check     # Check types
make security       # Run security scan
make check          # Run all quality checks
make all            # Run all checks and tests
make clean          # Clean up generated files
```

See `make help` for all available commands.

**Manual commands:**
```bash
# Tests
uv run pytest tests/                    # Run all tests
uv run pytest tests/ --cov=app          # Run with coverage
uv run pytest tests/unit/               # Run unit tests
uv run pytest tests/integration/        # Run integration tests

# Code Quality
uv run ruff check app/ tests/           # Check linting
uv run ruff check app/ tests/ --fix     # Fix linting issues
uv run ruff format app/ tests/          # Format code
uv run mypy app/                        # Type checking
uv run bandit -r app/                   # Security scan
```

## Running Tests

### Test Structure

- **Unit tests** (`tests/unit/`): Test API modules in isolation
- **Integration tests** (`tests/integration/`): Test complete tool workflows

### Running Tests

```bash
# All tests
uv run pytest tests/

# With coverage report
uv run pytest tests/ --cov=app --cov-report=html

# Specific test file
uv run pytest tests/test_server.py

# Integration tests only
uv run pytest tests/integration/

# Unit tests only
uv run pytest tests/unit/

# Verbose output
uv run pytest tests/ -v
```

## Debugging with MCP Inspector

The [MCP Inspector](https://modelcontextprotocol.io/docs/tools/inspector) is an interactive developer tool for testing and debugging MCP servers.

### Installation

Runs directly through `npx` without requiring installation:

```bash
npx @modelcontextprotocol/inspector <command>
```

### Usage

**For locally developed servers:**
```bash
# Using uv
npx @modelcontextprotocol/inspector uv run -m app

# Or with environment variables
HA_URL=http://localhost:8123 HA_TOKEN=your_token \
  npx @modelcontextprotocol/inspector uv run -m app
```

**With Docker:**
```bash
npx @modelcontextprotocol/inspector docker run -i --rm \
  -e HA_URL=http://homeassistant.local:8123 \
  -e HA_TOKEN=your_token \
  mmornati/hass-mcp:latest
```

The Inspector provides:
- **Tools Tab**: Test all available tools with custom inputs
- **Prompts Tab**: Test guided conversation prompts
- **Resources Tab**: Inspect resource endpoints
- **Notifications Pane**: Monitor server logs and errors

## Project Structure

```
hass-mcp/
├── app/                      # Main application code
│   ├── __main__.py           # Entry point
│   ├── config.py             # Configuration management
│   ├── run.py                # Server runner
│   ├── server.py             # MCP server orchestration
│   ├── prompts.py            # Guided conversation prompts
│   │
│   ├── core/                 # Core infrastructure layer
│   │   ├── client.py         # HTTP client management
│   │   ├── decorators.py     # Async handlers, error decorators
│   │   ├── errors.py         # Error handling utilities
│   │   └── types.py          # Shared type definitions
│   │
│   ├── api/                  # API layer (business logic)
│   │   ├── base.py           # BaseAPI class for common patterns
│   │   ├── entities.py       # Entity management
│   │   ├── automations.py    # Automation CRUD & execution
│   │   ├── scripts.py        # Script management
│   │   ├── devices.py        # Device management
│   │   ├── areas.py          # Area management
│   │   ├── scenes.py         # Scene management
│   │   ├── integrations.py   # Integration management
│   │   ├── system.py         # System functions
│   │   ├── services.py       # Service calls
│   │   ├── templates.py      # Template testing
│   │   ├── logbook.py        # Logbook access
│   │   ├── statistics.py     # Statistics & analytics
│   │   ├── diagnostics.py    # Debugging tools
│   │   ├── blueprints.py     # Blueprint management
│   │   ├── zones.py          # Zone management
│   │   ├── events.py         # Event firing
│   │   ├── notifications.py   # Notification services
│   │   ├── calendars.py      # Calendar & event management
│   │   ├── helpers.py        # Input helpers
│   │   ├── tags.py           # RFID/NFC tag management
│   │   ├── webhooks.py       # Webhook management
│   │   └── backups.py        # Backup & restore
│   │
│   └── tools/                # MCP Tool layer (thin wrappers)
│       └── ...               # Tool modules mirroring API structure
│
├── tests/                    # Test suite
│   ├── conftest.py           # Pytest configuration & fixtures
│   ├── test_server.py        # Server tests
│   ├── unit/                 # Unit tests for API layer
│   └── integration/          # Integration tests
│
├── docs/                     # User documentation (MkDocs)
├── .github/workflows/         # GitHub Actions workflows
├── scripts/                  # Utility scripts
├── .pre-commit-config.yaml   # Pre-commit hooks configuration
├── mkdocs.yml                # MkDocs configuration
├── pyproject.toml             # Project configuration & dependencies
├── Makefile                  # Development convenience commands
└── Dockerfile                # Docker image definition
```

## Architecture Principles

1. **Separation of Concerns**:
   - **Core**: Infrastructure and shared utilities
   - **API**: Business logic for Home Assistant interactions
   - **Tools**: MCP tool registration (thin wrappers)

2. **Testability**:
   - Unit tests for each API module
   - Integration tests for tool functionality
   - Comprehensive test coverage (>80%)

3. **Extensibility**:
   - New features can be added by creating API modules and corresponding tools
   - Follows established patterns for consistency

4. **Maintainability**:
   - Modular structure makes it easy to locate and modify code
   - Clear naming conventions
   - Comprehensive documentation

## Adding New Features

When adding new features to Hass-MCP:

1. **Create API Module** (`app/api/{domain}.py`):
   - Inherit from `BaseAPI` for common patterns
   - Implement business logic
   - Add error handling
   - Add unit tests

2. **Create Tools Module** (`app/tools/{domain}.py`):
   - Create thin wrappers around API functions
   - Add MCP tool registration in `server.py`
   - Add integration tests

3. **Add Documentation**:
   - Add user documentation in `docs/{domain}.md`
   - Update `mkdocs.yml` navigation
   - Add examples and use cases

4. **Test with MCP Inspector**:
   ```bash
   npx @modelcontextprotocol/inspector uv run -m app
   ```
   - Verify tools appear correctly
   - Test tool parameters
   - Verify responses

## Development Guidelines

### Code Style

- Follow PEP 8 style guide (enforced by Ruff)
- Line length: 100 characters
- Use type hints for all function signatures
- Use async/await for asynchronous operations
- Document all public functions and classes

### Type Hints

All functions should have type hints:
```python
async def get_entity(entity_id: str, fields: list[str] | None = None) -> dict:
    """Get entity state with optional field filtering."""
    ...
```

### Architecture Patterns

When adding new features, follow these patterns:

1. **API Module** (`app/api/{domain}.py`):
   ```python
   from app.api.base import BaseAPI

   class DomainAPI(BaseAPI):
       async def get_domain_entities(self, ...):
           # Business logic here
   ```

2. **Tools Module** (`app/tools/{domain}.py`):
   ```python
   from app.api.domain import DomainAPI

   async def get_domain_tool(...):
       # Thin wrapper calling API
       return await DomainAPI().get_domain_entities(...)
   ```

3. **Server Registration** (`app/server.py`):
   ```python
   mcp.tool()(async_handler("get_domain")(tools.domain.get_domain_tool))
   ```

### Testing

- Write tests for all new features
- Maintain test coverage above 80%
- Use descriptive test names
- Test both success and error cases
- Mock external API calls in tests
- Add integration tests for new tools

### Commit Messages

Follow conventional commit format:
```
feat: Add new automation management tools
fix: Fix entity state retrieval error
docs: Update README with new features
test: Add tests for area management
refactor: Simplify error handling
```

### Pull Requests

Before creating a PR:

1. Ensure all tests pass: `uv run pytest tests/`
2. Run code quality checks: `uv run pre-commit run --all-files`
3. Update documentation if needed
4. Add tests for new features (unit + integration)
5. Ensure CI workflows pass
6. Test with MCP Inspector (if adding new tools)
7. Update `docs/` if adding user-facing features

## Continuous Integration

The project uses GitHub Actions for CI/CD validation:

### Workflows

1. **Test Workflow** (`.github/workflows/test.yml`)
   - Runs on: push, pull_request
   - Executes: Test suite with coverage
   - Uploads: Coverage reports as artifacts

2. **Validate Workflow** (`.github/workflows/validate.yml`)
   - Runs on: push, pull_request
   - Includes: Lint, type check, security scan, coverage, pre-commit hooks

3. **Release Workflow** (`.github/workflows/release.yml`)
   - Runs on: tag push
   - Builds and publishes Docker image and PyPI package

4. **Docker Workflow** (`.github/workflows/docker.yml`)
   - Builds Docker image for testing
   - Validates: Docker image can run successfully

5. **Documentation Deployment** (`.github/workflows/docs-deploy.yml`)
   - Runs on: push to main (docs changes)
   - Deploys: Documentation to GitHub Pages

All workflows must pass before merging pull requests.

## Troubleshooting

### Pre-commit Hooks Failing

```bash
# Update hooks to latest versions
uv run pre-commit autoupdate

# Run specific hook to see detailed error
uv run pre-commit run ruff --verbose
```

### Type Checking Errors

```bash
# See detailed MyPy errors
uv run mypy app/ --show-error-codes
```

### Test Failures

```bash
# Run with more verbose output
uv run pytest tests/ -vv

# Run with print statements visible
uv run pytest tests/ -s

# Run specific test
uv run pytest tests/test_server.py::TestMCPServer::test_tool_functions_exist
```

### MCP Inspector Connection Issues

```bash
# Verify environment variables are set
echo $HA_URL
echo $HA_TOKEN

# Test server directly
uv run python -m app

# Check server logs in Inspector's Notifications pane
```

### Import Errors After Refactoring

- Ensure you're importing from new modules (`app.api.*`, `app.tools.*`)
- Legacy `app.hass` module has been removed
- Check `app/server.py` for correct import paths

## License

[MIT License](LICENSE)

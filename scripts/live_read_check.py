#!/usr/bin/env python
"""Exercise every read path against a real Home Assistant, without writing anything.

Read-only mode is forced on before the application is imported, so a mistake in this
script or in the code cannot change the instance: any write is refused before it is sent.

Usage:
    HA_URL=http://homeassistant.local:8123 HA_TOKEN=... uv run python scripts/live_read_check.py
    # optional: VM_URL=http://homeassistant.local:8428

Exit code 0 when every check passes.
"""

import asyncio
import json
import logging
import os
import sys

os.environ["HASS_MCP_READ_ONLY"] = "true"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

logging.disable(logging.CRITICAL)

from app import config  # noqa: E402
from app.api import (  # noqa: E402
    areas,
    assist,
    backups,
    blueprints,
    dashboards,
    devices,
    energy,
    entity_registry,
    floors,
    history,
    labels,
    metrics,
    radios,
    repairs,
    supervisor,
    system,
    tags,
    traces,
    updates,
    zones,
)
from app.api import logger as log_levels  # noqa: E402
from app.api.entities import get_entities, get_entity_state  # noqa: E402
from app.api.templates import test_template  # noqa: E402
from app.core.homegraph import get_home_graph  # noqa: E402
from app.core.readonly import ReadOnlyError  # noqa: E402
from app.core.redact import is_secret_key, redact  # noqa: E402
from app.core.vectordb.search import search_home  # noqa: E402
from app.core.websocket import cleanup_websocket, ws_command  # noqa: E402
from app.tools import home as home_tools  # noqa: E402
from app.tools.history import get_history  # noqa: E402


def describe(value: object) -> str:
    """Summarise a result without printing its content."""
    if isinstance(value, list):
        return f"{len(value)} items"
    if isinstance(value, dict):
        return f"keys: {', '.join(list(value)[:6])}"
    return type(value).__name__


def failed(value: object) -> str | None:
    """Return the error carried by a result, if any."""
    if isinstance(value, dict) and "error" in value:
        return str(value["error"])
    if isinstance(value, list) and value and isinstance(value[0], dict) and "error" in value[0]:
        return str(value[0]["error"])
    return None


async def main() -> int:  # noqa: PLR0915, PLR0912
    if not config.READ_ONLY:
        print("Read-only mode is not on; refusing to run.")
        return 2

    results: list[tuple[str, bool, str]] = []

    async def check(name: str, call, unset: str | None = None) -> object:
        """Record one read. `unset` is the answer of an instance where the thing was never
        set up, such as a fresh one: the read worked, there is simply nothing to return."""
        try:
            value = await call
            error = failed(value)
            if error and unset and unset.lower() in error.lower():
                results.append((name, True, f"not set up on this instance ({error})"))
                return None
            results.append((name, error is None, error or describe(value)))
            return None if error else value
        except Exception as e:
            results.append((name, False, f"{type(e).__name__}: {e}"))
            return None

    # The guard itself: a write must be refused before anything is sent.
    try:
        await ws_command("config/area_registry/create", name="hass-mcp live check")
        results.append(("read-only guard refuses a write", False, "the write was sent"))
    except ReadOnlyError:
        results.append(("read-only guard refuses a write", True, "refused"))

    # Secret controls. Only counts are printed, never a value.
    traversal = await get_entity_state("x/../../config")
    refused = isinstance(traversal, dict) and "Refused" in str(traversal.get("error", ""))
    results.append(("crafted entity ID is refused", refused, "refused" if refused else "sent"))

    raw_states = await get_entities(lean=False, limit=0)
    secrets_found = {
        str(value)
        for state in raw_states
        for key, value in (state.get("attributes") or {}).items()
        if is_secret_key(key) and isinstance(value, str) and len(value) >= 16
    }
    leaked = [value for value in secrets_found if value in json.dumps(redact(raw_states))]
    results.append(
        (
            "entity credentials are redacted",
            not leaked,
            f"{len(secrets_found)} credentials in raw states, {len(leaked)} after redaction",
        )
    )

    named = await test_template(
        "{{ states.camera | map(attribute='attributes.access_token') | list }}"
    )
    results.append(
        ("template naming a credential is refused", "error" in named, str(named.get("error"))[:40])
    )
    # Dump, through a template, the attributes of the domains whose entities carry a
    # credential. Each rendering must succeed (an error would make this check pass for
    # the wrong reason) and none may carry one of the credentials found above. A value is
    # looked for whole and by its first 24 characters, in case it was only cut.
    secret_domains = sorted(
        {
            state["entity_id"].split(".")[0]
            for state in raw_states
            for key, value in (state.get("attributes") or {}).items()
            if is_secret_key(key) and isinstance(value, str) and len(value) >= 16
        }
    )
    rendered, errors, leaked = 0, [], []
    for name in secret_domains:
        dump = await test_template(f"{{{{ states.{name} | map(attribute='attributes') | list }}}}")
        if "result" not in dump:
            errors.append(f"{name}: {str(dump.get('error'))[:50]}")
            continue
        rendered += len(str(dump["result"]))
        dumped = json.dumps(redact(dump))
        leaked += [value for value in secrets_found if value[:24] in dumped]
    results.append(
        (
            "template dump carries no credential",
            not errors and not leaked and (rendered > 0 or not secret_domains),
            "; ".join(errors)
            or f"{len(secret_domains)} domains, {rendered} characters, {len(leaked)} credentials",
        )
    )
    # A failing conversion makes Home Assistant quote the value in its error.
    quoted = []
    for name in secret_domains:
        failing = await test_template(
            f"{{{{ (states.{name} | list)[0].attributes.values() | list | first | float }}}}"
        )
        quoted += [value for value in secrets_found if value[:24] in json.dumps(redact(failing))]
    results.append(
        (
            "template error quotes no credential",
            not quoted,
            f"{len(secret_domains)} domains, {len(quoted)} credentials in errors",
        )
    )
    count = await test_template("{{ states | count }}")
    results.append(
        (
            "ordinary template",
            str(count.get("result", "")).strip().isdigit(),
            f"result: {str(count.get('result', count))[:40]}",
        )
    )
    invalid = await test_template("{{ states | no_such_filter }}")
    results.append(("invalid template reports the reason", "error" in invalid, str(invalid)[:60]))

    await check("states", get_entities(lean=True, limit=0))
    area_list = await check("areas", areas.get_areas())
    await check("floors", floors.get_floors())
    await check("labels", labels.get_labels())
    await check("zones", zones.list_zones())

    # The home graph and the search built on it (registries joined, no vector index needed).
    async def home_graph_and_search() -> dict:
        graph = await get_home_graph(refresh=True)
        inherited = sum(1 for e in graph.entities.values() if e.area_id and e.device_id)
        populated = next((a for a in graph.areas if graph.in_area(a)), None)
        if populated is None:
            return {"entities": len(graph.entities), "areas": 0}
        name = graph.areas[populated].get("name") or populated
        answer = await search_home(name, mode="hybrid", limit=5)
        if not answer.get("results"):
            return {"error": f"searching the area name '{name}' found nothing"}
        structure = await home_tools.get_home_structure(area=name)
        if "error" in structure:
            return structure
        return {
            "entities": len(graph.entities),
            "areas": len(graph.areas),
            "area_from_device": inherited,
            "search_engine": answer["engine"],
            "vector_index": answer["vector_index"].get("state")
            or answer["vector_index"].get("reason"),
        }

    await check("home graph and search", home_graph_and_search())
    await check("tags", tags.list_tags())
    await check("blueprints", blueprints.list_blueprints())
    device_list = await check("devices", devices.get_devices())
    await check("device statistics", devices.get_device_statistics())
    registry = await check("entity registry", entity_registry.list_entity_registry())
    await check("area summary", areas.get_area_summary())
    await check("system health", system.get_system_health())
    await check("statistic ids", history.list_statistic_ids())

    for area in (area_list or [])[:3]:
        area_id = area["area_id"]
        await check(f"entities in area {area_id}", areas.get_area_entities(area_id))
    if device_list:
        await check("device details", devices.get_device_details(device_list[0]["id"]))

    entity_ids = [e.get("entity_id", "") for e in registry or [] if not e.get("disabled_by")]
    sensor = next((e for e in entity_ids if e.startswith("sensor.") and "temperature" in e), None)
    sensor = sensor or next((e for e in entity_ids if e.startswith("sensor.")), None)
    automations = [e for e in entity_ids if e.startswith("automation.")]
    if sensor:
        await check("entity registry entry", entity_registry.get_entity_registry_entry(sensor))
        await check("history 24h", get_history(sensor, "24h"))
        await check("statistics 30d", get_history(sensor, "30d", source="statistics"))
        if metrics.is_configured():
            await check("metrics 1y", get_history(sensor, "1y", source="metrics"))
            await check("metrics search", metrics.search_series(sensor.split(".")[1]))
            await check("metrics instant", metrics.query_instant("count(up) or vector(1)"))
    # Find an automation that has run recently, to read one trace in full.
    for automation in automations[:15]:
        runs = await traces.list_traces(automation)
        if runs.get("runs"):
            results.append(("automation traces", True, f"{runs['count']} runs"))
            run_id = runs["runs"][0]["run_id"]
            await check("automation trace detail", traces.get_trace(automation, run_id))
            break
    else:
        if automations:
            await check("automation traces", traces.list_traces(automations[0]))

    # Dashboards, backups, updates, repairs, logs, energy.
    await check("dashboards", dashboards.list_dashboards())
    await check("default dashboard", dashboards.get_dashboard_config(), unset="No config found")
    await check("dashboard resources", dashboards.list_resources())
    await check("backups", backups.list_backups())
    await check("updates", updates.list_updates())
    await check("repairs", repairs.list_repairs())
    await check("system log", repairs.get_system_log(limit=5))
    await check("error log", system.get_hass_error_log(lines=5))
    await check("energy preferences", energy.get_energy_preferences(), unset="No prefs")

    await check("assist pipelines", assist.list_pipelines())
    await check("themes", log_levels.get_themes())
    await check("log levels", log_levels.get_log_levels())
    await check("radio networks", radios.get_radio_info())

    # The Supervisor only exists on Home Assistant OS and Supervised installations.
    addons = await supervisor.list_addons()
    if addons and "error" in addons[0]:
        results.append(("supervisor", True, f"skipped: {addons[0]['error'][:60]}"))
    else:
        results.append(("add-ons", True, describe(addons)))
        await check("host information", supervisor.get_supervisor_info("host"))
        started = next((a["slug"] for a in addons if a.get("state") == "started"), None)
        if started:
            await check("add-on details", supervisor.get_addon_info(started))
            await check("add-on logs", supervisor.get_addon_logs(started, 5))
            await check(
                "add-on log search",
                supervisor.get_addon_logs(started, 5, search="error|info", start_time="1d"),
            )

    await cleanup_websocket()

    width = max(len(name) for name, _, _ in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name.ljust(width)}  {detail[:110]}")
    failures = sum(1 for _, ok, _ in results if not ok)
    print(f"\n{len(results) - failures} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

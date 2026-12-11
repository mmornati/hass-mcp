#!/usr/bin/env python
"""Exercise the write paths against a throwaway Home Assistant, and clean up after.

Never for a real instance: the script refuses to start unless HA_LIVE_WRITES=throwaway
and HA_URL points at this machine (see scripts/ci/throwaway.py). Everything it creates
carries a random suffix and is deleted at the end, whatever happened in between.

Usage:
    HA_LIVE_WRITES=throwaway HA_URL=http://127.0.0.1:8123 HA_TOKEN=... \
        uv run python scripts/ci/live_write_check.py
"""

import asyncio
import logging
import os
import secrets
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
sys.path.insert(0, os.path.dirname(__file__))

from throwaway import writes_allowed  # noqa: E402

refusal = writes_allowed()
if refusal:
    sys.exit(f"Refusing to write: {refusal}.")
os.environ["HASS_MCP_READ_ONLY"] = "false"

logging.disable(logging.CRITICAL)

from app.api import areas, helpers, labels  # noqa: E402
from app.api.entities import get_entity_state  # noqa: E402
from app.api.services import call_service  # noqa: E402
from app.api.templates import test_template  # noqa: E402
from app.core.websocket import cleanup_websocket  # noqa: E402

SUFFIX = secrets.token_hex(3)


async def main() -> int:  # noqa: PLR0915
    results: list[tuple[str, bool, str]] = []
    cleanup: list = []

    def record(name: str, ok: bool, detail: object = "") -> bool:
        results.append((name, bool(ok), str(detail)[:110]))
        return bool(ok)

    async def step(name: str, call, accept=lambda _value: True) -> object:
        """Run one write; an 'error' key or a refused condition is a failure."""
        try:
            value = await call
        except Exception as e:
            record(name, False, f"{type(e).__name__}: {e}")
            return None
        error = value.get("error") if isinstance(value, dict) else None
        if error or not accept(value):
            record(name, False, error or value)
            return None
        record(name, True, "ok")
        return value

    try:
        # Registries, over the WebSocket API.
        area = await step("create area", areas.create_area(f"CI area {SUFFIX}"))
        if area:
            area_id = area["area_id"]
            cleanup.append(("delete area", lambda: areas.delete_area(area_id)))
            await step(
                "update area",
                areas.update_area(area_id, name=f"CI area {SUFFIX} renamed", icon="mdi:test-tube"),
                lambda v: v.get("icon") == "mdi:test-tube",
            )
            listed = await areas.get_areas()
            record("area is listed", any(a["area_id"] == area_id for a in listed), "listed")

        label = await step("create label", labels.create_label(f"ci-{SUFFIX}", color="red"))
        if label:
            label_id = label["label_id"]
            cleanup.append(("delete label", lambda: labels.delete_label(label_id)))
            await step(
                "update label",
                labels.update_label(label_id, {"description": "created by the CI"}),
                lambda v: v.get("description") == "created by the CI",
            )

        # A helper created from the storage collection, then driven by a service call.
        helper = await step(
            "create helper", helpers.create_helper("input_boolean", {"name": f"CI flag {SUFFIX}"})
        )
        if helper:
            entity_id = f"input_boolean.ci_flag_{SUFFIX}"
            cleanup.append(("delete helper", lambda: helpers.delete_helper(entity_id)))
            await step(
                "call service", call_service("input_boolean", "turn_on", {"entity_id": entity_id})
            )
            state = await get_entity_state(entity_id, lean=True)
            record("service changed the state", state.get("state") == "on", state.get("state"))
            await step("set helper value", helpers.update_helper(entity_id, False))
            state = await get_entity_state(entity_id, lean=True)
            record("helper value was set", state.get("state") == "off", state.get("state"))

        # A template is rendered by the server: no state changes, but it is a POST.
        rendered = await step("render template", test_template("{{ 6 * 7 }}"))
        if rendered is not None:
            record("template result", "42" in str(rendered), rendered)
    finally:
        for name, undo in reversed(cleanup):
            await step(name, undo())
        await cleanup_websocket()

    width = max(len(name) for name, _, _ in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name.ljust(width)}  {detail}")
    failures = sum(1 for _, ok, _ in results if not ok)
    print(f"\n{len(results) - failures} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

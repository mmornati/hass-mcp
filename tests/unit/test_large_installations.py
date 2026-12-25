"""Installations with more than 100 automations, some of them outside automations.yaml."""

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.api import helpers, scripts
from app.api.automations import get_automation_config, get_automations
from app.api.diagnostics import analyze_automation_conflicts
from app.api.entities import summarize_domain
from app.core.websocket import HassWebSocketError


def _response(status, payload):
    return httpx.Response(status, json=payload, request=httpx.Request("GET", "http://ha"))


@pytest.fixture
def client():
    states = [
        {"entity_id": f"{domain}.item_{i}", "state": "on", "attributes": {"friendly_name": "Item"}}
        for domain in ("automation", "script", "input_boolean")
        for i in range(234)
    ]
    client = MagicMock()
    client.get = AsyncMock(return_value=_response(200, states))
    with (
        patch("app.api.entities.get_client", AsyncMock(return_value=client)),
        patch("app.core.decorators.HA_TOKEN", "test_token"),
    ):
        yield client


@pytest.mark.asyncio
async def test_lists_are_not_truncated(client):
    assert len(await get_automations()) == 234
    assert len(await scripts.get_scripts()) == 234
    assert len(await helpers.list_helpers("input_boolean")) == 234
    assert (await summarize_domain("automation"))["total_count"] == 234


@pytest.mark.asyncio
@pytest.mark.parametrize("item_id", ["in_package", "automation.in_package"])
async def test_config_of_an_automation_outside_automations_yaml(item_id):
    client = MagicMock()
    client.get = AsyncMock(return_value=_response(404, {"message": "Resource not found"}))
    ws = AsyncMock(return_value={"config": {"alias": "Package"}})
    with (
        patch("app.api.automations.get_client", AsyncMock(return_value=client)),
        patch("app.api.automations.ws_command", ws),
        patch("app.core.decorators.HA_TOKEN", "test_token"),
    ):
        assert await get_automation_config(item_id) == {"alias": "Package"}
        ws.assert_awaited_once_with("automation/config", entity_id="automation.in_package")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answer", [{"return_value": {"config": None}}, {"side_effect": HassWebSocketError("no")}]
)
async def test_config_not_found_anywhere(answer):
    client = MagicMock()
    client.get = AsyncMock(return_value=_response(404, {}))
    with (
        patch("app.api.automations.get_client", AsyncMock(return_value=client)),
        patch("app.api.automations.ws_command", AsyncMock(**answer)),
        patch("app.core.decorators.HA_TOKEN", "test_token"),
    ):
        assert "404" in (await get_automation_config("missing"))["error"]


@pytest.mark.asyncio
async def test_conflicts_with_the_current_syntax():
    target = {"entity_id": ["light.salon"]}
    configs = {
        "on": {"actions": [{"action": "light.turn_on", "target": target}]},
        "off": {"actions": {"action": "light.turn_off", "target": target}},
        "blink": {
            "actions": [
                {"action": "light.turn_on", "target": {"entity_id": "light.cave"}},
                {"action": "light.turn_off", "target": {"entity_id": "light.cave"}},
            ]
        },
        "unreadable": {"error": "404"},
    }
    with (
        patch("app.core.decorators.HA_TOKEN", "test_token"),
        patch(
            "app.api.diagnostics.get_automations",
            AsyncMock(return_value=[{"entity_id": f"automation.{name}"} for name in configs]),
        ),
        patch("app.api.diagnostics.get_automation_config", AsyncMock(side_effect=configs.get)),
    ):
        result = await analyze_automation_conflicts()
    assert [c["entity_id"] for c in result["conflicts"]] == ["light.salon"]
    assert result["conflicts"][0]["automations"] == ["automation.on", "automation.off"]
    assert (result["total_automations"], result["analyzed_automations"]) == (4, 3)
    assert "1 automations were not analyzed" in result["warnings"][0]

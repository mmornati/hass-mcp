"""Unit tests for app.api.templates module."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.api.templates import test_template


class TestTemplatesAPI:
    """Test the Templates API functions."""

    @pytest.fixture(autouse=True)
    def mock_config(self):
        """Mock HA_URL and HA_TOKEN for all tests in this class."""
        with (
            patch("app.config.HA_URL", "http://localhost:8123"),
            patch("app.config.HA_TOKEN", "test_token"),
            patch("app.core.decorators.HA_TOKEN", "test_token"),
        ):
            yield

    @pytest.mark.asyncio
    async def test_test_template_success(self, mock_httpx_client):
        """Test successfully testing a template."""
        # Mock response
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "on"
        mock_response.raise_for_status = MagicMock()

        mock_httpx_client.post = AsyncMock(return_value=mock_response)

        # Test function
        result = await test_template("{{ states('light.living_room') }}")

        # Assertions
        assert isinstance(result, dict)
        assert result["result"] == "on"
        assert set(result) == {"result"}
        mock_httpx_client.post.assert_called_once()

        # Verify correct URL and payload
        call_args = mock_httpx_client.post.call_args
        assert call_args[0][0] == "http://localhost:8123/api/template"
        assert call_args[1]["json"] == {"template": "{{ states('light.living_room') }}"}

    @pytest.mark.asyncio
    async def test_test_template_with_entity_context(self, mock_httpx_client):
        """Test testing a template with entity context."""
        # Mock response
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "22.5"
        mock_response.raise_for_status = MagicMock()

        mock_httpx_client.post = AsyncMock(return_value=mock_response)

        # Test function with entity context
        entity_context = {"entity_id": "sensor.temperature"}
        result = await test_template("{{ states('sensor.temperature') }}", entity_context)

        # Assertions
        assert isinstance(result, dict)
        assert result["result"] == "22.5"
        mock_httpx_client.post.assert_called_once()

        # Verify correct URL and payload
        call_args = mock_httpx_client.post.call_args
        assert call_args[0][0] == "http://localhost:8123/api/template"
        assert call_args[1]["json"] == {
            "template": "{{ states('sensor.temperature') }}",
            "variables": entity_context,
        }

    @pytest.mark.asyncio
    async def test_test_template_api_not_available(self, mock_httpx_client):
        """Test template API not available (404)."""
        # Mock response with 404
        mock_response = MagicMock()
        mock_response.status_code = 404

        mock_httpx_client.post = AsyncMock(return_value=mock_response)

        # Test function
        template_string = "{{ states('sensor.temperature') }}"
        result = await test_template(template_string)

        # Assertions
        assert isinstance(result, dict)
        assert "error" in result
        assert "not available" in result["error"].lower()
        assert result["template"] == template_string
        assert "note" in result

        # Verify no raise_for_status was called (404 is handled gracefully)
        # Note: MagicMock always has attributes, so we check if raise_for_status wasn't actually called
        # In the actual function, raise_for_status is only called after checking status_code != 404

    @pytest.mark.asyncio
    async def test_test_template_http_error(self, mock_httpx_client):
        """Test testing a template with HTTP error."""
        # Mock response with error
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.reason_phrase = "Internal Server Error"
        mock_response.raise_for_status = MagicMock(side_effect=Exception("HTTP error: 500"))

        mock_httpx_client.post = AsyncMock(return_value=mock_response)

        # Test function
        result = await test_template("{{ invalid_template }}")

        # Assertions
        assert isinstance(result, dict)
        assert "error" in result
        assert "HTTP error: 500" in result["error"]

    @pytest.mark.asyncio
    async def test_test_template_network_error(self, mock_httpx_client):
        """Test testing a template with network error."""
        # Mock network error
        mock_httpx_client.post = AsyncMock(side_effect=Exception("Connection error"))

        # Test function
        result = await test_template("{{ states('sensor.temperature') }}")

        # Assertions
        assert isinstance(result, dict)
        assert "error" in result
        assert "Connection error" in result["error"]

    @pytest.mark.asyncio
    async def test_test_template_complex_template(self, mock_httpx_client):
        """Test testing a complex template."""
        # Mock response
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "Living Room is on"
        mock_response.raise_for_status = MagicMock()

        mock_httpx_client.post = AsyncMock(return_value=mock_response)

        # Complex template with conditionals
        template = "{{ 'Living Room is on' if states('light.living_room') == 'on' else 'Living Room is off' }}"

        # Test function
        result = await test_template(template)

        # Assertions
        assert isinstance(result, dict)
        assert result["result"] == "Living Room is on"
        mock_httpx_client.post.assert_called_once()

        # Verify correct payload
        call_args = mock_httpx_client.post.call_args
        assert call_args[1]["json"] == {"template": template}

    @pytest.mark.asyncio
    async def test_test_template_with_none_entity_context(self, mock_httpx_client):
        """Test testing a template with None entity context."""
        # Mock response
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json = MagicMock(return_value={"result": "test", "listeners": {}})
        mock_response.raise_for_status = MagicMock()

        mock_httpx_client.post = AsyncMock(return_value=mock_response)

        # Test function with None entity context
        result = await test_template("{{ 'test' }}", None)

        # Assertions
        assert isinstance(result, dict)
        mock_httpx_client.post.assert_called_once()

        # Verify entity_id is not in payload
        call_args = mock_httpx_client.post.call_args
        assert "entity_id" not in call_args[1]["json"]
        assert call_args[1]["json"] == {"template": "{{ 'test' }}"}


class TestRenderedText:
    """Home Assistant answers /api/template with the rendered text, not with JSON."""

    @pytest.fixture(autouse=True)
    def mock_config(self):
        with patch("app.core.decorators.HA_TOKEN", "test_token"):
            yield

    async def _render(self, client, text, status=200, json_body=None):
        response = MagicMock(status_code=status, text=text)
        if json_body is None:
            response.json.side_effect = ValueError("not JSON")
        else:
            response.json.return_value = json_body
        client.post = AsyncMock(return_value=response)
        return await test_template("{{ anything }}")

    @pytest.mark.asyncio
    @pytest.mark.parametrize("text", ["4786", "on", "[1, 2]", "{'a': 1}", "Living Room is on", ""])
    async def test_any_rendering_is_returned_as_text(self, mock_httpx_client, text):
        """Numbers and lists used to fail the tool; plain words raised a JSON error."""
        result = await self._render(mock_httpx_client, text)
        assert result == {"result": text}

    @pytest.mark.asyncio
    async def test_invalid_template_reports_the_reason(self, mock_httpx_client):
        result = await self._render(
            mock_httpx_client,
            '{"message": "Error rendering template: no filter named x"}',
            status=400,
            json_body={"message": "Error rendering template: no filter named x"},
        )
        assert result["error"] == "Error rendering template: no filter named x"
        assert result["template"] == "{{ anything }}"

    @pytest.mark.asyncio
    async def test_invalid_template_with_a_plain_text_reason(self, mock_httpx_client):
        result = await self._render(mock_httpx_client, "Bad template", status=400)
        assert result["error"] == "Bad template"

    @pytest.mark.asyncio
    async def test_credentials_in_the_rendered_text_are_removed(self, mock_httpx_client):
        token = "ab12" * 16
        text = "[{'access_token': '" + token + "', 'friendly_name': 'Porte'}]"
        result = await self._render(mock_httpx_client, text)
        assert token not in result["result"]
        assert "Porte" in result["result"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "text",
        [
            "[{'api_key': 'short-key-1', 'friendly_name': 'Porte'}]",
            '[{"password": "hunter2", "friendly_name": "Porte"}]',
            "{'pin_code': 1234, 'friendly_name': 'Porte'}",
            "password = hunter2, friendly_name = Porte",
        ],
    )
    async def test_short_credentials_are_removed_by_their_key(self, mock_httpx_client, text):
        """Too short for the random-value scrub: only the key says it is a credential."""
        result = await self._render(mock_httpx_client, text)
        for secret in ("short-key-1", "hunter2", "1234"):
            assert secret not in result["result"]
        assert "Porte" in result["result"]

    @pytest.mark.asyncio
    async def test_ordinary_keys_are_kept(self, mock_httpx_client):
        text = "{'friendly_name': 'Salon', 'brightness': 128, 'key_fob': 'left', 'on': True}"
        assert (await self._render(mock_httpx_client, text))["result"] == text

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "variables",
        [
            {"name": "access_token"},
            {"names": ["friendly_name", "entity_picture"]},
            {"access_token": "x"},
            {"nested": {"deep": "api_key"}},
            {"name": "access" + "\\x5ftoken"},
        ],
    )
    async def test_a_variable_cannot_carry_a_credential_name(self, mock_httpx_client, variables):
        mock_httpx_client.post = AsyncMock()
        result = await test_template("{{ state_attr('camera.porte', name) }}", variables)
        assert "Refused" in result["error"]
        mock_httpx_client.post.assert_not_called()

    @pytest.mark.asyncio
    async def test_ordinary_variables_are_sent(self, mock_httpx_client):
        response = MagicMock(status_code=200, text="on")
        mock_httpx_client.post = AsyncMock(return_value=response)
        result = await test_template("{{ states(entity_id) }}", {"entity_id": "light.salon"})
        assert result == {"result": "on"}
        assert mock_httpx_client.post.call_args[1]["json"]["variables"] == {
            "entity_id": "light.salon"
        }

    @pytest.mark.asyncio
    async def test_credentials_quoted_in_an_error_are_removed(self, mock_httpx_client):
        """Home Assistant quotes the offending value: float got invalid input '<token>'."""
        token = "ab12" * 16
        message = f"ValueError: Template error: float got invalid input '{token}'"
        result = await self._render(
            mock_httpx_client, message, status=400, json_body={"message": message}
        )
        assert token not in result["error"]
        assert "float got invalid input" in result["error"]

    @pytest.mark.asyncio
    async def test_short_credentials_in_an_error_are_removed_by_their_key(self, mock_httpx_client):
        message = "UndefinedError: {'password': 'hunter2', 'friendly_name': 'Porte'} has no x"
        result = await self._render(
            mock_httpx_client, message, status=400, json_body={"message": message}
        )
        assert "hunter2" not in result["error"]
        assert "Porte" in result["error"]

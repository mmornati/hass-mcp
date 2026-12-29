"""Unit tests for output redaction."""

import logging
import time
from unittest.mock import patch

import pytest

from app.core.decorators import async_handler
from app.core.redact import (
    REDACTED,
    RedactingFilter,
    is_secret_key,
    redact,
    redact_text,
)

TOKEN = "eyJhbGciOiJIUzI1NiJ9.eyJpc3MiOiJhYmMifQ.c2lnbmF0dXJlMTIz"


class TestKeys:
    @pytest.mark.parametrize(
        "key",
        [
            "password",
            "wifi_password",
            "access_token",
            "refresh_token",
            "apiKey",
            "api_key",
            "client_secret",
            "network_key",
            "s2_authenticated_key",
            "private-key",
            "webhook_id",
            "pin",
            "Authorization",
            "stream_source",
            "local_key",
        ],
    )
    def test_credential_keys(self, key):
        assert is_secret_key(key)

    @pytest.mark.parametrize(
        "key",
        [
            "key",
            "translation_key",
            "entity_id",
            "friendly_name",
            "tokens_used",
            "max_tokens",
            "state",
            "code_format",
            "device_class",
            "keypad",
            "spinning",
            "monkey",
        ],
    )
    def test_ordinary_keys(self, key):
        assert not is_secret_key(key)

    def test_allow_list(self):
        with patch.dict("os.environ", {"HASS_MCP_REDACT_ALLOW": "webhook_id, pin"}):
            assert not is_secret_key("webhook_id")
            assert is_secret_key("password")


class TestStructures:
    def test_entity_attributes(self):
        entity = {
            "entity_id": "camera.porte",
            "state": "idle",
            "attributes": {
                "access_token": "a" * 64,
                "entity_picture": "/api/camera_proxy/camera.porte?token=" + "a" * 64,
                "friendly_name": "Porte",
                "supported_features": 2,
            },
        }
        result = redact(entity)
        assert result["attributes"]["access_token"] == REDACTED
        assert result["attributes"]["entity_picture"] == (
            f"/api/camera_proxy/camera.porte?token={REDACTED}"
        )
        assert result["attributes"]["friendly_name"] == "Porte"
        assert result["attributes"]["supported_features"] == 2
        # The input may be shared with a cache: it must be left as it was.
        assert entity["attributes"]["access_token"] == "a" * 64

    def test_automation_config(self):
        config = {
            "trigger": [{"platform": "webhook", "webhook_id": "front-door-9f3a"}],
            "action": [
                {"service": "alarm_control_panel.alarm_disarm", "data": {"code": "1234"}},
                {
                    "service": "rest_command.push",
                    "data": {
                        "url": "https://user:hunter2@api.example.com/v1?api_key=ABCDEF123456&x=1",
                        "headers": {"Authorization": "Bearer abcdef0123456789"},
                    },
                },
            ],
        }
        result = redact(config)
        assert result["trigger"][0]["webhook_id"] == REDACTED
        assert result["action"][0]["data"]["code"] == REDACTED
        url = result["action"][1]["data"]["url"]
        assert "hunter2" not in url
        assert "ABCDEF123456" not in url
        assert url.endswith("&x=1")
        assert result["action"][1]["data"]["headers"]["Authorization"] == REDACTED

    def test_everything_under_a_credential_key_is_hidden(self):
        result = redact({"credentials": {"user": "me", "items": ["a", "b"]}})
        assert result == {"credentials": {"user": REDACTED, "items": [REDACTED, REDACTED]}}

    def test_booleans_empty_values_and_error_codes_stay(self):
        value = {
            "password": False,
            "token": None,
            "secret": "",
            "error": {"code": "not_found"},
            "status": {"code": 404},
            "key": "brightness",
        }
        assert redact(value) == value

    def test_other_objects_pass_through(self):
        marker = object()
        assert redact(marker) is marker
        assert redact(12.5) == 12.5
        assert redact(("a", {"password": "x"})) == ("a", {"password": REDACTED})

    def test_location_is_optional(self):
        value = {"latitude": 45.1, "longitude": 5.7, "name": "Maison"}
        assert redact(value) == value
        with patch.dict("os.environ", {"HASS_MCP_REDACT_LOCATION": "true"}):
            assert redact(value) == {"latitude": REDACTED, "longitude": REDACTED, "name": "Maison"}

    def test_can_be_disabled(self):
        with patch.dict("os.environ", {"HASS_MCP_REDACT": "false"}):
            assert redact({"password": "x"}) == {"password": "x"}


class TestText:
    @pytest.mark.parametrize(
        ("text", "leaked"),
        [
            (f"Authorization: Bearer {TOKEN}", TOKEN),
            (f"token is {TOKEN} here", TOKEN),
            ("mqtt connect failed password=hunter2 host=10.0.0.2", "hunter2"),
            ("redis://:s3cr3tpw@10.0.0.5:6379/0", "s3cr3tpw"),
            ("rtsp://admin:camPass1@10.0.0.9:554/stream", "camPass1"),
            ("POST https://ha.example/api/webhook/9f3a7c21b4", "9f3a7c21b4"),
            ("api_key: 'ABCDEF123456'", "ABCDEF123456"),
            ("https://x.example/img.jpg?authSig=abc.def.ghi&w=10", "abc.def.ghi"),
            ("-----BEGIN PRIVATE KEY-----\nMIIabc\n-----END PRIVATE KEY-----", "MIIabc"),
        ],
    )
    def test_credentials_in_text(self, text, leaked):
        cleaned = redact_text(text)
        assert leaked not in cleaned
        assert REDACTED in cleaned

    @pytest.mark.parametrize(
        "text",
        [
            "sensor.temperature_salon is 21.5",
            "Lumière du salon",
            "http://10.0.0.2:8123/api/states/light.salon",
            "2026-12-11T10:00:00+00:00",
            "0f" * 16,
        ],
    )
    def test_ordinary_text_is_unchanged(self, text):
        assert redact_text(text) == text

    def test_own_token_never_appears(self):
        with patch("app.config.HA_TOKEN", "plain-long-lived-token-value"):
            assert redact("x plain-long-lived-token-value y") == f"x {REDACTED} y"

    @pytest.mark.parametrize(
        "seed",
        [
            "a.",
            "token.",
            "http://a:",
            "-eyJaaaaaaaa",
            "-----BEGIN PRIVATE KEY-----",
        ],
    )
    def test_hostile_text_takes_linear_time(self, seed):
        """Logs are written by others: a crafted line must not block the server."""
        text = seed * (200_000 // len(seed))
        started = time.perf_counter()
        redact_text(text)
        assert time.perf_counter() - started < 2

    @pytest.mark.parametrize(
        ("prefix", "header_length"), [("", 20), ("", 20_000), ("Token: ", 20_000), ("id-", 900)]
    )
    def test_json_web_token_with_a_long_header(self, prefix, header_length):
        """A header can carry a certificate chain."""
        token = f"eyJ{'a' * header_length}.eyJpc3MiOiJhYmMi.c2lnbmF0dXJl"
        text = redact_text(f"{prefix}{token} ready")
        assert "aaaa" not in text
        assert "c2lnbmF0dXJl" not in text
        assert text.endswith("ready")

    def test_unfinished_private_key_before_another_one(self):
        begin, end = "-----BEGIN PRIVATE KEY-----", "-----END PRIVATE KEY-----"
        text = redact_text(f"{begin}\nfirst\n{begin}\nsecond\n{end}\nready")
        assert "first" not in text
        assert "second" not in text
        assert text.endswith("ready")


class TestWiring:
    @pytest.mark.asyncio
    async def test_every_tool_result_is_redacted(self):
        @async_handler("demo")
        async def tool() -> dict:
            return {"attributes": {"access_token": "abc12345"}}

        assert await tool() == {"attributes": {"access_token": REDACTED}}

    def test_log_filter(self):
        record = logging.LogRecord(
            "x", logging.INFO, __file__, 1, "Connected to %s", ("redis://:pw12345@h:6379",), None
        )
        assert RedactingFilter().filter(record)
        assert "pw12345" not in record.getMessage()


class TestFileCachePermissions:
    def test_cache_directory_is_private(self, tmp_path):
        from app.core.cache import file as file_cache

        target = tmp_path / "cache"
        with patch.object(file_cache, "aiofiles", object()):
            file_cache.FileCacheBackend(cache_dir=str(target))
        assert (target.stat().st_mode & 0o777) == 0o700


class TestKeyedText:
    """Credentials inside printed structures (redact_keyed_text)."""

    @pytest.mark.parametrize(
        ("text", "secret"),
        [
            ("{'access_token': 'abc123'}", "abc123"),
            ('{"password": "hun\\"ter2"}', "ter2"),
            ("{'api_key': 'it\\'s-secret'}", "secret"),
            ("pin_code: 1234", "1234"),
            ("password = hunter2", "hunter2"),
        ],
    )
    def test_value_of_a_credential_key_is_replaced(self, text, secret):
        from app.core.redact import redact_keyed_text

        assert secret not in redact_keyed_text(text)

    def test_other_keys_are_kept(self):
        from app.core.redact import redact_keyed_text

        text = "{'friendly_name': 'Salon', 'brightness': 128, 'on': True}"
        assert redact_keyed_text(text) == text

    def test_disabled(self, monkeypatch):
        from app.core.redact import redact_keyed_text

        monkeypatch.setenv("HASS_MCP_REDACT", "false")
        assert redact_keyed_text("{'password': 'x'}") == "{'password': 'x'}"

    HOSTILE = {
        "unterminated_backslashes": "'password': '" + "\\" * 5000 + "x",
        "unterminated_backslashes_double_quote": "'password': \"" + "\\" * 5001,
        "unterminated_long_value": "'password': '" + "a" * 200_000,
        "repeated_key_name": "password" * 30_000,
        "only_quotes": "'" * 100_000,
        "many_pairs": "'k': 'v', " * 20_000,
        "long_bare_key": "a" * 200_000 + ":",
    }

    # Short names: the texts themselves would be printed as test IDs.
    @pytest.mark.parametrize("name", sorted(HOSTILE))
    def test_hostile_text_is_handled_quickly(self, name):
        """An unterminated value full of backslashes used to take exponential time."""
        import time

        from app.core.redact import redact_keyed_text

        start = time.monotonic()
        redact_keyed_text(self.HOSTILE[name])
        assert time.monotonic() - start < 2.0

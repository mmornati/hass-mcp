#!/usr/bin/env python
"""Set up a brand-new Home Assistant without a browser and hand out an access token.

For a throwaway instance only, such as the container the CI starts. It answers the
onboarding questions through the API, creates the first user with a random password
that is never shown, and asks for a long-lived token over the WebSocket API.

Usage:
    uv run python scripts/ci/bootstrap_ha.py --url http://127.0.0.1:8123
        prints the token on standard output
    uv run python scripts/ci/bootstrap_ha.py --url http://127.0.0.1:8123 --github-env
        in GitHub Actions: masks the token and exports HA_URL and HA_TOKEN to later steps

An instance that already has a user is refused: this script never signs in anywhere.
"""

import argparse
import asyncio
import json
import os
import secrets
import sys
import time

import httpx
import websockets

ONBOARDING_STEPS = ("core_config", "analytics", "integration")


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


async def wait_until_up(client: httpx.AsyncClient, url: str, timeout: float) -> list[dict]:
    """Wait for the onboarding endpoint, which answers as soon as the frontend is loaded."""
    deadline = time.monotonic() + timeout
    last = "no answer"
    while time.monotonic() < deadline:
        try:
            response = await client.get(f"{url}/api/onboarding")
            if response.status_code == 200:
                return response.json()
            last = f"HTTP {response.status_code}"
        except httpx.HTTPError as e:
            last = type(e).__name__
        await asyncio.sleep(2)
    sys.exit(f"Home Assistant did not answer at {url} within {timeout:.0f}s ({last})")


async def wait_until_running(client: httpx.AsyncClient, url: str, token: str, timeout: float):
    """Wait for the end of the startup: integrations are still loading before that."""
    deadline = time.monotonic() + timeout
    state = "unknown"
    while time.monotonic() < deadline:
        response = await client.get(
            f"{url}/api/config", headers={"Authorization": f"Bearer {token}"}
        )
        if response.status_code == 200:
            config = response.json()
            state = config.get("state", "unknown")
            if state == "RUNNING":
                return config
        await asyncio.sleep(2)
    sys.exit(f"Home Assistant is still '{state}' after {timeout:.0f}s")


async def long_lived_token(url: str, access_token: str) -> str:
    ws_url = url.replace("http", "ws", 1) + "/api/websocket"
    async with websockets.connect(ws_url) as ws:
        await ws.recv()  # auth_required
        await ws.send(json.dumps({"type": "auth", "access_token": access_token}))
        answer = json.loads(await ws.recv())
        if answer.get("type") != "auth_ok":
            sys.exit(f"WebSocket authentication refused: {answer.get('type')}")
        await ws.send(
            json.dumps(
                {
                    "id": 1,
                    "type": "auth/long_lived_access_token",
                    "client_name": "hass-mcp-ci",
                    "lifespan": 1,
                }
            )
        )
        answer = json.loads(await ws.recv())
        if not answer.get("success"):
            sys.exit(f"Could not create a token: {answer.get('error')}")
        return answer["result"]


async def bootstrap(url: str, timeout: float) -> tuple[str, str]:
    client_id = url + "/"
    async with httpx.AsyncClient(timeout=15) as client:
        started = time.monotonic()
        steps = await wait_until_up(client, url, timeout)
        log(f"Home Assistant answers after {time.monotonic() - started:.0f}s")
        if any(step["step"] == "user" and step["done"] for step in steps):
            sys.exit("This instance already has a user: refusing to touch it.")

        response = await client.post(
            f"{url}/api/onboarding/users",
            json={
                "client_id": client_id,
                "name": "CI",
                "username": "ci",
                "password": secrets.token_urlsafe(24),
                "language": "en",
            },
        )
        response.raise_for_status()
        response = await client.post(
            f"{url}/auth/token",
            data={
                "grant_type": "authorization_code",
                "code": response.json()["auth_code"],
                "client_id": client_id,
            },
        )
        response.raise_for_status()
        access_token = response.json()["access_token"]

        headers = {"Authorization": f"Bearer {access_token}"}
        for step in ONBOARDING_STEPS:
            body = {"client_id": client_id, "redirect_uri": client_id}
            response = await client.post(
                f"{url}/api/onboarding/{step}",
                json=body if step == "integration" else {},
                headers=headers,
            )
            if response.status_code != 200:
                # Steps change between releases; a missing one must not hide the real checks.
                log(f"onboarding step '{step}' answered HTTP {response.status_code}, continuing")

        token = await long_lived_token(url, access_token)
        config = await wait_until_running(client, url, token, timeout)
        return token, config.get("version", "unknown")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default=os.environ.get("HA_URL", "http://127.0.0.1:8123"))
    parser.add_argument("--timeout", type=float, default=300, help="seconds to wait for startup")
    parser.add_argument(
        "--github-env",
        action="store_true",
        help="mask the token and export HA_URL, HA_TOKEN and HA_VERSION through GITHUB_ENV",
    )
    args = parser.parse_args()
    url = args.url.rstrip("/")

    token, version = asyncio.run(bootstrap(url, args.timeout))
    log(f"Home Assistant {version} is running and has a token")

    if args.github_env:
        print(f"::add-mask::{token}", flush=True)
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as env:
            env.write(f"HA_URL={url}\nHA_TOKEN={token}\nHA_VERSION={version}\n")
    else:
        print(token)
    return 0


if __name__ == "__main__":
    sys.exit(main())

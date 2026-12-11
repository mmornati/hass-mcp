"""Tell a throwaway Home Assistant from a real one, before anything is written to it."""

import os
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def writes_allowed() -> str | None:
    """Return None when writes may be sent, otherwise the reason they may not.

    Both conditions are needed: HA_LIVE_WRITES=throwaway says the instance was started
    to be thrown away, and the address must be this machine, so that the variable left
    in a shell cannot send writes to the Home Assistant of a house.
    """
    if os.environ.get("HA_LIVE_WRITES") != "throwaway":
        return "HA_LIVE_WRITES is not 'throwaway'"
    host = urlparse(os.environ.get("HA_URL", "")).hostname
    if host not in LOCAL_HOSTS:
        return f"HA_URL points at '{host}', not at this machine"
    return None

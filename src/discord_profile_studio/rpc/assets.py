import re
import threading
import time
from typing import NamedTuple, cast

import httpx

from discord_profile_studio.core import activity
from discord_profile_studio.core.exceptions import RpcError

API = "https://discord.com/api/v10"
CDN = "https://cdn.discordapp.com/app-assets"
ICON_CDN = "https://cdn.discordapp.com/app-icons"
TIMEOUT = 15.0
# Client ids are snowflakes, a shorter one is still being typed
CLIENT_ID = r"[0-9]{17,20}"
# A failed listing is asked for again after this long, a listing that worked is kept for the run
RETRY_S = 60.0


class Application(NamedTuple):
    name: str
    # The address of its picture, empty without one
    icon: str


_lock = threading.Lock()
# Client id -> when it was listed and what came back
_listed: dict[str, tuple[float, dict[str, str] | str]] = {}


# Blocks on the network the first time per client id, call it off the Tk thread
def icon_url(client_id: str, key: str) -> str | None:
    if key.startswith(("https://", "http://")):
        return key

    if not key or re.fullmatch(CLIENT_ID, client_id) is None:
        return None

    assets = application_assets(client_id)

    if isinstance(assets, str):
        raise RpcError(assets)

    asset = assets.get(key)

    return None if asset is None else f"{CDN}/{client_id}/{asset}.png"


# Art asset names to ids, or why they could not be listed; public, so no token is sent.
# Remembered, failures too for a while, so redraws never ask again and again
def application_assets(client_id: str) -> dict[str, str] | str:
    with _lock:
        known = _listed.get(client_id)

    if known is not None and (isinstance(known[1], dict) or time.monotonic() - known[0] < RETRY_S):
        return known[1]

    found = _list(client_id)

    with _lock:
        _listed[client_id] = (time.monotonic(), found)

    return found


# Blocks on the network; public, so no token is sent
def application(client_id: str) -> Application:
    url = f"{API}/applications/{client_id}/rpc"

    with activity.record("GET", url) as call:
        response = httpx.request("GET", url, timeout=TIMEOUT)
        call.result = str(response.status_code)

    response.raise_for_status()
    answer = cast("object", response.json())
    data = cast("dict[str, object]", answer) if type(answer) is dict else {}
    name, icon = data.get("name"), data.get("icon")

    return Application(
        name if type(name) is str else "",
        f"{ICON_CDN}/{client_id}/{icon}.png" if type(icon) is str else "",
    )


def forget_assets() -> None:
    with _lock:
        _listed.clear()


def _list(client_id: str) -> dict[str, str] | str:
    try:
        url = f"{API}/oauth2/applications/{client_id}/assets"

        with activity.record("GET", url) as call:
            response = httpx.request("GET", url, timeout=TIMEOUT)
            call.result = str(response.status_code)

        response.raise_for_status()
        data = cast("object", response.json())
    except (httpx.HTTPError, ValueError) as e:
        return f"could not list the art assets of application {client_id}: {e}"

    if type(data) is not list:
        return f"Discord returned no art asset list for application {client_id}"

    assets: dict[str, str] = {}

    for entry in cast("list[object]", data):
        fields = cast("dict[str, object]", entry) if type(entry) is dict else {}
        name, asset_id = fields.get("name"), fields.get("id")

        if type(name) is str and type(asset_id) is str:
            assets[name] = asset_id

    return assets

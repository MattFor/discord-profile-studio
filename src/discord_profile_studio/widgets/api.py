import math
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import quote, urlencode

import httpx

from discord_profile_studio import __version__
from discord_profile_studio.auth.redaction import scrub
from discord_profile_studio.auth.token import Token
from discord_profile_studio.core import activity
from discord_profile_studio.core.exceptions import WidgetError
from discord_profile_studio.models.widget import Widget, WidgetField
from discord_profile_studio.rpc.assets import ICON_CDN
from discord_profile_studio.widgets.config import (
    WidgetConfig,
    choose,
    read_config,
    to_surfaces,
)
from discord_profile_studio.widgets.spec import Spec, fit, from_payload, problems, to_payload

API = "https://discord.com/api/v10"
AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
PORTAL_URL = "https://discord.com/developers/applications"
USER_AGENT = f"DiscordBot (https://github.com/MattFor/discord-profile-studio, {__version__})"
TIMEOUT = 15.0
# Includes application_identities.write, which the profile endpoints need
IDENTITY_SCOPE = "sdk.social_layer_presence"
NOT_AUTHORIZED = 50025
# The player ID of a profile that this studio makes, an app has one player here: its owner
NEW_IDENTITY = "0"
RATE_LIMITED = 429
# Seconds that a request waits by itself until Discord takes it, and how often it is sent
PATIENCE = 10.0
TRIES = 3
# Longest name of a widget config
NAME_LIMIT = 100
UNSENDABLE = "the bot token has a character that tokens never contain, copy it again"

# When Discord takes the next request of a route, as the answer to the last one said
free_at: dict[tuple[str, str], float] = {}


def token_account(application_id: str) -> str:
    return f"widget:{application_id}"


def authorize_url(application_id: str) -> str:
    query = {"client_id": application_id, "response_type": "token", "scope": IDENTITY_SCOPE}

    return f"{AUTHORIZE_URL}?{urlencode(query)}"


# The page where the layout of an app's widget is designed
def portal_url(application_id: str) -> str:
    return f"{PORTAL_URL}/{application_id}/widget"


def _authorize_hints(application_id: str) -> dict[int, str]:
    return {
        NOT_AUTHORIZED: (
            "the app is not authorized for the account yet, finish its Social SDK form in the "
            f"Developer Portal, then open {authorize_url(application_id)}"
        )
    }


@dataclass(slots=True, frozen=True)
class Application:
    id: str
    name: str
    # Whose profile the widget lands on, the team owner for team apps
    owner_id: str
    # URL, empty for an app without an icon
    icon: str = ""


class WidgetApi:
    def __init__(self, token: Token) -> None:
        self._headers = {"Authorization": token.header, "User-Agent": USER_AGENT}

    def application(self) -> Application:
        data = _object(self._request("GET", f"{API}/oauth2/applications/@me"), "application")
        team, owner = data.get("team"), data.get("owner")

        if type(team) is dict:
            owner_id = cast("dict[str, object]", team).get("owner_user_id")
        else:
            owner_id = cast("dict[str, object]", owner).get("id") if type(owner) is dict else None

        application_id, icon = _text(data.get("id"), "application.id"), data.get("icon")

        return Application(
            id=application_id,
            name=_text(data.get("name"), "application.name"),
            owner_id=_text(owner_id, "application owner id"),
            icon=f"{ICON_CDN}/{application_id}/{icon}.png" if type(icon) is str and icon else "",
        )

    def config(self, application_id: str) -> WidgetConfig:
        config = self.found(application_id)

        if config is None:
            msg = (
                "Discord has no layout for this widget yet, design one here and send it, or "
                f"create it at {portal_url(application_id)}"
            )
            raise WidgetError(msg)

        return config

    # None while the app has no widget config
    def found(self, application_id: str) -> WidgetConfig | None:
        config = choose(self._request("GET", _configs_url(application_id)))

        return None if config is None else read_config(config, application_id)

    # Makes the app's widget config, or replaces the layout of the one that found() gave.
    # Discord documents neither this nor publish, the Developer Portal itself uses them
    def send_layout(self, widget: Widget, known: WidgetConfig | None) -> WidgetConfig:
        url, surfaces = _configs_url(widget.application_id), to_surfaces(widget.surfaces)

        if known is None:
            made: dict[str, object] = {"display_name": _label(widget)[:NAME_LIMIT]}
            data = self._request("POST", url, payload={**made, "surfaces": surfaces})
        else:
            target = f"{url}/{quote(known.id, safe='')}"
            data = self._request("PATCH", target, payload={"surfaces": surfaces})

        return read_config(_object(data, "widget config"), widget.application_id)

    # Shows the layout that Discord has to everybody, and gives its name
    def publish(self, application_id: str) -> str:
        config = self.config(application_id)
        url = f"{_configs_url(application_id)}/{quote(config.id, safe='')}/publish"
        self._request("POST", url)

        return config.name or application_id

    # A profile is stored under the player ID it was first written with, by this studio or by any
    # other program, and Discord refuses a write under another one
    def identity(self, application_id: str, user_id: str) -> str:
        data = self._request(
            "GET",
            f"{API}/users/{user_id}/application-identities/{application_id}",
            hints=_authorize_hints(application_id),
            missing=(403, 404),
        )
        found = cast("dict[str, object]", data).get("identities") if type(data) is dict else None
        entries = [
            cast("dict[str, object]", entry)
            for entry in (cast("list[object]", found) if type(found) is list else [])
            if type(entry) is dict
        ]
        # An identity of type NONE was made by a profile write, the others by linking an account
        entries.sort(key=lambda entry: entry.get("provider_type") != "NONE")
        known = [entry.get("provider_issued_user_id") for entry in entries]

        return next((key for key in known if type(key) is str and key), NEW_IDENTITY)

    def push(
        self,
        application_id: str,
        user_id: str,
        fields: list[WidgetField],
        identity: str = NEW_IDENTITY,
    ) -> None:
        self._request(
            "PATCH",
            _profile_url(application_id, user_id, identity),
            payload=to_payload(fields),
            hints=_authorize_hints(application_id),
        )

    # The values that Discord holds for the app's owner, none before the first push
    def stored(self, application_id: str) -> list[WidgetField]:
        user_id = self.application().owner_id
        profile = self._request(
            "GET",
            _profile_url(application_id, user_id, self.identity(application_id, user_id)),
            hints=_authorize_hints(application_id),
            missing=(404,),
        )
        data = cast("dict[str, object]", profile).get("data") if type(profile) is dict else None

        return from_payload({"data": data}) if data else []

    def _request(
        self,
        method: str,
        url: str,
        payload: object = None,
        hints: Mapping[int, str] | None = None,
        missing: tuple[int, ...] = (),
    ) -> object:
        # Checked here because httpx puts the whole header, token included, in its own errors
        header = self._headers["Authorization"]

        if not (header.isascii() and header.isprintable()):
            raise WidgetError(UNSENDABLE)

        try:
            response = self._send(method, url, payload)
        except httpx.HTTPError as e:
            msg = f"could not reach Discord: {scrub(str(e))}"
            raise WidgetError(msg) from e
        except httpx.InvalidURL as e:
            msg = f"could not build the Discord address, check the application ID: {e}"
            raise WidgetError(msg) from e

        if not response.is_success:
            if response.status_code in missing and _code(response) not in (hints or {}):
                return None

            raise WidgetError(_explain(response, hints or {}))

        if not response.content:
            return None

        try:
            return cast("object", response.json())
        except ValueError as e:
            msg = "Discord returned a response that is not JSON"
            raise WidgetError(msg) from e

    def _send(self, method: str, url: str, payload: object) -> httpx.Response:
        route, tries = (method, url), 0

        while True:
            tries += 1
            wait = free_at.get(route, 0.0) - time.monotonic()

            if wait > PATIENCE:
                msg = (
                    f"Discord takes no more of these requests now, try again in {math.ceil(wait)} s"
                )
                raise WidgetError(msg)

            if wait > 0:
                time.sleep(wait)

            with activity.record(method, url) as call:
                response = httpx.request(
                    method, url, headers=self._headers, json=payload, timeout=TIMEOUT
                )
                call.result = str(response.status_code)

            pause = _pause(response)

            if pause is not None:
                free_at[route] = time.monotonic() + pause

            limited = response.status_code == RATE_LIMITED

            if not limited or pause is None or pause > PATIENCE or tries == TRIES:
                return response


# Seconds until Discord takes another request of the same kind, None when it does not say
def _pause(response: httpx.Response) -> float | None:
    if response.status_code == RATE_LIMITED:
        body = _body(response)
        found = cast("dict[str, object]", body).get("retry_after") if type(body) is dict else None
        found = response.headers.get("Retry-After") if found is None else found
    elif response.headers.get("X-RateLimit-Remaining") == "0":
        found = response.headers.get("X-RateLimit-Reset-After")
    else:
        return None

    try:
        seconds = float(cast("str", found))
    except (TypeError, ValueError):
        return None

    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def _configs_url(application_id: str) -> str:
    return f"{API}/applications/{application_id}/widget-configs"


def _profile_url(application_id: str, user_id: str, identity: str) -> str:
    player = quote(identity, safe="")

    return f"{API}/applications/{application_id}/users/{user_id}/identities/{player}/profile"


# A widget added offline has no name until Discord is asked
def _label(widget: Widget) -> str:
    return widget.name or f"Widget {widget.application_id}"


def check_ready(layouts: Iterable[tuple[Widget, Spec]]) -> None:
    issues = [
        f"{_label(widget)}: {problem}"
        for widget, wanted in layouts
        for problem in problems(widget.fields, wanted)
    ]

    if issues:
        msg = "not pushed, fix these first:\n" + "\n".join(issues)
        raise WidgetError(msg)


def push_all(widgets: list[Widget], api_for: Callable[[str], WidgetApi]) -> None:
    ready: list[tuple[Widget, WidgetApi, str, str, list[WidgetField]]] = []
    layouts: list[tuple[Widget, Spec]] = []

    # Every widget is checked and its profile found before any is sent, so a favourite is not
    # half applied when an app is not authorized
    for widget in widgets:
        api = api_for(widget.application_id)
        wanted = api.config(widget.application_id).fields
        owner_id = api.application().owner_id

        identity = api.identity(widget.application_id, owner_id)

        layouts.append((widget, wanted))
        ready.append((widget, api, owner_id, identity, fit(widget.fields, wanted)))

    check_ready(layouts)

    pushed: list[str] = []

    for widget, api, owner_id, identity, fields in ready:
        try:
            api.push(widget.application_id, owner_id, fields, identity)
        except WidgetError as e:
            if not pushed:
                raise

            msg = f"{_label(widget)}: {e}\nalready pushed: {', '.join(pushed)}"
            raise WidgetError(msg) from e

        pushed.append(_label(widget))


def _body(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def _code(response: httpx.Response) -> int | None:
    body = _body(response)
    code = cast("dict[str, object]", body).get("code") if type(body) is dict else None

    return code if type(code) is int else None


def _explain(response: httpx.Response, hints: Mapping[int, str]) -> str:
    body = _body(response)
    wait = _pause(response) if response.status_code == RATE_LIMITED else None
    later = "" if wait is None else f"try again in {math.ceil(wait)} s"

    if type(body) is not dict:
        text = f"Discord rejected the request: {response.status_code} {scrub(response.text)}"
        return f"{text}, {later}" if later else text

    error = cast("dict[str, Any]", body)
    text = (
        f"Discord rejected the request: {response.status_code} {scrub(str(error.get('message')))}"
    )

    # Field-level reasons for a rejected body, e.g. which dynamic value was wrong
    reasons = _reasons(error.get("errors"))

    if reasons:
        text += f" ({'; '.join(reasons)})"

    code = _code(response)
    hint = later or (hints.get(code) if code is not None else None)

    return f"{text}, {hint}" if hint else text


def _reasons(errors: object, path: str = "") -> list[str]:
    if type(errors) is not dict:
        return []

    found: list[str] = []

    for key, value in cast("dict[str, object]", errors).items():
        if key == "_errors" and type(value) is list:
            found += [
                f"{path}: {scrub(str(cast('dict[str, object]', entry).get('message')))}"
                for entry in cast("list[object]", value)
                if type(entry) is dict
            ]
        else:
            found += _reasons(value, f"{path}.{key}" if path else key)

    return found


def _object(data: object, where: str) -> dict[str, object]:
    if type(data) is not dict:
        msg = f"{where}: Discord returned something that is not an object"
        raise WidgetError(msg)

    return cast("dict[str, object]", data)


def _text(value: object, where: str) -> str:
    if type(value) is not str or not value:
        msg = f"{where}: missing from Discord's response"
        raise WidgetError(msg)

    return value

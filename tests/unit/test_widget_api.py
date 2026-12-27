import copy
import json
import re
from typing import Any, cast
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from discord_profile_studio.auth.token import Token, TokenKind
from discord_profile_studio.core.exceptions import WidgetError
from discord_profile_studio.models import FieldType, Widget, WidgetField
from discord_profile_studio.widgets.api import (
    API,
    PORTAL_URL,
    Application,
    WidgetApi,
    authorize_url,
    check_ready,
    push_all,
)
from discord_profile_studio.widgets.design import design
from discord_profile_studio.widgets.spec import layout
from tests.conftest import WIDGET_APP, WIDGET_CONFIG, WIDGET_OWNER, FakeDiscord, FakePortal

SECRET = "bot-secret-token"
ME = ("GET", f"{API}/oauth2/applications/@me")
CONFIGS = ("GET", f"{API}/applications/{WIDGET_APP}/widget-configs")
IDENTITIES = ("GET", f"{API}/users/{WIDGET_OWNER}/application-identities/{WIDGET_APP}")
UNAUTHORIZED = {"code": 50025, "message": "Invalid OAuth2 access token"}
IDENTITY = (
    "PATCH",
    f"{API}/applications/{WIDGET_APP}/users/{WIDGET_OWNER}/identities/0/profile",
)


@pytest.fixture
def api() -> WidgetApi:
    return WidgetApi(Token(kind=TokenKind.BOT, access_token=SECRET))


def test_application_sends_the_bot_token_and_a_discordbot_user_agent(
    api: WidgetApi,
    discord: FakeDiscord,
):
    assert api.application() == Application(id=WIDGET_APP, name="Stats", owner_id=WIDGET_OWNER)

    headers = discord.calls[0][2]
    assert headers["Authorization"] == f"Bot {SECRET}"
    assert headers["User-Agent"].startswith("DiscordBot (https://")


def test_application_of_a_team_app_lands_on_the_team_owner(api: WidgetApi, discord: FakeDiscord):
    discord.routes[ME] = httpx.Response(
        200,
        json={
            "id": WIDGET_APP,
            "name": "Stats",
            "owner": {"id": "7"},
            "team": {"owner_user_id": "8"},
        },
    )

    assert api.application().owner_id == "8"


def test_application_without_an_id_raises(api: WidgetApi, discord: FakeDiscord):
    discord.routes[ME] = httpx.Response(200, json={"name": "Stats", "owner": {"id": "7"}})

    with pytest.raises(WidgetError, match=r"application\.id: missing"):
        api.application()


def test_config_reads_status_and_user_data_fields(api: WidgetApi, discord: FakeDiscord):
    config = api.config(WIDGET_APP)

    assert (config.id, config.draft) == ("99", True)
    assert {name: field.kind for name, field in config.fields.items()} == {
        "rank": FieldType.TEXT,
        "level": FieldType.NUMBER,
        "cover": FieldType.IMAGE,
    }
    assert discord.calls[0][:2] == CONFIGS


def test_config_takes_the_published_one_of_several(api: WidgetApi, discord: FakeDiscord):
    published = {**WIDGET_CONFIG, "config_id": "100", "status": "published"}
    discord.routes[CONFIGS] = httpx.Response(200, json=[WIDGET_CONFIG, published])

    assert api.config(WIDGET_APP).id == "100"


@pytest.mark.parametrize(
    ("icon", "expected"),
    [("abc", f"https://cdn.discordapp.com/app-icons/{WIDGET_APP}/abc.png"), (None, ""), ("", "")],
)
def test_application_has_the_url_of_its_icon(
    api: WidgetApi, discord: FakeDiscord, icon: str | None, expected: str
):
    discord.routes[ME] = httpx.Response(
        200, json={"id": WIDGET_APP, "name": "Stats", "owner": {"id": "7"}, "icon": icon}
    )

    assert api.application().icon == expected


def test_config_accepts_a_single_object(api: WidgetApi, discord: FakeDiscord):
    discord.routes[CONFIGS] = httpx.Response(200, json={"config_id": "5", "status": "published"})

    config = api.config(WIDGET_APP)

    assert (config.id, config.draft, config.fields) == ("5", False, {})


def test_missing_config_points_at_the_developer_portal(api: WidgetApi, discord: FakeDiscord):
    discord.routes[CONFIGS] = httpx.Response(200, json=[])

    with pytest.raises(WidgetError, match=f"{PORTAL_URL}/{WIDGET_APP}/widget"):
        api.config(WIDGET_APP)


@pytest.mark.parametrize(
    ("identities", "expected"),
    [
        ([], "0"),
        ([{"provider_type": "NONE", "provider_issued_user_id": "0"}], "0"),
        ([{"provider_type": "NONE", "provider_issued_user_id": "42"}], "42"),
        # One made by a profile write comes before a linked account
        (
            [
                {"provider_type": "OIDC", "provider_issued_user_id": "linked"},
                {"provider_type": "NONE", "provider_issued_user_id": "written"},
            ],
            "written",
        ),
        ([{"provider_type": "OIDC", "provider_issued_user_id": "linked"}], "linked"),
        (["junk", {"provider_type": "NONE"}, {"provider_issued_user_id": ""}], "0"),
        (None, "0"),
    ],
)
def test_identity_is_the_player_id_that_the_profile_already_has(
    api: WidgetApi, discord: FakeDiscord, identities: object, expected: str
):
    discord.routes[IDENTITIES] = httpx.Response(200, json={"identities": identities})

    assert api.identity(WIDGET_APP, WIDGET_OWNER) == expected


# The write that follows says what is wrong, or works because it makes the first identity
@pytest.mark.parametrize(("status", "code"), [(403, 0), (404, 0), (404, []), (404, None)])
def test_identity_is_a_new_one_when_discord_lists_none(
    api: WidgetApi, discord: FakeDiscord, status: int, code: object
):
    discord.routes[IDENTITIES] = httpx.Response(status, json={"code": code, "message": "Unknown"})

    assert api.identity(WIDGET_APP, WIDGET_OWNER) == "0"


@pytest.mark.parametrize("status", [401, 403])
def test_identity_of_an_unauthorized_app_says_how_to_authorize(
    api: WidgetApi, discord: FakeDiscord, status: int
):
    discord.routes[IDENTITIES] = httpx.Response(status, json=UNAUTHORIZED)

    with pytest.raises(WidgetError, match=r"then open https://discord\.com/oauth2/authorize"):
        api.identity(WIDGET_APP, WIDGET_OWNER)


def test_push_escapes_a_player_id_from_another_program(api: WidgetApi, discord: FakeDiscord):
    url = IDENTITY[1].replace("identities/0/", "identities/a%2Fb%3Fc/")
    discord.routes["PATCH", url] = httpx.Response(204)

    api.push(WIDGET_APP, WIDGET_OWNER, [], "a/b?c")

    assert discord.calls[0][1] == url


def test_stored_reads_the_values_of_the_owners_profile(api: WidgetApi, discord: FakeDiscord):
    discord.routes[IDENTITIES] = httpx.Response(
        200, json={"identities": [{"provider_type": "NONE", "provider_issued_user_id": "p1"}]}
    )
    profile = {
        "username": None,
        "metadata": None,
        "data": {
            "primary": {"total_wins": 57},
            "dynamic": [{"name": "rank", "type": 1, "value": "Gold"}],
        },
    }
    discord.routes["GET", IDENTITY[1].replace("identities/0/", "identities/p1/")] = httpx.Response(
        200, json=profile
    )

    assert api.stored(WIDGET_APP) == [
        WidgetField("total_wins", FieldType.NUMBER, "57"),
        WidgetField("rank", FieldType.TEXT, "Gold"),
    ]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404, json={"code": 10000, "message": "Unknown"}),
        httpx.Response(200, json={"username": "x", "data": None}),
        httpx.Response(200, json={"data": {}}),
        httpx.Response(204),
    ],
)
def test_stored_is_empty_before_the_first_push(
    api: WidgetApi, discord: FakeDiscord, response: httpx.Response
):
    discord.routes["GET", IDENTITY[1]] = response

    assert api.stored(WIDGET_APP) == []


def test_push_patches_the_identity_profile_with_the_payload(api: WidgetApi, discord: FakeDiscord):
    api.push(WIDGET_APP, WIDGET_OWNER, [WidgetField("level", FieldType.NUMBER, "42")])

    assert discord.calls[0][:2] == IDENTITY
    assert discord.calls[0][3] == {"data": {"dynamic": [{"name": "level", "type": 2, "value": 42}]}}


def test_push_to_an_unauthorized_app_says_how_to_authorize(api: WidgetApi, discord: FakeDiscord):
    discord.routes[IDENTITY] = httpx.Response(401, json=UNAUTHORIZED)

    with pytest.raises(WidgetError) as caught:
        api.push(WIDGET_APP, WIDGET_OWNER, [])

    assert "Invalid OAuth2 access token" in str(caught.value)
    assert authorize_url(WIDGET_APP) in str(caught.value)


def test_rejected_body_shows_discords_field_errors(api: WidgetApi, discord: FakeDiscord):
    reason = {"code": "BASE_TYPE_REQUIRED", "message": "This field is required"}
    errors = {"data": {"dynamic": {"0": {"value": {"_errors": [reason]}}}}}
    discord.routes[IDENTITY] = httpx.Response(
        400,
        json={"code": 50035, "message": "Invalid Form Body", "errors": errors},
    )

    with pytest.raises(WidgetError) as caught:
        api.push(WIDGET_APP, WIDGET_OWNER, [])

    assert str(caught.value) == (
        "Discord rejected the request: 400 Invalid Form Body "
        "(data.dynamic.0.value: This field is required)"
    )


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"message": "You are being rate limited.", "retry_after": 63.2}, "try again in 64 s"),
        ({"message": "You are being rate limited."}, "rate limited."),
        ({"message": "You are being rate limited.", "retry_after": 1e999}, "rate limited."),
        ({"message": "You are being rate limited.", "code": []}, "rate limited."),
    ],
)
def test_a_rate_limit_says_how_long_to_wait(
    api: WidgetApi, discord: FakeDiscord, body: dict[str, object], expected: str
):
    discord.routes[ME] = httpx.Response(429, content=json.dumps(body))

    with pytest.raises(WidgetError) as caught:
        api.application()

    assert str(caught.value).startswith("Discord rejected the request: 429 You are being rate")
    assert str(caught.value).endswith(expected)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr("discord_profile_studio.widgets.api.time", clock)
    return clock


def limited(seconds: float) -> httpx.Response:
    return httpx.Response(429, json={"message": "Slow down.", "retry_after": seconds})


def test_a_short_rate_limit_is_waited_for(
    api: WidgetApi, discord: FakeDiscord, clock: Clock, monkeypatch: pytest.MonkeyPatch
):
    answers = [limited(2), httpx.Response(429, headers={"Retry-After": "3"}), discord.routes[ME]]
    monkeypatch.setattr(httpx, "request", lambda *_, **__: answers.pop(0))

    assert api.application().id == WIDGET_APP
    assert clock.slept == [2, 3]


def test_a_rate_limit_that_goes_on_ends_after_three_tries(
    api: WidgetApi, discord: FakeDiscord, clock: Clock
):
    discord.routes[ME] = limited(2)

    with pytest.raises(WidgetError, match=r"429 Slow down\., try again in 2 s"):
        api.application()

    assert (len(discord.calls), clock.slept) == (3, [2, 2])


def test_nothing_is_sent_during_a_long_rate_limit(
    api: WidgetApi, discord: FakeDiscord, clock: Clock
):
    answer, discord.routes[ME] = discord.routes[ME], limited(60)

    for _ in range(2):
        with pytest.raises(WidgetError, match="try again in 60 s"):
            api.application()

    assert (len(discord.calls), clock.slept) == (1, [])

    discord.routes[ME] = answer
    clock.now += 60
    assert api.application().id == WIDGET_APP


def test_the_last_free_request_makes_the_next_one_wait(
    api: WidgetApi, discord: FakeDiscord, clock: Clock
):
    left = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset-After": "1.5"}
    discord.routes[IDENTITY] = httpx.Response(204, headers=left)

    for _ in range(3):
        api.push(WIDGET_APP, WIDGET_OWNER, [])

    assert (len(discord.calls), clock.slept) == (3, [1.5, 1.5])


def test_an_error_at_the_end_of_a_limit_keeps_its_reason(api: WidgetApi, discord: FakeDiscord):
    left = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset-After": "1.5"}
    discord.routes[IDENTITIES] = httpx.Response(401, json=UNAUTHORIZED, headers=left)

    with pytest.raises(WidgetError, match="finish its Social SDK form"):
        api.identity(WIDGET_APP, WIDGET_OWNER)


@pytest.mark.parametrize("body", [b"<html>Bad gateway</html>", b"[]", b""])
def test_an_error_without_a_json_object_shows_what_came(
    api: WidgetApi, discord: FakeDiscord, body: bytes
):
    discord.routes[ME] = httpx.Response(502, content=body)

    with pytest.raises(WidgetError, match=f"rejected the request: 502 {re.escape(body.decode())}"):
        api.application()


def test_a_success_that_is_not_json_raises(api: WidgetApi, discord: FakeDiscord):
    discord.routes[ME] = httpx.Response(200, content=b"<html>")

    with pytest.raises(WidgetError, match="not JSON"):
        api.application()


@pytest.mark.parametrize("body", [[], "x", None])
def test_an_application_of_another_shape_raises(api: WidgetApi, discord: FakeDiscord, body: object):
    discord.routes[ME] = httpx.Response(200, json=body)

    with pytest.raises(WidgetError, match="not an object"):
        api.application()


def test_network_errors_never_echo_the_token(api: WidgetApi, discord: FakeDiscord):
    discord.routes[ME] = httpx.ConnectError(f"refused, Authorization: Bot {SECRET}")

    with pytest.raises(WidgetError, match="could not reach Discord") as caught:
        api.application()

    assert SECRET not in str(caught.value)


def test_authorize_url_asks_for_the_identity_scope_with_the_implicit_grant():
    query = parse_qs(urlparse(authorize_url(WIDGET_APP)).query)

    assert query == {
        "client_id": [WIDGET_APP],
        "response_type": ["token"],
        "scope": ["sdk.social_layer_presence"],
    }


def test_check_ready_lists_every_problem_by_widget():
    stats = Widget("1", "Stats", [WidgetField("level", FieldType.NUMBER, "lots")])
    art = Widget("2", "Art", [])
    offline = Widget("3", "", [WidgetField("note", FieldType.TEXT, "")])

    with pytest.raises(WidgetError) as error:
        check_ready(
            [
                (stats, layout(stats.fields)),
                (art, layout([WidgetField("cover", FieldType.IMAGE)])),
                (offline, layout(offline.fields)),
            ]
        )

    assert str(error.value).splitlines() == [
        "not pushed, fix these first:",
        "Stats: level: expected a number, got 'lots'",
        "Art: cover: missing, the widget shows an image here",
        "Widget 3: note: no value yet",
    ]


def test_check_ready_passes_widgets_that_fit():
    stats = Widget("1", "Stats", [WidgetField("level", FieldType.NUMBER, "42")])

    check_ready([(stats, layout(stats.fields))])


FILLED = [
    WidgetField("rank", FieldType.TEXT, "Gold"),
    WidgetField("level", FieldType.NUMBER, "42"),
    WidgetField("cover", FieldType.IMAGE, "https://example.com/a.png"),
]


def test_push_all_writes_under_the_identity_that_exists(api: WidgetApi, discord: FakeDiscord):
    discord.routes[IDENTITIES] = httpx.Response(
        200, json={"identities": [{"provider_type": "NONE", "provider_issued_user_id": "p1"}]}
    )
    url = IDENTITY[1].replace("identities/0/", "identities/p1/")
    discord.routes["PATCH", url] = httpx.Response(204)

    # A field that the layout no longer has is not sent
    gone = WidgetField("gone", FieldType.TEXT, "x")
    push_all([Widget(WIDGET_APP, "Stats", [*FILLED, gone])], lambda _: api)

    method, sent_to, _, body = discord.calls[-1]
    assert (method, sent_to) == ("PATCH", url)
    assert [entry["name"] for entry in cast("Any", body)["data"]["dynamic"]] == [
        "rank",
        "level",
        "cover",
    ]


def test_push_all_sends_nothing_while_one_app_is_not_authorized(
    api: WidgetApi, discord: FakeDiscord
):
    second_app = "9876543210"
    for route in (CONFIGS, IDENTITIES):
        url = route[1].replace(WIDGET_APP, second_app)
        discord.routes["GET", url] = discord.routes[route]

    discord.routes["GET", IDENTITIES[1].replace(WIDGET_APP, second_app)] = httpx.Response(
        401, json=UNAUTHORIZED
    )
    widgets = [Widget(WIDGET_APP, "First", FILLED), Widget(second_app, "Second", FILLED)]

    with pytest.raises(WidgetError, match=f"client_id={second_app}"):
        push_all(widgets, lambda _: api)

    assert all(method != "PATCH" for method, *_ in discord.calls)


def test_push_all_leaves_an_empty_field_with_a_fallback_to_discord(
    api: WidgetApi, discord: FakeDiscord
):
    config = copy.deepcopy(WIDGET_CONFIG)
    title = config["surfaces"]["widget_top"]["components"]["title"]["fields"]["text"]
    title["fallback"] = {"value_type": "custom_string", "value": "Unranked"}
    discord.routes[CONFIGS] = httpx.Response(200, json=[config])
    # Saved before the fallback was added on Discord
    fields = [WidgetField("rank", FieldType.TEXT, ""), *FILLED[1:]]

    push_all([Widget(WIDGET_APP, "Stats", fields)], lambda _: api)

    body = cast("Any", discord.calls[-1][3])
    assert [entry["name"] for entry in body["data"]["dynamic"]] == ["level", "cover"]


def test_push_all_fetches_every_owner_before_sending_any_widget(
    discord: FakeDiscord,
    monkeypatch: pytest.MonkeyPatch,
):
    second_app = "9876543210"
    second_token = Token(kind=TokenKind.BOT, access_token="second-secret")
    first_token = Token(kind=TokenKind.BOT, access_token=SECRET)
    discord.routes["GET", f"{API}/applications/{second_app}/widget-configs"] = httpx.Response(
        200,
        json=[WIDGET_CONFIG],
    )
    first_app = {"id": WIDGET_APP, "name": "Stats", "owner": {"id": WIDGET_OWNER}}

    def route(
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json: object,
        **kwargs: object,
    ) -> httpx.Response:
        if method == "GET" and url == f"{API}/oauth2/applications/@me":
            discord.calls.append((method, url, headers, json))
            if headers["Authorization"] == second_token.header:
                return httpx.Response(500, json={"message": "Internal Server Error"})
            return httpx.Response(200, json=first_app)
        return discord(method, url, headers=headers, json=json, **kwargs)

    monkeypatch.setattr(httpx, "request", route)
    fields = [
        WidgetField("rank", FieldType.TEXT, "Gold"),
        WidgetField("level", FieldType.NUMBER, "42"),
        WidgetField("cover", FieldType.IMAGE, "https://example.com/a.png"),
    ]
    widgets = [Widget(WIDGET_APP, "First", fields), Widget(second_app, "Second", fields)]
    apis = {WIDGET_APP: WidgetApi(first_token), second_app: WidgetApi(second_token)}

    with pytest.raises(WidgetError, match="500"):
        push_all(widgets, apis.__getitem__)

    assert all(method != "PATCH" for method, *_ in discord.calls)


@pytest.mark.parametrize("secret", ["bot-sécret", "bot sec\x07ret", "bot\nsecret"])
@pytest.mark.usefixtures("discord")
def test_a_bot_token_with_an_impossible_character_raises_without_showing_it(secret: str):
    api = WidgetApi(Token(kind=TokenKind.BOT, access_token=secret))

    with pytest.raises(WidgetError, match="bot token") as caught:
        api.application()

    assert "ret" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_an_application_id_with_a_control_character_raises_a_widget_error(
    api: WidgetApi,
    monkeypatch: pytest.MonkeyPatch,
):
    def build_only(method: str, url: str, **_: object) -> httpx.Response:
        return httpx.Response(200, json=[], request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "request", build_only)

    with pytest.raises(WidgetError, match="check the application ID"):
        api.config("123\n")


def test_a_redirect_is_not_a_successful_push(api: WidgetApi, discord: FakeDiscord):
    discord.routes[IDENTITY] = httpx.Response(302, headers={"Location": "https://example.com"})

    with pytest.raises(WidgetError, match="302"):
        api.push(WIDGET_APP, WIDGET_OWNER, [])


def test_push_all_names_the_widgets_already_live_when_a_later_one_fails(
    api: WidgetApi,
    discord: FakeDiscord,
):
    second_app = "9876543210"
    second_config = f"{API}/applications/{second_app}/widget-configs"
    second_identity = IDENTITY[1].replace(WIDGET_APP, second_app)
    discord.routes["GET", IDENTITIES[1].replace(WIDGET_APP, second_app)] = httpx.Response(404)
    discord.routes["GET", second_config] = httpx.Response(200, json=[WIDGET_CONFIG])
    discord.routes["PATCH", second_identity] = httpx.Response(500, json={"message": "Broken"})
    fields = [
        WidgetField("rank", FieldType.TEXT, "Gold"),
        WidgetField("level", FieldType.NUMBER, "42"),
        WidgetField("cover", FieldType.IMAGE, "https://example.com/a.png"),
    ]
    widgets = [Widget(WIDGET_APP, "First", fields), Widget(second_app, "Second", fields)]

    with pytest.raises(WidgetError) as caught:
        push_all(widgets, lambda _: api)

    assert str(caught.value).splitlines() == [
        "Second: Discord rejected the request: 500 Broken",
        "already pushed: First",
    ]


MADE = Widget(WIDGET_APP, "Harbour", surfaces=design([("Wins", FieldType.NUMBER)]))
CONFIG_PATH = f"{API}/applications/{WIDGET_APP}/widget-configs"


def test_a_first_layout_makes_a_draft_with_the_name_of_the_widget(
    api: WidgetApi, portal: FakePortal
):
    assert api.found(WIDGET_APP) is None

    sent = api.send_layout(MADE, None)

    assert sent.draft
    assert (sent.name, sent.surfaces) == ("Harbour", MADE.surfaces)
    assert portal.calls[-1][:2] == ("POST", CONFIG_PATH)
    assert portal.calls[-1][2]["Authorization"] == f"Bot {SECRET}"
    assert api.config(WIDGET_APP) == sent


# The name was chosen in the Developer Portal, only the layout is replaced
def test_a_layout_replaces_the_one_that_was_found_and_keeps_its_name(
    api: WidgetApi, portal: FakePortal
):
    portal.configs = [{"config_id": "c7", "status": "published", "display_name": "Old"}]

    api.send_layout(MADE, api.found(WIDGET_APP))

    assert portal.writes() == ["PATCH /c7"]
    assert set(cast("dict[str, object]", portal.calls[-1][3])) == {"surfaces"}
    assert api.config(WIDGET_APP).name == "Old"


def test_publish_shows_the_layout_that_discord_has(api: WidgetApi, portal: FakePortal):
    api.send_layout(MADE, None)

    assert api.publish(WIDGET_APP) == "Harbour"
    assert not api.config(WIDGET_APP).draft
    assert portal.writes() == ["POST", "POST /c1/publish"]


def test_publish_without_a_layout_sends_nothing(api: WidgetApi, portal: FakePortal):
    with pytest.raises(WidgetError, match="no layout for this widget yet"):
        api.publish(WIDGET_APP)

    assert portal.writes() == []


def test_a_layout_that_discord_refuses_says_why(api: WidgetApi, discord: FakeDiscord):
    discord.routes["POST", CONFIG_PATH] = httpx.Response(
        403, json={"code": 50001, "message": "Missing Access"}
    )

    with pytest.raises(WidgetError, match="Missing Access"):
        api.send_layout(MADE, None)

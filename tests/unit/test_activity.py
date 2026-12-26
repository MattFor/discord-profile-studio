from collections.abc import Iterator

import httpx
import pytest

from discord_profile_studio.auth.oauth import OAuthFlow
from discord_profile_studio.core import activity
from discord_profile_studio.core.exceptions import AuthError
from discord_profile_studio.rpc.background import BackgroundPresence

APP = "118023148556686540"


@pytest.fixture
def calls() -> Iterator[list[activity.Call]]:
    heard: list[activity.Call] = []
    silence = activity.listen(heard.append)
    yield heard
    silence()


def test_a_call_shows_its_time_method_result_duration_and_target(calls: list[activity.Call]):
    with activity.record("GET", "https://discord.com/api/v10/gateway") as call:
        call.result = "200"

    assert calls == [call]
    text = str(call)
    assert text.startswith(f"{call.at:%H:%M:%S}  GET 200 in ")
    assert text.endswith(" ms  discord.com/api/v10/gateway")


def test_a_link_loses_its_login_and_its_query(calls: list[activity.Call]):
    with activity.record("GET", "https://me:pass@example.com:8443/a.png?token=abc#part"):
        pass

    assert calls[0].target == "example.com/a.png"


def test_a_call_that_raises_has_failed_and_raises_on(calls: list[activity.Call]):
    message = "gone"

    with pytest.raises(OSError, match=message), activity.record("GET", "https://[broken/"):
        raise OSError(message)

    assert calls[0].result == activity.FAILED
    assert calls[0].target == "an address that is not valid"


def test_a_listener_that_left_hears_nothing():
    heard: list[activity.Call] = []
    activity.listen(heard.append)()

    with activity.record("GET", "https://example.com/"):
        pass

    assert heard == []


# The client secret and the code are in the body, which the record must not know
def test_signing_in_records_the_address_only(
    calls: list[activity.Call], monkeypatch: pytest.MonkeyPatch
):
    def refuse(url: str, **_: object) -> httpx.Response:
        return httpx.Response(400, request=httpx.Request("POST", url), text="no")

    monkeypatch.setattr(httpx, "post", refuse)
    flow = OAuthFlow(APP, "client-secret-value", "http://localhost/callback")

    with pytest.raises(AuthError):
        flow.exchange("one-time-code")

    assert [(call.method, call.result) for call in calls] == [("POST", "400")]
    assert "client-secret-value" not in str(calls[0])
    assert "one-time-code" not in str(calls[0])


def test_the_presence_records_showing_and_stopping(calls: list[activity.Call]):
    replies = iter([{"name": "Coding"}, {"name": "Coding"}, None])
    presence = BackgroundPresence(ask=lambda _: next(replies))

    presence.show("Coding")
    presence.stop()
    presence.stop()

    assert [(call.method, call.result, call.target) for call in calls] == [
        ("IPC", "sent", "SET_ACTIVITY Coding"),
        ("IPC", "sent", "clear activity"),
        ("IPC", "not running", "clear activity"),
    ]


# The window asks every few seconds, which would push everything else out of the console
def test_a_status_check_is_not_recorded(calls: list[activity.Call]):
    BackgroundPresence(ask=lambda _: None).status()

    assert calls == []

import contextlib
from collections import deque
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self

import pytest

if __import__("sys").platform != "linux":
    pytest.skip("only Linux has a portal", allow_module_level=True)

from jeepney import DBusErrorResponse, Message, new_error, new_method_return

from discord_profile_studio.system import portal


class FakeBus:
    unique_name = ":1.42"

    def __init__(self) -> None:
        self.sent: list[Message] = []
        self.rules: list[Any] = []
        self.answer: tuple[int, dict[str, Any]] = (
            0,
            {"uris": ("as", ["file:///home/user/a%20b.json"])},
        )
        self.refused = False

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def send_and_get_reply(self, message: Message, *, timeout: float | None = None) -> Message:
        assert timeout
        self.sent.append(message)
        message.header.serial = len(self.sent)

        if self.refused and len(self.sent) > 1:
            return new_error(message, "org.freedesktop.DBus.Error.ServiceUnknown")

        return new_method_return(message)

    @contextlib.contextmanager
    def filter(self, rule: Any) -> Iterator[deque[Message]]:
        self.rules.append(rule)
        yield deque()

    def recv_until_filtered(self, _: deque[Message]) -> SimpleNamespace:
        return SimpleNamespace(body=self.answer)


@pytest.fixture
def bus(monkeypatch: pytest.MonkeyPatch) -> FakeBus:
    fake = FakeBus()
    monkeypatch.setattr(portal, "open_dbus_connection", lambda: fake)
    return fake


def test_it_asks_and_returns_the_paths(bus: FakeBus):
    assert portal.choose("OpenFile", "x11:1f", "Import", {"multiple": ("b", True)}) == [
        Path("/home/user/a b.json")
    ]

    match, call = bus.sent
    parent, title, options = call.body
    token = options["handle_token"][1]
    assert (parent, title, options["multiple"]) == ("x11:1f", "Import", ("b", True))
    # The answer comes to a path made of the sender and the token
    assert f"/org/freedesktop/portal/desktop/request/1_42/{token}" in match.body[0]


def test_a_cancelled_dialog_gives_no_path(bus: FakeBus):
    bus.answer = (1, {})

    assert portal.choose("OpenFile", "", "Import", {}) == []


def test_a_dialog_that_ended_in_another_way_is_an_error(bus: FakeBus):
    bus.answer = (2, {})

    with pytest.raises(OSError, match="status 2"):
        portal.choose("OpenFile", "", "Import", {})


def test_a_desktop_without_a_portal_is_an_error(bus: FakeBus):
    bus.refused = True

    with pytest.raises(DBusErrorResponse):
        portal.choose("OpenFile", "", "Import", {})

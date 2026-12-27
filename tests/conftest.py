import contextlib
import gc
import ipaddress
import json

# Before the window is imported, which reads its language from the settings
import os
import shutil
import socket
import struct
import sys
import tempfile
import threading
import time
import tkinter as tk
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tkinter import TclError
from types import SimpleNamespace
from typing import Any, override

os.environ["DPS_LANGUAGE"] = "en"

import httpx
import pytest
from PIL import Image

from discord_profile_studio.auth.token import Token, TokenKind
from discord_profile_studio.core.exceptions import TokenNotFoundError
from discord_profile_studio.gui import files, motion
from discord_profile_studio.gui.state import AppState
from discord_profile_studio.models import (
    ActivityType,
    Asset,
    Button,
    Favourite,
    FieldType,
    Presence,
    StatusDisplay,
    TimestampMode,
    Timestamps,
    Widget,
    WidgetField,
)
from discord_profile_studio.rpc import background, ipc
from discord_profile_studio.storage import pictures
from discord_profile_studio.system import discord_app, login
from discord_profile_studio.system.autostart import AutostartBackend
from discord_profile_studio.widgets.api import API, token_account

WIDGET_APP = "1234567890"
WIDGET_OWNER = "42"
WIDGET_TOKEN = Token(kind=TokenKind.BOT, access_token="bot-secret-token")

WIDGET_CONFIG: dict[str, Any] = {
    "application_id": WIDGET_APP,
    "config_id": "99",
    "display_name": "Season stats",
    "status": "draft",
    "surfaces": {
        "widget_top": {
            "layout": "widget_top_hero",
            "components": {
                "title": {
                    "fields": {
                        "text": {
                            "value_type": "data",
                            "value": "rank",
                            "presentation_type": "text",
                        },
                    },
                },
                "subtitle_1": {
                    "fields": {
                        "text": {
                            "value_type": "custom_string",
                            "value": "Season 3",
                            "presentation_type": "text",
                        },
                    },
                },
            },
        },
        "widget_bottom": {
            "layout": "widget_bottom_stats",
            "components": {
                "stat_1": {
                    "fields": {
                        "value": {
                            "value_type": "data",
                            "value": "level",
                            "presentation_type": "number",
                        },
                        "label": {
                            "value_type": "custom_string",
                            "value": "Level",
                            "presentation_type": "text",
                        },
                    },
                },
            },
        },
        "add_widget_preview": {
            "layout": "add_widget_preview_hero",
            "components": {
                "hero_image": {
                    "fields": {
                        "image": {
                            "value_type": "data",
                            "value": "cover",
                            "presentation_type": "image",
                        },
                    },
                },
            },
        },
    },
}

PLATFORM_MARKERS = {
    "windows": (sys.platform == "win32", "requires Windows"),
    "linux": (sys.platform == "linux", "requires Linux"),
    "macos": (sys.platform == "darwin", "requires macOS"),
    "posix": (sys.platform != "win32", "requires POSIX"),
}


def pytest_runtest_setup(item: pytest.Item) -> None:
    for name, (supported, reason) in PLATFORM_MARKERS.items():
        if not supported and item.get_closest_marker(name) is not None:
            pytest.skip(reason)


@pytest.fixture
def favourite() -> Favourite:
    moment = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    return Favourite(
        name="Coding",
        presence=Presence(
            name="Studio",
            activity_type=ActivityType.WATCHING,
            status_display=StatusDisplay.DETAILS,
            details="Writing tests",
            details_url="https://example.com/details",
            state_url="https://example.com/state",
            large_image=Asset(key="logo", url="https://example.com/logo.png"),
            timestamps=Timestamps(mode=TimestampMode.SINCE_START),
            buttons=[Button(label="Repo", url="https://example.com")],
        ),
        widgets=[
            Widget(
                application_id="1234567890",
                name="Stats",
                fields=[WidgetField(name="level", kind=FieldType.NUMBER, value="42")],
            ),
        ],
        tags=["dev"],
        created_at=moment,
        updated_at=moment,
    )


@pytest.fixture
def root() -> Iterator[tk.Tk]:
    try:
        instance = tk.Tk()
    except TclError:
        pytest.skip("no display server available")
    instance.withdraw()
    opened.append(True)
    yield instance
    instance.destroy()


opened: list[bool] = []


# Tk aborts the whole run when a thread of a later test happens to collect an old interpreter.
# Only here has pytest let go of the window
def pytest_runtest_logfinish() -> None:
    if opened:
        opened.clear()
        gc.collect()


@pytest.fixture
def state(favourite: Favourite) -> AppState:
    state = AppState()
    state.set_current(favourite)
    return state


class FakeAutostart(AutostartBackend):
    def __init__(self) -> None:
        self.active: bool = False
        self.minimized: bool | None = None
        self.error: Exception | None = None

    def _check(self) -> None:
        if self.error is not None:
            raise self.error

    def enabled(self) -> bool:
        self._check()
        return self.active

    def enable(self, *, minimized: bool = True) -> None:
        self._check()
        self.active = True
        self.minimized = minimized

    def disable(self) -> None:
        self._check()
        self.active = False

    def snapshot(self):
        self._check()
        before = self.active, self.minimized

        def restore() -> None:
            self._check()
            self.active, self.minimized = before

        return restore


# The portal would open its dialog on the real desktop
@pytest.fixture(autouse=True)
def no_desktop_dialogs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(files, "DESKTOP", False)


# No test may reach the Discord of whoever runs it
@pytest.fixture(autouse=True)
def no_real_discord(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ipc, "RUNTIME_ROOT", "/nowhere")


@pytest.fixture(autouse=True)
def no_real_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discord_app, "webbrowser", SimpleNamespace(open=lambda _: True))
    monkeypatch.setattr(discord_app, "_linux_handler", str)


@pytest.fixture(autouse=True)
def kept_pictures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "data" / "pictures"
    monkeypatch.setattr(pictures, "pictures_dir", lambda: path)
    return path


@pytest.fixture
def picture(tmp_path: Path) -> Path:
    path = tmp_path / "me.png"
    Image.new("RGB", (256, 256), "#2f6f5e").save(path)
    return path


@pytest.fixture(autouse=True)
def last_presence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "data" / "last-presence"
    monkeypatch.setattr(background, "last_presence_file", lambda: path)
    return path


# The launcher turns the motion on for the whole process, a test moves nothing unless it asks
@pytest.fixture(autouse=True)
def still() -> Iterator[None]:
    motion.enable(on=False)
    yield
    motion.enable(on=False)


class Clock:
    now: float = 0

    def perf_counter(self) -> float:
        return self.now


# Motion is on, and only as far as the test puts the clock
@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch, still: None) -> Clock:
    assert still is None
    clock = Clock()
    monkeypatch.setattr(motion, "time", clock)
    motion.enable(on=True)
    return clock


# Until the next frame at the time the clock shows has been drawn
def frames(root: tk.Misc) -> None:
    deadline = time.monotonic() + 0.08

    while time.monotonic() < deadline:
        root.update()
        time.sleep(0.005)


@pytest.fixture(autouse=True)
def login_entry(monkeypatch: pytest.MonkeyPatch) -> FakeAutostart:
    fake = FakeAutostart()
    monkeypatch.setattr(login, "backend", lambda: fake)
    monkeypatch.setattr(login, "supported", lambda: True)
    return fake


def _local(host: object) -> bool:
    if host is None or host in {"", "localhost"}:
        return True

    if isinstance(host, bytes):
        host = host.decode()

    try:
        address = ipaddress.ip_address(str(host))
    except ValueError:
        return False

    return address.is_loopback or address.is_unspecified


def _refuse(host: object) -> None:
    msg = f"a test tried to reach {host!r}: fake the network, no test may use it"
    raise AssertionError(msg)


def _internet(sock: socket.socket) -> bool:
    return sock.family in (socket.AF_INET, socket.AF_INET6)


# Any real outgoing connection fails the test; local sockets and loopback still work
@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def names[R](original: Callable[..., R]) -> Callable[..., R]:
        def guarded(host: Any, *args: Any, **kwargs: Any) -> R:
            if not _local(host):
                _refuse(host)

            return original(host, *args, **kwargs)

        return guarded

    def addressed[R](original: Callable[..., R], place: int) -> Callable[..., R]:
        # The address is the last argument, after the data of sendto
        def guarded(self: socket.socket, *args: Any) -> R:
            address = args[place] if place >= 0 else args[-1]

            if _internet(self) and not _local(address[0]):
                _refuse(address[0])

            return original(self, *args)

        return guarded

    for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr"):
        monkeypatch.setattr(socket, name, names(getattr(socket, name)))

    for name, place in (("connect", 0), ("connect_ex", 0), ("sendto", -1)):
        monkeypatch.setattr(socket.socket, name, addressed(getattr(socket.socket, name), place))


@pytest.fixture
def store(tmp_path: Path) -> Path:
    return tmp_path / "favourites.json"


class MemoryStore:
    name = "memory"

    def __init__(self) -> None:
        self.tokens: dict[str, Token] = {token_account(WIDGET_APP): WIDGET_TOKEN}

    def get(self, account: str) -> Token:
        try:
            return self.tokens[account]
        except KeyError as e:
            raise TokenNotFoundError(account) from e

    def set(self, account: str, token: Token) -> None:
        self.tokens[account] = token

    def delete(self, account: str) -> None:
        self.get(account)
        del self.tokens[account]

    def accounts(self) -> list[str]:
        return sorted(self.tokens)


class FakeDiscord:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, str], object]] = []
        profile = f"{API}/applications/{WIDGET_APP}/users/{WIDGET_OWNER}/identities/0/profile"
        identities = f"{API}/users/{WIDGET_OWNER}/application-identities/{WIDGET_APP}"
        application = {"id": WIDGET_APP, "name": "Stats", "owner": {"id": WIDGET_OWNER}}
        self.routes: dict[tuple[str, str], httpx.Response | httpx.HTTPError] = {
            ("GET", f"{API}/oauth2/applications/@me"): httpx.Response(200, json=application),
            ("GET", f"{API}/applications/{WIDGET_APP}/widget-configs"): httpx.Response(
                200,
                json=[WIDGET_CONFIG],
            ),
            ("GET", identities): httpx.Response(200, json={"identities": []}),
            ("PATCH", profile): httpx.Response(204),
        }

    def __call__(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json: object,
        **_: object,
    ) -> httpx.Response:
        self.calls.append((method, url, headers, json))
        result = self.routes[method, url]

        if isinstance(result, httpx.HTTPError):
            raise result

        return result


@pytest.fixture
def discord(monkeypatch: pytest.MonkeyPatch) -> FakeDiscord:
    fake = FakeDiscord()
    monkeypatch.setattr(httpx, "request", fake)
    monkeypatch.setattr("discord_profile_studio.widgets.api.free_at", {})
    return fake


# Keeps the widget configs like the Developer Portal does: made as a draft, shown once published
class FakePortal(FakeDiscord):
    def __init__(self) -> None:
        super().__init__()
        self.configs: list[dict[str, Any]] = []

    @override
    def __call__(
        self, method: str, url: str, *, headers: dict[str, str], json: Any, **_: object
    ) -> httpx.Response:
        base, found, rest = url.partition(f"/applications/{WIDGET_APP}/widget-configs")

        if base != API or not found or (method != "GET" and (method, url) not in self._writes()):
            return super().__call__(method, url, headers=headers, json=json)

        self.calls.append((method, url, headers, json))

        if method == "GET":
            return httpx.Response(200, json=self.configs)

        if not rest:
            entry = {"config_id": f"c{len(self.configs) + 1}", "status": "draft", **json}
            self.configs.append(entry)
            return httpx.Response(200, json=entry)

        entry = next(entry for entry in self.configs if entry["config_id"] == rest.split("/")[1])
        entry.update({"status": "published"} if rest.endswith("/publish") else json)
        return httpx.Response(200, json=entry)

    def _writes(self) -> set[tuple[str, str]]:
        base = f"{API}/applications/{WIDGET_APP}/widget-configs"
        known = [entry["config_id"] for entry in self.configs]
        patches = {("PATCH", f"{base}/{key}") for key in known}
        return patches | {("POST", f"{base}/{key}/publish") for key in known} | {("POST", base)}

    def writes(self) -> list[str]:
        return [
            f"{method} {url.partition('widget-configs')[2]}".strip()
            for method, url, *_ in self.calls
            if "widget-configs" in url and method != "GET"
        ]


@pytest.fixture
def portal(monkeypatch: pytest.MonkeyPatch) -> FakePortal:
    fake = FakePortal()
    monkeypatch.setattr(httpx, "request", fake)
    monkeypatch.setattr("discord_profile_studio.widgets.api.free_at", {})
    return fake


class DiscordIpc:
    def __init__(self, path: Path) -> None:
        self.handshakes: list[str] = []
        self.activities: list[dict[str, object]] = []
        self.connections: list[socket.socket] = []
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(path))
        self.server.listen()
        self.server.settimeout(0.05)
        self.stopped = threading.Event()
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while not self.stopped.is_set():
            try:
                connection, _ = self.server.accept()
            except TimeoutError:
                continue
            except OSError:
                return

            self.connections.append(connection)
            threading.Thread(target=self._talk, args=(connection,), daemon=True).start()

    @staticmethod
    def _send(connection: socket.socket, op: int, data: dict[str, object]) -> None:
        body = json.dumps(data).encode()
        connection.sendall(struct.pack("<II", op, len(body)) + body)

    def _talk(self, connection: socket.socket) -> None:
        with connection, connection.makefile("rb") as stream:
            while header := stream.read(8):
                op, length = struct.unpack("<II", header)
                data = json.loads(stream.read(length))

                if op == 0:
                    self.handshakes.append(data["client_id"])

                    if data["client_id"] == "bad":
                        self._send(connection, 2, {"code": 4000, "message": "Invalid Client ID"})
                        return

                    self._send(connection, 1, {"cmd": "DISPATCH", "evt": "READY", "data": {}})
                    continue

                activity = data["args"]["activity"]

                if activity.get("details") == "reject":
                    error = {"code": 4000, "message": "child details fails"}
                    self._send(
                        connection, 1, {"evt": "ERROR", "data": error, "nonce": data["nonce"]}
                    )
                    continue

                self.activities.append(activity)
                self._send(connection, 1, {"evt": None, "data": activity, "nonce": data["nonce"]})

    def drop(self) -> None:
        for connection in self.connections:
            with contextlib.suppress(OSError):
                connection.shutdown(socket.SHUT_RDWR)

    def close(self) -> None:
        self.stopped.set()
        self.drop()
        self.server.close()


@pytest.fixture
def sock_dir() -> Iterator[Path]:
    if sys.platform == "win32":
        path = Path(tempfile.mkdtemp(prefix="dps-"))
    else:
        path = Path(tempfile.mkdtemp(prefix="dps-", dir="/tmp"))

    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def discord_ipc(sock_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[DiscordIpc]:
    path = sock_dir / "discord-ipc-0"
    monkeypatch.setattr(ipc, "candidate_sockets", lambda: [str(path)])
    fake = DiscordIpc(path)
    yield fake
    fake.close()


@pytest.fixture
def no_discord(sock_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ipc, "candidate_sockets", lambda: [str(sock_dir / "discord-ipc-0")])


class FakeWeb:
    def __init__(self) -> None:
        self.routes: dict[str, bytes | httpx.Response] = {}
        self.calls: list[str] = []
        self.threads: list[threading.Thread] = []

    @contextmanager
    def stream(self, method: str, url: str, **_: object) -> Generator[httpx.Response]:
        self.calls.append(url)
        self.threads.append(threading.current_thread())

        if url not in self.routes:
            msg = "offline"
            raise httpx.ConnectError(msg)

        found = self.routes[url]
        response = (
            found
            if isinstance(found, httpx.Response)
            else httpx.Response(200, stream=httpx.ByteStream(found))
        )
        response.request = httpx.Request(method, url)
        yield response


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> FakeWeb:
    fake = FakeWeb()
    monkeypatch.setattr(httpx, "stream", fake.stream)
    return fake

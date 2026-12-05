import gzip
import os
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from pytest_mock import MockerFixture

from discord_profile_studio.core.exceptions import RpcError, StorageError
from discord_profile_studio.rpc import assets as rpc_assets
from discord_profile_studio.rpc.assets import CDN, forget_assets, icon_url
from discord_profile_studio.storage import assets as storage_assets
from discord_profile_studio.storage.assets import AssetCache
from tests.conftest import FakeWeb

URL = "https://cdn.example.com/a.png"
CLIENT = "383226320970055681"
OTHER_CLIENT = "1234567890123456789"
ASSETS_URL = f"{rpc_assets.API}/oauth2/applications/{CLIENT}/assets"


class Broken(httpx.SyncByteStream):
    def __iter__(self) -> Iterator[bytes]:
        yield b"half an image"
        msg = "connection cut"
        raise httpx.ReadError(msg)


# A byte at a time, without end; bounded only so a missing check fails instead of hanging
class Endless(httpx.SyncByteStream):
    def __init__(self) -> None:
        self.sent: int = 0

    def __iter__(self) -> Iterator[bytes]:
        while self.sent < 1000:
            self.sent += 1
            yield b"x"


# Slow enough that a second download of the same URL would start while the first runs
class Slow(httpx.SyncByteStream):
    def __iter__(self) -> Iterator[bytes]:
        time.sleep(0.2)
        yield b"image bytes"


class Site(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        routes = {
            "/moved": (302, {"Location": "/image.png"}),
            "/loop": (302, {"Location": "/loop"}),
            "/file": (302, {"Location": "file:///etc/passwd"}),
        }

        if self.path == "/stall":
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            self.wfile.write(b"x")
            self.wfile.flush()
            time.sleep(2)
            return

        status, headers = routes.get(self.path, (200, {"Content-Length": "11"}))
        self.send_response(status)

        for name, value in headers.items():
            self.send_header(name, value)

        self.end_headers()

        if status == 200:
            self.wfile.write(b"image bytes")


@pytest.fixture
def site() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture
def cache(tmp_path: Path) -> AssetCache:
    return AssetCache(tmp_path / "assets")


def aged(path: Path, seconds_ago: float, size: int = 10) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    moment = time.time() - seconds_ago
    os.utime(path, (moment, moment))
    return path


def test_path_for_is_a_stable_name_inside_the_cache(cache: AssetCache):
    assert cache.path_for(URL) == cache.path_for(URL)
    assert cache.path_for(URL) != cache.path_for(URL + "?v=2")
    assert cache.path_for(URL).parent == cache.root


def test_fetch_downloads_once_then_serves_the_cached_file(cache: AssetCache, web: FakeWeb):
    web.routes[URL] = b"image bytes"

    first = cache.fetch(URL)
    second = cache.fetch(URL)

    assert first == second == cache.path_for(URL)
    assert first.read_bytes() == b"image bytes"
    assert web.calls == [URL]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404),
        httpx.Response(200, stream=Broken()),
        httpx.Response(
            200,
            headers={"Content-Encoding": "gzip"},
            stream=httpx.ByteStream(gzip.compress(b"png")),
        ),
    ],
    ids=["not found", "cut off", "compressed"],
)
def test_a_failed_download_caches_nothing(
    cache: AssetCache,
    web: FakeWeb,
    response: httpx.Response,
):
    web.routes[URL] = response

    with pytest.raises(StorageError):
        cache.fetch(URL)

    assert not cache.path_for(URL).exists()


def test_a_crash_before_the_rename_never_counts_as_cached(
    cache: AssetCache,
    web: FakeWeb,
    mocker: MockerFixture,
):
    web.routes[URL] = b"image bytes"
    mocker.patch.object(Path, "replace", side_effect=OSError("power cut"))

    with pytest.raises(StorageError):
        cache.fetch(URL)

    mocker.stopall()
    assert list(cache.root.iterdir()) == []
    assert cache.fetch(URL).read_bytes() == b"image bytes"
    assert web.calls == [URL, URL]


def test_fetch_stops_reading_at_the_size_cap(
    cache: AssetCache,
    web: FakeWeb,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(storage_assets, "MAX_BYTES", 4)
    body = Endless()
    web.routes[URL] = httpx.Response(200, stream=body)

    with pytest.raises(StorageError, match="larger than"):
        cache.fetch(URL)

    assert body.sent == 5
    assert not cache.path_for(URL).exists()


def test_fetch_gives_up_on_a_download_past_its_deadline(
    cache: AssetCache,
    web: FakeWeb,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(storage_assets, "DEADLINE", 0)
    body = Endless()
    web.routes[URL] = httpx.Response(200, stream=body)

    with pytest.raises(StorageError, match="took longer"):
        cache.fetch(URL)

    assert body.sent == 1
    assert not cache.path_for(URL).exists()


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/a.png", "a.png"])
def test_fetch_refuses_anything_but_http(cache: AssetCache, web: FakeWeb, url: str):
    with pytest.raises(StorageError, match="not an http"):
        cache.fetch(url)

    assert web.calls == []


def test_two_loads_of_one_url_download_it_once(cache: AssetCache, web: FakeWeb):
    web.routes[URL] = httpx.Response(200, stream=Slow())
    found: list[Path] = []
    loads = [threading.Thread(target=lambda: found.append(cache.fetch(URL))) for _ in range(2)]

    for load in loads:
        load.start()

    for load in loads:
        load.join(5)

    assert found == [cache.path_for(URL)] * 2
    assert web.calls == [URL]


def test_a_cache_hit_counts_as_recent_use(cache: AssetCache, web: FakeWeb):
    path = aged(cache.path_for(URL), 3600)

    cache.fetch(URL)

    assert time.time() - path.stat().st_mtime < 60
    assert web.calls == []


def test_sweep_drops_the_least_recently_used_files_first(cache: AssetCache):
    old = aged(cache.root / "old", 300)
    middle = aged(cache.root / "middle", 200)
    new = aged(cache.root / "new", 100)

    cache.sweep(limit=20)

    assert [old.exists(), middle.exists(), new.exists()] == [False, True, True]


def test_sweep_drops_temporary_files_of_downloads_that_died(cache: AssetCache):
    dead = aged(cache.root / "abc123.tmp", 3600)
    running = aged(cache.root / "def456.tmp", 1)

    cache.sweep()

    assert [dead.exists(), running.exists()] == [False, True]


def test_a_download_keeps_the_cache_under_its_cap(
    cache: AssetCache,
    web: FakeWeb,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(storage_assets, "MAX_CACHE", 15)
    old = aged(cache.root / "old", 300)
    web.routes[URL] = b"image bytes"

    path = cache.fetch(URL)

    assert path.exists()
    assert not old.exists()


def test_fetch_follows_redirects(cache: AssetCache, site: str):
    path = cache.fetch(f"{site}/moved")

    assert path.read_bytes() == b"image bytes"


@pytest.mark.parametrize("route", ["/loop", "/file"], ids=["loop", "to a file"])
def test_a_redirect_that_leads_nowhere_caches_nothing(cache: AssetCache, site: str, route: str):
    with pytest.raises(StorageError, match="could not download"):
        cache.fetch(f"{site}{route}")

    assert not cache.path_for(f"{site}{route}").exists()


def test_a_server_that_stops_sending_is_given_up(
    cache: AssetCache,
    site: str,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(storage_assets, "TIMEOUT", 0.3)

    with pytest.raises(StorageError, match="could not download"):
        cache.fetch(f"{site}/stall")

    assert not cache.path_for(f"{site}/stall").exists()


def test_clear_empties_the_cache(cache: AssetCache, web: FakeWeb):
    web.routes[URL] = b"image bytes"
    cache.fetch(URL)

    cache.clear()
    cache.clear()

    assert not cache.root.exists()


class FakeAssets:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.status: int = 200
        self.assets: object = [
            {"id": "111", "type": 1, "name": "logo"},
            {"id": "222", "type": 1, "name": "python"},
            "not an entry",
        ]

    def __call__(self, method: str, url: str, **_: object) -> httpx.Response:
        self.calls.append(url)
        return httpx.Response(self.status, json=self.assets, request=httpx.Request(method, url))


@pytest.fixture
def portal(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeAssets]:
    fake = FakeAssets()
    monkeypatch.setattr(httpx, "request", fake)
    forget_assets()
    yield fake
    forget_assets()


def test_a_url_key_is_used_as_is(portal: FakeAssets):
    assert icon_url(CLIENT, URL) == URL
    assert portal.calls == []


def test_an_asset_name_resolves_to_its_cdn_image(portal: FakeAssets):
    assert icon_url(CLIENT, "logo") == f"{CDN}/{CLIENT}/111.png"
    assert portal.calls == [ASSETS_URL]


@pytest.mark.usefixtures("portal")
def test_an_unknown_asset_name_resolves_to_nothing():
    assert icon_url(CLIENT, "missing") is None


@pytest.mark.parametrize(
    ("client_id", "key"),
    [
        ("", "logo"),
        ("12/../34", "logo"),
        (CLIENT[:16], "logo"),
        (CLIENT + "123", "logo"),
        (CLIENT, ""),
    ],
    ids=["no id", "path", "half typed", "too long", "no name"],
)
def test_no_lookup_without_a_client_id_and_a_name(portal: FakeAssets, client_id: str, key: str):
    assert icon_url(client_id, key) is None
    assert portal.calls == []


def test_the_asset_list_is_fetched_once_per_client(portal: FakeAssets):
    icon_url(CLIENT, "logo")
    icon_url(CLIENT, "python")
    icon_url(OTHER_CLIENT, "logo")

    assert portal.calls == [
        ASSETS_URL,
        f"{rpc_assets.API}/oauth2/applications/{OTHER_CLIENT}/assets",
    ]


@pytest.mark.parametrize("status", [200, 404])
def test_an_unusable_asset_list_raises_an_rpc_error(portal: FakeAssets, status: int):
    portal.status = status
    portal.assets = {"message": "Unknown Application"}

    with pytest.raises(RpcError):
        icon_url(CLIENT, "logo")


def test_a_failed_asset_list_is_not_fetched_again(portal: FakeAssets):
    portal.status = 404

    for _ in range(3):
        with pytest.raises(RpcError, match="could not list"):
            icon_url(CLIENT, "logo")

    assert portal.calls == [ASSETS_URL]


def test_a_failed_asset_list_is_asked_for_again_after_a_while(
    portal: FakeAssets,
    monkeypatch: pytest.MonkeyPatch,
):
    portal.status = 404

    with pytest.raises(RpcError):
        icon_url(CLIENT, "logo")

    monkeypatch.setattr(rpc_assets, "RETRY_S", 0)
    portal.status = 200

    assert icon_url(CLIENT, "logo") == f"{CDN}/{CLIENT}/111.png"
    assert portal.calls == [ASSETS_URL, ASSETS_URL]


def test_an_asset_list_that_worked_is_kept_for_the_run(
    portal: FakeAssets,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(rpc_assets, "RETRY_S", 0)

    icon_url(CLIENT, "logo")
    icon_url(CLIENT, "python")

    assert portal.calls == [ASSETS_URL]

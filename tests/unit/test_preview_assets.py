import gc
import io
import threading
import time
import tkinter as tk
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from PIL import Image

from discord_profile_studio.gui.preview import images as images_module
from discord_profile_studio.gui.preview.images import ImageStore
from discord_profile_studio.rpc.assets import (
    API,
    CDN,
    ICON_CDN,
    TIMEOUT,
    application,
    forget_assets,
)
from tests.conftest import FakeWeb

pytestmark = pytest.mark.gui

CLIENT = "383226320970055681"
OTHER_CLIENT = "1234567890123456789"
URL = "https://cdn.example.com/a.png"
LOGO = f"{CDN}/{CLIENT}/111.png"
OTHER_LOGO = f"{CDN}/{OTHER_CLIENT}/222.png"


class FakeListing:
    def __init__(self) -> None:
        self.assets: dict[str, dict[str, str]] = {
            CLIENT: {"logo": "111"},
            OTHER_CLIENT: {"logo": "222"},
        }
        self.calls: list[str] = []
        self.threads: list[threading.Thread] = []

    def request(self, method: str, url: str, **_: object) -> httpx.Response:
        self.calls.append(url)
        self.threads.append(threading.current_thread())
        request = httpx.Request(method, url)

        for client_id, assets in self.assets.items():
            if url == listing_url(client_id):
                entries = [{"name": name, "id": asset_id} for name, asset_id in assets.items()]
                return httpx.Response(200, json=entries, request=request)

        return httpx.Response(404, request=request)


def listing_url(client_id: str) -> str:
    return f"{API}/oauth2/applications/{client_id}/assets"


@pytest.fixture(autouse=True)
def listing(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeListing]:
    fake = FakeListing()
    monkeypatch.setattr(httpx, "request", fake.request)
    forget_assets()
    yield fake
    forget_assets()


@pytest.fixture(autouse=True)
def collected() -> Iterator[None]:
    gc.collect()
    gc.disable()
    yield
    gc.enable()
    gc.collect()


@pytest.mark.parametrize(
    ("status", "answer", "expected"),
    [
        (200, {"name": "App", "icon": "abc"}, ("App", f"{ICON_CDN}/{CLIENT}/abc.png")),
        (200, {"name": "App", "icon": None}, ("App", "")),
        (200, ["odd"], ("", "")),
        (404, {"message": "Unknown Application"}, None),
    ],
)
def test_an_application_is_looked_up_without_a_token(
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    answer: object,
    expected: tuple[str, str] | None,
):
    sent: list[tuple[str, dict[str, object]]] = []

    def request(method: str, url: str, **options: object) -> httpx.Response:
        sent.append((url, options))
        return httpx.Response(status, json=answer, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "request", request)

    if expected is None:
        with pytest.raises(httpx.HTTPStatusError):
            application(CLIENT)
    else:
        assert application(CLIENT) == expected

    assert sent == [(f"{API}/applications/{CLIENT}/rpc", {"timeout": TIMEOUT})]


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(images_module, "DEBOUNCE_MS", 1)


@pytest.fixture
def changes() -> list[None]:
    return []


@pytest.fixture
def images(root: tk.Tk, tmp_path: Path, web: FakeWeb, changes: list[None]) -> ImageStore:
    web.routes = {URL: png("green"), LOGO: png("red"), OTHER_LOGO: png("blue")}
    return ImageStore(tmp_path, root, lambda: changes.append(None))


def png(colour: str) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), colour).save(buffer, "PNG")
    return buffer.getvalue()


def settle(root: tk.Tk, images: ImageStore) -> None:
    deadline = time.monotonic() + 5

    while images.timer is not None or images.pending:
        assert time.monotonic() < deadline, "the load never finished"
        root.update()
        time.sleep(0.01)


def colour(root: tk.Tk, image: object, x: int, y: int) -> tuple[int, int, int]:
    red, green, blue = root.tk.call(str(image), "get", x, y)
    return int(red), int(green), int(blue)


def transparent(root: tk.Tk, image: object, x: int, y: int) -> bool:
    return bool(root.tk.call(str(image), "transparency", "get", x, y))


def test_an_asset_name_loads_through_the_asset_list(
    root: tk.Tk,
    images: ImageStore,
    listing: FakeListing,
    web: FakeWeb,
    changes: list[None],
):
    assert images.rounded("logo", 48, 8, CLIENT) is None
    assert not images.has_failed("logo", 48, 8, CLIENT)
    settle(root, images)
    image = images.rounded("logo", 48, 8, CLIENT)

    assert image is not None
    assert colour(root, image, 24, 24) == (255, 0, 0)
    assert listing.calls == [listing_url(CLIENT)]
    assert web.calls == [LOGO]
    assert changes == [None]


def test_an_unknown_asset_name_fails_without_a_download(
    root: tk.Tk,
    images: ImageStore,
    web: FakeWeb,
    changes: list[None],
):
    images.rounded("missing", 48, 8, CLIENT)
    settle(root, images)

    assert images.has_failed("missing", 48, 8, CLIENT)
    assert images.rounded("missing", 48, 8, CLIENT) is None
    assert web.calls == []
    assert changes == [None]


@pytest.mark.parametrize("client_id", ["", "123"])
def test_an_asset_name_without_a_whole_client_id_fails_without_any_request(
    root: tk.Tk,
    images: ImageStore,
    listing: FakeListing,
    web: FakeWeb,
    client_id: str,
):
    images.rounded("logo", 48, 8, client_id)
    settle(root, images)

    assert images.has_failed("logo", 48, 8, client_id)
    assert listing.calls == []
    assert web.calls == []


def test_a_listing_that_fails_marks_the_image_failed(
    root: tk.Tk,
    images: ImageStore,
    listing: FakeListing,
    web: FakeWeb,
):
    listing.assets.clear()

    images.rounded("logo", 48, 8, CLIENT)
    settle(root, images)

    assert images.has_failed("logo", 48, 8, CLIENT)
    assert listing.calls == [listing_url(CLIENT)]
    assert web.calls == []


def test_failed_names_can_be_retried_at_once_but_failed_urls_wait(
    root: tk.Tk, images: ImageStore, listing: FakeListing, web: FakeWeb
):
    broken = "https://cdn.example.com/missing.png"
    images.rounded("new", 48, 8, CLIENT)
    images.rounded(broken, 48, 8, CLIENT)
    settle(root, images)
    assert images.has_failed("new", 48, 8, CLIENT)
    listing.assets[CLIENT]["new"] = "111"
    forget_assets()

    images.retry_names()

    assert not images.has_failed("new", 48, 8, CLIENT)
    assert images.has_failed(broken, 48, 8, CLIENT)
    images.rounded("new", 48, 8, CLIENT)
    settle(root, images)
    assert images.rounded("new", 48, 8, CLIENT) is not None
    assert web.calls.count(broken) == 1


def test_one_name_in_two_applications_is_two_images(root: tk.Tk, images: ImageStore):
    images.rounded("logo", 48, 8, CLIENT)
    images.rounded("logo", 48, 8, OTHER_CLIENT)
    settle(root, images)
    first = images.rounded("logo", 48, 8, CLIENT)
    second = images.rounded("logo", 48, 8, OTHER_CLIENT)

    assert colour(root, first, 24, 24) == (255, 0, 0)
    assert colour(root, second, 24, 24) == (0, 0, 255)


def test_a_name_failing_in_one_application_does_not_fail_in_another(
    root: tk.Tk,
    images: ImageStore,
    listing: FakeListing,
):
    listing.assets[CLIENT].clear()

    images.rounded("logo", 48, 8, CLIENT)
    images.rounded("logo", 48, 8, OTHER_CLIENT)
    settle(root, images)

    assert images.has_failed("logo", 48, 8, CLIENT)
    assert not images.has_failed("logo", 48, 8, OTHER_CLIENT)
    assert images.rounded("logo", 48, 8, OTHER_CLIENT) is not None


def test_the_asset_lookup_runs_off_the_tk_thread(
    root: tk.Tk,
    images: ImageStore,
    listing: FakeListing,
):
    images.rounded("logo", 48, 8, CLIENT)
    settle(root, images)

    assert len(listing.threads) == 1
    assert listing.threads[0] is not threading.current_thread()


def test_a_url_is_one_image_whatever_the_client_id(
    root: tk.Tk,
    images: ImageStore,
    listing: FakeListing,
    web: FakeWeb,
):
    images.rounded(URL, 48, 8, CLIENT)
    settle(root, images)
    image = images.rounded(URL, 48, 8, CLIENT)

    assert image is not None
    assert images.rounded(URL, 48, 8, OTHER_CLIENT) is image
    assert images.rounded(URL, 48, 8) is image
    assert listing.calls == []
    assert web.calls == [URL]


@pytest.mark.parametrize("size", [24, 25])
def test_a_radius_as_large_as_the_size_gives_a_circle(
    root: tk.Tk,
    images: ImageStore,
    size: int,
):
    images.rounded("logo", size, size, CLIENT)
    settle(root, images)
    image = images.rounded("logo", size, size, CLIENT)
    far, middle, near = size - 1, size // 2, size // 12

    assert image is not None
    assert all(transparent(root, image, x, y) for x in (0, far) for y in (0, far))
    assert transparent(root, image, near, near)
    assert not any(
        transparent(root, image, x, y)
        for x, y in ((0, middle), (far, middle), (middle, 0), (middle, far))
    )

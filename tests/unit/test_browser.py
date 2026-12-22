import json
import re
import struct
import sys
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from discord_profile_studio.browser import host, manifest
from discord_profile_studio.cli import app
from discord_profile_studio.core.exceptions import ConfigError
from discord_profile_studio.models import Favourite
from discord_profile_studio.storage.repository import FavouriteRepository
from tests.conftest import DiscordIpc

EXTENSION = Path(__file__).parents[2] / "extension"


def frame(message: object) -> bytes:
    body = json.dumps(message).encode()
    return struct.pack("=I", len(body)) + body


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(manifest, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(manifest, "REGISTRY_KEY", r"Software\DiscordProfileStudioTest\Host")
    monkeypatch.setattr(manifest, "_script", lambda: "/opt/dps-browser-host")
    return tmp_path


@pytest.mark.usefixtures("home")
def test_install_writes_a_manifest_for_our_extension_and_remove_takes_it_back():
    runner = CliRunner()
    result = runner.invoke(app, ["browser", "install"])

    assert result.exit_code == 0, result.output
    path = manifest.manifest_file()
    written = json.loads(path.read_text(encoding="utf-8"))
    assert written["name"] == path.stem
    assert written["path"] == "/opt/dps-browser-host"
    assert written["allowed_extensions"] == [manifest.EXTENSION_ID]

    assert "can no longer" in runner.invoke(app, ["browser", "remove"]).output
    assert not path.exists()
    assert "was not set up" in runner.invoke(app, ["browser", "remove"]).output


@pytest.mark.windows
@pytest.mark.usefixtures("home")
def test_install_registers_the_manifest_on_windows():
    if sys.platform == "win32":
        import winreg  # noqa: PLC0415

        path = manifest.install()

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, manifest.REGISTRY_KEY) as key:
            assert winreg.QueryValueEx(key, "")[0] == str(path)

        manifest.remove()

        with pytest.raises(FileNotFoundError):
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, manifest.REGISTRY_KEY)


def test_install_needs_the_host_script(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(manifest.shutil, "which", lambda *_, **__: None)

    with pytest.raises(ConfigError, match="cannot find dps-browser-host"):
        manifest.install()


def test_the_extension_uses_the_same_names():
    declared = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))
    assert declared["browser_specific_settings"]["gecko"]["id"] == manifest.EXTENSION_ID

    for script in ("background.js", "popup.js"):
        assert f'"{manifest.HOST}"' in (EXTENSION / script).read_text(encoding="utf-8")


def test_the_extension_asks_for_no_site_on_install():
    declared = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))
    assert not [name for name in declared["permissions"] if re.search(r"[:*<]", name)]


@pytest.mark.parametrize(
    "tail",
    [
        pytest.param(b"", id="end"),
        pytest.param(b"\x01\x00", id="cut-length"),
        pytest.param(frame({"cmd": "clear"})[:-1], id="cut-body"),
        pytest.param(struct.pack("=I", 5) + b"{oops", id="not-json"),
        pytest.param(struct.pack("=I", host.MAX_MESSAGE + 1) + b"{}", id="too-long"),
    ],
)
def test_reading_stops_at_the_end_or_at_a_broken_message(tail: bytes):
    assert list(host.read(BytesIO(frame({"cmd": "favourites"}) + tail))) == [{"cmd": "favourites"}]


@pytest.mark.posix
def test_the_host_shows_a_presence_until_the_browser_closes_it(
    store: Path, favourite: Favourite, discord_ipc: DiscordIpc, monkeypatch: pytest.MonkeyPatch
):
    favourite.presence.client_id = "123456789012345678"
    FavouriteRepository(store).add(favourite)
    request = {"cmd": "show", "favourite": "Coding", "presence": {"details": "Пісня"}}
    output = BytesIO()
    monkeypatch.setattr(host, "favourites_file", lambda: store)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=BytesIO(frame(request))))
    monkeypatch.setattr(sys, "stdout", SimpleNamespace(buffer=output))

    host.main()

    assert output.getvalue() == frame({"shown": True})
    assert discord_ipc.activities[-1]["details"] == "Пісня"

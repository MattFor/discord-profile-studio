import json
import re
import struct
import subprocess
import sys
import sysconfig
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
from discord_profile_studio.system.native_messaging import FolderHosts, backend
from tests.conftest import DiscordIpc

EXTENSION = Path(__file__).parents[2] / "extension"


def frame(message: object) -> bytes:
    body = json.dumps(message).encode()
    return struct.pack("=I", len(body)) + body


@pytest.fixture
def scripts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # The first call reads Python's own folders, so it comes before they are replaced
    sysconfig.get_config_vars()

    def folder(name: str, scheme: str) -> str:
        assert name == "scripts"
        return str(tmp_path / scheme)

    monkeypatch.setattr(sysconfig, "get_path", folder)
    return tmp_path


def host_script(folder: Path) -> Path:
    path = folder / f"{manifest.SCRIPT}{sysconfig.get_config_var('EXE') or ''}"
    path.parent.mkdir(exist_ok=True)
    path.touch()
    return path


def test_install_writes_a_manifest_for_our_extension_and_remove_takes_it_back(
    scripts: Path, monkeypatch: pytest.MonkeyPatch
):
    script = host_script(scripts / sysconfig.get_default_scheme())
    hosts = FolderHosts(scripts / "hosts")
    monkeypatch.setattr(manifest, "backend", lambda: hosts)
    runner = CliRunner()
    result = runner.invoke(app, ["browser", "install"])

    assert result.exit_code == 0, result.output
    path = scripts / "hosts" / "discord_profile_studio.json"
    written = json.loads(path.read_text(encoding="utf-8"))
    assert written["name"] == path.stem
    assert written["path"] == str(script)
    assert written["allowed_extensions"] == [manifest.EXTENSION_ID]

    assert "can no longer" in runner.invoke(app, ["browser", "remove"]).output
    assert not path.exists()
    assert "was not set up" in runner.invoke(app, ["browser", "remove"]).output


def test_install_finds_the_script_of_a_user_install(scripts: Path):
    script = host_script(scripts / sysconfig.get_preferred_scheme("user"))

    assert manifest.host_script() == str(script)


def test_install_ignores_a_script_in_the_current_folder(
    scripts: Path, monkeypatch: pytest.MonkeyPatch
):
    host_script(scripts)
    monkeypatch.chdir(scripts)
    monkeypatch.setenv("PATH", str(scripts))

    with pytest.raises(ConfigError, match="cannot find dps-browser-host"):
        manifest.host_script()


@pytest.mark.linux
def test_linux_browsers_look_in_the_folder_of_mozilla(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    assert backend().folder == tmp_path / ".mozilla" / "native-messaging-hosts"


@pytest.mark.macos
def test_macos_browsers_look_in_the_folder_of_mozilla(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    library = tmp_path / "Library" / "Application Support"

    assert backend().folder == library / "Mozilla" / "NativeMessagingHosts"


@pytest.mark.windows
def test_windows_browsers_find_the_manifest_through_the_registry(tmp_path: Path):
    if sys.platform == "win32":
        import winreg  # noqa: PLC0415

        from discord_profile_studio.system.native_messaging.windows import (  # noqa: PLC0415
            RegistryHosts,
        )

        hosts = backend()
        assert isinstance(hosts, RegistryHosts)
        assert hosts.key == r"Software\Mozilla\NativeMessagingHosts"

        hosts = RegistryHosts(tmp_path, key="DPS-Test-DoNotUse")
        path = hosts.install("host", "{}")

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"DPS-Test-DoNotUse\host") as key:
            assert winreg.QueryValueEx(key, "")[0] == str(path)

        assert hosts.remove("host")
        assert not hosts.remove("host")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, "DPS-Test-DoNotUse")


def test_the_extension_uses_the_same_names():
    declared = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))
    assert declared["browser_specific_settings"]["gecko"]["id"] == manifest.EXTENSION_ID

    for script in ("background.js", "popup.js"):
        assert f"'{manifest.HOST}'" in (EXTENSION / script).read_text(encoding="utf-8")


def test_the_extension_asks_for_no_site_on_install():
    declared = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))
    assert not [name for name in declared["permissions"] if re.search(r"[:*<]", name)]


@pytest.mark.parametrize(
    "tail",
    [
        pytest.param(b"", id="end"),
        pytest.param(b"\x01\x00", id="cut-length"),
        pytest.param(frame({"cmd": "clear"})[:-1], id="cut-body"),
        pytest.param(struct.pack("=I", host.MAX_MESSAGE + 1) + b"{}", id="too-long"),
    ],
)
def test_reading_stops_at_the_end_or_at_a_broken_message(tail: bytes):
    assert list(host.read(BytesIO(frame({"cmd": "clear"}) + tail))) == [b'{"cmd": "clear"}']


@pytest.mark.parametrize(
    ("module", "sent", "received"),
    [
        pytest.param(
            "from discord_profile_studio.browser.host import main; main()",
            frame({"cmd": "Пісня"}) + struct.pack("=I", 5) + b"{oops" + frame({"cmd": "clear"}),
            frame({"shown": False}),
            id="host",
        ),
        pytest.param(
            "from discord_profile_studio.cli.app import app; app(['presence', 'pipe'])",
            '{"cmd": "Пісня"}\n{oops\n{"cmd": "clear"}\n'.encode(),
            b'{"shown": false}',
            id="pipe",
        ),
    ],
)
def test_a_real_process_answers_every_request_in_utf_8(module: str, sent: bytes, received: bytes):
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", module], input=sent, capture_output=True, check=True, timeout=60
    )

    assert json.dumps("unknown command 'Пісня'")[1:-1].encode() in result.stdout
    assert b"not valid JSON" in result.stdout
    assert result.stdout.rstrip(b"\r\n").endswith(received)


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

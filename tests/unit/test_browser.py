import base64
import hashlib
import json
import re
import struct
import subprocess
import sys
import sysconfig
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from typer.testing import CliRunner

from discord_profile_studio.browser import host, manifest
from discord_profile_studio.cli import app
from discord_profile_studio.core.exceptions import ConfigError
from discord_profile_studio.models import Favourite
from discord_profile_studio.storage.repository import FavouriteRepository
from discord_profile_studio.system.native_messaging import (
    FolderHosts,
    chromium,
    factory,
    firefox,
)
from tests.conftest import DiscordIpc

ROOT = Path(__file__).parents[2]
EXTENSION = ROOT / "extension"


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


def test_install_writes_a_manifest_for_each_browser_and_remove_takes_all_back(
    scripts: Path, monkeypatch: pytest.MonkeyPatch
):
    script = host_script(scripts / sysconfig.get_default_scheme())
    vivaldi = scripts / "vivaldi"
    vivaldi.mkdir()
    chrome = [
        FolderHosts(scripts / "vivaldi-hosts", vivaldi),
        FolderHosts(scripts / "opera-hosts", scripts / "opera"),
    ]
    monkeypatch.setattr(manifest, "firefox", lambda: FolderHosts(scripts / "hosts"))
    monkeypatch.setattr(manifest, "chromium", lambda: chrome)
    runner = CliRunner()
    result = runner.invoke(app, ["browser", "install"])

    assert result.exit_code == 0, result.output
    name = "discord_profile_studio.json"
    paths = [scripts / "hosts" / name, scripts / "vivaldi-hosts" / name]
    assert sorted(scripts.rglob(name)) == sorted(paths)
    mozilla, chromium = (json.loads(path.read_text(encoding="utf-8")) for path in paths)
    assert mozilla["name"] == chromium["name"] == manifest.HOST
    assert mozilla["path"] == chromium["path"] == str(script)
    assert mozilla["allowed_extensions"] == [manifest.EXTENSION_ID]
    assert chromium["allowed_origins"] == [f"chrome-extension://{manifest.CHROME_EXTENSION_ID}/"]
    # Firefox refuses a manifest with a field it does not know
    assert "allowed_origins" not in mozilla

    # A browser that was removed after the installation leaves nothing behind
    vivaldi.rmdir()
    assert "can no longer" in runner.invoke(app, ["browser", "remove"]).output
    assert not list(scripts.rglob(name))
    assert "was not set up" in runner.invoke(app, ["browser", "remove"]).output


def test_install_finds_the_script_of_a_user_install(scripts: Path):
    script = host_script(scripts / sysconfig.get_preferred_scheme("user"))

    assert manifest.host_script() == str(script)


@pytest.mark.skipif(sys.platform == "win32", reason="an AppImage is for Linux")
def test_an_appimage_gets_a_link_with_the_name_of_the_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(manifest, "data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(manifest, "firefox", lambda: FolderHosts(tmp_path / "hosts"))
    monkeypatch.setattr(manifest, "chromium", list)

    # The second one is a newer file, at another place
    for image in (tmp_path / "old.AppImage", tmp_path / "new.AppImage"):
        monkeypatch.setattr(manifest, "appimage", lambda image=image: str(image))
        link = Path(manifest.host_script())
        assert (link.name, link.readlink()) == (manifest.SCRIPT, image)

    manifest.remove()
    assert not link.is_symlink()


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

    assert firefox().folder == tmp_path / ".mozilla" / "native-messaging-hosts"
    assert firefox().wanted()


@pytest.mark.macos
def test_macos_browsers_look_in_the_folder_of_mozilla(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    library = tmp_path / "Library" / "Application Support"

    assert firefox().folder == library / "Mozilla" / "NativeMessagingHosts"
    assert firefox().wanted()


@pytest.mark.posix
@pytest.mark.parametrize(
    ("platform", "root", "chrome"),
    [
        pytest.param("linux", ".config", "google-chrome", id="linux"),
        pytest.param("darwin", "Library/Application Support", "Google/Chrome", id="macos"),
    ],
)
def test_browsers_of_chromium_look_in_their_own_folder_or_in_the_one_of_chrome(
    platform: str, root: str, chrome: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(factory, "user_config_path", lambda: tmp_path / ".config")
    monkeypatch.setattr(sys, "platform", platform)
    assert len(chromium()) == 6
    assert not [hosts for hosts in chromium() if hosts.wanted()]

    brave = tmp_path / root / "BraveSoftware" / "Brave-Browser"
    brave.mkdir(parents=True)
    assert [hosts.folder for hosts in chromium() if hosts.wanted()] == [
        tmp_path / root / chrome / "NativeMessagingHosts",
        brave / "NativeMessagingHosts",
    ]


@pytest.mark.windows
def test_windows_browsers_find_the_manifest_through_the_registry(tmp_path: Path):
    if sys.platform == "win32":
        import winreg  # noqa: PLC0415

        from discord_profile_studio.system.native_messaging.windows import (  # noqa: PLC0415
            RegistryHosts,
        )

        mozilla = firefox()
        (chrome,) = chromium()
        assert isinstance(mozilla, RegistryHosts)
        assert isinstance(chrome, RegistryHosts)
        assert mozilla.key == r"Software\Mozilla\NativeMessagingHosts"
        assert chrome.key == r"Software\Google\Chrome\NativeMessagingHosts"
        assert mozilla.path("host") != chrome.path("host")
        assert chrome.wanted()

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
    assert "host_permissions" not in declared


# Mozilla signs a version once: a change to the extension needs a new version, then its signature
def test_the_signed_extension_is_the_source_of_its_version():
    with ZipFile(ROOT / "site/download/discord-profile-studio.xpi") as archive:
        names = [name for name in archive.namelist() if not name.startswith("META-INF/")]
        signed = {name: archive.read(name) for name in names}

    source = {path.name: path.read_bytes() for path in EXTENSION.iterdir()}
    assert "META-INF/mozilla.rsa" in archive.namelist()
    manifests = [json.loads(files.pop("manifest.json")) for files in (signed, source)]

    if manifests[0]["version"] == manifests[1]["version"]:
        assert manifests[0] == manifests[1]
        assert signed == source


def test_the_build_packs_the_extension_for_firefox_and_for_chrome(tmp_path: Path):
    build = [sys.executable, str(ROOT / "tools" / "extension.py")]
    subprocess.run(build, cwd=tmp_path, check=True)  # noqa: S603
    packed = {path.name: path.read_bytes() for path in (tmp_path / "dist").iterdir()}
    assert sorted(packed) == ["discord-profile-studio-chrome.zip", "discord-profile-studio.xpi"]

    files: dict[str, dict[str, bytes]] = {}

    for name, data in packed.items():
        with ZipFile(BytesIO(data)) as archive:
            assert archive.namelist() == sorted(path.name for path in EXTENSION.iterdir())
            # No time or system of this machine, so that the checksum is the same everywhere
            assert {(info.date_time[0], info.create_system) for info in archive.infolist()} == {
                (1980, 3)
            }
            files[name] = {item: archive.read(item) for item in archive.namelist()}

    chrome, mozilla = (
        json.loads(files[name].pop("manifest.json").decode()) for name in sorted(files)
    )
    source = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))
    assert files["discord-profile-studio.xpi"] == files["discord-profile-studio-chrome.zip"]
    assert mozilla == source
    # Chrome before 121 refuses background.scripts
    assert chrome["background"] == {"service_worker": "background.js"}
    assert chrome.keys() - source.keys() == {"key", "minimum_chrome_version"}
    assert source.keys() - chrome.keys() == {"browser_specific_settings"}

    # Chrome makes the ID from the key: the start of its SHA-256, with the letters a to p
    digest = hashlib.sha256(base64.b64decode(chrome["key"])).hexdigest()[:32]
    letters = str.maketrans("0123456789abcdef", "abcdefghijklmnop")
    assert digest.translate(letters) == manifest.CHROME_EXTENSION_ID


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

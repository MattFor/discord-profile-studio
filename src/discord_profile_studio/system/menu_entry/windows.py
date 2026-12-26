import ctypes
import subprocess
import uuid
from ctypes import wintypes
from pathlib import Path

from discord_profile_studio.assets import ICON_WINDOWS
from discord_profile_studio.core.paths import data_dir, write_atomic
from discord_profile_studio.system.launcher import APP_ID, TITLE, window_command
from discord_profile_studio.system.menu_entry.base import MenuEntry

PROGRAMS = "{A77F5D77-2E2B-44C3-A6A2-ABA601054A51}"
SHELL_LINK = "{00021401-0000-0000-C000-000000000046}"
I_SHELL_LINK = "{000214F9-0000-0000-C000-000000000046}"
I_PERSIST_FILE = "{0000010B-0000-0000-C000-000000000046}"
I_PROPERTY_STORE = "{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}"
APP_USER_MODEL = "{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"
APP_USER_MODEL_ID = 5
IN_PROCESS = 1
VT_LPWSTR = 31

# The places of the methods in their COM interfaces
QUERY_INTERFACE, RELEASE = 0, 2
SET_DESCRIPTION, SET_ARGUMENTS, SET_ICON, SET_PATH = 7, 11, 17, 20
SAVE = 6
SET_VALUE, COMMIT = 6, 7


class _Key(ctypes.Structure):
    _fields_ = (("format", ctypes.c_byte * 16), ("id", wintypes.DWORD))


class _Text(ctypes.Structure):
    _fields_ = (
        ("kind", ctypes.c_ushort),
        ("reserved", ctypes.c_ushort * 3),
        ("text", ctypes.c_wchar_p),
        ("unused", ctypes.c_void_p),
    )


def _guid(text: str) -> ctypes.Array[ctypes.c_byte]:
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


# Raises OSError when the method fails
def _call(this: ctypes.c_void_p, method: int, *arguments: object) -> None:
    kinds = [
        ctypes.c_wchar_p
        if isinstance(a, str)
        else ctypes.c_int
        if isinstance(a, int)
        else ctypes.c_void_p
        for a in arguments
    ]
    ctypes.WINFUNCTYPE(ctypes.HRESULT, *kinds)(method, "method")(this, *arguments)


def _interface(this: ctypes.c_void_p, name: str) -> ctypes.c_void_p:
    found = ctypes.c_void_p()
    _call(this, QUERY_INTERFACE, ctypes.byref(_guid(name)), ctypes.byref(found))
    return found


def _release(this: ctypes.c_void_p) -> None:
    ctypes.WINFUNCTYPE(wintypes.ULONG)(RELEASE, "Release")(this)


# The user can move the folder, so Windows is asked for it
def _programs() -> Path:
    found = ctypes.c_wchar_p()
    ctypes.oledll.shell32.SHGetKnownFolderPath(
        ctypes.byref(_guid(PROGRAMS)), 0, None, ctypes.byref(found)
    )
    path = Path(str(found.value))
    ctypes.windll.ole32.CoTaskMemFree(found)
    return path


# Through COM and not a script host, which loses letters outside the system's code page
def _write_shortcut(path: Path, command: list[str], icon: Path) -> None:
    ole32 = ctypes.oledll.ole32
    ole32.CoInitialize(None)
    link = ctypes.c_void_p()

    try:
        ole32.CoCreateInstance(
            ctypes.byref(_guid(SHELL_LINK)),
            None,
            IN_PROCESS,
            ctypes.byref(_guid(I_SHELL_LINK)),
            ctypes.byref(link),
        )
        _call(link, SET_PATH, command[0])
        _call(link, SET_ARGUMENTS, subprocess.list2cmdline(command[1:]))
        _call(link, SET_DESCRIPTION, "Design Discord Rich Presence and profile widgets")
        _call(link, SET_ICON, str(icon), 0)

        # The ID that the window sets too, or a pinned entry gets a second button in the taskbar
        store = _interface(link, I_PROPERTY_STORE)
        key = _Key(_guid(APP_USER_MODEL), APP_USER_MODEL_ID)
        _call(store, SET_VALUE, ctypes.byref(key), ctypes.byref(_Text(VT_LPWSTR, text=APP_ID)))
        _call(store, COMMIT)
        _release(store)

        file = _interface(link, I_PERSIST_FILE)
        _call(file, SAVE, str(path), 1)
        _release(file)
    finally:
        if link:
            _release(link)

        ctypes.windll.ole32.CoUninitialize()


class WindowsMenu(MenuEntry):
    def __init__(self, programs: Path | None = None, data: Path | None = None) -> None:
        self.shortcut: Path = (programs or _programs()) / f"{TITLE}.lnk"
        self.icon: Path = (data or data_dir()) / "icon.ico"

    def install(self) -> Path:
        self.icon.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(self.icon, ICON_WINDOWS.read_bytes())
        self.shortcut.parent.mkdir(parents=True, exist_ok=True)
        _write_shortcut(self.shortcut, window_command(), self.icon)
        return self.shortcut

    def remove(self) -> bool:
        found = self.shortcut.exists()
        self.shortcut.unlink(missing_ok=True)
        self.icon.unlink(missing_ok=True)
        return found

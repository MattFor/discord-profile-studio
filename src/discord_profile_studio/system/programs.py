import ctypes
import subprocess
import sys
from pathlib import Path

from discord_profile_studio.core.exceptions import StudioError

PROC = Path("/proc")
TH32CS_SNAPPROCESS = 0x2
INVALID = ctypes.c_void_p(-1).value
TIMEOUT = 5.0


# blender for Blender.exe, /usr/bin/blender and C:\Apps\blender.exe
def plain(name: str) -> str:
    return name.replace("\\", "/").rpartition("/")[2].strip().casefold().removesuffix(".exe")


# The names of the programs that run, each as plain() writes it
def running() -> set[str]:
    if sys.platform == "win32":
        found = _windows()
    elif sys.platform == "darwin":
        found = _macos()
    else:
        found = _linux()

    return {plain(name) for name in found} - {""}


# The kernel cuts its name after 15 characters. The command has the whole one, and the one of a
# Windows program under Wine
def _linux() -> list[str]:
    found: list[str] = []

    for folder in PROC.glob("[0-9]*"):
        try:
            found.append((folder / "comm").read_text(errors="replace"))
            command = (folder / "cmdline").read_bytes().split(b"\0")[0]
        except OSError:
            continue  # It has ended

        found.append(command.decode(errors="replace"))

    return found


def _macos() -> list[str]:
    try:
        done = subprocess.run(
            ["/bin/ps", "-axco", "comm="],
            capture_output=True,
            text=True,
            errors="replace",
            check=True,
            timeout=TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as e:
        msg = f"cannot list the programs that run: {e}"
        raise StudioError(msg) from e

    return done.stdout.splitlines()


class _Entry(ctypes.Structure):
    _fields_ = (
        ("dwSize", ctypes.c_uint32),
        ("cntUsage", ctypes.c_uint32),
        ("th32ProcessID", ctypes.c_uint32),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", ctypes.c_uint32),
        ("cntThreads", ctypes.c_uint32),
        ("th32ParentProcessID", ctypes.c_uint32),
        ("pcPriClassBase", ctypes.c_int32),
        ("dwFlags", ctypes.c_uint32),
        ("szExeFile", ctypes.c_wchar * 260),
    )


def _windows() -> list[str]:
    if sys.platform != "win32":
        return []

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]

    for name in ("Process32FirstW", "Process32NextW"):
        getattr(kernel, name).argtypes = [ctypes.c_void_p, ctypes.POINTER(_Entry)]

    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    snapshot = kernel.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)

    if snapshot in {None, INVALID}:
        msg = f"cannot list the programs that run: {ctypes.WinError(ctypes.get_last_error())}"
        raise StudioError(msg)

    entry = _Entry(dwSize=ctypes.sizeof(_Entry))
    found: list[str] = []

    try:
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))

        while more:
            found.append(entry.szExeFile)
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)

    return found

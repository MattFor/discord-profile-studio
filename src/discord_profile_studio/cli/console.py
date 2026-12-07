import io
import shutil
import subprocess
import sys
from typing import NoReturn, cast

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from discord_profile_studio.auth.redaction import scrub

FILE_TYPE_PIPE = 3
FILE_NAME_INFO = 2
PIPE_NAME_BUFFER = 1024

console = Console()
# Errors, warnings and the words around a prompt, so a redirected stdout holds only the output
err_console = Console(stderr=True)


def table(title: str, columns: list[str]) -> Table:
    result = Table(title=title, title_justify="left", header_style="bold")

    for column in columns:
        result.add_column(column)

    return result


# Soft-wrapped: a long path stays one line in a pipe instead of breaking at 80 columns
def error(message: str) -> None:
    err_console.print(f"[bold red]error[/bold red] {escape(message)}", soft_wrap=True)


def warning(message: str) -> None:
    err_console.print(f"[bold yellow]warning[/bold yellow] {escape(message)}", soft_wrap=True)


def success(message: str) -> None:
    console.print(f"[bold green]ok[/bold green] {escape(message)}", soft_wrap=True)


def note(message: str) -> None:
    err_console.print(message, markup=False, highlight=False, soft_wrap=True)


# User data printed as is: no markup, no colouring, no wrapping
def line(text: str) -> None:
    console.print(text, markup=False, highlight=False, soft_wrap=True)


def fail(message: str) -> NoReturn:
    error(message)

    raise typer.Exit(1)


def describe(problem: OSError | UnicodeDecodeError) -> str:
    if isinstance(problem, UnicodeDecodeError):
        return f"cannot read a file that is not UTF-8 text: {problem}"

    if problem.strerror and problem.filename:
        return scrub(f"{problem.filename}: {problem.strerror}")

    return scrub(str(problem))


def _unicode(encoding: str | None) -> bool:
    return (encoding or "").lower().replace("-", "").replace("_", "") in {"utf8", "utf16"}


# ASCII-escaped where the stream cannot take every character, so the JSON stays lossless
def print_json(data: object) -> None:
    console.print_json(data=data, ensure_ascii=not _unicode(console.encoding))


# A Windows pipe or redirect gets the ANSI code page; a name it cannot encode must not crash
def safe_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper) and not _unicode(stream.encoding):
            stream.reconfigure(errors="replace")


def _is_msys_pty_name(name: str | None) -> bool:
    if not name:
        return False

    lower = name.casefold()
    return lower.startswith(("\\msys-", "\\cygwin-")) and "-pty" in lower and "-master" in lower


# Git Bash (Mintty) uses an MSYS2 named pipe where isatty() is False and msvcrt.getwch() fails
def _pipe_name(stream: object) -> str | None:
    if sys.platform != "win32" or stream is None:
        return None

    import ctypes  # noqa: PLC0415
    import msvcrt  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    fileno = getattr(stream, "fileno", None)

    if not callable(fileno):
        return None

    try:
        handle = msvcrt.get_osfhandle(cast("int", fileno()))
    except (OSError, ValueError, io.UnsupportedOperation):
        return None

    kernel32 = ctypes.windll.kernel32
    get_file_type = kernel32.GetFileType
    get_file_type.argtypes = [wintypes.HANDLE]
    get_file_type.restype = wintypes.DWORD

    if get_file_type(handle) != FILE_TYPE_PIPE:
        return None

    get_info = kernel32.GetFileInformationByHandleEx
    get_info.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    get_info.restype = wintypes.BOOL

    buffer = ctypes.create_string_buffer(PIPE_NAME_BUFFER)

    if not get_info(handle, FILE_NAME_INFO, buffer, len(buffer)):
        return None

    length = min(int.from_bytes(buffer.raw[:4], "little"), len(buffer) - 4)
    return buffer.raw[4 : 4 + length].decode("utf-16-le", errors="replace")


def _msys_pty(stream: object) -> bool:
    return _is_msys_pty_name(_pipe_name(stream))


def _stty(mode: str) -> bool:
    stty = shutil.which("stty")

    if stty is None:
        return False

    result = subprocess.run(  # noqa: S603
        [stty, mode],
        stdin=sys.stdin,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def _read_msys(text: str, *, secret: bool) -> str:
    if secret and not _stty("-echo"):
        fail("cannot hide input in this terminal; run in Windows Terminal, PowerShell or cmd")

    try:
        sys.stderr.write(f"{text}: ")
        sys.stderr.flush()
        raw = sys.stdin.readline() if sys.stdin is not None else ""
    finally:
        if secret:
            _stty("echo")
            sys.stderr.write("\n")
            sys.stderr.flush()

    if not raw:
        raise typer.Abort

    return raw.rstrip("\r\n")


def _ask_msys(text: str, *, secret: bool = False, confirm: bool = False) -> str:
    while True:
        first = _read_msys(text, secret=secret)

        if not first:
            continue

        if not confirm:
            return first

        second = _read_msys("Repeat for confirmation", secret=secret)

        if first == second:
            return first

        sys.stderr.write("Error: The two entered values do not match.\n")
        sys.stderr.flush()


def _confirm_msys(text: str) -> bool:
    while True:
        sys.stderr.write(f"{text} [y/N]: ")
        sys.stderr.flush()
        raw = sys.stdin.readline() if sys.stdin is not None else ""

        if not raw:
            return False

        answer = raw.strip().casefold()

        if answer in {"", "n", "no"}:
            return False

        if answer in {"y", "yes"}:
            return True

        sys.stderr.write("Error: invalid input\n")
        sys.stderr.flush()


def interactive() -> bool:
    return sys.stdin is not None and (sys.stdin.isatty() or _msys_pty(sys.stdin))


def ask(text: str, *, secret: bool = False, confirm: bool = False) -> str:
    if _msys_pty(sys.stdin):
        return _ask_msys(text, secret=secret, confirm=confirm)

    if interactive():
        answer: str = typer.prompt(text, hide_input=secret, confirmation_prompt=confirm, err=True)
        return answer

    # Piped or closed input: one line from it, where getpass would read the terminal or wait
    value = (sys.stdin.readline() if sys.stdin is not None else "").rstrip("\r\n")

    if not value:
        fail(f"{text[:1].lower()}{text[1:]} is needed, run this in a terminal or pipe it in")

    return value


def confirm(text: str) -> bool:
    if _msys_pty(sys.stdin):
        return _confirm_msys(text)

    if interactive():
        return bool(typer.confirm(text, default=False, err=True))

    raw = sys.stdin.readline() if sys.stdin is not None else ""

    if not raw:
        fail("confirmation is needed, run this in a terminal or pass --yes")

    return raw.strip().casefold() in {"y", "yes"}

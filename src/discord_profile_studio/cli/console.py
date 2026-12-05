import io
import sys
from typing import NoReturn

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from discord_profile_studio.auth.redaction import scrub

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


def interactive() -> bool:
    return sys.stdin is not None and sys.stdin.isatty()


def ask(text: str, *, secret: bool = False, confirm: bool = False) -> str:
    if interactive():
        answer: str = typer.prompt(text, hide_input=secret, confirmation_prompt=confirm, err=True)
        return answer

    # Piped or closed input: one line from it, where getpass would read the terminal or wait
    value = (sys.stdin.readline() if sys.stdin is not None else "").rstrip("\r\n")

    if not value:
        fail(f"{text[:1].lower()}{text[1:]} is needed, run this in a terminal or pipe it in")

    return value

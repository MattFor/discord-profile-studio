from typing import Any

import pytest
import typer.main
from typer.core import TyperGroup
from typer.testing import CliRunner

from discord_profile_studio.cli import app

runner = CliRunner(env={"COLUMNS": "80", "NO_COLOR": "1", "TERM": "dumb"})


def _groups(command: Any, path: tuple[str, ...] = ()) -> list[tuple[str, ...]]:
    if not isinstance(command, TyperGroup):
        return []

    found = [path]

    for name, child in command.commands.items():
        found.extend(_groups(child, (*path, name)))

    return found


@pytest.mark.parametrize("path", _groups(typer.main.get_command(app)), ids=" ".join)
def test_a_command_list_cuts_no_summary_at_80_columns(path: tuple[str, ...]):
    result = runner.invoke(app, [*path, "--help"])

    assert result.exit_code == 0, result.output
    cut = [
        line
        for line in result.output.splitlines()
        if line.rstrip().endswith(("...", "…")) and not line.startswith("Usage:")
    ]
    assert cut == []

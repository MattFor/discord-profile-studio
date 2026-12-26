import io
import re
import sys
from collections.abc import Iterator

import pytest

from discord_profile_studio.core import logging

log = logging.get("discord_profile_studio.test")


@pytest.fixture(autouse=True)
def quiet() -> Iterator[None]:
    logging.setup()
    yield
    logging.setup()


def test_a_quiet_run_words_its_problems_like_the_cli(capsys: pytest.CaptureFixture[str]):
    log.info("connected")
    log.warning("Discord is %s", "gone")

    assert capsys.readouterr().err == "warning Discord is gone\n"


@pytest.mark.parametrize(("verbose", "shown"), [(1, ["info"]), (2, ["info", "debug"])])
def test_each_verbose_flag_shows_one_more_level(
    capsys: pytest.CaptureFixture[str], verbose: int, shown: list[str]
):
    logging.setup(verbose=verbose)
    log.info("info")
    log.debug("debug")

    lines = capsys.readouterr().err.splitlines()
    assert [line.rpartition(": ")[2] for line in lines] == shown
    assert all(
        re.match(r"\[ *\d+\.\d{3}s\] [A-Z]+ +discord_profile_studio\.test: ", x) for x in lines
    )


@pytest.mark.parametrize("verbose", [0, 1])
def test_an_error_keeps_its_trace(capsys: pytest.CaptureFixture[str], verbose: int):
    logging.setup(verbose=verbose)

    try:
        _ = 1 / 0
    except ZeroDivisionError:
        log.exception("could not divide")

    first, *trace = capsys.readouterr().err.splitlines()
    assert first.endswith("could not divide")
    assert trace[0].startswith("Traceback")
    assert trace[-1].startswith("ZeroDivisionError")


def test_a_program_without_a_console_logs_nothing(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sys, "stderr", None)

    log.warning("nobody reads this")


def test_a_console_that_went_away_does_not_stop_the_program(monkeypatch: pytest.MonkeyPatch):
    class Gone(io.StringIO):
        def write(self, _: str) -> int:
            raise BrokenPipeError

    monkeypatch.setattr(sys, "stderr", Gone())

    log.warning("nobody reads this")

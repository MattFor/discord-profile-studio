import tkinter as tk

import pytest

from discord_profile_studio.gui import motion
from discord_profile_studio.gui.motion import Motion, blend
from tests.conftest import Clock, frames


@pytest.fixture
def seen() -> list[float | str]:
    return []


@pytest.fixture
def window(root: tk.Tk) -> tk.Tk:
    root.deiconify()
    root.update()
    return root


def test_colours_blend_from_one_to_the_other():
    assert [blend("#000000", "#ff8000", part) for part in (0, 0.5, 1)] == [
        "#000000",
        "#804000",
        "#ff8000",
    ]


def test_without_motion_everything_lands_at_once(window: tk.Tk, seen: list[float | str]):
    Motion(window).run(seen.append, done=lambda: seen.append("done"))

    assert seen == [1, "done"]


@pytest.mark.usefixtures("clock")
def test_a_hidden_window_does_not_wait_for_a_motion(root: tk.Tk, seen: list[float | str]):
    Motion(root).run(seen.append, done=lambda: seen.append("done"))

    assert seen == [1, "done"]


def test_a_motion_follows_the_clock_to_its_end(
    window: tk.Tk, clock: Clock, seen: list[float | str]
):
    moving = Motion(window)
    moving.run(seen.append, 200, lambda: seen.append("done"))
    frames(window)
    assert moving.running
    assert set(seen) == {0}

    clock.now = 0.1
    frames(window)
    assert seen[-1] == pytest.approx(motion.eased(0.5))

    # However late the last frame is
    clock.now = 9
    frames(window)
    assert seen[-2:] == [1, "done"]
    assert seen.count("done") == 1
    assert not moving.running


def test_a_new_motion_takes_over(window: tk.Tk, clock: Clock, seen: list[float | str]):
    moving = Motion(window)
    moving.run(lambda _: seen.append("old"), done=lambda: seen.append("old done"))
    frames(window)
    seen.clear()

    moving.run(lambda _: seen.append("new"))
    clock.now = 9
    frames(window)

    assert set(seen) == {"new"}


@pytest.mark.usefixtures("clock")
def test_a_motion_can_be_sent_to_its_end(window: tk.Tk, seen: list[float | str]):
    moving = Motion(window)
    moving.run(seen.append, done=lambda: seen.append("done"))

    moving.finish()
    moving.finish()

    assert seen == [0, 1, "done"]


def test_a_motion_goes_with_its_widget(
    window: tk.Tk, clock: Clock, seen: list[float | str], monkeypatch: pytest.MonkeyPatch
):
    errors: list[object] = []
    monkeypatch.setattr(window, "report_callback_exception", lambda *e: errors.append(e))
    label = tk.Label(window)
    label.pack()
    window.update()
    Motion(label).run(seen.append)
    frames(window)
    seen.clear()

    label.destroy()
    clock.now = 9
    frames(window)

    assert seen == []
    assert errors == []

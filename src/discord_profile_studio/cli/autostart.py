import contextlib
from collections.abc import Callable

from discord_profile_studio.core.exceptions import StudioError
from discord_profile_studio.system.autostart import AutostartBackend, backend, supported


def _set(target: AutostartBackend, *, enabled: bool) -> None:
    if enabled:
        target.enable(minimized=True)
    else:
        target.disable()


# The login entry changes first; if storing the setting then fails, the entry goes back
def apply(enabled: bool, store: Callable[[], None]) -> None:
    # Without a backend there is no entry to remove, so switching off only stores the setting
    if not enabled and not supported():
        store()
        return

    target = backend()
    before = target.enabled()
    _set(target, enabled=enabled)

    try:
        store()
    except StudioError:
        with contextlib.suppress(StudioError):
            _set(target, enabled=before)
        raise


def registered() -> bool:
    return supported() and backend().enabled()

import contextlib
from collections.abc import Callable

from discord_profile_studio.core.exceptions import StudioError
from discord_profile_studio.system.autostart import AutostartBackend, backend


def _set(target: AutostartBackend, *, enabled: bool) -> None:
    if enabled:
        target.enable(minimized=True)
    else:
        target.disable()


# The login entry changes first; if storing the setting then fails, the entry goes back
def apply(enabled: bool, store: Callable[[], None]) -> None:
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
    return backend().enabled()

import contextlib
from collections.abc import Callable

from discord_profile_studio.core.exceptions import AutostartError, StudioError
from discord_profile_studio.system.autostart import AutostartBackend, backend, supported


def _set(target: AutostartBackend, *, enabled: bool) -> None:
    if enabled:
        target.enable(minimized=True)
    else:
        target.disable()


# The login entry changes first; if storing the setting then fails, the entry goes back as it was
def apply(enabled: bool, store: Callable[[], None]) -> None:
    # Without a backend there is no entry to remove, so switching off only stores the setting
    if not enabled and not supported():
        store()
        return

    target = backend()
    restore: Callable[[], None] | None

    try:
        restore = target.snapshot()
    except AutostartError:
        # An entry that cannot be read can still be removed, there is just nothing to put back
        if enabled:
            raise

        restore = None

    _set(target, enabled=enabled)

    try:
        store()
    except StudioError:
        if restore is not None:
            with contextlib.suppress(StudioError):
                restore()
        raise


def registered() -> bool:
    return supported() and backend().enabled()

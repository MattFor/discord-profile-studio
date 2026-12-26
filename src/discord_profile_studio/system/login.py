from collections.abc import Callable

from discord_profile_studio.core.exceptions import AutostartError, StudioError
from discord_profile_studio.system.autostart import AutostartBackend, backend, supported


def _set(target: AutostartBackend, *, enabled: bool) -> None:
    if enabled:
        target.enable(minimized=True)
    else:
        target.disable()


# The login entry changes first; if that or storing the setting fails, it goes back as it was
def apply(enabled: bool, store: Callable[[], None]) -> None:  # noqa: FBT001
    # Without a backend there is no entry to remove, so switching off only stores the setting
    if not enabled and not supported():
        store()
        return

    target = backend()

    try:
        restore = target.snapshot()
    except AutostartError:
        if enabled:
            raise

        _remove_unread(target, store)
        return

    try:
        _set(target, enabled=enabled)
        store()
    except StudioError as e:
        try:
            restore()
        except StudioError as failed:
            msg = f"{e}; {failed}"
            raise AutostartError(msg) from failed

        raise


# An entry that cannot be read can still be removed, there is just nothing to put back
def _remove_unread(target: AutostartBackend, store: Callable[[], None]) -> None:
    target.disable()

    try:
        store()
    except StudioError as e:
        msg = f"{e}; the login entry could not be read and is already removed"
        raise AutostartError(msg) from e


def registered() -> bool:
    return supported() and backend().enabled()

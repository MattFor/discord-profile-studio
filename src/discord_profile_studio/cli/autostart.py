from discord_profile_studio.system.autostart import backend


# The login entry is written before the setting, so a failure leaves the setting as it was
def apply(enabled: bool) -> None:
    target = backend()

    if enabled:
        target.enable(minimized=True)
    else:
        target.disable()


def registered() -> bool:
    return backend().enabled()

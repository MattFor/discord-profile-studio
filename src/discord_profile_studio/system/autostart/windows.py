import winreg
from collections.abc import Callable

from discord_profile_studio.core.exceptions import AutostartError
from discord_profile_studio.system.autostart.base import (
    APP_NAME,
    START_MINIMIZED,
    AutostartBackend,
)
from discord_profile_studio.system.launcher import window_command

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


class WindowsAutostart(AutostartBackend):
    def __init__(self, value_name: str = APP_NAME) -> None:
        self.value_name: str = value_name

    def command(self, *, minimized: bool) -> str:
        program, *rest = window_command()
        return " ".join([f'"{program}"', *rest, *([START_MINIMIZED] if minimized else [])])

    def enabled(self) -> bool:
        try:
            with winreg.OpenKey(
                key=winreg.HKEY_CURRENT_USER, sub_key=RUN_KEY, reserved=0, access=winreg.KEY_READ
            ) as key:
                winreg.QueryValueEx(key, self.value_name)
        except FileNotFoundError:
            return False
        except OSError as e:
            msg = f"Failed to read autostart state: {e}"
            raise AutostartError(msg) from e
        else:
            return True

    def enable(self, *, minimized: bool = True) -> None:
        try:
            self._write(self.command(minimized=minimized), winreg.REG_SZ)
        except OSError as e:
            msg = f"Failed to enable autostart: {e}"
            raise AutostartError(msg) from e

    def _write(self, value: str, kind: int) -> None:
        with winreg.CreateKeyEx(
            key=winreg.HKEY_CURRENT_USER,
            sub_key=RUN_KEY,
            reserved=0,
            access=winreg.KEY_SET_VALUE,
        ) as key:
            winreg.SetValueEx(key, self.value_name, 0, kind, value)

    def disable(self) -> None:
        try:
            with winreg.OpenKey(
                key=winreg.HKEY_CURRENT_USER,
                sub_key=RUN_KEY,
                reserved=0,
                access=winreg.KEY_SET_VALUE,
            ) as key:
                winreg.DeleteValue(key, self.value_name)
        except FileNotFoundError:
            return
        except OSError as e:
            msg = f"Failed to disable autostart: {e}"
            raise AutostartError(msg) from e

    def snapshot(self) -> Callable[[], None]:
        try:
            with winreg.OpenKey(
                key=winreg.HKEY_CURRENT_USER, sub_key=RUN_KEY, reserved=0, access=winreg.KEY_READ
            ) as key:
                value, kind = winreg.QueryValueEx(key, self.value_name)
        except FileNotFoundError:
            return self.disable
        except OSError as e:
            msg = f"Failed to read autostart state: {e}"
            raise AutostartError(msg) from e

        # The value keeps its type, so an expandable path stays expandable
        def restore() -> None:
            try:
                self._write(value, kind)
            except OSError as e:
                msg = f"Failed to restore autostart: {e}"
                raise AutostartError(msg) from e

        return restore

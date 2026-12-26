import winreg
from pathlib import Path
from typing import override

from discord_profile_studio.system.native_messaging.folder import FolderHosts

HOSTS_KEY = r"Software\Mozilla\NativeMessagingHosts"
CHROME_KEY = r"Software\Google\Chrome\NativeMessagingHosts"


# Windows browsers read the place of the manifest from the registry
class RegistryHosts(FolderHosts):
    def __init__(self, folder: Path, key: str = HOSTS_KEY) -> None:
        super().__init__(folder)
        self.key: str = key

    @override
    def install(self, name: str, manifest: str) -> Path:
        path = super().install(name, manifest)

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{self.key}\{name}") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(path))

        return path

    @override
    def remove(self, name: str) -> bool:
        found = super().remove(name)

        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{self.key}\{name}")
        except FileNotFoundError:
            return found

        return True

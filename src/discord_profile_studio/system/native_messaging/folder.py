from pathlib import Path


# The programs that a browser may start for an extension, one manifest file each
class FolderHosts:
    def __init__(self, folder: Path) -> None:
        self.folder: Path = folder

    def path(self, name: str) -> Path:
        return self.folder / f"{name}.json"

    def install(self, name: str, manifest: str) -> Path:
        path = self.path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(manifest, encoding="utf-8", newline="\n")
        return path

    # False when there was nothing to remove
    def remove(self, name: str) -> bool:
        try:
            self.path(name).unlink()
        except FileNotFoundError:
            return False

        return True

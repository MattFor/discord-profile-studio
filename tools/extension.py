# Packs the browser extension for Firefox and Chrome into dist: make extension
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

SOURCE = Path(__file__).parents[1] / "extension"
OUT = Path("dist")

# The extension ID follows from the key, and the browser lets only that ID start dps
KEY = (
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAvHaAUTcqshsl70PGeL/MBFIVO05eY2Nq+7uNvPbB"
    "h1w6v1HZoU751+Ny0+DgtA7cXh4JLMPMxNuyGS5xKDMghWbQ6PeiFDpXi2AgXP5MJkbp26uwzaeqJxu6oeD2"
    "hJ7JqAa4gIgDDD4p91pzw8voQGKCQuAqxrvepdhCdxWET63UpzpmwTNVm7x1zkqmvM5FWzs/+q4bfQ1yfu0x"
    "CFO973KmvFjnpmzzex+FeK59igmn2tOlGB17p8tC9pue/LGASp1NHXjkpYtVvrt09ThLAnf1TZgQRfLuYIBq"
    "iCea4s/NPwCumZaYh+/OuLURgIdx6FpM7yxZnNf+maZ9A2xJWwIDAQAB"
)
CHROME = {
    "key": KEY,
    "minimum_chrome_version": "120",
    "background": {"service_worker": "background.js"},
}


# ZipInfo and no compression: the file has the same checksum on every machine and day
def pack(name: str, manifest: dict[str, object]) -> None:
    with ZipFile(OUT / name, "w") as archive:
        for file in sorted(SOURCE.glob("[!.]*")):
            info = ZipInfo(file.name)
            info.create_system = 3
            data = file.read_bytes()

            if file.name == "manifest.json":
                data = json.dumps(manifest, indent=2).encode() + b"\n"

            archive.writestr(info, data)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    firefox = json.loads((SOURCE / "manifest.json").read_text("utf-8"))
    pack("discord-profile-studio.xpi", firefox)

    chrome = firefox | CHROME
    del chrome["browser_specific_settings"]
    pack("discord-profile-studio-chrome.zip", chrome)


if __name__ == "__main__":
    main()

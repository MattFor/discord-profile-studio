# Writes the files of winget, Homebrew and the AUR for the installers in dist into dist/stores:
# gh release download v1.0.0 -D dist && python tools/bundle/stores.py 1.0.0
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).parents[2]
REPO = "MattFor/discord-profile-studio"
HOME = "https://dps.mattfor.com"
NAME = "Discord Profile Studio"
ABOUT = (
    "Discord profiles worth a second look. Design, save and switch whole profiles on Windows, "
    "macOS and Linux, with Rich Presence, widgets, addons and an MCP server."
)
LICENSE = f"https://github.com/{REPO}/blob/master/LICENSE"
FILES = {
    "setup": "Discord-Profile-Studio-windows-x64-setup.exe",
    "arm": "Discord-Profile-Studio-macos-arm64.dmg",
    "intel": "Discord-Profile-Studio-macos-x64.dmg",
    "deb": "Discord-Profile-Studio-linux-x86_64.deb",
}

WINGET = """# yaml-language-server: $schema=https://aka.ms/winget-manifest.{kind}.1.10.0.schema.json
PackageIdentifier: MattFor.DiscordProfileStudio
PackageVersion: {version}
{body}
ManifestType: {kind}
ManifestVersion: 1.10.0
"""

INSTALLER = """InstallerType: inno
Scope: user
MinimumOSVersion: 10.0.17763.0
UpgradeBehavior: install
Commands:
- dps
ProductCode: '{{7B0C1F5E-0E0B-4C55-9C43-5D6B0B6F3C1A}}_is1'
Installers:
- Architecture: x64
  InstallerUrl: {url}/{setup}
  InstallerSha256: {sums[setup]}"""

LOCALE = f"""PackageLocale: en-US
Publisher: MattFor
PublisherUrl: https://mattfor.com
PublisherSupportUrl: https://github.com/{REPO}/issues
PackageName: {NAME}
PackageUrl: {HOME}
License: MIT
LicenseUrl: {LICENSE}
ShortDescription: {ABOUT}
Moniker: dps
Tags:
- discord
- mcp
- presence
- profile
- rich-presence
- rpc
- widgets"""

CASK = """cask "discord-profile-studio" do
  arch arm: "arm64", intel: "x64"

  version "{version}"
  sha256 arm:   "{sums[arm]}",
         intel: "{sums[intel]}"

  url "https://github.com/{repo}/releases/download/v#{{version}}/Discord-Profile-Studio-macos-#{{arch}}.dmg"
  name "Discord Profile Studio"
  desc "Design, save and switch Discord profiles"
  homepage "https://dps.mattfor.com/"

  depends_on macos: ">= :big_sur"

  app "Discord Profile Studio.app"
  binary "#{{appdir}}/Discord Profile Studio.app/Contents/MacOS/dps"

  uninstall quit: "com.mattfor.discord-profile-studio"

  zap trash: [
    "~/Library/Application Support/discord-profile-studio",
    "~/Library/Caches/discord-profile-studio",
    "~/Library/Logs/discord-profile-studio",
  ]

  caveats <<~EOS
    macOS does not know the publisher. After the first start, allow the app under
    System Settings > Privacy & Security > Open Anyway.
  EOS
end
"""

PKGBUILD = """# Maintainer: MattFor <mattfor@relaxy.xyz>
pkgname=discord-profile-studio-bin
pkgver={version}
pkgrel=1
pkgdesc="Design, save and switch Discord profiles, with Rich Presence, widgets and addons"
arch=('x86_64')
url="https://dps.mattfor.com"
license=('MIT')
depends=('fontconfig' 'glibc' 'libxcb')
provides=("discord-profile-studio=$pkgver")
conflicts=('discord-profile-studio')
options=('!strip' '!debug')
source=("$pkgname-$pkgver.deb::{url}/{deb}")
sha256sums=('{sums[deb]}')

package() {{
    bsdtar -xf data.tar.* -C "$pkgdir"
    install -Dm644 "$pkgdir/usr/share/doc/discord-profile-studio/copyright" \\
        "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}}
"""


def stores(version: str, sums: dict[str, str]) -> dict[str, str]:
    url = f"https://github.com/{REPO}/releases/download/v{version}"
    ident = "MattFor.DiscordProfileStudio"
    folder = f"winget/manifests/m/MattFor/DiscordProfileStudio/{version}"
    installer = INSTALLER.format(url=url, sums=sums, **FILES)
    parts = {
        f"{ident}.yaml": ("version", "DefaultLocale: en-US"),
        f"{ident}.installer.yaml": ("installer", installer),
        f"{ident}.locale.en-US.yaml": ("defaultLocale", LOCALE),
    }
    manifests = {
        f"{folder}/{name}": WINGET.format(kind=kind, version=version, body=body)
        for name, (kind, body) in parts.items()
    }

    return manifests | {
        "homebrew/Casks/discord-profile-studio.rb": CASK.format(
            version=version, sums=sums, repo=REPO
        ),
        "aur/PKGBUILD": PKGBUILD.format(version=version, url=url, sums=sums, **FILES),
    }


if __name__ == "__main__":
    [_, number] = sys.argv
    found = {
        kind: hashlib.sha256((ROOT / "dist" / name).read_bytes()).hexdigest()
        for kind, name in FILES.items()
    }

    for path, text in stores(number, found).items():
        target = ROOT / "dist/stores" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        print(target.relative_to(ROOT))

#!/bin/sh
# Packs dist/Discord Profile Studio as an AppImage, a .deb, a .rpm and a portable archive
set -eu
umask 022

cd "$(dirname "$0")/../.."
name=discord-profile-studio
file=Discord-Profile-Studio-linux
work=$PWD/build/linux
root=$work/root
programs=$root/usr/lib/$name
VERSION=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' src/discord_profile_studio/__init__.py)
export VERSION

# fetch FILE SHA256 URL
fetch() {
    [ -e "$work/$1" ] || curl -sSfL --retry 3 -o "$work/$1" "$3"
    echo "$2  $work/$1" | sha256sum -c --quiet
}

rm -rf "${root:?}" "$work/AppDir" "$work/portable"
mkdir -p "$programs" "$root/usr/bin" "$root/usr/share/applications" \
    "$root/usr/share/icons/hicolor/256x256/apps" "$root/usr/share/doc/$name" "$root/usr/share/metainfo"
cp -a "dist/Discord Profile Studio/." "$programs"
chmod -R u+w,go=rX "$programs"
ln -s "../lib/$name/dps" "$root/usr/bin/dps"
ln -s "../lib/$name/Discord Profile Studio" "$root/usr/bin/$name-gui"
cp src/discord_profile_studio/assets/icons/icon.png "$root/usr/share/icons/hicolor/256x256/apps/$name.png"
cp LICENSE "$root/usr/share/doc/$name/copyright"
sed "s/@VERSION@/$VERSION/; s/@DATE@/$(date -u +%F)/" tools/bundle/metainfo.xml \
    > "$root/usr/share/metainfo/com.mattfor.$name.metainfo.xml"
# The entry that dps menu install writes, with the name of the program
python -c '
from discord_profile_studio.system import desktop_entry
from discord_profile_studio.system.menu_entry.linux import LINES

print(desktop_entry.render(lines=LINES), end="")
' | sed "s/^Exec=.*/Exec=$name-gui/" > "$root/usr/share/applications/$name.desktop"

mkdir -p "$work/portable"
cp -a "$programs" "$work/portable/Discord Profile Studio"
install -D -m 644 tools/bundle/portable.txt "$work/portable/Discord Profile Studio/data/README.txt"
tar -C "$work/portable" --owner=0 --group=0 -czf "dist/$file-x86_64.tar.gz" "Discord Profile Studio"

fetch nfpm.tar.gz 494554fc9105c0bcea5c5e8e6cb9b4ac155ff5b22f27501c9e9e8d8803ca1c15 \
    https://github.com/goreleaser/nfpm/releases/download/v2.49.2/nfpm_2.49.2_Linux_x86_64.tar.gz
tar -xzf "$work/nfpm.tar.gz" -C "$work" nfpm

for kind in deb rpm; do
    "$work/nfpm" package -f tools/bundle/nfpm.yaml -p $kind -t "dist/$file-x86_64.$kind"
done

fetch appimagetool ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0 \
    https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage
fetch runtime 2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d \
    https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64
chmod +x "$work/appimagetool"
cp -a "$root" "$work/AppDir"
cp tools/bundle/AppRun "$root/usr/share/applications/$name.desktop" \
    "$root/usr/share/icons/hicolor/256x256/apps/$name.png" "$work/AppDir"
chmod +x "$work/AppDir/AppRun"
ln -s "$name.png" "$work/AppDir/.DirIcon"
ARCH=x86_64 "$work/appimagetool" --appimage-extract-and-run --no-appstream \
    --runtime-file "$work/runtime" "$work/AppDir" "dist/$file-x86_64.AppImage"

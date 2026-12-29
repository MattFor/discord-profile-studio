# Contributing

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
make install
```

## Before a pull request

```bash
make lint
make typecheck
make test
```

To see the window as on a new computer, run `dps gui --first-launch`. It opens beside a running studio, with the default
size and the quick guide, and saves no layout. The favourites and the settings are the real ones.

## Website and addons

The website lives in [MattFor/dps.mattfor.com](https://github.com/MattFor/dps.mattfor.com). The addons live in
[MattFor/discord-profile-studio-addons](https://github.com/MattFor/discord-profile-studio-addons), with
the browser extension and the form for new ones. They have versions of their own.

## Installers

`pyinstaller tools/bundle/bundle.spec` puts the studio and its own Python into `dist`, for the system that it runs on. It
needs `pip install '.[mcp]' pyinstaller`. The other files in `tools/bundle` pack the result:

| System  | File          | Result                                                          |
|---------|---------------|-----------------------------------------------------------------|
| Windows | `windows.iss` | Installer, with [Inno Setup](https://jrsoftware.org/isinfo.php) |
| Linux   | `linux.sh`    | AppImage, `.deb`, `.rpm` and a portable `.tar.gz`               |

macOS needs no more than `hdiutil`. The portable archives have a `data` folder with `portable.txt` in it. CI builds, installs and starts all of them for each pull request, and a release
carries them.

After a release, `stores.py` writes the files for winget, Homebrew and the AUR into `dist/stores`:

```bash
gh release download v1.0.0 -D dist
python tools/bundle/stores.py 1.0.0
```

## Translations

The texts of the window are in `languages/CODE.json`, one file for each language: the English text, then the
translation. To correct one, edit the file and run `make languages`. Keep the names in braces, such as `{count}`. A text
with other names in braces is dropped.

`python tools/languages.py --missing CODE` prints the texts that a language lacks. A new language also needs a line in
`storage/languages.py`.

`make fonts` builds the fonts of the window from free ones, with [uv](https://docs.astral.sh/uv/). It is needed when a
translation has a character that they lack. Then a test fails, or the command prints the character.

In the code, `tr("Text {name}", name=name)` marks a text of the window. Give it a whole sentence and never a joined one,
because the order of words differs between languages.

## Conventions

- Ruff handles both linting and formatting; basedpyright runs in `recommended` mode.

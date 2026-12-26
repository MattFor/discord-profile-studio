# Discord Profile Studio

[![CI](https://github.com/MattFor/discord-profile-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/MattFor/discord-profile-studio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A CLI-driven Tkinter studio for designing Discord Rich Presence and profile widgets, with a live preview beside the
editor.

![The studio window with favourites, the editor and the live preview: a presence with images and buttons, its widget in the Widgets tab, a song with a progress bar, and the light theme](docs/images/showcase.gif)

## Requirements

Windows, Linux and macOS compatible. Python 3.12 or newer with Tk. The Discord desktop app must run to show a presence.

## Install

The project is not on PyPI yet. Install it from source:

```bash
git clone https://github.com/MattFor/discord-profile-studio
cd discord-profile-studio
python -m pip install .
dps menu install  # adds the studio to the application menu
```

## Usage

```bash
dps --help
dps gui
dps fav save Coding -c 123456789012345678 -d "Writing docs"
dps presence apply Coding
```

See the [command line reference](docs/cli.md) and the [window guide](docs/window.md). A browser extension, an AI agent
or your own program can [show presences too](docs/sources.md).

## Contributing

### Roadmap

- [x] Lay out the package, CLI entry point, and packaging metadata.
- [x] Define the presence, widget, account, and favourite data models.
- [x] Resolve per-platform config, data, cache, and runtime paths.
- [x] Read and write favourites to a versioned JSON store.
- [x] Store tokens in the OS keyring with an encrypted local file as fallback.
- [x] Add the OAuth2 sign-in flow and token refresh.
- [x] Import existing CustomRP presets and settings into favourites.
- [x] Connect to Discord over IPC and push a presence payload.
- [x] Wire up the CLI commands for presence, widgets, favourites, and auth.
- [x] Build the Tkinter window with the editor on the left and the preview on the right.
- [x] Fill in the RPC section of the editor and its presence card in the preview.
- [x] Fill in the widget section of the editor and its widget cards in the preview.
- [x] Add a favourites list that previews an entry on hover and loads it on click.
- [x] Cache and render asset images for the large and small icons.
- [x] Put the app in the tray on Windows, Linux and macOS with a close-to-tray option.
- [x] Register autostart through the Windows run key, a Linux desktop entry and a macOS launch agent.
- [x] Add the app, with an icon, to the application menu of Windows, Linux and macOS.
- [x] Guard against a second instance and hand off to the running one.
- [x] Cover the models, storage, token store, and RPC layers with tests in CI.
- [x] Let a browser extension, MCP clients and other programs show presences of their own.
- [ ] Publish the first release to PyPI.

### Tasks

MattFor

- [x] Cli
- [x] Auth
- [x] Secrets
- [x] Secrets storage
- [x] Widget section

Kamil

- [x] Tray integration
- [ ] Tests
- [x] Autostart integration
- [x] Custom Rich Presence section
- [ ] Colour picker

Combined

- [x] Favourites

## License

MIT, see [LICENSE](LICENSE). By [MattFor](https://github.com/MattFor) and [KamilKlimas](https://github.com/KamilKlimas).

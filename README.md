# Discord Profile Studio

[![CI](https://github.com/MattFor/discord-profile-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/MattFor/discord-profile-studio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A CLI-driven Tkinter studio for designing Discord Rich Presence and profile widgets, with a live preview beside the
editor.

![The studio window: the preview follows a line as it is typed, shows other favourites under the pointer, updates a statistic of a profile widget, and switches to the light theme](docs/images/showcase.gif)

## Features

- See the card before you show it. The preview redraws its text, images, party, timer and buttons as you type.
- Fill in the widgets of your own apps. The preview draws each one with its layout from the Developer Portal, and one
  button sends the values to your profile.
- Keep every design as a favourite. Point at one to preview it, click to load it, or import your CustomRP presets.
- Leave it in the tray. A presence stays up while the window is hidden, and the studio can start at login.
- Do all of it from a terminal too: `dps` has a command for each step, with JSON output for scripts.
- Show what a browser tab, an AI agent or your own program is doing, [with the look of a favourite](docs/sources.md).

## Requirements

Windows, Linux or macOS, and Python 3.12 or newer with Tk. The Discord desktop app must run to show a presence.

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
dps gui                                                         # open the window
dps fav save Coding -c 123456789012345678 -d "Writing docs"     # or save a favourite from the terminal
dps presence apply Coding                                       # show it on Discord
dps presence status                                             # what is shown now
dps presence clear                                              # stop it
dps widget add Coding 123456789012345678 --config widget.json   # add a widget copied from the Developer Portal
```

`123456789012345678` stands for the application ID from the [Developer Portal](https://discord.com/developers/applications).
The [window guide](docs/window.md) and the [command line reference](docs/cli.md) have the rest.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) has the setup and the checks. The [roadmap](docs/roadmap.md) shows what is done and
who did it. The first release on PyPI is next.

## License

MIT, see [LICENSE](LICENSE). By [MattFor](https://github.com/MattFor) and [KamilKlimas](https://github.com/KamilKlimas).

# Discord Profile Studio

[![CI](https://github.com/MattFor/discord-profile-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/MattFor/discord-profile-studio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A CLI-driven Tkinter studio for designing Discord Rich Presence and profile widgets, with a live preview beside the
editor.

![The studio window: the preview follows each letter typed, shows other favourites under the pointer, updates a widget statistic, changes the profile, and switches to the light theme](https://raw.githubusercontent.com/MattFor/discord-profile-studio/master/docs/images/showcase.gif)

## Features

- Write the activity card of the profile: text, images, a party, a timer and buttons. The preview follows each key.
- Make a profile widget for a game from a list of statistics, without the Developer Portal's editor.
- Save whole profiles as favourites. Switch between them by hand, by program or by time. CustomRP presets import too.
- Close the window and keep the presence. The tray icon shows its state, and the studio can start at login.
- Show what [a browser tab, an AI agent or another program](docs/sources.md) does, with the look of a favourite.
- Play and save the favourite GIFs of a Discord account.

The window speaks 63 languages. [dps.mattfor.com](https://dps.mattfor.com) has the browser extension and a card to try.

## Requirements

Windows, Linux or macOS, and Python 3.12 or newer with Tk. On Linux, Tk is a package of its own: `python3-tk` on Debian
and Ubuntu, `python3-tkinter` on Fedora. The Discord desktop app must run to show a presence.

## Install

```bash
pipx install git+https://github.com/MattFor/discord-profile-studio
dps menu install  # adds the studio to the application menu
```

`uv tool install` takes the same address.

## Usage

1. Create an application in the [Developer Portal](https://discord.com/developers/applications) and copy its
   Application ID.
2. Start the studio from the application menu or with `dps gui`. Paste the ID into Client ID.
3. Fill in the pages and click Show presence.

### Widgets

![The Design widget page with a name and three statistics, and the finished widget card with their values beside it](https://raw.githubusercontent.com/MattFor/discord-profile-studio/master/docs/images/widget.png)

Name up to six statistics, then fill in their values. Send layout, Publish layout and Push widgets put the widget on
Discord. Discord offers widgets only to games that are claimed in the Developer Portal and have the Social SDK enabled.

### Terminal

```bash
dps fav save Coding -c 123456789012345678 -d "Writing docs"         # save a favourite
dps presence apply Coding                                           # show it on Discord
dps presence status                                                 # what is shown now
dps presence clear                                                  # stop it
dps widget design Coding 123456789012345678 --stat Commits:number   # give it a widget
```

Lists and states also print as JSON for scripts, with `--json`.

### Help

The [guide](https://dps.mattfor.com/guide.html) and the [commands](https://dps.mattfor.com/commands.html) explain every
page. Report a problem in the [issues](https://github.com/MattFor/discord-profile-studio/issues).

[![Support MattFor on Ko-fi](https://img.shields.io/badge/Ko--fi-Support_MattFor-465686?style=for-the-badge&logo=kofi&logoColor=white)](https://ko-fi.com/mattfor)

## Removal

```bash
dps menu remove
pipx uninstall discord-profile-studio
```

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) has the setup and the checks. The [roadmap](docs/roadmap.md) shows what is done and
what comes next.

## License

MIT, see [LICENSE](LICENSE). By [MattFor](https://github.com/MattFor) and [KamilKlimas](https://github.com/KamilKlimas).
The fonts come from Barlow, Chakra Petch, IBM Plex, M PLUS and Noto, under the [OFL](https://openfontlicense.org).
Discord and its logo are trademarks of Discord Inc. This project is not affiliated with Discord.

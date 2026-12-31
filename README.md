# Discord Profile Studio

[![CI](https://github.com/MattFor/discord-profile-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/MattFor/discord-profile-studio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![MCP Registry](https://img.shields.io/badge/MCP%20Registry-discord--profile--studio-blue)](https://registry.modelcontextprotocol.io/?q=io.github.MattFor/discord-profile-studio)
![|](https://img.shields.io/badge/-6e7681?style=flat)
[![Discord](https://img.shields.io/badge/Discord-5865F2?logo=discord&logoColor=white)](https://discord.gg/T2yNra8A9x)
[![Ko-fi](https://img.shields.io/badge/Ko--fi-FF5E5B?logo=kofi&logoColor=white)](https://ko-fi.com/mattfor)

Discord profiles worth a second look. Design, save and switch whole profiles on Windows, macOS and Linux, with Rich
Presence, widgets, addons and an MCP server.

![The studio window: the preview follows each letter typed, shows other favourites under the pointer, updates a widget statistic and changes the profile](https://raw.githubusercontent.com/MattFor/discord-profile-studio/master/docs/images/showcase.gif)

<!-- mcp-name: io.github.MattFor/discord-profile-studio -->

## Features

- Write the activity card of the profile: text, images, a party, a timer and buttons. The preview follows each key.
- Make a profile widget for a game from a list of statistics, without the Developer Portal's editor.
- Save whole profiles as favourites. Switch between them by hand, by program or by time. CustomRP presets import too.
- Close the window and keep the presence. The tray icon shows its state, and the studio can start at login.
- Show what [a browser tab, an AI agent or another program](docs/sources.md) does, with the look of a favourite.
- Play and save the favourite GIFs of a Discord account.

It speaks 63 languages. [dps.mattfor.com](https://dps.mattfor.com) has addons and a card to try.

## Requirements

Windows 10, macOS 11 or a Linux distribution from 2022, or newer. The Discord desktop app must run to show a presence.

## Install

The [newest release](https://github.com/MattFor/discord-profile-studio/releases/latest) has an installer and a portable
`.zip` for Windows, a `.dmg` for macOS, and an AppImage, `.deb`, `.rpm` and portable `.tar.gz` for Linux. With Homebrew
or [Python](docs/window.md#requirements):

```bash
brew install --cask MattFor/tap/discord-profile-studio

pipx install discord-profile-studio
dps menu install  # adds the studio to the application menu
```

## Usage

1. Create an application in the [Developer Portal](https://discord.com/developers/applications) and copy its
   Application ID.
2. Start the studio from the application menu or with `dps gui`. Paste the ID into Client ID.
3. Fill in the pages and click Show presence.

### Widgets

![The Design widget page with a name and three statistics, and the finished widget card with their values beside it](https://raw.githubusercontent.com/MattFor/discord-profile-studio/master/docs/images/widget.png)

Name up to six statistics and fill in their values. Discord offers widgets only to games that are claimed in the Developer Portal and have the Social SDK enabled.

### Terminal

```bash
dps fav save Coding -c 123456789012345678 -d "Writing docs"         # save a favourite
dps presence apply Coding                                           # show it on Discord
dps presence clear                                                  # stop it
dps widget design Coding 123456789012345678 --stat Commits:number   # give it a widget
```

### Help

The [guide](https://dps.mattfor.com/guide) and the [commands](https://dps.mattfor.com/commands) explain every
page. Report a problem in the [issues](https://github.com/MattFor/discord-profile-studio/issues).

[![Support MattFor on Ko-fi](https://img.shields.io/badge/Ko--fi-Support_MattFor-465686?style=for-the-badge&logo=kofi&logoColor=white)](https://ko-fi.com/mattfor)

## Removal

As any other program of the system. The Python package:

```bash
dps menu remove
pipx uninstall discord-profile-studio
```

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) has the setup and the checks. The [roadmap](docs/roadmap.md) shows what is done and
what comes next.

## License

MIT, see [LICENSE](LICENSE). By [MattFor](https://github.com/MattFor) and [KamilKlimas](https://github.com/KamilKlimas).
The fonts come from [Barlow](https://github.com/jpt/barlow), [Chakra Petch](https://github.com/cadsondemak/Chakra-Petch), [IBM Plex](https://github.com/IBM/plex), [M PLUS](https://github.com/coz-m/MPLUS_FONTS) and [Noto](https://fonts.google.com/noto), under the [OFL](https://openfontlicense.org).
Discord and its logo are trademarks of [Discord Inc.](https://discord.com) This project is not affiliated with Discord.

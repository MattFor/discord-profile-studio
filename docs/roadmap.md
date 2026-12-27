# Roadmap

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
- [x] Draw widgets with the layout from the Developer Portal, and read stored values back from Discord.
- [x] Design a widget in the studio and send its layout to Discord.
- [x] Add a favourites list that previews an entry on hover and loads it on click.
- [x] Cache and render asset images for the large and small icons.
- [x] Put the app in the tray on Windows, Linux and macOS with a close-to-tray option.
- [x] Register autostart through the Windows run key, a Linux desktop entry and a macOS launch agent.
- [x] Add the app, with an icon, to the application menu of Windows, Linux and macOS.
- [x] Guard against a second instance and hand off to the running one.
- [x] Cover the models, storage, token store, and RPC layers with tests in CI.
- [x] Let a browser extension, MCP clients and other programs show presences of their own.
- [x] Build installers and portable archives for Windows and Linux, and an application for macOS.
- [ ] Publish the first release to PyPI.
- [ ] Support Windows 7.

## Tasks

### MattFor

- [x] Cli
- [x] Auth
- [x] Secrets
- [x] Secrets storage
- [x] Widget section

### Kamil

- [x] Tray integration
- [x] Tests
- [x] Autostart integration
- [x] Custom Rich Presence section
- [x] Colour picker

### Combined

- [x] Favourites

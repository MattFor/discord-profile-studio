# Changelog

## [Unreleased]

### Added

- The studio window: favourites list, editor and live preview side by side, with dark and light themes.
- Widgets tab: add a widget by application ID or from a sample file, edit its values with checks as you type, reorder,
  refresh from Discord, replace or forget its bot token, and push to your profile.
- Widget cards in the preview, with images loaded and cached in the background.
- Account tab: choose the token backend, list stored tokens, sign in and sign out.
- Favourites list: preview on hover, load on click, filter by name or tag, rename, duplicate, delete, import CustomRP
  presets and export.
- Show and stop a favourite's presence from the window, with its state in the status bar.
- A second launch brings the running window to the front and can load a favourite into it.
- The window remembers its size and pane widths.
- Help text for every `dps` command and option, `dps --version`, and shell completion of favourite names, widget
  application IDs and setting keys.
- `dps fav rename`, `dps fav duplicate`, tags on `dps fav save`, and a search term on `dps fav list`.
- `dps widget list`, `dps widget move`, `dps widget forget`, and `dps widget add --offline --sample`.
- `--json` on `dps fav list`, `dps widget list`, `dps widget show`, `dps auth status` and `dps auth list`.

### Changed

- `dps` prints only its own output by default. `-v` adds log lines and `-vv` adds debug detail.
- Errors and warnings go to stderr as one line, never as a traceback.
- Prompts read from stdin when there is no terminal, and the pasted sign-in code is hidden.

### Fixed

- A disabled OS keyring no longer counts as available and silently drops tokens.
- The encrypted token store reads a file that another `dps` command created after the store was opened.
- A damaged token store or an invalid token reply gives an error message instead of a traceback.

## [1.0.0] - 19:24 CEST 23-08-2026

### Added

- Initial project skeleton.

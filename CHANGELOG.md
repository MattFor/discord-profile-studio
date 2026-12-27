# Changelog

## [Unreleased]

### Added

- The studio window: favourites list, editor and live preview side by side, with dark and light themes. A column of
  icons opens the pages of each tab and marks a page that has a field to fix.
- Widgets tab: add a widget by application ID or from a file, edit its values with checks on each change, reorder,
  refresh from Discord, replace or forget its bot token, and push to the profile.
- Widget cards in the preview with the layout from the Developer Portal: header, statistics, progress bar, mini profile
  and activity. Numbers, durations and fallbacks show as on Discord. Images load and stay cached in the background.
- Widgets take the config or the sample data that the Developer Portal copies, with Add from file or
  `dps widget add --config`. This needs no bot token.
- Find on the Account tab, or `dps auth find`, takes the bot tokens and client secrets of applications from the clipboard
  or from the folder of a bot.
- A look of its own for the window: cut metal plates, a gear for the open page, a brush stroke for the open tab, and its
  own typefaces.
- Help > User guide, or F1, opens the guide in the window. The Help menu also has the issue tracker and Ko-fi.
- The header shows the open favourite and its unsaved changes, and opens another one from a list.
- A console line in the bottom row shows each request to Discord with its result and duration, without tokens.
- File menu: open, revert, rename, duplicate, delete, import and export favourites, and set the tray and login options.
- The favourites start folded. The strip at the left edge, or View > Favourites, unfolds them.
- A quick guide goes through the parts of the window on the first launch. Help > Quick guide shows it again.
- View > Favourite GIFs... shows the favourite GIFs of a Discord account, plays them and saves them as files. The saved
  ones play in the list.
- The window speaks 62 more languages. The first start takes the one of the system, and View > Language... changes it.
- The font of the window has Cyrillic, Greek, Georgian, Armenian, Hebrew, Thai and Lao letters. Other scripts, such as
  Japanese, come with their language.
- Presence > Switch automatically shows a favourite while a program runs, at a time of day, or in turns with others. The
  new Automatic page sets the conditions.
- Several presences at once: Show presence adds a favourite beside the ones that run. One that Discord would hide, such as
  a second Playing one, makes room for the newer one. Stop ends one of them or all.
- Limits of Discord: over five changes in 20 seconds, the newest state waits and shows as soon as Discord takes it. A
  presence that Discord lets wait keeps its place in the line. A widget request waits for a short limit by itself.
- Presence > Discord client picks one of several clients that run at the same time.
- Presence > Music from players shows what a music player on the computer plays, as `dps presence players` does.
- The Profile tab saves a whole Discord profile with a favourite: names, texts, pictures and colours. Use this profile
  shows the presence, pushes the widgets, and opens Discord's settings with a Copy button for each value. The commands
  are `dps profile set`, `show` and `open`.
- Edit > Undo and Redo, with Ctrl+Z and Ctrl+Shift+Z, for each change to a favourite. Undo also brings back a deleted
  favourite, so Delete no longer asks.
- Unsaved changes come back after a crash or a power cut.
- File > Settings > Show the last presence at the start, or `dps config set autoconnect true`.
- Animations: the favourites slide open, the brush stroke moves between the tabs, the gear turns, and the pages and lists
  glide. View > Animations turns them off.
- Widgets can be designed without the Developer Portal: Design new, or `dps widget design`, makes one with statistics or a
  progress bar. Send layout and Publish layout, or `dps widget layout --publish`, put it on Discord.
- Load values, or `dps widget pull`, fills in the values that Discord stores for a widget.
- Duration fields, optional fields and Discord's own statistics such as `total_wins` in widgets.
- Accent colour: View > Accent colour, with a colour field and a hex code, or `dps config set accent "#EA580C"`.
- On Linux, files are opened and saved in the dialog of the desktop.
- Account tab: choose the token backend, list stored tokens, sign in and sign out. It shows bot tokens added or removed
  in the Widgets tab at once. A slow or locked keyring does not freeze the window.
- Favourites list: preview on hover, load on click, filter by name or tag, rename, duplicate, delete, export, and import
  of exported files and CustomRP presets.
- Presence tab: edit the client ID, name, type, text, images, party, time and buttons. Each field is checked against
  Discord's limits while it changes.
- Asset picker: load the image names of an application and choose one for the large or small image.
- Presence card in the preview, drawn as Discord draws it: the title of each activity type, party, time and progress bar,
  and the name and icon of the application where the presence has none.
- Custom start times: a start in the future counts down.
- Tray icon with Show, Start/stop presence and Quit. Closing the window hides it in the tray; set `close_to_tray` to
  `false` to quit instead. Presence results show as notifications while the window is hidden, on Windows too.
- The tray icon shows whether a presence is connected. On macOS it is in the menu bar, and a click on the Dock icon
  brings a hidden window back.
- Autostart at login on Windows, Linux and macOS with `dps tray autostart --enable` or `dps config set autostart true`.
- Installers: a setup for Windows, an application for macOS, and an AppImage, a `.deb` and a `.rpm` for Linux.
- Portable archives for Windows and Linux keep favourites, settings and pictures in their own folder.
- `dps menu install` adds the studio, with its icon, to the application menu of Windows, Linux and macOS.
  `dps menu remove` removes it. On macOS the notifications of that application have the name of the studio, and a click
  on one opens the window.
- `dps tray run` and `dps tray status`, and `--json` on `dps presence status`.
- On Windows, a Discord client that stops answering does not block `dps`.
- Show and stop a favourite's presence from the window, with its state in the status bar.
- A second launch brings the running window to the front and can load a favourite into it.
- The window remembers its size and pane widths. With `start_minimized` set to `true` it starts hidden in the tray.
- Help text for every `dps` command and option, `dps --version`, and shell completion of favourite names, widget
  application IDs and setting keys.
- `dps fav rename`, `dps fav duplicate`, tags on `dps fav save`, and a search term on `dps fav list`.
- `dps fav save` sets every field of the Presence tab: name, type, image texts and links, party, times and two buttons.
- `dps widget list`, `dps widget move`, `dps widget forget`, and `dps widget add --offline --sample`.
- `--json` on `dps fav list`, `dps widget list`, `dps widget show`, `dps auth status` and `dps auth list`.
- A Windows archive on each release page that needs no Python: extract it and start `Discord Profile Studio.exe`.
- [dps.mattfor.com](https://dps.mattfor.com) has the guide, a card to edit and a search through the commands.
- The browser extension shows on YouTube if the video loops, or if the playlist loops or is shuffled.
- [Addons](https://dps.mattfor.com/addons.html) put more on the profile, such as the song in a browser tab or a focus
  timer. They are programs, scripts or browser extensions, and a form takes those of other authors.
- A browser extension for Firefox 140, Chrome 120 and their forks (Edge, Brave, Vivaldi, Opera, Waterfox) shows what a
  site plays, with the look of a favourite chosen for that site. It can read only the sites that were allowed.
  `dps browser install` sets it up.
- `dps presence players` shows what a desktop music or video player plays: title, artist, cover and time.
- `dps mcp`: an AI agent can make, change, show and push favourites. It needs the `mcp` extra.
- `dps presence pipe`: another program shows a presence with one line of JSON.

### Changed

- `dps` prints only its own output by default. `-v` adds log lines and `-vv` adds debug detail.
- Errors and warnings go to stderr as one line, never as a traceback.
- Command lists in `--help` fit in 80 columns.
- Prompts read from stdin when there is no terminal, and the pasted sign-in code is hidden.

### Fixed

- Linux: the tray icon starts for a favourite with any letters in its name, such as Polish or Japanese ones.
- Linux: the studio no longer stays in the background when it is closed while its tray icon still starts.
- A disabled OS keyring no longer counts as available and silently drops tokens.
- The encrypted token store reads a file that another `dps` command created after the store was opened.
- A refused presence with another client ID no longer removes the one shown before.
- Linux and macOS: a Discord socket that belongs to another user of the computer is ignored.
- An encrypted token store with an extreme iteration count is refused instead of blocking for hours.
- A damaged token store, an invalid token reply or a settings file that is not text gives an error message instead of a
  traceback.
- Linux and macOS: Ctrl+C ends `dps presence run` at once, not after two seconds.
- `dps presence run` and `dps presence apply` refuse an incomplete client ID. A presence that starts in the background
  warns when Discord is not running.
- `dps fav save` checks a second button that has no first one, and warns about a start or end time that the time mode
  does not use.
- The login entry stays as it was when switching autostart fails.
- The window goes on drawing while the encrypted token store unlocks.
- Stop works as soon as the presence is on.
- Quit, or another token backend, asks before it closes a sign-in with a client secret in it.
- Windows: a Discord that hangs no longer holds the presence for good.
- Animations are off where the system is set to less movement.

## [1.0.0] - 19:24 CEST 23-08-2026

### Added

- Initial project skeleton.

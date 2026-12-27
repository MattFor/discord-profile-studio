# Command line reference

`dps` is the command line of Discord Profile Studio. The long name `discord-profile-studio` runs the same program.
Run `dps COMMAND --help` for the options of any command.

## Global options

| Option                 | Effect                                                         |
|------------------------|----------------------------------------------------------------|
| `-v`, `--verbose`      | Log what happens to stderr. `-vv` adds debug detail.           |
| `--version`            | Print the version and exit.                                    |
| `--install-completion` | Install completion for the current shell.                      |
| `--show-completion`    | Print the completion script, to copy it or install it by hand. |

Completion fills in favourite names, widget application IDs and setting keys.

## Output and errors

`dps` prints only its own output by default. Prompts read from stdin when there is no terminal.

These commands print JSON with `--json`:

- `dps fav list`
- `dps widget list`
- `dps widget show`
- `dps auth status`
- `dps auth list`
- `dps presence status`

`dps config show` and `dps fav show` always print JSON.

An error goes to stderr as one line that starts with `error`, and the exit code is 1. A warning starts with `warning`
and does not change the exit code.

These mistakes print the usage and exit with code 2: an unknown command or option, a missing argument, and a wrong
`APP_ID`, `POSITION` or token store. Any other wrong value is an error with exit code 1.

```console
$ dps fav show missing
error no favourite named 'missing'
```

## Where files are stored

| What               | Linux                                   | Windows                                       | macOS                                                  |
|--------------------|-----------------------------------------|-----------------------------------------------|--------------------------------------------------------|
| Settings, window   | `~/.config/discord-profile-studio`      | `%LOCALAPPDATA%\discord-profile-studio`       | `~/Library/Application Support/discord-profile-studio` |
| Favourites, tokens | `~/.local/share/discord-profile-studio` | `%LOCALAPPDATA%\discord-profile-studio`       | `~/Library/Application Support/discord-profile-studio` |
| Cache              | `~/.cache/discord-profile-studio`       | `%LOCALAPPDATA%\discord-profile-studio\Cache` | `~/Library/Caches/discord-profile-studio`              |

The Linux paths follow the XDG variables when they are set. The files are `settings.json`, `window.json`,
`favourites.json` and `tokens.enc`. `tokens.enc` exists only with the encrypted file store. Files are private
to the account where the system allows it.

`dps config path` prints the path of the settings file.

The portable archives of Windows and Linux have a `data` folder beside the program. While it is there, all these files
stay in it, and the whole folder can move to another computer. Tokens stay in the password store of the computer, unless
the token store is `encrypted-file`. The AppImage keeps its files beside itself after one start with
`--appimage-portable-home`.

## Settings

`dps config` reads and writes `settings.json`. The window and the CLI share it.

| Key                      | Type   | Default   | Meaning                                                                          |
|--------------------------|--------|-----------|----------------------------------------------------------------------------------|
| `theme`                  | text   | `dark`    | Window theme, `dark` or `light`. Changed by View > Theme.                        |
| `accent`                 | text   | empty     | Accent colour like `#EA580C`. Empty: the colour of the theme.                    |
| `animations`             | switch | `true`    | Movement in the window. Changed by View > Animations. Read at start.             |
| `token_backend`          | text   | `keyring` | Token store: `keyring`, `encrypted-file` or `auto`. Changed by `dps auth store`. |
| `close_to_tray`          | switch | `true`    | Closing the window hides it in the tray. The window reads it at each close.      |
| `autostart`              | switch | `false`   | Start the studio hidden in the tray at login.                                    |
| `hover_preview_delay_ms` | number | `120`     | Wait before the preview shows a favourite under the pointer. Read at start.      |
| `account`                | text   | empty     | Stored, not used yet.                                                            |
| `autoconnect`            | switch | `false`   | Show the last presences when the studio starts.                                  |
| `start_minimized`        | switch | `false`   | Every start of the window works like `dps gui --minimized`.                      |
| `language`               | text   | empty     | Language of the window, like `pl`. View > Language... also gets its file.        |
| `discord_client`         | number | `0`       | With several Discord clients open: which one, from 1. `0` takes the first.       |
| `switching`              | switch | `false`   | The studio picks favourites by the conditions of their Automatic page.           |
| `turn_minutes`           | number | `10`      | How long a favourite is shown that takes turns.                                  |
| `gif_folder`             | text   | empty     | Where the favourite GIFs go. Empty: `discord-gifs` in the pictures folder.       |
| `player`                 | text   | empty     | The favourite that shows the music of the players while the studio runs.         |

A value of the wrong type in the file is ignored and the default stays.

## dps auth

Sign in to Discord with OAuth2 and manage stored tokens. Tokens live in the OS keyring or in a file encrypted with a
passphrase. Tokens show masked.

Most commands take `-b`, `--backend NAME`: the token store for this run (`keyring`, `encrypted-file` or `auto`).
The default is the store chosen with `dps auth store`.

### dps auth login

`dps auth login [OPTIONS] ACCOUNT`

Sign in through the browser and store the token. Discord redirects to the redirect URL. Paste that URL, or its code,
back into the terminal.

| Option                      | Meaning                                                                          |
|-----------------------------|----------------------------------------------------------------------------------|
| `ACCOUNT`                   | Label the token is stored under. Any name.                                       |
| `-c`, `--client-id ID`      | Application ID of the OAuth2 app. Required.                                      |
| `--client-secret SECRET`    | Client secret. Asked for when left out, which keeps it out of the shell history. |
| `--redirect-uri URL`        | Redirect URL registered for the app. Default `http://127.0.0.1:6420/callback`.   |
| `--scope SCOPE`             | OAuth2 scope. Repeat for more. Default `identify rpc`.                           |
| `-b`, `--backend NAME`      | Token store for this run.                                                        |
| `--browser`, `--no-browser` | Open the approval page in the default browser. Default: open it.                 |

```console
$ dps auth login main --client-id 123456789012345678
```

### dps auth find

`dps auth find [--yes] [--backend NAME] PATH`

Find the bot tokens of apps in a folder or a file and store them. Discord confirms each token first. The command
asks before it stores one; `--yes` stores all of them. It names the client secrets that `dps auth login` can use. The
values are never shown. It reads the same files as the [Find page](window.md#find-credentials) of the window.

```console
$ dps auth find ~/projects/night-harbour
```

### dps auth logout

`dps auth logout [OPTIONS] ACCOUNT`

Remove the stored token of an account. With `--revoke`, Discord cancels it too, so it stops working everywhere.
`--revoke` needs `--client-id`, `--client-secret` and `--redirect-uri` as in `login`. `--client-id` and the secret are
asked for when left out.

```console
$ dps auth logout main --revoke --client-id 123456789012345678
```

### dps auth status

`dps auth status [--backend NAME] [--json]`

Show which token stores work here, and the accounts in the store in use.

### dps auth list

`dps auth list [--backend NAME] [--json]`

List the stored account names, one per line.

### dps auth store

`dps auth store [BACKEND]`

Without an argument, show the token stores and which one is selected. With a name, choose the store that every
command uses from now on: `keyring`, `encrypted-file`, or `auto` (the keyring where it works).

```console
$ dps auth store encrypted-file
```

## dps browser

Let the [browser extension](sources.md#the-browser-extension) show what a site plays. For Firefox, Chrome and their
forks.

### dps browser install

Allow the extension to start `dps` for this user, in Firefox and in each installed browser of Chrome, Chromium, Edge,
Brave, Vivaldi and Opera. The command prints the files it wrote. Run it again after the installation of another browser,
or after a move of the Python environment that holds `dps`.

### dps browser remove

Take that permission back in every browser.

## dps config

### dps config show

Print all settings as JSON, defaults included.

### dps config set

`dps config set KEY VALUE`

Change one setting. A switch takes `true` or `false` (also `yes`/`no`, `on`/`off`, `1`/`0`). Setting `autostart` also
adds or removes the login entry, as `dps tray autostart` does.

```console
$ dps config set close_to_tray false
```

### dps config path

Print the path of the settings file.

## dps fav

A favourite is a named presence with its widgets. `NAME` is the name of a saved favourite.

### dps fav list

`dps fav list [--json] [QUERY]`

List the favourites in the order of the window. With `QUERY`, list only favourites whose name or tags hold every
word of it.

```console
$ dps fav list coding --json
```

### dps fav show

`dps fav show NAME`

Print one favourite as JSON, every field included.

### dps fav save

`dps fav save [OPTIONS] NAME`

Save a favourite, or change a saved one. A new favourite starts blank. Options left out keep the stored values.

| Option                  | Meaning                                                                            |
|-------------------------|------------------------------------------------------------------------------------|
| `-c`, `--client-id ID`  | Application ID that shows the presence.                                            |
| `-d`, `--details TEXT`  | First line under the activity name.                                                |
| `-s`, `--state TEXT`    | Second line under the activity name.                                               |
| `--large-image KEY`     | Large image: an art asset key of the application, or an image URL.                 |
| `--small-image KEY`     | Small image in the corner of the large one: an asset key or an image URL.          |
| `-t`, `--tag TAG`       | Tag. Repeat for several. It replaces the stored tags. `--tag ''` removes them all. |
| `--name TEXT`           | Activity name, the title of the presence.                                          |
| `--type TYPE`           | `playing`, `listening`, `watching` or `competing`.                                 |
| `--status-display WHAT` | What the member list shows: `name`, `state` or `details`.                          |
| `--details-url URL`     | Link of the details line.                                                          |
| `--state-url URL`       | Link of the state line.                                                            |
| `--large-text TEXT`     | Hover text of the large image.                                                     |
| `--large-url URL`       | Link of the large image.                                                           |
| `--small-text TEXT`     | Hover text of the small image.                                                     |
| `--small-url URL`       | Link of the small image.                                                           |
| `--party-size N`        | Current party size. It needs `--party-max`.                                        |
| `--party-max N`         | Maximum party size.                                                                |
| `--timestamps MODE`     | `none`, `since-start`, `since-connect`, `since-update`, `local-time` or `custom`.  |
| `--start TIME`          | Custom start, local time as `YYYY-MM-DD HH:MM:SS`. Used by `--timestamps custom`.  |
| `--end TIME`            | Custom end, written like `--start`. It must be later than the start.               |
| `--button1-label TEXT`  | Label of the first button, 32 characters at most.                                  |
| `--button1-url URL`     | Link of the first button.                                                          |
| `--button2-label TEXT`  | Label of the second button.                                                        |
| `--button2-url URL`     | Link of the second button.                                                         |

Every option sets its field. An empty value (`--name ''`) clears any text, link, number or time. `--type`,
`--status-display` and `--timestamps` take no empty value; reset them with `--type playing`, `--status-display name`
and `--timestamps none`. A button needs a label and a link; give both empty to remove it.

The limits are the same as in the window. The window marks a value over a limit and still saves it. This command
prints one line for each problem on stderr, exits with 1 and saves nothing.

A check runs only when one of its options is given, so a stored value that is off does not block another change. Some
checks cover a group, with the stored values of the options that are left out:

- **Party:** a size needs a maximum, and may not exceed it.
- **Time:** the `custom` mode needs a start or an end, and the end must be later than the start. In another mode,
  `--start` and `--end` are saved, but a warning says that they show nothing.
- **Button:** a label needs a link, and a link needs a label.

```console
$ dps fav save Coding -c 123456789012345678 -d "Writing docs" -s "In the editor" -t work
$ dps fav save Coding --name "Studio" --type watching --large-text "Editor" --party-size 1 --party-max 4
$ dps fav save Coding --timestamps custom --start "2030-01-01 10:00:00"
$ dps fav save Coding --button1-label "Repo" --button1-url https://example.com/repo
```

### dps fav rename

`dps fav rename NAME NEW_NAME`

Rename a favourite. No other favourite may have the new name.

### dps fav duplicate

`dps fav duplicate NAME [NEW_NAME]`

Copy a favourite. Without `NEW_NAME`, the copy gets the name with a number, like `Coding (1)`.

### dps fav delete

`dps fav delete [-y] NAME`

Delete a favourite. There is no undo. `-y`, `--yes` skips the confirmation.

### dps fav import

`dps fav import [--source FORMAT] PATH...`

Import favourites from files. The command reads every file before it adds any favourite. A name that is taken gets a
number.

| Source               | Files                                                                       |
|----------------------|-----------------------------------------------------------------------------|
| `customrp` (default) | CustomRP presets (`.crp`), a CustomRP `user.config`, or a folder of presets |
| `dps`                | A file written by `dps fav export`                                          |

```console
$ dps fav import --source customrp ~/presets
```

### dps fav export

`dps fav export [-f] NAME FILE`

Write a favourite to a file, usually `.json`. `dps fav import --source dps` reads it. `-f`, `--force` overwrites
an existing file.

## dps gui

`dps gui [OPTIONS]`

Open the studio window, or bring a running one to the front. See [the window guide](window.md).

| Option                   | Meaning                                                                    |
|--------------------------|----------------------------------------------------------------------------|
| `-f`, `--favourite NAME` | Favourite to load when the window opens.                                   |
| `--minimized`            | Start hidden in the tray, or minimised when there is no tray.              |
| `--tray`, `--no-tray`    | Keep an icon in the system tray and close the window to it. Default: tray. |

## dps menu

Put the studio in the application menu of the system.

### dps menu install

Add the studio, with its icon, to the application menu of this user. The command prints the path of the entry:

| System  | Entry                                                                        |
|---------|------------------------------------------------------------------------------|
| Linux   | `~/.local/share/applications/discord-profile-studio.desktop`                 |
| Windows | `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Discord Profile Studio.lnk` |
| macOS   | `Discord Profile Studio.app` in the Applications folder of the home folder   |

Run it again after a move, replacement or update of the Python environment that holds `dps`.

On macOS, the application and `dps` are two programs for the keychain. When one of them needs a token that the other
stored, macOS asks for the login password. Choose Always Allow to be asked only once for each token.

### dps menu remove

Remove the entry and its icon.

```console
$ dps gui --favourite Coding --minimized
```

## dps mcp

Serve MCP on stdin and stdout, so an [AI agent](sources.md#ai-agents-mcp) can edit favourites and show them. It needs
the `mcp` extra.

## dps presence

Show a favourite as Rich Presence. The Discord desktop app must run on the same computer. If it does not run yet, a
warning says so, and the presence shows once Discord runs. The favourite needs a client ID of 17 to 20 digits.

### dps presence run

`dps presence run NAME`

Show the favourite in this terminal. It stays until Ctrl+C or `dps presence clear`.

### dps presence apply

`dps presence apply NAME`

Show the favourite from a background process, beside the presences that already run. Discord shows only one presence of
the type Playing, so a second one takes the place of the first. See
[Several presences at once](window.md#several-presences-at-once) for all rules.

```console
$ dps presence apply Coding
```

### dps presence pipe

`dps presence pipe`

Show presences that a program writes to stdin, one JSON request on each line. See
[Presences from other programs](sources.md#another-program).

```console
$ echo '{"cmd": "favourites"}' | dps presence pipe
{"favourites": ["Coding"]}
```

### dps presence players

`dps presence players [--list] [NAME]`

Show what a desktop player plays, with the look of a favourite. It stays until Ctrl+C. See
[Desktop players](sources.md#desktop-players) for the players of each system. The type `listening` fits music.

`--list` prints the title, artist and player of everything that is open, without Discord.

```console
$ dps presence players --list
VLC media player: 'Song' by Band
```

### dps presence clear

`dps presence clear [NAME]`

Stop the presence of a favourite and clear it from the profile. Without a name, all of them stop.

### dps presence status

`dps presence status [--json]`

Show which favourites are presences now and whether Discord has them. JSON has the keys `running`, `names`, `connected`
and `discord_running`.

## dps profile

Keep the [profile](window.md#the-profile-tab) of a favourite: the values that go into Discord's profile settings by hand.

### dps profile set

Change the profile of a saved or a new favourite. Options left out keep the stored values. An empty one removes its
value.

| Option                                                   | Value                                           |
|----------------------------------------------------------|-------------------------------------------------|
| `--display-name`, `--pronouns`, `--about`, `--status`    | Text of up to 32, 40, 190 and 128 characters.   |
| `--avatar`, `--banner`                                   | A PNG, JPEG, GIF or WebP file. A copy is kept.  |
| `--banner-colour`, `--primary-colour`, `--accent-colour` | A colour as `#RRGGBB`.                          |
| `--extras`                                               | A reminder of decoration, effect and nameplate. |

```console
$ dps profile set "Night Owl" --display-name "Night Owl" --pronouns they/them --avatar owl.png
```

### dps profile show

Print the profile of a favourite, in the order of Discord's settings. `--json` prints it for scripts, with the paths of
the pictures.

### dps profile open

Open the profile settings of the Discord app.

## dps tray

### dps tray run

`dps tray run [-f NAME]`

Open the studio hidden in the tray. A running studio gets the request instead. `-f`, `--favourite NAME` loads a
favourite.

### dps tray status

Show whether the studio runs and what the presence shows.

```console
$ dps tray status
Studio is not running, no presence is running
```

### dps tray autostart

`dps tray autostart [--enable | --disable]`

Start the studio hidden in the tray at login. Without a flag, print `enabled` or `disabled`. The login entry
decides. A warning appears when the stored `autostart` setting differs. Autostart works on Windows (the `Run` key of
the current user), on Linux (`~/.config/autostart/discord-profile-studio.desktop`) and on macOS
(`~/Library/LaunchAgents/com.mattfor.discord-profile-studio.plist`). On other systems there is no login entry: the
command prints `disabled`, `--disable` stores the setting and succeeds, and only `--enable` fails.

```console
$ dps tray autostart --enable
```

## dps widget

Fill in and push profile widgets. Each widget belongs to one Developer Portal application. The bot
token of that application is stored once and serves every favourite. `FAVOURITE` is the name of a saved favourite and
`APP_ID` is the application ID.

### dps widget token

`dps widget token [--backend NAME]`

Store the bot token of a widget's app, after Discord confirms it. The command asks for the token and never reads it
from the command line. It prints the link that authorises the app for the account. Open it once.

### dps widget forget

`dps widget forget [--backend NAME] APP_ID`

Forget the stored bot token of an app. Every favourite with its widget uses that token.

### dps widget show

`dps widget show [--backend NAME] [--json] APP_ID`

Show the fields that the widget's config on Discord asks for: the type, whether the field can stay empty, and where the
widget shows it. It needs the bot token.

### dps widget list

`dps widget list [--json] FAVOURITE`

List the widgets of a favourite in profile order, with their values.

### dps widget add

`dps widget add [OPTIONS] FAVOURITE APP_ID`

Add an app's widget to a favourite. The fields and the layout come from its config on Discord. Adding it again
refreshes them and keeps the values that still fit. With `--config` the command needs no bot token.

| Option                 | Meaning                                                                                  |
|------------------------|------------------------------------------------------------------------------------------|
| `--config FILE`        | Widget config that the widget editor in the Developer Portal copied, instead of Discord. |
| `--sample FILE`        | Sample data, JSON like `{"data": {"dynamic": [...]}}`. Matching values are filled in.    |
| `--offline`            | Take the fields from `--sample` instead of Discord. `dps widget push` checks them.       |
| `-b`, `--backend NAME` | Token store for this run.                                                                |

### dps widget design

`dps widget design [--name NAME] [--stat LABEL:TYPE]... FAVOURITE APP_ID`

Design a widget and add it to a favourite, without the Developer Portal. The top shows a title, a subtitle and a
picture. Below come up to six statistics, or a progress bar without any. `TYPE` is `number`, `duration` or `text`; without
it a statistic is a number. Values that still fit stay. Nothing is sent to Discord.

```console
$ dps widget design Coding 123456789012345678 --name "Night Harbour" --stat Wins --stat "Time played:duration"
```

### dps widget layout

`dps widget layout [--publish] [--yes] [--backend NAME] FAVOURITE APP_ID`

Send the layout of a widget to Discord, which keeps it as a draft. `--publish` also lets other people see it. The command
asks before it replaces another layout; `--yes` replaces it without a question. It needs the bot token. Discord does not
document these requests, so it can refuse or change them.

### dps widget set

`dps widget set FAVOURITE APP_ID FIELD VALUE`

Set one field. The value is checked against the type of the field: text, a number, a duration like `6h 30m`, or an
`http(s)` image URL. `FIELD` is the name that `dps widget list` shows.

```console
$ dps widget set Coding 123456789012345678 title "Docs"
```

### dps widget pull

`dps widget pull [--backend NAME] FAVOURITE APP_ID`

Fill in the values that Discord stores for a widget. A field that Discord has no value for keeps its own.

### dps widget move

`dps widget move FAVOURITE APP_ID POSITION`

Move a widget to another place. `POSITION` starts at 1. The order is the order on the profile.

### dps widget remove

`dps widget remove FAVOURITE APP_ID`

Remove an app's widget from a favourite.

### dps widget push

`dps widget push [--backend NAME] FAVOURITE`

Push the widget values of a favourite to the profile. Nothing is sent while a value is missing or wrong.

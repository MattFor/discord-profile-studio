# Presences from other programs

A browser extension, a desktop player, an AI agent or another program can show a presence through Discord Profile
Studio. Each one has its own connection to Discord and does not touch the favourite from `dps presence apply`. Its
presence ends when the program ends.

The look comes from a favourite: client ID, name, type, images and buttons. The program replaces only what changes,
such as the title of a song. So first save a favourite with a client ID, in the window or with `dps fav save`.

`dps presence status` and the window show only favourites, not these presences.

[Addons](https://dps.mattfor.com/addons.html) has ready ones to download. Anyone can submit one there.

## The browser extension

The addon Now Playing shows what a site plays: title, artist, cover and time. It has no access to any site until one is
allowed, and it works only on `https` sites.

| Browser                                       | Version | File                                                                                                    |
|-----------------------------------------------|---------|---------------------------------------------------------------------------------------------------------|
| Firefox, Waterfox, LibreWolf                  | 140     | [discord-profile-studio.xpi](https://dps.mattfor.com/download/discord-profile-studio.xpi)               |
| Chrome, Chromium, Edge, Brave, Vivaldi, Opera | 120     | [discord-profile-studio-chrome.zip](https://dps.mattfor.com/download/discord-profile-studio-chrome.zip) |

The version is the oldest one of Firefox or Chromium that the extension supports.

1. Allow the extension to start `dps`. This covers every browser above that is installed, so run it again after the
   installation of another one:

   ```bash
   dps browser install
   ```

2. Download the file for the browser. Its [source code](https://github.com/MattFor/discord-profile-studio-addons/tree/master/addons/now-playing)
   and its versions are in the repository of the addons.
3. Install it, as the next two sections show.
4. Open a site that plays something. Click the puzzle piece in the toolbar, then Discord Profile Studio.
5. Choose a favourite, click "Show this site" and allow the access that the browser asks for.

### Firefox and its forks

Mozilla signed the file, so no setting has to change. Click the file, then Continue to Installation and
Add. The browser installs newer versions itself.

### Chrome and its forks

1. Unpack `discord-profile-studio-chrome.zip` into a folder that can stay. The browser reads the extension from there
   at every start.
2. Open `chrome://extensions` and turn on "Developer mode".
3. Click "Load unpacked" and choose the folder.

The ID on that page must be `jfnjfegbmicledmnefgakkmammmnmebd`. With another ID the browser does not start `dps`.

### What it shows

Each site has its own favourite, so a music site can say "Listening to" and a video site "Watching". With several
pages playing, the one that started last is shown. A pause of more than 10 seconds ends the presence. The popup shows
the last error of that site, for example a favourite without a client ID.

On YouTube the small picture shows what plays next: the same video again, a shuffled playlist or a playlist that loops.
With none of them the favourite keeps its own small picture.

The extension reads the page title and what the page tells the browser about its player. It sends that to `dps` on
the same computer, and `dps` sends it to Discord. The browser keeps extensions out of private windows unless they are allowed
there.

To remove it, remove the extension in the browser and run `dps browser remove`. A browser from Flatpak or Snap may not
be able to start `dps`. Beta and developer versions of Chrome and its forks have folders of their own, which
`dps browser install` does not set up.

## Desktop players

`dps` can show what a music or video player on the desktop plays: title, artist, cover and time. Save a favourite with a
client ID and the type `listening`, then run:

```bash
dps presence players NAME
```

It stays until Ctrl+C. `dps presence players --list` prints what the players have open, and sends nothing to Discord.

| System  | Players                                                        | Cover                         |
|---------|----------------------------------------------------------------|-------------------------------|
| Linux   | Players with MPRIS, such as VLC, Spotify, Rhythmbox and Elisa. | When the player gives a link. |
| Windows | Players that show in the media controls of Windows.            | No.                           |
| macOS   | Music and Spotify.                                             | Spotify only.                 |

- With several players, the one that started last is shown.
- A pause of more than 10 seconds ends the presence. It comes back when the player plays again.
- Discord loads a cover only from a link that starts with `https://`. Without one, the image of the favourite stays.
- Browsers are left out, because any page can play something. The [browser extension](#the-browser-extension) shows only
  the sites that are allowed.
- A new name for the favourite ends the presence at the next track.

On macOS, a question appears the first time: allow the terminal or the studio to control Music or Spotify. The setting is
in System Settings > Privacy & Security > Automation. Music may not tell the title of a song that plays from Apple Music
and is not in the library.

## AI agents (MCP)

`dps mcp` is an MCP server on stdin and stdout. It needs the `mcp` extra, from the clone:

```bash
python -m pip install ".[mcp]"
```

Set the command of the MCP client to `dps mcp`. In Claude Code:

```bash
claude mcp add discord -- dps mcp
```

Any other client takes the same command, in its list of MCP servers:

```json
{
  "mcpServers": {
    "discord": { "command": "dps", "args": ["mcp"] }
  }
}
```

| Tool                                   | Effect                                                                     |
|----------------------------------------|----------------------------------------------------------------------------|
| `list_favourites`                      | List the names of the favourites.                                          |
| `get_favourite`                        | Read the presence, widgets, profile and tags of a favourite.               |
| `save_favourite`                       | Make a favourite, or change the given fields of a saved one.               |
| `rename_favourite`, `delete_favourite` | Rename or delete a favourite.                                              |
| `show_presence`                        | Show a favourite. `details` and `state` replace its first and second line. |
| `clear_presence`                       | Remove the presence of a favourite, or all of them.                        |
| `set_widget_values`                    | Fill in the fields of a widget.                                            |
| `push_widgets`                         | Send the widgets of a favourite to the profile.                            |
| `show_profile_settings`                | Open Discord's profile settings, to paste the values of a profile.         |

The presence ends with the session of the agent. Everyone who sees the profile can read what an agent writes there. An
agent cannot unlock the encrypted token store: push the widgets in the window or with `dps widget push` then.

Without MCP, an agent can use the commands: `dps fav save`, `dps profile set` and `dps widget set` write, and `--json`
gives answers for programs.

## Another program

Start `dps presence pipe` and write one JSON object on each line of its stdin. It answers each line with one JSON
object on stdout. Keep stdin open: the presence ends when it closes.

```python
import json
import subprocess

dps = subprocess.Popen(
    ["dps", "presence", "pipe"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
)


def ask(**request):
    print(json.dumps(request), file=dps.stdin, flush=True)
    return json.loads(dps.stdout.readline())


print(ask(cmd="show", favourite="Coding", presence={"details": "Chapter 3"}))
input("Enter stops the presence")
```

### Requests

| Request                                                         | Answer                      |
|-----------------------------------------------------------------|-----------------------------|
| `{"cmd": "show", "favourite": NAME, "presence": {…}, "id": ID}` | `{"shown": true}`           |
| `{"cmd": "clear", "id": ID}`                                    | `{"shown": false}`          |
| `{"cmd": "favourites"}`                                         | `{"favourites": [NAME, …]}` |

- `favourite` and `presence` are both optional, but together they need a `client_id`.
- `id` is any text and optional. Each ID is a presence of its own, so a program can show several. A `show` with the same
  ID replaces what that ID showed. `clear` without an ID removes all of them.
- Discord shows only one presence of the type Playing. When a new one takes the place of another one of the program, the
  answer names it: `{"shown": true, "replaced": [ID]}`.
- A field in `presence` replaces the whole field of the favourite. Fields that are left out stay.
- While Discord does not run, `show` answers `{"shown": false, "warning": TEXT}`. The presence shows once Discord runs.
- An application can connect to Discord twice at once, and then once every 30 seconds. Each ID is a connection, so the
  third one of the same application answers with a warning and shows later.
- Discord takes five changes in 20 seconds, counted over all presences. After that, `show` answers with a warning too, and the last presence sent
  shows as soon as Discord takes it.
- A refused request answers `{"error": TEXT}`, and what was shown before stays.

### Presence fields

| Field                        | Value                                                                                                                                          |
|------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------|
| `client_id`                  | Application ID from the Developer Portal, as text.                                                                                             |
| `name`, `details`, `state`   | Text of 2 to 128 characters.                                                                                                                   |
| `details_url`, `state_url`   | A link of at most 256 characters.                                                                                                              |
| `activity_type`              | 0 playing, 2 listening, 3 watching, 5 competing.                                                                                               |
| `status_display`             | What the member list shows: 0 name, 1 state, 2 details.                                                                                        |
| `large_image`, `small_image` | `{"key": …, "text": …, "url": …}`. The key is an image name of the application or a link.                                                      |
| `party`                      | `{"size": 1, "maximum": 4}`                                                                                                                    |
| `timestamps`                 | `{"mode": "custom", "start": …, "end": …}` in Unix seconds. Other modes: `none`, `since_start`, `since_connect`, `since_update`, `local_time`. |
| `buttons`                    | At most two of `{"label": …, "url": …}`.                                                                                                       |

`dps fav show NAME` prints a favourite with these fields.

To share the program, submit it with the [form](https://github.com/MattFor/discord-profile-studio-addons/issues/new?template=addon.yml).
If it is verified and proven safe, it is added to the [Addons](https://dps.mattfor.com/addons.html). The
[Focus Timer](https://github.com/MattFor/discord-profile-studio-addons/blob/master/addons/focus-timer/focus-timer.py)
there is a short example.

The browser extension uses the same requests through native messaging: the browser starts `dps-browser-host`, and the
browser lets only the extension ID in the file that `dps browser install` writes do that.

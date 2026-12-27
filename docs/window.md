# The studio window

The window designs a favourite: a named presence with its widgets. It shows a live preview beside the editor. This guide
is also in the window: choose Help > User guide, or press F1.

## Requirements

- The files of a release bring everything along. The Python package needs Python 3.12 or newer with Tk. On Linux, Tk is a
  package of its own: `python3-tk` on Debian and Ubuntu, `python3-tkinter` on Fedora, `tk` on Arch.
- To show a presence, run the Discord desktop app on the same computer.
- A presence needs a client ID. It is the Application ID of an application in the Discord Developer Portal. Create the
  application there and copy the number from its General Information page.
- A widget needs the Application ID of an application in the Developer Portal, and the bot token of it. Discord
  offers widgets to games that are claimed in the Developer Portal and have the Social SDK enabled. Only the team of
  an application sees a draft widget.

## Start the window

```console
$ dps gui
```

The command `discord-profile-studio-gui` does the same and opens no terminal window on Windows.

| Option                   | Meaning                                                       |
|--------------------------|---------------------------------------------------------------|
| `-f`, `--favourite NAME` | Load this favourite when the window opens.                    |
| `--minimized`            | Start hidden in the tray, or minimised when there is no tray. |
| `--tray`, `--no-tray`    | Keep an icon in the system tray. Default: tray.               |

Only one window runs at a time. A second launch brings the running window to the front. With `--favourite`, it loads
that favourite there. If a dialog is open, the window answers the dialog first. If the running window does not answer in
five seconds, the second launch ends with an error.

If no display is available, the command stops with the error `could not open the window`.

## The three panes

| Pane   | Content                                                                               |
|--------|---------------------------------------------------------------------------------------|
| Left   | The favourites list, with a filter box and the New button. It starts folded.          |
| Middle | The editor, with the tabs Presence, Widgets, Profile and Account.                     |
| Right  | The preview, with Push widgets below on the Widgets tab. On Account, the token store. |

Click the strip with the name Favourites at the left edge to unfold them, or pull the edge to the right. The arrow beside
New folds them again. View > Favourites does both. The window remembers the choice.

On the first launch, a quick guide goes through the parts of the window. Skip or Escape ends it. Help > Quick guide shows
it again.

The panes, the pages and the lists move when they change. To turn this off, clear View > Animations. A system that is set
to less movement also turns it off.

Each tab has a rail of pages on its left side. Click a page to open it, or move with the Up and Down keys and press
Enter or Space. A gear marks the open page, and a red ring marks a page with a problem.

Drag the borders to resize the panes. The window remembers its size and pane widths. View > Theme switches between dark
and light, and the preview cards follow it. View > Accent colour... changes the colour of the main button, the open item
and the focused field. Click a colour, move it with the arrow keys, or type it like `#EA580C`. The colour gets lighter or
darker where it is too close to the background.

### The header

The header holds the menus. On the right it shows the name of the open favourite, and Unsaved changes while there are
some. Click the name to open another favourite from a list. On macOS the menus are in the menu bar at the top of the
screen.

### The bottom row

The bottom row shows the last message and the state of the presence, then the buttons Show presence, Stop, Save as...
and Save.

The small line on the left is the console. It shows the last request of the studio: the time, the method, the result,
the duration and the address. `IPC` marks a request to the Discord app on the computer. Rest the pointer on the line to
see the last eight. The console never shows a token, the text of a request or the part of an address after the `?`.

### Language

View > Language... lists the languages. Type a part of the name to find one, and choose Use. The studio downloads the
file of that language from `dps.mattfor.com`, and shows it after a restart. No other language is on the computer.
Languages with a script of their own, such as Japanese, Korean, Chinese, Arabic and Hindi, also bring a font of 1 to 6 MB.

The first start takes the language of the system by itself, and the quick guide names it. The studio opens in English when
it does not have that language, or when the file cannot be reached.

A new version of the studio gets the new file of the language at its start. A text without a translation shows in
English, and so do this guide, the commands and most messages from Discord and the system.

On Linux, the window toolkit cannot join letters or write from right to left. So Arabic, Bengali, Burmese, Hebrew, Hindi,
Kannada, Malayalam, Persian, Punjabi, Tamil and Urdu are in the list only on Windows and macOS.

The first translations are made by a machine. Corrections are welcome: see
[Translations](https://github.com/MattFor/discord-profile-studio/blob/master/CONTRIBUTING.md#translations).

### Menus and keys

| Action                | Key          |
|-----------------------|--------------|
| New favourite         | Ctrl+N       |
| Save                  | Ctrl+S       |
| Save as               | Ctrl+Shift+S |
| Import                | Ctrl+O       |
| Show presence         | F5           |
| Stop presence         | Shift+F5     |
| Undo                  | Ctrl+Z       |
| Redo                  | Ctrl+Shift+Z |
| User guide            | F1           |
| Open the first menu   | F10          |
| Quit (not on Windows) | Ctrl+Q       |

On macOS, use Command instead of Ctrl, and Command+W to close the window. On Windows, use Alt+F4 to exit. On Windows and
Linux, Alt with the underlined letter opens a menu.

The File menu works on the open favourite:

| Entry                           | Effect                                                                           |
|---------------------------------|----------------------------------------------------------------------------------|
| Open                            | Load another favourite.                                                          |
| Revert to saved...              | Drop the unsaved changes. It asks first.                                         |
| Rename..., Duplicate            | Give the favourite another name, or make a copy of it.                           |
| Delete                          | Delete the favourite. Undo brings it back.                                       |
| Import..., Export...            | Read favourites from files, or write the open one to a file.                     |
| Settings > Keep running...      | Hide the window in the tray when it closes. See [Close to tray](#close-to-tray). |
| Settings > Start in the tray... | Start the studio at login. See [Autostart](#autostart).                          |
| Settings > Show the last...     | Show the last presence when the studio starts. See [Autostart](#autostart).      |

Edit > Undo takes back the last change to the open favourite, in any field or widget. It also works after a save. Edit >
Redo makes the change again. After Delete, Undo brings the favourite back with its unsaved changes. Another favourite
starts with no changes to undo.

The studio keeps unsaved changes in a draft. After a crash or a power cut, the next start brings them back.

The Help menu opens this guide. Its other entries open the issue tracker and Ko-fi in the browser.

## The favourites list

The list shows each favourite with its tags. The number of favourites shows in the header.

- **Preview.** Rest the pointer on a favourite to see it in the preview, except on the Account tab. The delay
  is the `hover_preview_delay_ms` setting.
- **Load.** Click a favourite, or select it and press Enter or Space. If the current favourite has unsaved changes,
  the window asks to save them first.
- **Filter.** Type in the box. The list keeps the favourites whose name or tags hold every word in it.
- **Rename.** Choose Rename in the right-click menu, or press F2. Enter confirms. A name in use is refused and the
  edit stays open.
- **Duplicate.** Choose Duplicate, or press Ctrl+D. The copy gets a number, like `Coding (1)`.
- **Delete.** Choose Delete, or press Delete. Undo brings the favourite back until another one is deleted or the studio
  quits.
- **Import.** File > Import... reads the JSON files that Export writes, CustomRP `.crp` presets and CustomRP
  `user.config` files. It takes several files at a time. A name in use gets a number.
- **Export.** Choose Export in the right-click menu, or File > Export.... The window writes a JSON file that File >
  Import... and `dps fav import --source dps` read.

On Linux the file dialogs are those of the desktop. A desktop without the `xdg-desktop-portal` service gets a plain one.

Right-click opens the menu with Load, Rename, Duplicate, Export and Delete. On the keyboard, Shift+F10 or the Menu key
opens it. Arrow keys, Page Up, Page Down, Home and End move the cursor.

New starts a blank favourite. Save writes the current favourite. Save as writes it under a new name. A favourite with unsaved
changes shows a `*` before its name in the title (a dot in the close button on macOS).

## The Presence tab

The tab edits the presence of the favourite. The preview shows it as Discord draws it on a profile. A game has its name as
the title. For the other types, the name goes into the first line and the details are the title. A presence without a name
shows the name of the application, and one without images shows its icon.
The rail has six pages and shows a summary of each one. Each field is checked while the text changes. A problem shows
under the field, and the rail counts the fields to fix on each page. Save keeps the saved value of a field that does not
parse. If the rest of its party or time does not fit that saved value, the rest keeps its saved values too. The message
names every field that was not saved.

| Page        | Field                        | Check                                                                                             |
|-------------|------------------------------|---------------------------------------------------------------------------------------------------|
| Application | Client ID                    | 17 to 20 digits. Required to show the presence.                                                   |
|             | Name                         | 2 to 128 characters, or empty.                                                                    |
|             | Type                         | Playing, Listening to, Watching or Competing in.                                                  |
|             | Member list shows            | Which line the member list shows: Name, State or Details.                                         |
| Text        | Details, State               | 2 to 128 characters each, or empty.                                                               |
|             | Details link, State link     | A link that starts with `http://` or `https://`, up to 256 characters.                            |
| Images      | Large image, Small image     | A key of at most 256 characters, or an image link.                                                |
|             | Large/small image text, link | Hover text, and a link for the image.                                                             |
| Party       | Size, Maximum                | Whole numbers that are not negative. A size needs a maximum. The size may not exceed the maximum. |
| Time        | Time shown                   | See below.                                                                                        |
| Buttons     | Label, link                  | At most 2 buttons. A label has at most 32 characters. A link has at most 512 characters.          |

A third button that came from an import is kept, but the window cannot edit it.

### Images and the asset picker

An image key is either the key of an art asset that was uploaded to the application, or a web link to an image. To
list the keys of the application, enter the client ID and choose Load names beside the image field. The field then
offers the keys in a list. If the application has no uploaded images, the picker says so. If the client ID changes
while the names load, load them again.

The preview shows the images when it can load them. It caches them in the background.

### Time

| Time shown                  | Effect                                       |
|-----------------------------|----------------------------------------------|
| None                        | No time.                                     |
| Since the presence started  | Elapsed time from the start of the presence. |
| Since connecting to Discord | Elapsed time from the connection to Discord. |
| Since the last update       | Elapsed time from the last update.           |
| Local time of day           | Elapsed time since midnight.                 |
| Custom                      | A start, an end, or both.                    |

The Custom start and Custom end fields are active only in the Custom mode. They use local time, written as
`YYYY-MM-DD HH:MM:SS`. The end must be later than the start. A custom start in the future with no end counts down to
that time. The preview shows the time since the start, the time left with an hourglass, or a progress bar for listening
and watching.

### Automatic

Presence > Switch automatically lets the studio pick the favourites. The Automatic page says when a favourite fits:

- _While this program runs_: the name of a program, like `blender` or `blender.exe`.
- _From_ and _Until_: local times of day, like `22:00`. An end before the start is on the next day.
- _Turns_: the favourite takes turns with the others that take turns. Presence > Length of a turn sets the minutes.

All conditions of a favourite have to hold. Favourites that Discord can show
[together](#several-presences-at-once) are all shown. Of the others, one with a program comes before one with a time of
day, and that one before one that only takes turns. The studio acts only when the choice changes, so a presence that is
started or stopped by hand stays as it is until then. When a favourite no longer fits, the studio stops it.

This works while the studio runs, also in the tray.

### Music from players

Presence > Music from players shows what a music player on the computer plays. The favourite that is picked there gives
the application, the images and the buttons. The page about the [command line](cli.md) says which players work.

### Several Discord clients

Presence > Discord client lists the clients that run on the computer, for example Discord and Discord PTB with two
accounts. The presence goes to the one that is picked. _First that answers_ is right when only one runs.

## The Widgets tab

Widgets show on a Discord profile. Each widget belongs to one application in the Developer Portal.

1. Enter the Application ID and choose Add widget. The window fetches the fields of the widget from Discord.
2. Enter the bot token of the application when the window asks. Discord confirms it before it is stored. The token
   serves every favourite.
3. Choose Authorise app... once and accept the request in the browser. Discord then lets the application write to the
   profile.
4. Fill in the fields. Each value is checked while it changes.
5. Choose Push widgets to send the values to the profile.

A favourite can hold any number of widgets, one for each application. Before the first request, the studio checks the
limits of Discord: 30 values and 10 KB for each widget, and 100 characters for a text. When Discord asks to slow down,
the studio waits up to 10 seconds and sends the request again. After a longer limit it says when to try again.

### Design a widget

The Developer Portal has an editor for widgets, but a simple widget can also be made in the window:

1. Enter the Application ID and choose Design new....
2. Enter the name of the widget and up to six statistics, each with its type. Without statistics the widget gets a
   progress bar.
3. Choose Use layout. The widget joins the favourite, and the preview shows it. Fill in its values.
4. Choose Send layout. Discord keeps the layout as a draft. If Discord has another layout for the application, the
   window asks before it replaces that one.
5. Choose Publish layout to let other people see the widget.
6. Choose Push widgets to send the values.

Send layout and Publish layout use the bot token. If none is stored, choose Replace bot token... first. Discord does not
document these two requests, so it can refuse or change them. The application itself, its name, its icon and the claim
of a game stay in the Developer Portal.

### Add a widget from a file

Add from file... needs no bot token. It reads the JSON that the widget editor in the Developer Portal copies: the
config of the widget, or its sample data. A config also brings the layout.

Each widget has its own page:

| Button                                 | Result                                                                         |
|----------------------------------------|--------------------------------------------------------------------------------|
| Up, Down                               | Move the widget. The order is the order on the profile.                        |
| Refresh                                | Fetch the fields and the layout again. Values that still fit stay.             |
| Load values                            | Fill in the values that Discord stores now.                                    |
| Design...                              | Change the name and the statistics. Values that still fit stay.                |
| Send layout                            | Put the layout on Discord. It asks before it replaces another one.             |
| Publish layout                         | Let other people see the widget, with the layout that Discord has.             |
| Open portal...                         | Open the widget editor of the application in the Developer Portal.             |
| Authorise app...                       | Open the page that lets the application write to the profile.                  |
| Replace bot token..., Forget bot token | Change or remove the stored token. Every favourite with this widget uses it.   |
| Remove widget                          | Remove the widget from the favourite. The profile on Discord keeps its values. |

A field has one of four types:

- Text: at most 100 characters.
- Number: the profile shows it short, 1500 as 1.5K.
- Duration: write `6h 30m`, or a number of milliseconds.
- Image: an `http` or `https` address that Discord can reach.

An optional field has a fallback in the layout. Discord shows the fallback while the field is empty. Push widgets sends
nothing while a value is missing or wrong.

The preview draws each widget with its layout and outlines the open one. A widget that was saved without a layout shows
as a list of its fields: choose Refresh to get the layout.

## The Profile tab

A favourite can also hold a whole Discord profile: display name, pronouns, about me, status, avatar, banner and colours.
Save one favourite for each identity, and change between them in a few clicks. The preview shows the profile card above
the presence.

- **Text.** Discord takes 32 characters for the display name, 40 for the pronouns, 190 for about me and 128 for the
  status. A longer text is marked.
- **Pictures.** PNG, JPEG, GIF and WebP. The studio keeps a copy, so the original file can go.
- **Colours.** The banner colour, the two colours of the theme, and a reminder of the decoration, effect and nameplate.
- **Copy to Discord.** One Copy button for each value, in the order of Discord's settings.

Use this profile does all that a program can do at once. It shows the presence, pushes the widgets, and opens Discord's
profile settings beside the Copy page. Copy each value and paste it there. A picture is copied as the path of its file:
paste it in the file dialog.

Discord lets no program change the profile of a person. A program that does it anyway uses the login of the account,
which Discord forbids and can close the account for. So the studio leaves the last step to the clipboard.

An exported favourite holds the texts and colours of the profile, but not its pictures.

## The Account tab

The rail lists the stored tokens in two groups, Accounts and Widget bots. The page of a token shows its kind,
application, scopes, expiry and a masked access token. A bot token added or removed in the Widgets tab shows here at
once.

- **Sign in.** Choose Sign in in the rail. Enter an account name, the client ID and secret of an OAuth2 application,
  the redirect URI and the scopes. Open the sign-in page in the browser, then paste the redirect URL or its code and
  choose Sign in.
- **Find.** Finds the bot tokens and client secrets of the applications, so there is nothing to type. See
  [Find credentials](#find-credentials).
- **Sign out.** Removes the token of the open account. An OAuth2 token can also be revoked at Discord, which needs the
  client ID and secret.
- **Remove token.** Removes the bot token of the open widget. Adding or pushing that widget asks for it again.

The token store column on the right replaces the preview:

- **Backend.** Choose the OS keyring, the encrypted file or auto, then choose Use. The text below shows the backend in
  use, the available ones and where the encrypted store lives.
- **Refresh.** Reads the tokens again. If the encrypted file is locked, the button reads Unlock and asks for the
  passphrase.

The store opens in the background, so a slow or locked keyring does not freeze the window.

### Find credentials

Choose Find in the rail. The page looks in three places:

- **The clipboard.** Choose Open portal and copy the bot token of an application. Go back to the window, and the page
  lists it. For a client secret, copy the application ID first. The page reads the clipboard when it opens, and each time
  the window gets the focus while it is open.
- **A folder.** Choose Choose folder... and pick the folder of a bot. The search reads `.env`, settings and source files up
  to 1 MB. It leaves out hidden folders, packages, builds, and the folders where macOS and Windows keep the data of
  programs.
- **The environment variables** of the studio.

The list shows the application and the place of each find, never the value. Store checks each selected bot token with
Discord and puts it in the token store. The Widgets tab then offers that application to add. A client secret is not
stored: Sign in... fills in the sign-in page with it.

The studio does not take the login of a Discord account from the Discord app or the browser. Discord does not permit
programs to use one, and can close an account for it.

## Show and stop a presence

Choose Show presence (F5) to show the current favourite. Choose Stop (Shift+F5) to clear it. The status bar shows
`Showing NAME, connected to Discord` or `waiting for Discord`. The presence runs in a background process that stays
after the window closes. `dps presence status` and `dps presence clear` control the same presence.

The favourite must be saved, without unsaved changes, and have a valid client ID. Otherwise the window tells what to
fix. If something else stops the presence, the window reports it.

### Several presences at once

Open another favourite and choose Show presence again: it shows beside the first one. When several run, Stop asks which
one to end, or ends all of them. Discord has these rules:

- Only one presence of the type Playing shows. A second one takes the place of the first. A game that Discord detects
  by itself is Playing too.
- Listening, Watching and Competing have no maximum. Two of the same type with the same application and the same name
  count as one, so the newer one stays.
- Discord takes five changes in 20 seconds, counted over all presences. The studio keeps the newest state of the rest
  and sends it as soon as Discord takes it.
- An application can connect to Discord twice at once, and then once every 30 seconds. More presences of the same
  application wait for their turn, and show by themselves. A favourite that takes the place of another one of its
  application keeps the connection and does not wait.
- Discord sets the order of the presences by itself.

When Discord refuses a presence, for example after its application was deleted, the studio tries it less and less
often, at most every five minutes.

## Favourite GIFs

View > Favourite GIFs... shows the favourite GIFs of a Discord account. Discord keeps them as links only, so it needs a
list first. Discord in a browser gives one, in the way that
[Download Favourite Discord GIFs](https://github.com/MattFor/download-favourite-discord-gifs#readme) describes. Open
that file with Open list... It stays on the computer.

- Saved GIFs play in the list, unless View > Animations is off. Click any GIF to play it larger. Find searches the
  names, and Page Up and Page Down turn the pages.
- Save stores the GIF that plays, and Save all stores every GIF with a working link. Stop ends that after the current
  files. The files go to `discord-gifs` in the pictures folder. Folder... changes that.
- GIFs that were sent as a file have a link that ends after a day. They are last, as Link expired. A new list has fresh
  links for them.
- Some GIFs are videos on the internet. [FFmpeg](https://ffmpeg.org) is needed to play them here.

## The tray

With the tray on, the window keeps an icon in the system tray, which is the menu bar on macOS. The dot in the icon is
filled while a presence is connected to Discord. The menu has three entries:

| Entry               | Effect                                                      |
|---------------------|-------------------------------------------------------------|
| Show                | Bring the window back. It is the default entry of the icon. |
| Start/stop presence | Show the current favourite, or stop the running presence.   |
| Quit                | Close the studio. It asks about unsaved changes first.      |

On Windows and Linux, a left click on the icon opens the window and a right click opens the menu. A Linux panel with
AppIndicator can open the menu for both.

A click on Start/stop presence while the presence starts or stops waits until that is done.

While the window is hidden or in the back, the studio sends a desktop notification for the result of a presence
action. Linux needs `notify-send` or `gdbus` for it. On Windows it comes from the tray icon, so there is none with
`--no-tray`. On macOS, start the studio from the application that `dps menu install` makes. macOS then asks once to
allow the notifications, which have the name of the studio. A click on one opens the window. In other cases they come
from Script Editor.

### Close to tray

With File > Settings > Keep running in the tray when closed on (the default), closing the window hides it in the tray.
On macOS, a click on the icon in the Dock also brings it back. With the setting off, or without a tray icon, closing the
window quits the studio. A change applies at once. The command line has the same setting:

```console
$ dps config set close_to_tray false
```

### Autostart

Autostart starts the studio hidden in the tray at login. Choose File > Settings > Start in the tray at login, or run:

```console
$ dps tray autostart --enable
```

File > Settings > Show the last presence at the start, or `dps config set autoconnect true`, shows the presence again
that was on when the computer or the studio stopped. A presence that was stopped with Stop or `dps presence clear` stays
off.

`dps config set autostart true` does the same as the menu. `dps tray run` opens the studio hidden in the tray, and
`dps tray status` shows whether it runs.

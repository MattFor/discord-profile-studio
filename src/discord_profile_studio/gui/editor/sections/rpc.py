import re
import tkinter as tk
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from tkinter import ttk

from discord_profile_studio.core.validation import MAX_BUTTONS, validate_presence
from discord_profile_studio.gui.components.scrollable import ScrollableFrame
from discord_profile_studio.gui.editor.asset_picker import AssetPicker
from discord_profile_studio.gui.editor.fields import (
    NOTE_MIN_WRAP,
    ButtonRow,
    LabelledCombo,
    LabelledEntry,
    LabelledField,
)
from discord_profile_studio.gui.editor.sections.base import EditorSection
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.models.presence import (
    ActivityType,
    Button,
    Presence,
    StatusDisplay,
    TimestampMode,
)

TYPES = {
    ActivityType.PLAYING: "Playing",
    ActivityType.LISTENING: "Listening to",
    ActivityType.WATCHING: "Watching",
    ActivityType.COMPETING: "Competing in",
}
DISPLAYS = {
    StatusDisplay.NAME: "Name",
    StatusDisplay.STATE: "State",
    StatusDisplay.DETAILS: "Details",
}
MODES = {
    TimestampMode.NONE: "None",
    TimestampMode.SINCE_START: "Since the presence started",
    TimestampMode.SINCE_CONNECT: "Since connecting to Discord",
    TimestampMode.SINCE_UPDATE: "Since the last update",
    TimestampMode.LOCAL_TIME: "Local time of day",
    TimestampMode.CUSTOM: "Custom",
}

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
TIME_HINT = "Custom times are local, written as YYYY-MM-DD HH:MM:SS"
MORE_BUTTONS = f"Buttons after number {MAX_BUTTONS} are kept, but cannot be edited here"
BAD_TIME = "expected a time like 2026-01-31 18:30:00"
BAD_NUMBER = "expected a whole number"

CUSTOM_TIMES = ("timestamps.start", "timestamps.end")
# Problems of a whole group are shown under its last field
GROUP_FIELDS = {"party": "party.maximum", "timestamps": "timestamps.end"}


# How a model value is written in its field and read back, parse raises ValueError with what to fix
@dataclass(frozen=True, slots=True)
class Format:
    show: Callable[[object], str]
    parse: Callable[[str], object]


def _show_number(value: object) -> str:
    return str(value) if value else ""


def _parse_number(text: str) -> int:
    text = text.strip()

    if not text:
        return 0

    # int() alone would also accept "1_000" and digits of other scripts
    if re.fullmatch(r"-?[0-9]{1,18}", text) is None:
        raise ValueError(BAD_NUMBER)

    return int(text)


def _show_time(value: object) -> str:
    if not isinstance(value, int):
        return ""

    try:
        moment = datetime.fromtimestamp(value, UTC).astimezone()
    except (OSError, OverflowError, ValueError):
        # No calendar date to show, e.g. for milliseconds
        return str(value)

    return moment.replace(tzinfo=None).isoformat(" ", "seconds")


def _parse_time(text: str) -> int | None:
    text = text.strip()

    if not text:
        return None

    # strptime() alone would also accept "18:30:4", a time that is still being typed
    if re.fullmatch(r"[0-9]{4}(-[0-9]{2}){2} [0-9]{2}(:[0-9]{2}){2}", text) is None:
        raise ValueError(BAD_TIME)

    try:
        return int(datetime.strptime(text, TIME_FORMAT).astimezone().timestamp())
    except (OSError, OverflowError, ValueError) as e:
        raise ValueError(BAD_TIME) from e


def _choice[T: Enum](captions: Mapping[T, str]) -> Format:
    values = {caption: value for value, caption in captions.items()}

    def show(value: object) -> str:
        return next(caption for caption, known in values.items() if known is value)

    return Format(show, values.__getitem__)


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


TEXT = Format(str, str)
CLIENT_ID = Format(str, str.strip)
NUMBER = Format(_show_number, _parse_number)
TIME = Format(_show_time, _parse_time)


class RpcSection(EditorSection):
    section: Section = Section.RPC
    scroll: ScrollableFrame
    # By path in the model, as validate_presence names them
    fields: dict[str, LabelledField]
    pickers: list[AssetPicker]
    button_rows: list[ButtonRow]
    buttons_note: ttk.Label
    buttons_problem: tk.StringVar

    def build(self) -> None:
        self.fields = {}
        self._formats: dict[str, Format] = {}
        # What each field showed when it was filled, and the exact value behind it
        self._opened: dict[str, tuple[str, object]] = {}
        # What each field held at the last event, choosing the same entry of a list writes it again
        self._texts: dict[str, str] = {}
        # Fields whose text is not a value, the model keeps the last one that was
        self._broken: dict[str, str] = {}
        self._presence: Presence = Presence()
        self._filling: bool = False

        self.scroll = ScrollableFrame(self)
        self.scroll.build()
        self.scroll.pack(fill="both", expand=True)

        self._build_application()
        self._build_text()
        self._build_images()
        self._build_party()
        self._build_time()
        self._build_buttons()
        self.read()

    def read(self) -> None:
        self.from_model(self.state_store.current.presence)

    def write(self) -> None:
        self.state_store.current.presence = self.to_model()
        self.state_store.dirty = True
        self.state_store.notify()

    # Only edited fields differ from what from_model was given
    def to_model(self) -> Presence:
        return deepcopy(self._presence)

    # Edited fields whose text is not a value, with that text: saving leaves them out
    def left_out(self) -> dict[LabelledField, str]:
        return {self.fields[path]: text for path, text in self._left_out().items()}

    # What to save: a field left out keeps its stored value, not the half-typed one held live
    def to_save(self, stored: Presence) -> Presence:
        presence = self.to_model()

        for path in self._left_out():
            self._store(path, self._value(path, stored), presence)

        return presence

    def _left_out(self) -> dict[str, str]:
        custom = self._presence.timestamps.mode is TimestampMode.CUSTOM

        return {
            path: text
            for path, field in self.fields.items()
            if path in self._broken
            and (text := field.variable.get()) != self._opened[path][0]
            and (custom or path not in CUSTOM_TIMES)
        }

    def from_model(self, presence: Presence) -> None:
        self._presence = deepcopy(presence)
        self._broken.clear()
        self._filling = True

        try:
            # Also drops the image names listed for the previous favourite
            for picker in self.pickers:
                picker.reset()

            for path, field in self.fields.items():
                value = self._value(path)
                text = self._formats[path].show(value)
                self._opened[path] = text, value
                field.variable.set(text)
                self._texts[path] = field.variable.get()
                self._parse(path, text)
        finally:
            self._filling = False

        self._refresh()

    def _build_application(self) -> None:
        group = self._group("Application")
        self._add("client_id", LabelledEntry(group, "Client ID", limit=None), CLIENT_ID)
        self._add("name", LabelledEntry(group, "Name", limit=None))
        self._add(
            "activity_type", LabelledCombo(group, "Type", list(TYPES.values())), _choice(TYPES)
        )
        self._add(
            "status_display",
            LabelledCombo(group, "Member list shows", list(DISPLAYS.values())),
            _choice(DISPLAYS),
        )

    def _build_text(self) -> None:
        group = self._group("Text")
        self._add("details", LabelledEntry(group, "Details", limit=None))
        self._add("details_url", LabelledEntry(group, "Details link", limit=None))
        self._add("state", LabelledEntry(group, "State", limit=None))
        self._add("state_url", LabelledEntry(group, "State link", limit=None))

    def _build_images(self) -> None:
        group = self._group("Images")
        self.pickers = []

        for path, label in (("large_image", "Large image"), ("small_image", "Small image")):
            picker = AssetPicker(group, label, lambda: self._presence.client_id)
            picker.build()
            picker.pack(fill="x", pady=(8 if self.pickers else 2, 2))
            picker.load_button.bind(
                "<FocusIn>", lambda _, key=picker.key: self.scroll.reveal(key), add="+"
            )
            self.pickers.append(picker)
            self._watch(f"{path}.key", picker.key)
            self._watch(f"{path}.text", picker.text)
            self._watch(f"{path}.url", picker.url)

    def _build_party(self) -> None:
        group = self._group("Party")
        self._add("party.size", LabelledEntry(group, "Size", limit=None), NUMBER)
        self._add("party.maximum", LabelledEntry(group, "Maximum", limit=None), NUMBER)

    def _build_time(self) -> None:
        group = self._group("Time")
        self._add(
            "timestamps.mode",
            LabelledCombo(group, "Time shown", list(MODES.values())),
            _choice(MODES),
        )
        self._add("timestamps.start", LabelledEntry(group, "Custom start", limit=None), TIME)
        self._add("timestamps.end", LabelledEntry(group, "Custom end", limit=None), TIME)
        self._note(group, "Muted.TLabel", TIME_HINT).pack(fill="x", pady=(2, 0))

    def _build_buttons(self) -> None:
        group = self._group("Buttons")
        self.button_rows = []

        for index in range(MAX_BUTTONS):
            row = ButtonRow(group, index)
            row.build()
            row.pack(fill="x", pady=(8 if index else 2, 2))
            self.button_rows.append(row)
            self._watch(f"buttons.{index}.label", row.label)
            self._watch(f"buttons.{index}.url", row.url)

        self.buttons_problem = tk.StringVar(self)
        self.buttons_note = self._note(group, "Error.TLabel")
        self.buttons_note.configure(textvariable=self.buttons_problem)

    def _group(self, title: str) -> ttk.Labelframe:
        group = ttk.Labelframe(self.scroll.inner, text=title, padding=8)
        group.pack(fill="x", pady=(0, 8))
        return group

    # width=1 on wrapping labels: one that asks for its wrapped width feeds back into the layout
    def _note(self, group: ttk.Labelframe, style: str, text: str = "") -> ttk.Label:
        note = ttk.Label(group, text=text, style=style, justify="left", width=1)
        note.bind(
            "<Configure>",
            lambda event: note.configure(wraplength=max(event.width, NOTE_MIN_WRAP)),
        )
        return note

    def _add(self, path: str, field: LabelledField, form: Format = TEXT) -> None:
        field.build()
        field.pack(fill="x", pady=2)
        self._watch(path, field, form)

    def _watch(self, path: str, field: LabelledField, form: Format = TEXT) -> None:
        self.fields[path] = field
        self._formats[path] = form
        field.variable.trace_add("write", lambda *_: self._edited(path))
        field.entry.bind("<FocusIn>", lambda _: self.scroll.reveal(field), add="+")

    def _edited(self, path: str) -> None:
        if self._filling:
            return

        text = self.fields[path].variable.get()

        if text == self._texts[path]:
            return

        self._texts[path] = text
        client_id = self._presence.client_id
        value = self._parse(path, text)

        shown, opened = self._opened[path]

        # Not every value survives its text, e.g. the hour repeated when summer time ends
        if text == shown:
            self._store(path, opened)
        elif path not in self._broken:
            self._store(path, value)

        if self._presence.client_id != client_id:
            for picker in self.pickers:
                picker.reset()

        self._refresh()
        self.write()

    def _parse(self, path: str, text: str) -> object:
        self._broken.pop(path, None)

        try:
            return self._formats[path].parse(text)
        except ValueError as e:
            self._broken[path] = str(e)
            return None

    def _value(self, path: str, presence: Presence | None = None) -> object:
        presence = self._presence if presence is None else presence
        group, _, name = path.rpartition(".")

        if group.startswith("buttons."):
            index = int(group.removeprefix("buttons."))
            buttons = presence.buttons
            return getattr(buttons[index], name) if index < len(buttons) else ""

        return getattr(getattr(presence, group) if group else presence, name)

    def _store(self, path: str, value: object, presence: Presence | None = None) -> None:
        presence = self._presence if presence is None else presence
        group, _, name = path.rpartition(".")

        if group.startswith("buttons."):
            self._store_button(presence, int(group.removeprefix("buttons.")), name, value)
        else:
            setattr(getattr(presence, group) if group else presence, name, value)

    @staticmethod
    def _store_button(presence: Presence, index: int, name: str, value: object) -> None:
        buttons = presence.buttons

        while len(buttons) <= index:
            buttons.append(Button())

        setattr(buttons[index], name, value)

        # Emptied rows leave the list, unless buttons that have no row follow them
        while buttons and len(buttons) <= MAX_BUTTONS and buttons[-1] == Button():
            buttons.pop()

    def _refresh(self) -> None:
        custom = self._presence.timestamps.mode is TimestampMode.CUSTOM

        for path in CUSTOM_TIMES:
            self.fields[path].entry.state(["!disabled" if custom else "disabled"])

        found = {
            GROUP_FIELDS.get(path, path): problem
            for path, problem in validate_presence(self._presence).items()
        }
        found.update(self._broken)

        for path, field in self.fields.items():
            problem = found.pop(path, "")
            unused = path in CUSTOM_TIMES and not custom
            field.mark(None if unused else _sentence(problem))

        self._mark_buttons(found)

    # What is left belongs to the whole list or to a button that has no row
    def _mark_buttons(self, found: dict[str, str]) -> None:
        lines: list[str] = []

        for path, problem in found.items():
            group, *rest = path.split(".")

            if group == "buttons":
                caption = "URL" if rest[-1:] == ["url"] else "label"
                where = f"button {int(rest[0]) + 1} {caption}: " if rest else ""
                lines.append(_sentence(where + problem))

        if len(self._presence.buttons) > MAX_BUTTONS:
            lines.append(MORE_BUTTONS)

        self.buttons_problem.set("\n".join(lines))

        if lines:
            self.buttons_note.pack(fill="x", pady=(4, 0))
        else:
            self.buttons_note.pack_forget()

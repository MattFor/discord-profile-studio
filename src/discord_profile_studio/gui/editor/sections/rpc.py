import tkinter as tk
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from tkinter import ttk

from discord_profile_studio.core.entry import parse_number, parse_time
from discord_profile_studio.core.exceptions import ValidationError
from discord_profile_studio.core.language import tr
from discord_profile_studio.core.validation import MAX_BUTTONS, validate_presence
from discord_profile_studio.gui.components.rail import Rail, RailItem
from discord_profile_studio.gui.components.rail_form import RailForm
from discord_profile_studio.gui.components.scrollable import ScrollableFrame
from discord_profile_studio.gui.editor.asset_picker import AssetPicker
from discord_profile_studio.gui.editor.fields import (
    LABEL_EDGES,
    NOTE_MIN_WRAP,
    STACK_GAP,
    ButtonRow,
    LabelledCombo,
    LabelledEntry,
    LabelledField,
    Placing,
    side_by_side,
)
from discord_profile_studio.gui.editor.sections.base import EditorSection
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.models.presence import (
    ActivityType,
    Button,
    Presence,
    StatusDisplay,
    TimestampMode,
    When,
)

TYPES = {
    ActivityType.PLAYING: tr("Playing"),
    ActivityType.LISTENING: tr("Listening to"),
    ActivityType.WATCHING: tr("Watching"),
    ActivityType.COMPETING: tr("Competing in"),
}
DISPLAYS = {
    StatusDisplay.NAME: tr("Name"),
    StatusDisplay.STATE: tr("State"),
    StatusDisplay.DETAILS: tr("Details"),
}
MODES = {
    TimestampMode.NONE: tr("None"),
    TimestampMode.SINCE_START: tr("Since the presence started"),
    TimestampMode.SINCE_CONNECT: tr("Since connecting to Discord"),
    TimestampMode.SINCE_UPDATE: tr("Since the last update"),
    TimestampMode.LOCAL_TIME: tr("Local time of day"),
    TimestampMode.CUSTOM: tr("Custom"),
}

# In rail order, each key is also the name of its icon
PAGES = {
    "application": tr("Application"),
    "text": tr("Text"),
    "images": tr("Images"),
    "party": tr("Party"),
    "time": tr("Time"),
    "buttons": tr("Buttons"),
    "when": tr("Automatic"),
}
# The page of a path in the model, by the path's first part
PAGE_OF = {
    "client_id": "application",
    "name": "application",
    "activity_type": "application",
    "status_display": "application",
    "details": "text",
    "details_url": "text",
    "state": "text",
    "state_url": "text",
    "large_image": "images",
    "small_image": "images",
    "party": "party",
    "timestamps": "time",
    "buttons": "buttons",
    "when": "when",
}
TURNS = {False: tr("Takes no turns"), True: tr("Takes turns with the others")}
PANEL: Placing = {"stacked": True, "surface": "Panel"}
PAGE_PADDING = (20, 18)

WHEN_HINT = tr(
    "Presence > Switch automatically shows the favourite whose conditions all hold. "
    "A program counts more than a time of day, and a time more than taking turns."
)
TIME_HINT = tr("Custom times are local, written as YYYY-MM-DD HH:MM:SS")
MORE_BUTTONS = tr(
    "Buttons after number {count} are kept, but cannot be edited here",
    count=MAX_BUTTONS,
)

CUSTOM_TIMES = ("timestamps.start", "timestamps.end")
# Problems of a whole group are shown under its last field
GROUP_FIELDS = {"party": "party.maximum", "timestamps": "timestamps.end"}


# How a model value is written in its field and read back, parse raises ValidationError
@dataclass(frozen=True, slots=True)
class Format:
    show: Callable[[object], str]
    parse: Callable[[str], object]


def _show_number(value: object) -> str:
    return str(value) if value else ""


def _show_time(value: object) -> str:
    if not isinstance(value, int):
        return ""

    try:
        moment = datetime.fromtimestamp(value, UTC).astimezone()
    except (OSError, OverflowError, ValueError):
        # No calendar date to show, e.g. for milliseconds
        return str(value)

    return moment.replace(tzinfo=None).isoformat(" ", "seconds")


def _choice[T: Enum](captions: Mapping[T, str]) -> Format:
    values = {caption: value for value, caption in captions.items()}

    def show(value: object) -> str:
        return next(caption for caption, known in values.items() if known is value)

    return Format(show, values.__getitem__)


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


# One line for the rail, whatever the values contain
def _listed(texts: Iterable[str], empty: str) -> str:
    return ", ".join(line for text in texts if (line := " ".join(text.split()))) or empty


def _condition(when: When) -> str:
    hours = f"{when.start or '00:00'} - {when.end or '24:00'}" if when.start or when.end else ""
    turns = tr("Takes turns") if when.rotate else ""
    return _listed([when.program, hours, turns], tr("Never"))


def _summaries(presence: Presence) -> dict[str, str]:
    party = presence.party

    return {
        "application": _listed([presence.name], tr("No name yet")),
        "text": _listed([presence.details, presence.state], tr("No lines")),
        "images": _listed([presence.large_image.key, presence.small_image.key], tr("No images")),
        "party": tr("{size} of {maximum}", size=party.size, maximum=party.maximum)
        if party.size and party.maximum
        else tr("Not shown"),
        "time": MODES[presence.timestamps.mode],
        "buttons": _listed([button.label for button in presence.buttons], tr("No buttons")),
        "when": _condition(presence.when),
    }


TEXT = Format(str, str)
CLIENT_ID = Format(str, str.strip)
NUMBER = Format(_show_number, parse_number)
TIME = Format(_show_time, parse_time)


class RpcSection(EditorSection):
    section: Section = Section.RPC
    rail: Rail
    pages: dict[str, ttk.Frame]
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

        body = RailForm(self, self.open_page)
        body.build()
        body.pack(fill="both", expand=True)
        self.rail, self.scroll = body.rail, body.scroll
        self.pages = {}

        self._build_application()
        self._build_text()
        self._build_images()
        self._build_party()
        self._build_time()
        self._build_buttons()
        self._build_when()
        self.read()
        self.open_page(next(iter(PAGES)))

    def open_page(self, key: str) -> None:
        self.rail.select(key)
        page = self.pages[key]

        if page.winfo_manager():
            return

        for other in self.pages.values():
            other.pack_forget()

        page.pack(fill="x")
        self.scroll.turn()

    def read(self) -> None:
        self.from_model(self.state_store.current.presence)

    def write(self) -> None:
        self.state_store.current.presence = self.to_model()
        self.state_store.dirty = True
        self.state_store.notify()

    # Only edited fields differ from what from_model was given
    def to_model(self) -> Presence:
        return deepcopy(self._presence)

    # What to save, and the fields it leaves out with their texts. A field whose text is not a value
    # keeps its stored value, not the half-typed one held live
    def to_save(self, stored: Presence) -> tuple[Presence, dict[LabelledField, str]]:
        presence = self.to_model()
        texts = {path: field.variable.get() for path, field in self.fields.items()}
        left_out = {path for path in self._broken if texts[path] != self._opened[path][0]}

        for path in left_out:
            self._store(path, self._value(path, stored), presence)

        # The rest of a group stays out too when it does not fit the stored value
        for group in GROUP_FIELDS.keys() & validate_presence(presence).keys():
            members = [path for path in self.fields if path.startswith(f"{group}.")]

            if left_out.isdisjoint(members):
                continue

            for path in members:
                value = self._value(path, stored)

                if self._value(path, presence) != value:
                    left_out.add(path)
                    self._store(path, value, presence)

        # A custom time that is not in use is no problem to tell
        if self._presence.timestamps.mode is not TimestampMode.CUSTOM:
            left_out.difference_update(CUSTOM_TIMES)

        return presence, {
            field: texts[path] for path, field in self.fields.items() if path in left_out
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
        page = self._page("application")
        self._add("client_id", LabelledEntry(page, tr("Client ID"), limit=None, **PANEL), CLIENT_ID)
        self._add("name", LabelledEntry(page, tr("Name"), limit=None, **PANEL))
        row = self._row(page)
        kind = LabelledCombo(row, tr("Type"), list(TYPES.values()), **PANEL)
        shown = LabelledCombo(row, tr("Member list shows"), list(DISPLAYS.values()), **PANEL)
        self._pair(row, kind, shown)
        self._watch("activity_type", kind, _choice(TYPES))
        self._watch("status_display", shown, _choice(DISPLAYS))

    def _build_text(self) -> None:
        page = self._page("text")
        self._add("details", LabelledEntry(page, tr("Details"), limit=None, **PANEL))
        self._add("details_url", LabelledEntry(page, tr("Details link"), limit=None, **PANEL))
        self._add("state", LabelledEntry(page, tr("State"), limit=None, **PANEL))
        self._add("state_url", LabelledEntry(page, tr("State link"), limit=None, **PANEL))

    def _build_images(self) -> None:
        page = self._page("images")
        self.pickers = []

        for path, label in (("large_image", tr("Large image")), ("small_image", tr("Small image"))):
            picker = AssetPicker(page, label, lambda: self._presence.client_id)
            picker.build()
            picker.pack(fill="x", pady=(STACK_GAP, 0))
            picker.load_button.bind(
                "<FocusIn>", lambda _, key=picker.key: self.scroll.reveal(key), add="+"
            )
            self.pickers.append(picker)
            self._watch(f"{path}.key", picker.key)
            self._watch(f"{path}.text", picker.text)
            self._watch(f"{path}.url", picker.url)

    def _build_party(self) -> None:
        row = self._row(self._page("party"))
        size = LabelledEntry(row, tr("Size"), limit=None, **PANEL)
        maximum = LabelledEntry(row, tr("Maximum"), limit=None, **PANEL)
        self._pair(row, size, maximum)
        self._watch("party.size", size, NUMBER)
        self._watch("party.maximum", maximum, NUMBER)

    def _build_time(self) -> None:
        page = self._page("time")
        self._add(
            "timestamps.mode",
            LabelledCombo(page, tr("Time shown"), list(MODES.values()), **PANEL),
            _choice(MODES),
        )
        row = self._row(page)
        start = LabelledEntry(row, tr("Custom start"), limit=None, **PANEL)
        end = LabelledEntry(row, tr("Custom end"), limit=None, **PANEL)
        self._pair(row, start, end)
        self._watch("timestamps.start", start, TIME)
        self._watch("timestamps.end", end, TIME)
        self._note(page, "Panel.Muted.TLabel", TIME_HINT).pack(fill="x", pady=(8, 0))

    def _build_when(self) -> None:
        page = self._page("when")
        self._add(
            "when.program",
            LabelledEntry(page, tr("While this program runs"), limit=None, **PANEL),
            TEXT,
        )
        row = self._row(page)
        start = LabelledEntry(row, tr("From"), limit=None, **PANEL)
        end = LabelledEntry(row, tr("Until"), limit=None, **PANEL)
        self._pair(row, start, end)
        self._watch("when.start", start, TEXT)
        self._watch("when.end", end, TEXT)
        self._add(
            "when.rotate",
            LabelledCombo(page, tr("Turns"), list(TURNS.values()), **PANEL),
            Format(lambda value: TURNS[bool(value)], lambda text: text == TURNS[True]),
        )
        self._note(page, "Panel.Muted.TLabel", WHEN_HINT).pack(fill="x", pady=(8, 0))

    def _build_buttons(self) -> None:
        page = self._page("buttons")
        self.button_rows = []

        for index in range(MAX_BUTTONS):
            row = ButtonRow(page, index, **PANEL)
            row.build()
            row.pack(fill="x", pady=(STACK_GAP, 0))
            self.button_rows.append(row)
            self._watch(f"buttons.{index}.label", row.label)
            self._watch(f"buttons.{index}.url", row.url)

        self.buttons_problem = tk.StringVar(self)
        self.buttons_note = self._note(page, "Panel.Error.TLabel")
        self.buttons_note.configure(textvariable=self.buttons_problem)

    def _page(self, key: str) -> ttk.Frame:
        page = ttk.Frame(self.scroll.inner, style="Panel.TFrame", padding=PAGE_PADDING)
        ttk.Label(page, text=PAGES[key], style="Panel.Title.TLabel").pack(anchor="w")
        self.pages[key] = page
        return page

    # width=1 on wrapping labels: one that asks for its wrapped width feeds back into the layout
    def _note(self, page: ttk.Frame, style: str, text: str = "") -> ttk.Label:
        note = ttk.Label(page, text=text, style=style, justify="left", width=1)
        note.bind(
            "<Configure>",
            lambda event: note.configure(wraplength=max(event.width - LABEL_EDGES, NOTE_MIN_WRAP)),
        )
        return note

    def _row(self, page: ttk.Frame) -> ttk.Frame:
        row = ttk.Frame(page, style="Panel.TFrame")
        row.pack(fill="x", pady=(STACK_GAP, 0))
        return row

    @staticmethod
    def _pair(row: ttk.Frame, first: LabelledField, second: LabelledField) -> None:
        first.build()
        second.build()
        side_by_side(row, first, second)

    def _add(self, path: str, field: LabelledField, form: Format = TEXT) -> None:
        field.build()
        field.pack(fill="x", pady=(STACK_GAP, 0))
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
        except ValidationError as e:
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

        # Nobody has started this presence yet, and a favourite can be for its widgets alone
        blank = self._presence == Presence()
        found = {
            GROUP_FIELDS.get(path, path): problem
            for path, problem in ({} if blank else validate_presence(self._presence)).items()
        }
        found.update(self._broken)

        for path, field in self.fields.items():
            problem = found.pop(path, "")
            unused = path in CUSTOM_TIMES and not custom
            field.mark(None if unused else _sentence(problem))

        self._mark_buttons(found)
        self._mark_pages(found)

    # rest holds the problems no field shows
    def _mark_pages(self, rest: Iterable[str]) -> None:
        marked = [path for path, field in self.fields.items() if field.problem.get()]
        counts = Counter(PAGE_OF[path.partition(".")[0]] for path in (*marked, *rest))
        summaries = _summaries(self._presence)
        items: list[RailItem] = []

        for key, title in PAGES.items():
            count = counts[key]
            summary = tr("To fix: {count}", count=count) if count else summaries[key]
            items.append(RailItem(key, title, summary, icon=key, problem=count > 0))

        self.rail.set_items(items)

    # What is left belongs to the whole list or to a button that has no row
    def _mark_buttons(self, found: dict[str, str]) -> None:
        lines: list[str] = []

        for path, problem in found.items():
            group, *rest = path.split(".")

            if group == "buttons":
                number = int(rest[0]) + 1 if rest else 0
                url = tr("Button {number} URL", number=number)
                label = tr("Button {number} label", number=number)
                where = f"{url if rest[-1:] == ['url'] else label}: " if rest else ""
                lines.append(_sentence(where + problem))

        if len(self._presence.buttons) > MAX_BUTTONS:
            lines.append(MORE_BUTTONS)

        self.buttons_problem.set("\n".join(lines))

        if lines:
            self.buttons_note.pack(fill="x", pady=(8, 0))
        else:
            self.buttons_note.pack_forget()

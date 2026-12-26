import tkinter as tk
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from tkinter import ttk

from discord_profile_studio.core.language import tr
from discord_profile_studio.core.validation import PROFILE_LIMITS, validate_profile
from discord_profile_studio.gui.components.rail import Rail, RailItem
from discord_profile_studio.gui.components.rail_form import RailForm
from discord_profile_studio.gui.editor.fields import (
    LABEL_EDGES,
    NOTE_MIN_WRAP,
    STACK_GAP,
    LabelledEntry,
    LabelledField,
    Placing,
    side_by_side,
)
from discord_profile_studio.gui.editor.profile_fields import (
    LabelledColour,
    LabelledText,
    PictureField,
)
from discord_profile_studio.gui.editor.sections.base import EditorSection
from discord_profile_studio.gui.sections import Section
from discord_profile_studio.models.profile import CAPTIONS, PICTURES, Profile
from discord_profile_studio.storage import pictures
from discord_profile_studio.system.discord_app import PROFILE_PLACE, open_profile_settings

PAGES = {
    "text": tr("Text"),
    "images": tr("Pictures"),
    "colours": tr("Colours"),
    "copy": tr("Copy to Discord"),
}
PAGE_OF = {
    "display_name": "text",
    "pronouns": "text",
    "about": "text",
    "status": "text",
    "avatar": "images",
    "banner": "images",
    "banner_color": "colours",
    "primary_color": "colours",
    "accent_color": "colours",
    "extras": "colours",
}
# Called as in the settings of Discord
NAMES = {name: tr(caption) for name, caption in CAPTIONS.items()}
PANEL: Placing = {"stacked": True, "surface": "Panel"}
PAGE_PADDING = (20, 18)
SHOWN = 46

COLOURS_HINT = tr("A picture banner and the two theme colours need Nitro.")
COPY_HINT = tr(
    "Discord lets no program change a profile. Copy each value, and paste it in Discord "
    "under {place}. A picture is copied as the path of its file, for the file dialog.",
    place=PROFILE_PLACE,
)
NOTHING = tr("This profile is empty. The other pages fill it.")
NO_APP = tr(
    "No Discord app opens links here. The settings are in Discord: {place}", place=PROFILE_PLACE
)
OPENED = tr("Discord shows its profile settings")
USE_HINT = tr("Shows the presence, pushes the widgets and opens Discord's profile settings.")


class ProfileSection(EditorSection):
    section: Section = Section.PROFILE
    rail: Rail
    pages: dict[str, ttk.Frame]
    fields: dict[str, LabelledField]
    pictures: dict[str, PictureField]
    nothing: ttk.Label
    # Of the page to copy from, one row for each value
    values: dict[str, tuple[ttk.Frame, tk.StringVar, ttk.Button]]

    # Set by the window: shows the presence and pushes the widgets
    on_use: Callable[[], None]

    def build(self) -> None:
        self.on_use = lambda: None
        self.status = tk.StringVar(self)
        self.fields = {}
        self.pictures = {}
        self.pages = {}
        self.values = {}
        # The values copied since they last changed
        self.copied: set[tuple[str, str]] = set()
        self._profile: Profile = Profile()
        self._filling: bool = False

        body = RailForm(self, self.open_page)
        body.build()
        body.pack(fill="both", expand=True)
        self.rail, self.scroll = body.rail, body.scroll

        self._build_text()
        self._build_pictures()
        self._build_colours()
        self._build_copy()
        self.read()
        self.open_page(next(iter(PAGES)))

    def build_actions(self, master: tk.Misc) -> ttk.Frame:
        frame = ttk.Frame(master)
        self._wrapping(ttk.Label(frame, textvariable=self.status)).pack(fill="x")
        self.status.set(USE_HINT)
        use = ttk.Button(
            frame, text=tr("Use this profile"), style="Accent.TButton", command=self.use
        )
        use.pack(fill="x", pady=(8, 0))
        return frame

    def open_page(self, key: str) -> None:
        self.rail.select(key)
        page = self.pages[key]

        if page.winfo_manager():
            return

        for other in self.pages.values():
            other.pack_forget()

        page.pack(fill="x")
        self.scroll.turn()

    def use(self) -> None:
        self.open_page("copy")
        self.on_use()
        self.open_discord()

    def open_discord(self) -> None:
        self.status.set(OPENED if open_profile_settings() else NO_APP)

    def read(self) -> None:
        self._profile = deepcopy(self.state_store.current.profile)
        self._filling = True

        try:
            for name, field in (*self.fields.items(), *self.pictures.items()):
                field.variable.set(getattr(self._profile, name))
        finally:
            self._filling = False

        self._refresh()

    def write(self) -> None:
        self.state_store.current.profile = deepcopy(self._profile)
        self.state_store.dirty = True
        self.state_store.notify()

    def copy(self, name: str) -> None:
        text = self._text(name)
        self.clipboard_clear()
        self.clipboard_append(text)
        self.copied.add((name, text))
        self._list_values()

    def _build_text(self) -> None:
        page = self._page("text")
        row = ttk.Frame(page, style="Panel.TFrame")
        row.pack(fill="x", pady=(STACK_GAP, 0))
        name = LabelledEntry(row, NAMES["display_name"], limit=None, **PANEL)
        pronouns = LabelledEntry(row, NAMES["pronouns"], limit=None, **PANEL)
        name.build()
        pronouns.build()
        side_by_side(row, name, pronouns)
        about = LabelledText(page, NAMES["about"], **PANEL)
        status = LabelledEntry(page, NAMES["status"], limit=None, **PANEL)

        for field in (about, status):
            field.build()
            field.pack(fill="x", pady=(STACK_GAP, 0))

        for path, field in zip(PROFILE_LIMITS, (name, pronouns, about, status), strict=True):
            self._watch(path, field)

    def _build_pictures(self) -> None:
        page = self._page("images")

        for name, hint in (
            ("avatar", tr("Square, 128 x 128 or more")),
            ("banner", tr("17 to 6, as wide")),
        ):
            field = PictureField(page, NAMES[name], hint, self.guard)
            field.build()
            field.pack(fill="x", pady=(STACK_GAP, 0))
            self.pictures[name] = field
            field.variable.trace_add("write", lambda *_, name=name: self._edited(name))

    def _build_colours(self) -> None:
        page = self._page("colours")

        for name in ("banner_color", "primary_color", "accent_color"):
            field = LabelledColour(page, NAMES[name], self.guard)
            field.build()
            field.pack(fill="x", pady=(STACK_GAP, 0))
            self._watch(name, field)

        hint = ttk.Label(page, text=COLOURS_HINT, style="Panel.Muted.TLabel")
        self._wrapping(hint).pack(fill="x", pady=(8, 0))
        extras = LabelledEntry(page, NAMES["extras"], limit=None, **PANEL)
        extras.build()
        extras.pack(fill="x", pady=(STACK_GAP, 0))
        self._watch("extras", extras)

    def _build_copy(self) -> None:
        page = self._page("copy")
        hint = ttk.Label(page, text=COPY_HINT, style="Panel.Muted.TLabel")
        self._wrapping(hint).pack(fill="x", pady=(8, 0))
        ttk.Button(
            page,
            text=tr("Open Discord's profile settings"),
            style="Panel.TButton",
            command=self.open_discord,
        ).pack(anchor="w", pady=(12, 0))
        rows = ttk.Frame(page, style="Panel.TFrame")
        rows.pack(fill="x", pady=(STACK_GAP, 0))
        rows.columnconfigure(0, weight=1)
        self.nothing = ttk.Label(rows, text=NOTHING, style="Panel.TLabel")

        for name, caption in NAMES.items():
            cell = ttk.Frame(rows, style="Panel.TFrame")
            shown = tk.StringVar(self)
            ttk.Label(cell, text=caption, style="Panel.Muted.TLabel").pack(anchor="w")
            ttk.Label(cell, textvariable=shown, style="Panel.TLabel").pack(anchor="w")
            button = ttk.Button(
                rows, width=8, style="Panel.TButton", command=lambda name=name: self.copy(name)
            )
            self.values[name] = cell, shown, button

    def _page(self, key: str) -> ttk.Frame:
        page = ttk.Frame(self.scroll.inner, style="Panel.TFrame", padding=PAGE_PADDING)
        ttk.Label(page, text=PAGES[key], style="Panel.Title.TLabel").pack(anchor="w")
        self.pages[key] = page
        return page

    # width=1: a label that asks for its wrapped width feeds back into the layout
    @staticmethod
    def _wrapping(label: ttk.Label) -> ttk.Label:
        label.configure(justify="left", width=1)
        label.bind(
            "<Configure>",
            lambda e: label.configure(wraplength=max(e.width - LABEL_EDGES, NOTE_MIN_WRAP)),
        )
        return label

    def _watch(self, name: str, field: LabelledField) -> None:
        self.fields[name] = field
        field.variable.trace_add("write", lambda *_: self._edited(name))
        field.entry.bind("<FocusIn>", lambda _: self.scroll.reveal(field), add="+")

    def _edited(self, name: str) -> None:
        field = self.fields.get(name) or self.pictures[name]
        value = field.variable.get()

        if self._filling or value == getattr(self._profile, name):
            return

        setattr(self._profile, name, value)
        self._refresh()
        self.write()

    def _refresh(self) -> None:
        problems = validate_profile(self._profile)

        for name, field in self.fields.items():
            problem = problems.get(name, "")
            field.mark(problem[:1].upper() + problem[1:])

        self._list_values()
        self._list_pages(problems)

    def _list_pages(self, problems: dict[str, str]) -> None:
        profile = self._profile
        text = " ".join((profile.display_name or profile.pronouns or profile.status).split())
        kept = [NAMES[name] for name in PICTURES if getattr(profile, name)]
        colours = (profile.banner_color, profile.primary_color, profile.accent_color)
        count = len(self._filled())
        summaries = {
            "text": text or tr("No name yet"),
            "images": ", ".join(kept) or tr("No pictures"),
            "colours": ", ".join(filter(None, colours)) or tr("No colours"),
            "copy": tr("Values: {count}", count=count) if count else tr("Nothing yet"),
        }
        items: list[RailItem] = []

        for key, title in PAGES.items():
            wrong = sum(PAGE_OF[name] == key for name in problems)
            summary = tr("To fix: {count}", count=wrong) if wrong else summaries[key]
            items.append(RailItem(key, title, summary, icon=key, problem=wrong > 0))

        self.rail.set_items(items)

    def _filled(self) -> list[str]:
        return [name for name in NAMES if self._text(name)]

    # What goes to the clipboard: a picture as the path of its copy
    def _text(self, name: str) -> str:
        value: str = getattr(self._profile, name)

        if name in PICTURES:
            return str(pictures.find(value) or "")

        return value.strip()

    def _list_values(self) -> None:
        filled = self._filled()

        if filled:
            self.nothing.grid_remove()
        else:
            self.nothing.grid(row=0, column=0, sticky="w")

        for row, (name, (cell, shown, button)) in enumerate(self.values.items()):
            if name not in filled:
                cell.grid_remove()
                button.grid_remove()
                continue

            text = self._text(name)
            kind = Path(text).suffix.removeprefix(".").upper()
            picture = tr("{kind} picture", kind=kind)
            line = picture if name in PICTURES else " ".join(text.split())
            shown.set(line if len(line) <= SHOWN else f"{line[: SHOWN - 1]}…")
            button.configure(text=tr("Copied") if (name, text) in self.copied else tr("Copy"))
            cell.grid(row=row, column=0, sticky="ew", pady=(0, 12))
            button.grid(row=row, column=1, sticky="e", padx=(12, 0), pady=(0, 12))

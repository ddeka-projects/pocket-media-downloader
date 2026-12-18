"""Browse the library: list entries, open one, delete or restore it, see its history."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import subprocess
import sys
from typing import TYPE_CHECKING, Any, Callable

from .console import duration_text, local_time, shorten
from .library import COMPLETED, FAILED, PENDING, UNAVAILABLE, Entry, LibraryError

if TYPE_CHECKING:
    from .app import App

PAGE_SIZE = 15
FILTERS = [
    ("1", "All entries", None, False),
    ("2", "Completed", COMPLETED, False),
    ("3", "Failed", FAILED, False),
    ("4", "Pending", PENDING, False),
    ("5", "Unavailable", UNAVAILABLE, False),
    ("6", "Deleted", None, True),
]


def media_files(entry: Entry, library: Path) -> list[Path]:
    files = entry.detail.get("media_files")
    if not isinstance(files, list):
        return []
    return [library / Path(*name.split("/")) for name in files if isinstance(name, str)]


def file_is_present(entry: Entry, library: Path) -> bool:
    files = media_files(entry, library)
    return bool(files) and all(path.is_file() for path in files)


def reveal(path: Path) -> None:
    """Open the file's folder with the file selected."""
    if sys.platform == "win32":
        explorer = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe")
        subprocess.run(f'"{explorer}" /select,"{path}"')
    elif sys.platform == "darwin":
        subprocess.run(["open", "-R", str(path)])
    else:
        subprocess.run(["xdg-open", str(path.parent)])


def detail_lines(detail: dict[str, Any]) -> list[str]:
    """Readable rendering of any source's detail. 'Show raw detail' shows the exact JSON."""
    lines = []
    for key, value in detail.items():
        label = key.replace("_", " ").capitalize()
        if key == "duration":
            value = duration_text(value)
        if isinstance(value, list):
            lines.append(f"  {label}:" + ("" if value else " none"))
            lines += [f"    {item}" for item in value]
        elif isinstance(value, dict):
            lines.append(f"  {label}:")
            lines += [f"    {k.replace('_', ' ') + ':':<16}{v}" for k, v in value.items()]
        else:
            lines.append(f"  {label + ':':<16}{value}")
    return lines


def event_text(detail: dict[str, Any]) -> str:
    """{"yt-dlp": "2026.12.12", "cookies": true, "error": "..."} -> "yt-dlp 2026.12.12, cookies - ..." """
    parts = [
        key if value is True else f"{key} {value}"
        for key, value in detail.items()
        if key != "error"
    ]
    text = ", ".join(parts)
    if "error" in detail:
        text = (text + " - " if text else "") + str(detail["error"])
    return text


class Explorer:
    def __init__(self, app: App):
        self.app = app
        self.console = app.console
        self.library = app.library
        self.filter = FILTERS[0]
        self.search: str | None = None
        self.page = 0

    def run(self) -> None:
        while True:
            _, name, status, deleted = self.filter
            entries, total = self.library.list_entries(
                status=status,
                deleted=deleted,
                search=self.search,
                limit=PAGE_SIZE,
                offset=self.page * PAGE_SIZE,
            )
            pages = max(1, math.ceil(total / PAGE_SIZE))
            if self.page >= pages:
                self.page = pages - 1
                continue
            showing = name + (f', titles containing "{self.search}"' if self.search else "")
            self.console.heading(
                f"Library - {showing} - {total} found - page {self.page + 1}/{pages}"
            )
            self.show_table(entries, deleted)
            self.console.say()
            self.console.say("Type an entry's # to open it, or choose:")
            options = []
            if self.page + 1 < pages:
                options.append(("n", "Next page"))
            if self.page > 0:
                options.append(("p", "Previous page"))
            options += [("f", "Filter by status"), ("s", "Search titles")]
            if self.search:
                options.append(("c", "Clear search"))
            options.append(("0", "Back to main menu"))
            self.console.show_options(options)
            answer = self.console.ask("Choose: ").lower().lstrip("#")
            keys = [key for key, _ in options]
            if answer == "0":
                return
            if answer == "n" and "n" in keys:
                self.page += 1
            elif answer == "p" and "p" in keys:
                self.page -= 1
            elif answer == "f":
                self.choose_filter()
            elif answer == "s":
                self.search = self.console.ask("Search titles for (empty to cancel): ") or None
                self.page = 0
            elif answer == "c" and self.search:
                self.search, self.page = None, 0
            elif answer.isdigit():
                self.show_entry(int(answer))
            else:
                self.console.say("Please type an entry # or one of the letters/numbers shown.")

    def show_table(self, entries: list[Entry], deleted: bool) -> None:
        if not entries:
            self.console.say("  No entries to show.")
            return
        when = "Deleted" if deleted else "Added"
        title_width = max(20, self.console.width - 54)
        self.console.say(f"  {'#':>5}  {'Status':<11}  {when:<16}  {'Source':<9}  Title")
        for entry in entries:
            timestamp = entry.deleted_at if deleted else entry.created_at
            self.console.say(
                f"  {entry.id:>5}  {entry.last_status:<11}  {local_time(timestamp):<16}  "
                f"{shorten(entry.source, 9):<9}  {shorten(entry.title, title_width)}"
            )

    def choose_filter(self) -> None:
        self.console.say("Show which entries?")
        key = self.console.choose([(key, name) for key, name, _, _ in FILTERS])
        self.filter = next(item for item in FILTERS if item[0] == key)
        self.page = 0

    def show_entry(self, media_id: int) -> None:
        while True:
            entry = self.library.get(media_id)
            if entry is None:
                self.console.say(f"There is no entry #{media_id}.")
                return
            self.print_entry(entry)
            files = media_files(entry, self.app.settings.library)
            present = file_is_present(entry, self.app.settings.library)
            actions: list[tuple[str, Callable[[], None]]] = []
            if present:
                actions.append(("Show the file in its folder", lambda: reveal(files[0])))
            label = self.download_action(entry, present)
            if label:
                actions.append((label, lambda: self.app.run_download(entry)))
            actions.append(
                (
                    "Restore this entry" if entry.is_deleted else "Delete this entry",
                    lambda: self.toggle_deleted(entry),
                )
            )
            actions.append(("Show raw detail JSON", lambda: self.show_raw(entry)))
            self.console.say()
            options = [(str(number), text) for number, (text, _) in enumerate(actions, 1)]
            choice = self.console.choose([*options, ("0", "Back to the list")])
            if choice == "0":
                return
            actions[int(choice) - 1][1]()

    def show_raw(self, entry: Entry) -> None:
        self.console.say(json.dumps(entry.detail, indent=2, ensure_ascii=False))
        self.console.pause()

    def download_action(self, entry: Entry, present: bool) -> str | None:
        if entry.is_deleted or not self.app.can_download(entry):
            return None
        if entry.last_status == COMPLETED:
            return None if present else "Download again (the file is missing)"
        return "Download now" if entry.last_status == PENDING else "Retry the download"

    def print_entry(self, entry: Entry) -> None:
        say = self.console.say
        self.console.heading(f"Entry #{entry.id}: {shorten(entry.title, self.console.width - 12)}")
        say(f"  {'Source:':<16}{entry.source}")
        say(f"  {'Identifier:':<16}{entry.identifier}")
        say(f"  {'URL:':<16}{entry.url}")
        say(f"  {'Status:':<16}{entry.last_status}")
        say(f"  {'Added:':<16}{local_time(entry.created_at, seconds=True)}")
        say(f"  {'Updated:':<16}{local_time(entry.updated_at, seconds=True)}")
        if entry.is_deleted:
            say(f"  {'Deleted:':<16}{local_time(entry.deleted_at, seconds=True)}")
        if entry.detail:
            say("Details")
            for line in detail_lines(entry.detail):
                say(line)
        files = media_files(entry, self.app.settings.library)
        if files and not file_is_present(entry, self.app.settings.library):
            say("  Note: the downloaded file is no longer at this location.")
        say("History")
        for event in self.library.events(entry.id):
            text = event_text(event.detail)
            say(f"  {local_time(event.at, seconds=True)}  {event.event:<12} {text}".rstrip())

    def toggle_deleted(self, entry: Entry) -> None:
        try:
            if entry.is_deleted:
                self.library.restore(entry.id)
                self.console.say(f"Restored #{entry.id}.")
                return
            if self.console.confirm(
                f"Delete #{entry.id}? It will be skipped from now on. "
                "Downloaded files are not touched, and you can restore it later.",
                "Yes, delete it",
                "No, keep it",
            ):
                self.library.delete(entry.id)
                self.console.say(f"Deleted #{entry.id}.")
        except LibraryError as error:
            self.console.say(str(error))

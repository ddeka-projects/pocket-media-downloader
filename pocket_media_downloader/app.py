"""The main menu."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import traceback
from typing import Any, Callable

from . import tools, youtube
from .config import (
    ENV_PATH,
    LIBRARY_KEY,
    ConfigError,
    Settings,
    load_settings,
    parse_library,
    save_library,
)
from .console import Console, enable_safe_output, shorten
from .explorer import Explorer, file_is_present
from .library import COMPLETED, FAILED, STATUSES, Entry, Library, LibraryError

RESTART_EXIT_CODE = 3  # the Windows launcher starts the app again after an update


class App:
    def __init__(
        self,
        console: Console,
        *,
        env_path: Path = ENV_PATH,
        settings_loader: Callable[[], Settings | None] | None = None,
        tool_checker: Callable[[Settings], list[tools.Check]] = tools.check_all,
        ydl_class: Callable[..., Any] | None = None,
    ):
        self.console = console
        self.env_path = env_path
        self.load = settings_loader or (lambda: load_settings(env_path))
        self.check_tools = tool_checker
        self.ydl_class = ydl_class
        self.settings: Settings
        self.library: Library

    def run(self) -> int:
        self.console.say("Pocket Media Downloader")
        settings = self.load()
        if settings is None:
            settings = self.first_run()
        if not settings.library.is_dir():
            # Never start a new, empty library just because a drive is disconnected.
            raise ConfigError(
                f"The downloads folder {settings.library} was not found. Connect its drive, "
                f"or change {LIBRARY_KEY} in {self.env_path}."
            )
        self.settings = settings
        with Library(settings.database_path) as library:
            self.library = library
            return self.main_menu()

    def first_run(self) -> Settings:
        self.console.say()
        self.console.say("Welcome! First, choose the folder where downloads should be saved.")
        self.console.say("Type or paste its full path, for example E:\\Archive")
        self.console.say("(it is created if needed; the library database is kept inside it).")
        while True:
            try:
                path = parse_library(self.console.ask("Folder: "))
                path.mkdir(parents=True, exist_ok=True)
            except (ConfigError, OSError) as error:
                self.console.say(f"That folder can't be used: {error}")
                continue
            save_library(path, self.env_path)
            settings = self.load()
            if settings is not None:
                self.console.say(f"Saved. Downloads go to {settings.library}")
                self.console.say(
                    f"(To change it later, edit {self.env_path.name} in the app folder.)"
                )
                return settings

    def main_menu(self) -> int:
        while True:
            self.console.heading("Main menu")
            self.console.say(f"Downloads folder: {self.settings.library}")
            self.console.say(f"Library: {self.library_summary()}")
            self.console.say()
            version = tools.package_version("yt-dlp") or "not installed"
            choice = self.console.choose(
                [
                    ("1", "Download a YouTube video"),
                    ("2", "Browse the library"),
                    ("3", "Check setup"),
                    ("4", f"Update yt-dlp (installed: {version})"),
                    ("0", "Exit"),
                ]
            )
            try:
                if choice == "0":
                    return 0
                if choice == "1":
                    self.download_screen()
                elif choice == "2":
                    Explorer(self).run()
                elif choice == "3":
                    self.setup_screen()
                elif choice == "4" and self.update_screen():
                    return RESTART_EXIT_CODE
            except KeyboardInterrupt:
                self.console.say()
                self.console.say("Cancelled.")

    def library_summary(self) -> str:
        counts = self.library.counts()
        parts = [f"{counts[status]} {status}" for status in STATUSES if counts[status]]
        total = counts["total"]
        text = f"{total} {'entry' if total == 1 else 'entries'}"
        text += f" ({', '.join(parts)})" if parts else ""
        return text + (f", plus {counts['deleted']} deleted" if counts["deleted"] else "")

    # Downloads

    def can_download(self, entry: Entry) -> bool:
        return entry.source == youtube.SOURCE

    def ready_to_download(self) -> bool:
        problems = tools.blocking(self.check_tools(self.settings))
        if not problems:
            return True
        self.console.say("Downloads can't start until this is fixed:")
        for problem in problems:
            self.console.say(f"  [!!] {problem.name}: {problem.summary}")
            if problem.fix:
                self.console.say(f"       {problem.fix}")
        self.console.pause()
        return False

    def download_screen(self) -> None:
        self.console.heading("Download a YouTube video")
        if not self.ready_to_download():
            return
        while True:
            self.console.say()
            self.console.say("Paste a YouTube video link and press Enter (empty to go back).")
            text = self.console.ask("Link: ")
            if not text:
                return
            try:
                self.download_link(text)
            except KeyboardInterrupt:
                self.console.say()
                self.console.say("Download cancelled. Partial data is kept and reused next time.")

    def download_link(self, text: str) -> None:
        try:
            link = youtube.parse_video_link(text)
        except youtube.LinkError as error:
            self.console.say(str(error))
            return
        entry = self.library.find(youtube.SOURCE, link.identifier)
        if entry is not None and entry.is_deleted:
            self.console.say(
                f"This video is entry #{entry.id} ({shorten(entry.title, 60)}), which you deleted, "
                "so it is skipped. To download it, restore it first: "
                f"Browse the library -> #{entry.id} -> Restore."
            )
            return
        if entry is not None and entry.last_status == COMPLETED:
            if file_is_present(entry, self.settings.library):
                self.console.say(
                    f"Already downloaded as entry #{entry.id}: {shorten(entry.title, 60)}"
                )
                return
            self.console.say(f"Entry #{entry.id} was downloaded before, but the file is missing.")
        if entry is None:
            try:
                entry = self.library.add(
                    youtube.SOURCE,
                    link.identifier,
                    link.url,
                    event_detail={"pasted": text},
                )
            except LibraryError as error:
                self.console.say(str(error))
                return
        self.download_entry(entry)

    def run_download(self, entry: Entry) -> None:
        """Download an existing entry (used by the library browser)."""
        if self.ready_to_download():
            self.download_entry(entry)

    def download_entry(self, entry: Entry) -> None:
        self.console.say(f"Entry #{entry.id}: {entry.url}")
        try:
            outcome = youtube.download(
                entry.url, self.settings, self.console, ydl_class=self.ydl_class
            )
        except KeyboardInterrupt:
            self.library.record(entry.id, "interrupted")
            raise
        except Exception as error:  # an unexpected yt-dlp or file system problem
            self.console.say(traceback.format_exc())
            self.library.record(
                entry.id,
                FAILED,
                status=FAILED,
                event_detail={"error": f"Unexpected {type(error).__name__}: {error}"},
            )
            self.console.say("Could not download because of an unexpected error (details above).")
            return
        self.library.record(
            entry.id,
            outcome.status,
            status=outcome.status,
            detail=outcome.detail,
            event_detail=outcome.event_detail,
        )
        self.console.say(outcome.message)

    # Setup

    def setup_screen(self) -> None:
        self.console.heading("Check setup")
        for check in self.check_tools(self.settings):
            mark = "[ok]" if check.ok else ("[!!]" if check.required else "[--]")
            self.console.say(f"  {mark} {check.name}: {check.summary}")
            if check.fix:
                self.console.say(f"       {check.fix}")
        self.console.say()
        self.console.say(f"  Downloads folder:  {self.settings.library}")
        self.console.say(f"  Database:          {self.settings.database_path}")
        self.console.say(f"  Input files:       {self.settings.inputs}")
        self.console.say(f"  Settings file:     {self.env_path}")
        self.console.pause()

    def update_screen(self) -> bool:
        """Returns True when the app should restart to load the new version."""
        self.console.heading("Update yt-dlp")
        before = tools.package_version("yt-dlp")
        self.console.say(f"Installed: {before or 'not installed'}. Checking for a newer version...")
        if tools.update_yt_dlp() != 0:
            self.console.say("The update did not finish. See the messages above.")
            self.console.pause()
            return False
        after = tools.installed_yt_dlp_version()
        if after == before:
            self.console.say(f"yt-dlp is up to date ({after}).")
            self.console.pause()
            return False
        self.console.say(f"Updated yt-dlp {before} -> {after}. Restarting the app to use it...")
        return True


def main() -> int:
    enable_safe_output()
    console = Console()
    try:
        code = App(console).run()
    except (KeyboardInterrupt, EOFError):
        console.say()
        return 0
    except (ConfigError, LibraryError) as error:
        console.say(f"Problem: {error}")
        return 1
    except (OSError, sqlite3.Error) as error:
        console.say(f"Problem: {type(error).__name__}: {error}")
        return 1
    if code == RESTART_EXIT_CODE:
        console.say("(If the app does not reopen by itself, start it again.)")
    return code

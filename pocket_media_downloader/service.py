"""What the window's buttons do to the library, kept free of any UI code so it can be tested."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import youtube
from .config import Settings
from .library import COMPLETED, FAILED, PENDING, Entry, Library, LibraryError
from .presentation import file_is_present, shorten

INFO, SUCCESS, WARNING, ERROR = "info", "success", "warning", "error"


@dataclass(frozen=True)
class Notice:
    text: str
    level: str = INFO


class Service:
    def __init__(self, settings: Settings, library: Library):
        self.settings = settings
        self.library = library

    def can_download(self, entry: Entry) -> bool:
        return entry.source == youtube.SOURCE and not entry.is_deleted

    def submit_link(self, text: str) -> tuple[Entry | None, Notice]:
        """Turn a pasted link into an entry to download, or explain why it is skipped."""
        try:
            link = youtube.parse_video_link(text)
        except youtube.LinkError as error:
            return None, Notice(f"{shorten(text, 60)}: {error}", ERROR)
        entry = self.library.find(youtube.SOURCE, link.identifier)
        if entry is None:
            entry = self.library.add(
                youtube.SOURCE, link.identifier, link.url, event_detail={"pasted": text}
            )
            return entry, Notice(f"Added #{entry.id}.")
        name = f"#{entry.id} {shorten(entry.title, 60)}"
        if entry.is_deleted:
            return None, Notice(
                f"{name} is deleted, so it is skipped. Restore it in the library to download it.",
                WARNING,
            )
        if entry.last_status == COMPLETED:
            if file_is_present(entry, self.settings.library):
                return None, Notice(f"Already downloaded: {name}.")
            return entry, Notice(f"{name} was downloaded before, but the file is missing.")
        return entry, Notice(f"Trying {name} again.")

    def download_label(self, entry: Entry) -> str | None:
        """The library's download button text for this entry, or None if it has no button."""
        if not self.can_download(entry):
            return None
        if entry.last_status == COMPLETED:
            if file_is_present(entry, self.settings.library):
                return None
            return "Download again"
        return "Download" if entry.last_status == PENDING else "Retry"

    def startable(self, media_id: int) -> Entry | None:
        """Re-read a queued entry just before it starts; deleted ones are skipped."""
        entry = self.library.get(media_id)
        return entry if entry is not None and self.can_download(entry) else None

    def looked_up(self, media_id: int, detail: dict[str, Any]) -> Entry:
        """Keep what the lookup found right away, so a cancel, quit or crash doesn't lose it."""
        return self.library.merge_detail(media_id, detail)

    def finish(self, media_id: int, outcome: youtube.Outcome) -> Entry:
        return self.library.record(
            media_id,
            outcome.status,
            status=outcome.status,
            detail=outcome.detail,
            event_detail=outcome.event_detail,
        )

    def interrupted(self, media_id: int) -> Entry:
        return self.library.record(media_id, "interrupted")

    def crashed(self, media_id: int, error: BaseException) -> Entry:
        return self.library.record(
            media_id,
            FAILED,
            status=FAILED,
            event_detail={"error": f"Unexpected {type(error).__name__}: {error}"},
        )

    def toggle_deleted(self, media_id: int) -> Notice:
        try:
            entry = self.library.get(media_id)
            if entry is not None and entry.is_deleted:
                self.library.restore(media_id)
                return Notice(f"Restored #{media_id}.", SUCCESS)
            self.library.delete(media_id)
            return Notice(f"Deleted #{media_id}. Its files were not touched.", SUCCESS)
        except LibraryError as error:
            return Notice(str(error), ERROR)

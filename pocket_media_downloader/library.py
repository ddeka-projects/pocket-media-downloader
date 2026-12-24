"""Where everything is kept: the downloads, staging and backup folders, and the record of them.

The record is a SQLite file with one table per source. A video is green when downloaded_at is
set and red when it is not. The record outlives the files: it never checks they are still there.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sqlite3
from typing import Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS youtube (
    id            INTEGER PRIMARY KEY,
    -- what the video is
    video_id      TEXT NOT NULL UNIQUE,
    title         TEXT,
    channel       TEXT,
    upload_date   TEXT,           -- YYYY-MM-DD
    description   TEXT,
    -- what happened to my copy
    path          TEXT,           -- relative to downloads/, with forward slashes
    added_at      TEXT NOT NULL,  -- UTC, like 2026-12-23T14:30:05Z
    downloaded_at TEXT,           -- UTC; NULL = red
    CHECK (downloaded_at IS NULL OR path IS NOT NULL)
)
"""


@dataclass(frozen=True)
class Video:
    id: int
    video_id: str
    title: str | None
    channel: str | None
    upload_date: str | None
    description: str | None
    path: str | None
    added_at: str
    downloaded_at: str | None

    @property
    def name(self) -> str:
        return self.title or self.video_id

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video_id}"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Library:
    def __init__(self, root: Path):
        self.downloads = root / "downloads"
        self.staging = root / "staging"
        self.backup = root / "backup"
        self.database = root / "library.sqlite3"
        with self._open() as db:
            db.execute(SCHEMA)
            db.execute("PRAGMA user_version = 1")

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        """One connection and one transaction per use, so any thread can call any method."""
        db = sqlite3.connect(self.database)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def videos(self) -> list[Video]:
        """Newest first."""
        with self._open() as db:
            rows = db.execute("SELECT * FROM youtube ORDER BY added_at DESC, id DESC").fetchall()
        return [Video(**row) for row in rows]

    def find(self, video_id: str) -> Video | None:
        with self._open() as db:
            row = db.execute("SELECT * FROM youtube WHERE video_id = ?", [video_id]).fetchone()
        return Video(**row) if row else None

    def add(self, video_id: str) -> None:
        with self._open() as db:
            db.execute(
                "INSERT OR IGNORE INTO youtube (video_id, added_at) VALUES (?, ?)",
                [video_id, _now()],
            )

    def begin_download(self, video_id: str, details: dict[str, str | None]) -> None:
        """Turn the video red, refresh its details, and move any earlier copy to backup/.

        Call this only once YouTube has answered the lookup. It is one transaction: if the earlier
        copy can't be moved, for example because a player has it open, nothing changes.
        """
        with self._open() as db:
            db.execute(
                """
                UPDATE youtube SET
                    downloaded_at = NULL,
                    title = coalesce(:title, title),
                    channel = coalesce(:channel, channel),
                    upload_date = coalesce(:upload_date, upload_date),
                    description = coalesce(:description, description)
                WHERE video_id = :video_id
                """,
                {**details, "video_id": video_id},
            )
            row = db.execute("SELECT path FROM youtube WHERE video_id = ?", [video_id]).fetchone()
            if row["path"] and (self.downloads / row["path"]).is_file():
                target = self.backup / row["path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    (self.downloads / row["path"]).replace(target)
                except PermissionError:
                    raise OSError(
                        "The copy you already have is open in another program. "
                        "Close it there and try again."
                    ) from None

    def finish_download(self, video_id: str, file: Path) -> None:
        with self._open() as db:
            db.execute(
                "UPDATE youtube SET path = ?, downloaded_at = ? WHERE video_id = ?",
                [file.relative_to(self.downloads).as_posix(), _now(), video_id],
            )

    def empty_staging(self) -> None:
        shutil.rmtree(self.staging, ignore_errors=True)

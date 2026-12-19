"""The SQLite database: one row per media item, plus an append-only history of what happened.

Rows are never removed. Deleting an entry sets deleted_at, and restoring clears it. The schema
enforces this with triggers, so even manual edits in a database browser cannot remove rows,
rewrite history, or change an entry's identity.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterator

PENDING = "pending"
COMPLETED = "completed"
FAILED = "failed"
UNAVAILABLE = "unavailable"
STATUSES = (PENDING, COMPLETED, FAILED, UNAVAILABLE)

SCHEMA_VERSION = 1
_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"

_SCHEMA_V1 = [
    f"""
    CREATE TABLE media (
        id          INTEGER PRIMARY KEY,
        source      TEXT NOT NULL CHECK (source <> ''),
        identifier  TEXT NOT NULL CHECK (identifier <> ''),
        url         TEXT NOT NULL,
        last_status TEXT NOT NULL DEFAULT '{PENDING}',
        created_at  TEXT NOT NULL DEFAULT ({_NOW}),
        updated_at  TEXT NOT NULL DEFAULT ({_NOW}),
        deleted_at  TEXT,
        detail      TEXT NOT NULL DEFAULT '{{}}'
                    CHECK (json_valid(detail) AND json_type(detail) = 'object'),
        UNIQUE (source, identifier)
    )
    """,
    "CREATE INDEX media_by_status ON media (last_status)",
    f"""
    CREATE TABLE media_events (
        id       INTEGER PRIMARY KEY,
        media_id INTEGER NOT NULL REFERENCES media (id),
        at       TEXT NOT NULL DEFAULT ({_NOW}),
        event    TEXT NOT NULL CHECK (event <> ''),
        detail   TEXT NOT NULL DEFAULT '{{}}'
                 CHECK (json_valid(detail) AND json_type(detail) = 'object')
    )
    """,
    "CREATE INDEX media_events_by_media ON media_events (media_id, id)",
    """
    CREATE TRIGGER media_identity_is_frozen BEFORE UPDATE ON media
    WHEN NEW.source IS NOT OLD.source
      OR NEW.identifier IS NOT OLD.identifier
      OR NEW.created_at IS NOT OLD.created_at
    BEGIN
        SELECT RAISE(ABORT, 'source, identifier and created_at never change');
    END
    """,
    f"""
    CREATE TRIGGER media_updated_at AFTER UPDATE ON media
    WHEN NEW.updated_at IS OLD.updated_at
    BEGIN
        UPDATE media SET updated_at = {_NOW} WHERE id = NEW.id;
    END
    """,
    """
    CREATE TRIGGER media_rows_are_kept BEFORE DELETE ON media
    BEGIN
        SELECT RAISE(ABORT, 'media rows are never removed; set deleted_at to soft-delete');
    END
    """,
    """
    CREATE TRIGGER media_events_no_update BEFORE UPDATE ON media_events
    BEGIN
        SELECT RAISE(ABORT, 'media_events is append-only');
    END
    """,
    """
    CREATE TRIGGER media_events_no_delete BEFORE DELETE ON media_events
    BEGIN
        SELECT RAISE(ABORT, 'media_events is append-only');
    END
    """,
]


class LibraryError(Exception):
    """The database cannot be used as requested."""


@dataclass(frozen=True)
class Entry:
    id: int
    source: str
    identifier: str
    url: str
    last_status: str
    created_at: str
    updated_at: str
    deleted_at: str | None
    detail: dict[str, Any]

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    @property
    def title(self) -> str:
        """Every source stores a human-readable name as detail["title"] when it knows one."""
        title = self.detail.get("title")
        return title if isinstance(title, str) and title else self.identifier


@dataclass(frozen=True)
class Event:
    id: int
    media_id: int
    at: str
    event: str
    detail: dict[str, Any]


def _json(value: dict[str, Any] | None) -> str:
    return json.dumps(value or {}, ensure_ascii=False)


def _entry(row: sqlite3.Row) -> Entry:
    return Entry(
        id=row["id"],
        source=row["source"],
        identifier=row["identifier"],
        url=row["url"],
        last_status=row["last_status"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        deleted_at=row["deleted_at"],
        detail=json.loads(row["detail"]),
    )


class Library:
    def __init__(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Autocommit mode; every write below runs inside an explicit transaction.
        self._db = sqlite3.connect(path, timeout=10, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.execute("PRAGMA foreign_keys = ON")
            self._migrate()
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> Library:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def _migrate(self) -> None:
        with self._transaction():
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise LibraryError(
                    "This database was created by a newer version of Pocket Media Downloader. "
                    "Update the app (git pull) before using it."
                )
            if version == 0:
                for statement in _SCHEMA_V1:
                    self._db.execute(statement)
                self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    # Reading

    def get(self, media_id: int) -> Entry | None:
        row = self._db.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
        return _entry(row) if row else None

    def find(self, source: str, identifier: str) -> Entry | None:
        row = self._db.execute(
            "SELECT * FROM media WHERE source = ? AND identifier = ?", (source, identifier)
        ).fetchone()
        return _entry(row) if row else None

    def list_entries(
        self,
        *,
        status: str | None = None,
        deleted: bool = False,
        search: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Entry], int]:
        """Newest first. Deleted entries are only listed when deleted=True, and then only they."""
        clauses = ["deleted_at IS NOT NULL" if deleted else "deleted_at IS NULL"]
        parameters: list[Any] = []
        if status is not None:
            clauses.append("last_status = ?")
            parameters.append(status)
        if search:
            pattern = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern += "%"
            clauses.append(
                "(json_extract(detail, '$.title') LIKE ? ESCAPE '\\' OR identifier LIKE ? ESCAPE '\\')"
            )
            parameters += [pattern, pattern]
        where = " AND ".join(clauses)
        total = self._db.execute(f"SELECT COUNT(*) FROM media WHERE {where}", parameters).fetchone()
        rows = self._db.execute(
            f"SELECT * FROM media WHERE {where} ORDER BY id DESC LIMIT ? OFFSET ?",
            [*parameters, limit, offset],
        ).fetchall()
        return [_entry(row) for row in rows], total[0]

    def counts(self) -> dict[str, int]:
        """Entry counts by status (not deleted), plus 'deleted' and 'total'."""
        counts = {status: 0 for status in STATUSES}
        for status, count in self._db.execute(
            "SELECT last_status, COUNT(*) FROM media WHERE deleted_at IS NULL GROUP BY last_status"
        ):
            counts[status] = count
        counts["deleted"] = self._db.execute(
            "SELECT COUNT(*) FROM media WHERE deleted_at IS NOT NULL"
        ).fetchone()[0]
        counts["total"] = sum(counts[status] for status in counts if status != "deleted")
        return counts

    def events(self, media_id: int) -> list[Event]:
        rows = self._db.execute(
            "SELECT * FROM media_events WHERE media_id = ? ORDER BY id", (media_id,)
        ).fetchall()
        return [
            Event(row["id"], row["media_id"], row["at"], row["event"], json.loads(row["detail"]))
            for row in rows
        ]

    # Writing

    def _log(self, media_id: int, event: str, detail: dict[str, Any] | None) -> None:
        self._db.execute(
            "INSERT INTO media_events (media_id, event, detail) VALUES (?, ?, ?)",
            (media_id, event, _json(detail)),
        )

    def _require(self, media_id: int) -> Entry:
        entry = self.get(media_id)
        if entry is None:
            raise LibraryError(f"There is no entry #{media_id}.")
        return entry

    def add(
        self,
        source: str,
        identifier: str,
        url: str,
        *,
        detail: dict[str, Any] | None = None,
        event_detail: dict[str, Any] | None = None,
    ) -> Entry:
        with self._transaction():
            try:
                cursor = self._db.execute(
                    "INSERT INTO media (source, identifier, url, detail) VALUES (?, ?, ?, ?)",
                    (source, identifier, url, _json(detail)),
                )
            except sqlite3.IntegrityError as error:
                raise LibraryError(f"{source} {identifier} is already in the library.") from error
            self._log(cursor.lastrowid, "added", event_detail)
        return self._require(cursor.lastrowid)

    def record(
        self,
        media_id: int,
        event: str,
        *,
        status: str | None = None,
        detail: dict[str, Any] | None = None,
        event_detail: dict[str, Any] | None = None,
    ) -> Entry:
        """Log an event and, in the same transaction, optionally change status and detail.

        detail is merged into the stored detail one top-level key at a time.
        """
        if status is not None and status not in STATUSES:
            raise ValueError(f"Unknown status: {status}")
        with self._transaction():
            entry = self._require(media_id)
            assignments, parameters = [], []
            if status is not None:
                assignments.append("last_status = ?")
                parameters.append(status)
            if detail:
                assignments.append("detail = ?")
                parameters.append(_json({**entry.detail, **detail}))
            if assignments:
                self._db.execute(
                    f"UPDATE media SET {', '.join(assignments)} WHERE id = ?",
                    [*parameters, media_id],
                )
            self._log(media_id, event, event_detail)
        return self._require(media_id)

    def merge_detail(self, media_id: int, detail: dict[str, Any]) -> Entry:
        """Merge facts into the stored detail without a history event; the status is unchanged.

        For what a lookup finds out about an item, which is not a change in its state.
        """
        with self._transaction():
            entry = self._require(media_id)
            self._db.execute(
                "UPDATE media SET detail = ? WHERE id = ?",
                (_json({**entry.detail, **detail}), media_id),
            )
        return self._require(media_id)

    def delete(self, media_id: int) -> Entry:
        with self._transaction():
            if self._require(media_id).is_deleted:
                raise LibraryError(f"Entry #{media_id} is already deleted.")
            self._db.execute(f"UPDATE media SET deleted_at = {_NOW} WHERE id = ?", (media_id,))
            self._log(media_id, "deleted", None)
        return self._require(media_id)

    def restore(self, media_id: int) -> Entry:
        with self._transaction():
            if not self._require(media_id).is_deleted:
                raise LibraryError(f"Entry #{media_id} is not deleted.")
            self._db.execute("UPDATE media SET deleted_at = NULL WHERE id = ?", (media_id,))
            self._log(media_id, "restored", None)
        return self._require(media_id)

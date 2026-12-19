"""The database keeps every row, freezes identities, and logs history append-only."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile
import unittest

from pocket_media_downloader.library import (
    COMPLETED,
    FAILED,
    PENDING,
    SCHEMA_VERSION,
    Library,
    LibraryError,
)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "nested" / "library.sqlite3"
        self.library = Library(self.path)
        self.addCleanup(self.library.close)

    def add(self, identifier="abc", **detail):
        return self.library.add(
            "youtube", identifier, f"https://youtu.be/{identifier}", detail=detail or None
        )

    def test_new_entry_is_pending_with_timestamps_and_an_added_event(self):
        entry = self.add(title="First")
        self.assertEqual(entry.last_status, PENDING)
        self.assertRegex(entry.created_at, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(entry.created_at, entry.updated_at)
        self.assertIsNone(entry.deleted_at)
        self.assertEqual(entry.title, "First")
        self.assertEqual([event.event for event in self.library.events(entry.id)], ["added"])

    def test_title_falls_back_to_identifier(self):
        self.assertEqual(self.add().title, "abc")

    def test_source_and_identifier_are_unique(self):
        self.add()
        with self.assertRaises(LibraryError):
            self.add()
        self.library.add("instagram", "abc", "https://instagram.com/p/abc")
        self.assertEqual(self.library.counts()["total"], 2)

    def test_record_changes_status_merges_detail_and_logs(self):
        entry = self.add(title="Old", channel="Someone")
        self.library._db.execute(
            "UPDATE media SET updated_at = '2000-01-01T00:00:00Z' WHERE id = ?", (entry.id,)
        )
        updated = self.library.record(
            entry.id,
            COMPLETED,
            status=COMPLETED,
            detail={"title": "New", "media_files": ["a.webm"]},
            event_detail={"yt-dlp": "2026.12.12"},
        )
        self.assertEqual(updated.last_status, COMPLETED)
        self.assertEqual(
            updated.detail, {"title": "New", "channel": "Someone", "media_files": ["a.webm"]}
        )
        self.assertNotEqual(updated.updated_at, "2000-01-01T00:00:00Z")
        self.assertEqual(updated.created_at, entry.created_at)
        events = self.library.events(entry.id)
        self.assertEqual([event.event for event in events], ["added", COMPLETED])
        self.assertEqual(events[-1].detail, {"yt-dlp": "2026.12.12"})

    def test_merge_detail_keeps_status_and_history(self):
        entry = self.add(title="Old", channel="Someone")
        updated = self.library.merge_detail(entry.id, {"title": "New", "duration": 19})
        self.assertEqual(updated.detail, {"title": "New", "channel": "Someone", "duration": 19})
        self.assertEqual(updated.last_status, entry.last_status)
        self.assertEqual([event.event for event in self.library.events(entry.id)], ["added"])

    def test_record_rejects_unknown_status_without_logging(self):
        entry = self.add()
        with self.assertRaises(ValueError):
            self.library.record(entry.id, "weird", status="weird")
        self.assertEqual(len(self.library.events(entry.id)), 1)

    def test_soft_delete_and_restore(self):
        kept, removed = self.add("one"), self.add("two")
        deleted = self.library.delete(removed.id)
        self.assertIsNotNone(deleted.deleted_at)
        self.assertTrue(deleted.is_deleted)
        active, total = self.library.list_entries()
        self.assertEqual(([entry.id for entry in active], total), ([kept.id], 1))
        trash, total = self.library.list_entries(deleted=True)
        self.assertEqual(([entry.id for entry in trash], total), ([removed.id], 1))
        self.assertEqual(self.library.counts()["deleted"], 1)
        self.assertEqual(self.library.find("youtube", "two").id, removed.id)
        with self.assertRaises(LibraryError):
            self.library.delete(removed.id)

        restored = self.library.restore(removed.id)
        self.assertIsNone(restored.deleted_at)
        self.assertEqual(
            [event.event for event in self.library.events(removed.id)],
            ["added", "deleted", "restored"],
        )
        with self.assertRaises(LibraryError):
            self.library.restore(removed.id)

    def test_rows_and_history_cannot_be_removed_or_rewritten(self):
        entry = self.add()
        attempts = [
            ("DELETE FROM media WHERE id = ?", (entry.id,)),
            ("UPDATE media SET created_at = '2000-01-01T00:00:00Z' WHERE id = ?", (entry.id,)),
            ("UPDATE media SET identifier = 'other' WHERE id = ?", (entry.id,)),
            ("UPDATE media SET source = 'other' WHERE id = ?", (entry.id,)),
            ("UPDATE media_events SET event = 'x' WHERE media_id = ?", (entry.id,)),
            ("DELETE FROM media_events WHERE media_id = ?", (entry.id,)),
            ("UPDATE media SET detail = 'not json' WHERE id = ?", (entry.id,)),
            ("UPDATE media SET detail = '[1, 2]' WHERE id = ?", (entry.id,)),
        ]
        for statement, parameters in attempts:
            with self.subTest(statement=statement):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.library._db.execute(statement, parameters)
        self.assertEqual(self.library.get(entry.id), entry)

    def test_listing_filters_searches_and_pages_newest_first(self):
        for number in range(1, 8):
            self.add(f"id{number}", title=f"Video {number}")
        self.library.record(self.library.find("youtube", "id3").id, FAILED, status=FAILED)
        self.add("odd", title="100% fun_stuff")

        page, total = self.library.list_entries(limit=3)
        self.assertEqual(total, 8)
        self.assertEqual([entry.identifier for entry in page], ["odd", "id7", "id6"])
        page, _ = self.library.list_entries(limit=3, offset=6)
        self.assertEqual([entry.identifier for entry in page], ["id2", "id1"])

        failed, total = self.library.list_entries(status=FAILED)
        self.assertEqual(([entry.identifier for entry in failed], total), (["id3"], 1))
        found, _ = self.library.list_entries(search="video 5")
        self.assertEqual([entry.identifier for entry in found], ["id5"])
        found, _ = self.library.list_entries(search="100%")
        self.assertEqual([entry.identifier for entry in found], ["odd"])
        found, _ = self.library.list_entries(search="_")
        self.assertEqual([entry.identifier for entry in found], ["odd"])
        found, _ = self.library.list_entries(search="ID4")
        self.assertEqual([entry.identifier for entry in found], ["id4"])

    def test_counts_by_status(self):
        self.add("a")
        b = self.add("b")
        self.library.record(b.id, COMPLETED, status=COMPLETED)
        self.library.delete(self.add("c").id)
        counts = self.library.counts()
        self.assertEqual(counts[PENDING], 1)
        self.assertEqual(counts[COMPLETED], 1)
        self.assertEqual(counts["total"], 2)
        self.assertEqual(counts["deleted"], 1)

    def test_reopening_keeps_data_and_a_newer_schema_is_refused(self):
        entry = self.add(title="Kept")
        self.library.close()
        with Library(self.path) as reopened:
            self.assertEqual(reopened.get(entry.id).title, "Kept")
            reopened._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
        with self.assertRaises(LibraryError):
            Library(self.path)


if __name__ == "__main__":
    unittest.main()

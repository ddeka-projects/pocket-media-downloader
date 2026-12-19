"""What pasting a link and the library buttons do to the database."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from pocket_media_downloader import youtube
from pocket_media_downloader.library import COMPLETED, FAILED, PENDING, Library
from pocket_media_downloader.service import ERROR, INFO, SUCCESS, WARNING, Service

from helpers import settings_for

LINK = "https://youtu.be/jNQXAC9IVRw?si=shared"


class ServiceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.settings = settings_for(Path(temporary.name))
        self.library = Library(self.settings.database_path)
        self.addCleanup(self.library.close)
        self.service = Service(self.settings, self.library)

    def complete(self, entry, *, with_file=True):
        name = "youtube/jawed/Me at the zoo [jNQXAC9IVRw].webm"
        if with_file:
            path = self.settings.library / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("video")
        outcome = youtube.Outcome(
            COMPLETED, "Saved", {"title": "Me at the zoo", "media_files": [name]}, {"yt-dlp": "x"}
        )
        return self.service.finish(entry.id, outcome)

    def test_new_link_creates_a_pending_entry(self):
        entry, notice = self.service.submit_link(LINK)
        self.assertEqual(entry.last_status, PENDING)
        self.assertEqual(entry.url, "https://www.youtube.com/watch?v=jNQXAC9IVRw")
        self.assertEqual((notice.text, notice.level), ("Added #1.", INFO))
        self.assertEqual(self.library.events(entry.id)[0].detail, {"pasted": LINK})

    def test_invalid_links_create_nothing(self):
        entry, notice = self.service.submit_link("https://www.youtube.com/playlist?list=PLx")
        self.assertIsNone(entry)
        self.assertEqual(notice.level, ERROR)
        self.assertIn("playlist or channel", notice.text)
        self.assertEqual(self.library.counts()["total"], 0)

    def test_downloaded_entries_are_skipped_until_the_file_goes_missing(self):
        entry, _ = self.service.submit_link(LINK)
        self.complete(entry)
        again, notice = self.service.submit_link("https://www.youtube.com/shorts/jNQXAC9IVRw")
        self.assertIsNone(again)
        self.assertIn("Already downloaded: #1 Me at the zoo", notice.text)
        self.assertIsNone(self.service.download_label(self.library.get(entry.id)))

        (self.settings.library / "youtube/jawed/Me at the zoo [jNQXAC9IVRw].webm").unlink()
        again, notice = self.service.submit_link(LINK)
        self.assertEqual(again.id, entry.id)
        self.assertIn("file is missing", notice.text)
        self.assertEqual(self.service.download_label(again), "Download again")

    def test_failed_entries_are_retried(self):
        entry, _ = self.service.submit_link(LINK)
        self.service.finish(entry.id, youtube.Outcome(FAILED, "no", {}, {"error": "403"}))
        again, notice = self.service.submit_link(LINK)
        self.assertEqual(again.id, entry.id)
        self.assertIn("Trying #1", notice.text)
        self.assertEqual(self.service.download_label(again), "Retry")
        self.assertEqual(len(self.library.events(entry.id)), 2)  # no second "added"

    def test_deleted_entries_are_skipped_everywhere_until_restored(self):
        entry, _ = self.service.submit_link(LINK)
        notice = self.service.toggle_deleted(entry.id)
        self.assertEqual(notice.level, SUCCESS)
        again, notice = self.service.submit_link(LINK)
        self.assertIsNone(again)
        self.assertEqual(notice.level, WARNING)
        self.assertIsNone(self.service.startable(entry.id))
        self.assertIsNone(self.service.download_label(self.library.get(entry.id)))

        self.assertIn("Restored", self.service.toggle_deleted(entry.id).text)
        self.assertEqual(self.service.startable(entry.id).id, entry.id)
        self.assertEqual(self.service.download_label(self.library.get(entry.id)), "Download")

    def test_lookup_details_are_kept_before_the_download_finishes(self):
        entry, _ = self.service.submit_link(LINK)
        self.service.looked_up(entry.id, {"title": "Me at the zoo", "channel": "jawed"})
        self.service.interrupted(entry.id)
        entry = self.library.get(entry.id)
        self.assertEqual(entry.title, "Me at the zoo")
        self.assertEqual(entry.last_status, PENDING)
        self.assertEqual(
            [event.event for event in self.library.events(entry.id)], ["added", "interrupted"]
        )

    def test_interruptions_and_crashes_are_logged(self):
        entry, _ = self.service.submit_link(LINK)
        self.assertEqual(self.service.interrupted(entry.id).last_status, PENDING)
        crashed = self.service.crashed(entry.id, OSError("disk full"))
        self.assertEqual(crashed.last_status, FAILED)
        events = self.library.events(entry.id)
        self.assertEqual([event.event for event in events], ["added", "interrupted", FAILED])
        self.assertEqual(events[-1].detail, {"error": "Unexpected OSError: disk full"})


if __name__ == "__main__":
    unittest.main()

"""Offline tests of the rules that protect the record and the files, with a stand-in for yt-dlp."""

from __future__ import annotations

from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest import mock

from yt_dlp.utils import DownloadError

from pocket_media_downloader import screens, theme, youtube
from pocket_media_downloader.app import App
from pocket_media_downloader.library import Library

ID = "jNQXAC9IVRw"
FILE = f"YouTube/Me at the zoo [{ID}].webm"


class FakeYoutubeDL:
    """Behaves like yt-dlp for one video, or fails where it is told to."""

    title = "Me at the zoo"
    live_status = "not_live"
    lookup_error = download_error = None
    cancel: youtube.Attempt | None = None  # an attempt to cancel once its download has begun

    def __init__(self, options):
        self.options = options

    def __enter__(self):
        return self

    def __exit__(self, *error):
        pass

    def extract_info(self, url, download):
        if self.lookup_error:
            raise DownloadError(self.lookup_error)
        info = {"id": ID, "title": self.title, "channel": "jawed", "description": "Elephants"}
        return {**info, "upload_date": "20050424", "live_status": self.live_status}

    def process_ie_result(self, info, download):
        partial = Path(self.options["paths"]["temp"]) / "YouTube" / "video.part"
        partial.parent.mkdir(parents=True)
        partial.write_text("part")
        if self.cancel:
            self.cancel.cancel.set()
        update = {"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100}
        self.options["progress_hooks"][0](update)
        if self.download_error:
            raise DownloadError(self.download_error)
        file = Path(self.options["paths"]["home"]) / FILE
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(self.title)
        return {
            **info,
            "resolution": "320x240",
            "requested_downloads": [{"filepath": str(file)}],
        }


class LinkTests(unittest.TestCase):
    def test_links_to_one_video(self):
        for link in (
            f"https://www.youtube.com/watch?v={ID}",
            f"https://youtu.be/{ID}?si=abc&t=3",
            f"https://www.youtube.com/shorts/{ID}",
            f"https://music.youtube.com/watch?v={ID}",
            f"https://www.youtube.com/live/{ID}",
            f"https://www.youtube.com/watch?v={ID}&list=PLabc&index=2",
            f' "www.youtube.com/watch?v={ID}" ',
        ):
            with self.subTest(link):
                self.assertEqual(youtube.parse_link(link), ID)

    def test_anything_else_is_refused(self):
        for text, reason in {
            "": "first",
            ID: "not a YouTube link",
            f"https://example.com/watch?v={ID}": "not a YouTube link",
            "https://www.youtube.com/playlist?list=PLabc": "single video",
            "https://www.youtube.com/@jawed": "single video",
            "https://www.youtube.com/feed/nonsense/x": "single video",
            f"https://youtu.be/{ID} https://youtu.be/{ID}": "one link",
        }.items():
            with self.subTest(text), self.assertRaisesRegex(youtube.LinkError, reason):
                youtube.parse_link(text)


class DownloadTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name))
        self.library.add(ID)

    def fetch(self, cancel=False, **changes) -> youtube.Attempt:
        attempt = youtube.Attempt(ID, ID)
        if cancel:
            changes["cancel"] = attempt
        youtube.fetch(self.library, attempt, type("Fake", (FakeYoutubeDL,), changes))
        self.assertFalse(self.library.staging.exists(), "staging is emptied however it ends")
        return attempt

    def test_success_turns_the_video_green(self):
        attempt = self.fetch()
        self.assertEqual(attempt.state, youtube.DOWNLOADED)
        self.assertIn("320x240", attempt.about)
        video = self.library.find(ID)
        self.assertTrue(video.downloaded_at)
        self.assertEqual(video.path, FILE)
        self.assertEqual(
            (video.title, video.channel, video.upload_date, video.description),
            ("Me at the zoo", "jawed", "2005-04-24", "Elephants"),
        )

    def test_a_failed_first_download_stays_red_but_knows_what_it_was(self):
        attempt = self.fetch(download_error="ERROR: [youtube] abc: HTTP Error 403: Forbidden")
        self.assertEqual((attempt.state, attempt.error), ("failed", "HTTP Error 403: Forbidden"))
        video = self.library.find(ID)
        self.assertEqual((video.downloaded_at, video.title), (None, "Me at the zoo"))

    def test_a_live_stream_is_refused_but_recorded(self):
        self.assertIn("live", self.fetch(live_status="is_live").error)
        video = self.library.find(ID)
        self.assertEqual((video.downloaded_at, video.title), (None, "Me at the zoo"))

    def test_a_failed_lookup_changes_nothing(self):
        self.fetch()
        before = self.library.find(ID)
        self.assertEqual(self.fetch(lookup_error="Private video").state, youtube.FAILED)
        self.assertEqual(self.library.find(ID), before)
        self.assertTrue((self.library.downloads / FILE).is_file())

    def test_downloading_again_backs_up_the_old_copy_and_refreshes_the_details(self):
        self.fetch()
        self.fetch(title="New title")
        self.assertEqual(self.library.find(ID).title, "New title")
        self.assertEqual((self.library.downloads / FILE).read_text(), "New title")
        self.assertEqual((self.library.backup / FILE).read_text(), "Me at the zoo")

    def test_downloading_again_works_when_the_old_file_is_gone(self):
        self.fetch()
        (self.library.downloads / FILE).unlink()
        self.assertEqual(self.fetch().state, youtube.DOWNLOADED)
        self.assertFalse(self.library.backup.exists())

    def test_cancelling_a_repeat_leaves_it_red_with_the_old_copy_in_backup(self):
        self.fetch()
        self.assertEqual(self.fetch(cancel=True).state, youtube.CANCELLED)
        self.assertIsNone(self.library.find(ID).downloaded_at)
        self.assertTrue((self.library.backup / FILE).is_file())

    def test_nothing_changes_when_the_old_file_cannot_be_moved(self):
        self.fetch()
        before = self.library.find(ID)
        with mock.patch.object(Path, "replace", side_effect=PermissionError("in use")):
            attempt = self.fetch(title="New title")
        self.assertEqual(attempt.state, youtube.FAILED)
        self.assertIn("open in another program", attempt.error)
        self.assertEqual(self.library.find(ID), before)


class WindowTests(unittest.TestCase):
    def test_every_screen_opens(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        theme.apply(root)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        app = App(root, Path(folder.name))
        errors = []
        root.report_callback_exception = lambda kind, error, trace: errors.append(error)
        everything = (screens.sources, screens.youtube_home, screens.download, screens.library)
        for screen in everything:  # with nothing in the record
            app.show(screen)
            root.update()
        app.library.add(ID)
        youtube.fetch(app.library, youtube.Attempt(ID, ID), FakeYoutubeDL)
        app.library.add("aaaaaaaaaaa")
        for state in (
            youtube.DOWNLOADED,
            youtube.SKIPPED,
            youtube.FAILED,
            youtube.CANCELLED,
            youtube.DOWNLOADING,
        ):
            app.remember(youtube.Attempt(ID, "Me at the zoo", state))
            app.show(screens.download)
            root.update()
        for screen in everything:
            app.show(screen)
            root.update()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()

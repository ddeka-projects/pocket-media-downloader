"""YouTube link parsing, error handling and the download result, without the network."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from pocket_media_downloader import youtube
from pocket_media_downloader.library import COMPLETED, FAILED, UNAVAILABLE

import threading

from helpers import INFO, FakeYoutubeDL, RecordingReporter, settings_for


class LinkTests(unittest.TestCase):
    def test_video_links_in_any_common_form(self):
        links = [
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
            "https://youtu.be/jNQXAC9IVRw?si=abc&t=3",
            "https://www.youtube.com/shorts/jNQXAC9IVRw",
            "https://m.youtube.com/watch?v=jNQXAC9IVRw&feature=share",
            "https://music.youtube.com/watch?v=jNQXAC9IVRw",
            "https://www.youtube.com/live/jNQXAC9IVRw",
            "https://www.youtube.com/embed/jNQXAC9IVRw",
            "www.youtube.com/watch?v=jNQXAC9IVRw",
            ' "https://youtu.be/jNQXAC9IVRw" ',
            # A video opened from a playlist is still just that video.
            "https://www.youtube.com/watch?v=jNQXAC9IVRw&list=PLabc&index=2",
        ]
        for text in links:
            with self.subTest(text=text):
                link = youtube.parse_video_link(text)
                self.assertEqual(link.identifier, "jNQXAC9IVRw")
                self.assertEqual(link.url, "https://www.youtube.com/watch?v=jNQXAC9IVRw")

    def test_playlists_channels_and_other_text_are_refused(self):
        cases = {
            "https://www.youtube.com/playlist?list=PLabc": "playlist",
            "https://www.youtube.com/@jawed": "playlist or channel",
            "jNQXAC9IVRw": "full link",
            "https://example.com/watch?v=jNQXAC9IVRw": "full link",
            "https://www.youtube.com/feed/nonsense/x": "video",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                with self.assertRaises(youtube.LinkError) as caught:
                    youtube.parse_video_link(text)
                self.assertIn(expected, str(caught.exception))


class ErrorTests(unittest.TestCase):
    def test_classification(self):
        cases = {
            "[youtube] x: Video unavailable. This video has been removed by the uploader": UNAVAILABLE,
            "[youtube] x: Private video. Sign in if you've been granted access": FAILED,
            "[youtube] x: Video unavailable. This content isn't available, try again later.": FAILED,
            "[youtube] x: The uploader has not made this video available in your country": FAILED,
            "[youtube] x: Sign in to confirm you're not a bot": FAILED,
            "[youtube] x: This video is no longer available because the account associated "
            "with this video has been terminated.": UNAVAILABLE,
            "[youtube] aaaaaaaaaaa: This video is unavailable": UNAVAILABLE,
            "Unable to download webpage: HTTP Error 503": FAILED,
        }
        for message, status in cases.items():
            with self.subTest(message=message):
                self.assertEqual(youtube.classify_error(message), status)

    def test_clean_error_removes_colour_and_prefix(self):
        error = Exception("\x1b[0;31mERROR:\x1b[0m [youtube] x: Video unavailable")
        self.assertEqual(youtube.clean_error(error), "[youtube] x: Video unavailable")


class DescribeTests(unittest.TestCase):
    def test_metadata_kept_in_the_database(self):
        detail = youtube.describe(dict(INFO, fps=None, acodec="none"))
        self.assertEqual(detail["title"], "Me at the zoo")
        self.assertEqual(detail["channel"], "jawed")
        self.assertEqual(detail["channel_handle"], "@jawed")
        self.assertEqual(detail["upload_date"], "2005-04-24")
        self.assertEqual(detail["duration"], 19)
        self.assertEqual(detail["format"]["id"], "395+251")
        self.assertNotIn("fps", detail["format"])
        self.assertNotIn("audio_codec", detail["format"])
        self.assertEqual(
            youtube.quality_text(youtube.describe(INFO)), "320x240, SDR, av01 + opus -> .webm"
        )

    def test_missing_values_are_left_out(self):
        self.assertEqual(youtube.describe({"title": "Only a title"}), {"title": "Only a title"})


class DownloadTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.settings = settings_for(self.root)
        self.reporter = RecordingReporter()
        self.cancel = threading.Event()
        FakeYoutubeDL.reset()

    def download(self):
        return youtube.download(
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
            self.settings,
            self.reporter,
            cancel=self.cancel,
            ydl_class=FakeYoutubeDL,
        )

    def test_success_records_relative_files_and_metadata(self):
        outcome = self.download()
        self.assertEqual(outcome.status, COMPLETED)
        folder = "youtube/jawed/Me at the zoo [jNQXAC9IVRw]"
        self.assertEqual(outcome.detail["media_files"], [f"{folder}.webm"])
        self.assertEqual(outcome.detail["sidecar_files"], [f"{folder}.info.json", f"{folder}.webp"])
        self.assertEqual(outcome.detail["title"], "Me at the zoo")
        self.assertIn("yt-dlp", outcome.event_detail)
        self.assertNotIn("cookies", outcome.event_detail)
        self.assertTrue(outcome.path.is_file())
        self.assertTrue(self.settings.staging_dir.is_dir())
        self.assertEqual(
            self.reporter.kinds(),
            ["stage", "found", "stage", "progress", "progress", "stage"],
        )
        self.assertEqual(self.reporter.calls[1][1]["title"], "Me at the zoo")
        self.assertEqual(self.reporter.calls[3][1], ("video", 100, 200, 1000.0, 1))
        self.assertIn("Joining video and audio", self.reporter.calls[-1][1])

    def test_params_save_untouched_best_quality_with_sidecars(self):
        params = youtube.build_params(self.settings, self.reporter)
        self.assertNotIn("format", params)  # yt-dlp's default is the best available
        self.assertNotIn("postprocessors", params)  # nothing is converted
        self.assertTrue(params["writeinfojson"] and params["writethumbnail"])
        self.assertTrue(params["noplaylist"] and params["windowsfilenames"])
        self.assertEqual(params["paths"]["temp"], str(self.settings.staging_dir))
        self.assertEqual(params["js_runtimes"], {"deno": {}})
        self.assertNotIn("cookiefile", params)

    def test_cookies_are_used_when_provided(self):
        self.settings.youtube_cookies.parent.mkdir(parents=True)
        self.settings.youtube_cookies.write_text("# Netscape HTTP Cookie File\n")
        params = youtube.build_params(self.settings, self.reporter)
        self.assertEqual(params["cookiefile"], str(self.settings.youtube_cookies))
        self.assertTrue(self.download().event_detail["cookies"])

    def test_unavailable_video(self):
        FakeYoutubeDL.extract_error = (
            "[youtube] jNQXAC9IVRw: Video unavailable. This video is private"
        )
        outcome = self.download()
        self.assertEqual(outcome.status, UNAVAILABLE)
        self.assertEqual(outcome.detail, {})
        self.assertIn("Video unavailable", outcome.event_detail["error"])
        self.assertNotIn("\x1b", outcome.event_detail["error"])

    def test_failed_download_keeps_metadata_and_suggests_a_fix(self):
        FakeYoutubeDL.download_error = "Unable to download video data: HTTP Error 403: Forbidden"
        outcome = self.download()
        self.assertEqual(outcome.status, FAILED)
        self.assertEqual(outcome.detail["title"], "Me at the zoo")
        self.assertIn("Update yt-dlp", outcome.message)

    def test_sign_in_errors_point_to_cookies(self):
        FakeYoutubeDL.extract_error = "[youtube] x: Sign in to confirm your age."
        self.assertIn("inputs/README.md", self.download().message)

    def test_live_streams_are_not_downloaded(self):
        FakeYoutubeDL.info = dict(INFO, live_status="is_live")
        outcome = self.download()
        self.assertEqual(outcome.status, FAILED)
        self.assertEqual([call[0] for call in FakeYoutubeDL.calls], ["extract"])

    def test_params_never_write_to_a_console(self):
        params = youtube.build_params(self.settings, self.reporter)
        self.assertTrue(params["noprogress"])
        self.assertIsNotNone(params["logger"])

    def test_cancelling_stops_at_the_next_progress_update(self):
        self.cancel.set()
        with self.assertRaises(youtube.Cancelled):
            self.download()
        self.assertEqual([call[0] for call in FakeYoutubeDL.calls], ["extract"])

    def test_cancelling_during_the_download(self):
        hook = youtube.build_params(self.settings, self.reporter, self.cancel)["progress_hooks"][0]
        hook({"status": "downloading", "downloaded_bytes": 1, "info_dict": {}})
        self.cancel.set()
        with self.assertRaises(youtube.Cancelled):
            hook({"status": "downloading", "downloaded_bytes": 2, "info_dict": {}})
        self.assertEqual(self.reporter.calls[0][1][0], "audio")


if __name__ == "__main__":
    unittest.main()

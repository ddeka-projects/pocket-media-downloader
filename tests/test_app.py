"""The numbered menus, driven with scripted answers and an offline yt-dlp stand-in."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest import mock

from pocket_media_downloader.app import RESTART_EXIT_CODE, App
from pocket_media_downloader.config import LIBRARY_KEY, ConfigError, load_settings
from pocket_media_downloader.library import COMPLETED, FAILED, PENDING, Library

from helpers import FakeYoutubeDL, ScriptedConsole, all_tools_ok, ffmpeg_missing

LINK = "https://youtu.be/jNQXAC9IVRw?si=shared"


class AppTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.env = self.root / ".env"
        self.archive = self.root / "Archive"
        FakeYoutubeDL.reset()

    def settings(self):
        return load_settings(self.env, environ={}, inputs=self.root / "inputs")

    def run_app(self, answers, *, configured=True, tool_checker=all_tools_ok):
        if configured and not self.env.exists():
            self.env.write_text(f'{LIBRARY_KEY}="{self.archive}"\n', encoding="utf-8")
            self.archive.mkdir()
        console = ScriptedConsole(answers)
        app = App(
            console,
            env_path=self.env,
            settings_loader=self.settings,
            tool_checker=tool_checker,
            ydl_class=FakeYoutubeDL,
        )
        code = app.run()
        self.assertEqual(console.answers, [], "not every scripted answer was used")
        return code, console.text

    def library(self):
        library = Library(self.settings().database_path)
        self.addCleanup(library.close)
        return library

    def test_first_run_asks_for_the_downloads_folder(self):
        code, text = self.run_app(["Archive", f'"{self.archive}"', "0"], configured=False)
        self.assertEqual(code, 0)
        self.assertIn("not a full path", text)
        self.assertIn(f"Downloads go to {self.archive}", text)
        self.assertEqual(self.settings().library, self.archive)
        self.assertTrue(self.settings().database_path.is_file())

    def test_a_missing_downloads_folder_is_not_recreated(self):
        self.env.write_text(f'{LIBRARY_KEY}="{self.archive}"\n', encoding="utf-8")
        with self.assertRaises(ConfigError) as caught:
            self.run_app([])
        self.assertIn("was not found", str(caught.exception))
        self.assertFalse(self.archive.exists())

    def test_unexpected_errors_are_recorded_as_failures(self):
        with mock.patch.object(
            FakeYoutubeDL, "process_ie_result", side_effect=OSError("disk full")
        ):
            _, text = self.run_app(["1", LINK, "", "0"])
        self.assertIn("unexpected error", text)
        self.assertIn("OSError: disk full", text)
        entry = self.library().get(1)
        self.assertEqual(entry.last_status, FAILED)
        self.assertEqual(
            self.library().events(1)[-1].detail, {"error": "Unexpected OSError: disk full"}
        )

    def test_download_a_link_then_skip_it_when_pasted_again(self):
        answers = ["1", LINK, "https://www.youtube.com/watch?v=jNQXAC9IVRw", "", "0"]
        code, text = self.run_app(answers)
        self.assertEqual(code, 0)
        self.assertEqual([call[0] for call in FakeYoutubeDL.calls], ["extract", "download"])
        self.assertIn("Saved:", text)
        self.assertIn("Already downloaded as entry #1", text)
        self.assertIn("Library: 1 entry (1 completed)", text)
        entry = self.library().find("youtube", "jNQXAC9IVRw")
        self.assertEqual(entry.last_status, COMPLETED)
        self.assertEqual(entry.url, "https://www.youtube.com/watch?v=jNQXAC9IVRw")
        events = self.library().events(entry.id)
        self.assertEqual([event.event for event in events], ["added", COMPLETED])
        self.assertEqual(events[0].detail, {"pasted": LINK})

    def test_redownloads_when_the_file_went_missing(self):
        self.run_app(["1", LINK, "", "0"])
        media = self.archive / self.library().get(1).detail["media_files"][0]
        media.unlink()
        _, text = self.run_app(["1", LINK, "", "0"])
        self.assertIn("the file is missing", text)
        self.assertEqual(len([call for call in FakeYoutubeDL.calls if call[0] == "download"]), 2)
        self.assertTrue(media.is_file())

    def test_bad_links_and_menu_choices_are_explained(self):
        answers = ["9", "1", "not a link", "https://www.youtube.com/playlist?list=PLx", "", "0"]
        _, text = self.run_app(answers)
        self.assertIn("Please type 1, 2, 3, 4 or 0.", text)
        self.assertIn("doesn't look like a YouTube link", text)
        self.assertIn("playlist or channel link", text)
        self.assertEqual(FakeYoutubeDL.calls, [])

    def test_missing_tools_block_downloads_with_instructions(self):
        _, text = self.run_app(["1", "", "0"], tool_checker=ffmpeg_missing)
        self.assertIn("Downloads can't start", text)
        self.assertIn("winget install Gyan.FFmpeg", text)
        self.assertEqual(FakeYoutubeDL.calls, [])

    def test_deleted_entries_are_skipped(self):
        self.run_app(["0"])
        library = self.library()
        entry = library.add("youtube", "jNQXAC9IVRw", "https://www.youtube.com/watch?v=jNQXAC9IVRw")
        library.delete(entry.id)
        _, text = self.run_app(["1", LINK, "", "0"])
        self.assertIn("which you deleted", text)
        self.assertEqual(FakeYoutubeDL.calls, [])

    def test_failures_are_recorded_and_can_be_retried_from_the_library(self):
        FakeYoutubeDL.download_error = "HTTP Error 403: Forbidden"
        _, text = self.run_app(["1", LINK, "", "0"])
        self.assertIn("Could not download: HTTP Error 403", text)
        self.assertEqual(self.library().get(1).last_status, FAILED)

        FakeYoutubeDL.download_error = None
        # Browse -> open #1 -> 1 "Retry the download" -> back -> back -> exit
        _, text = self.run_app(["2", "1", "1", "0", "0", "0"])
        self.assertIn("1  Retry the download", text)
        entry = self.library().get(1)
        self.assertEqual(entry.last_status, COMPLETED)
        self.assertEqual(
            [event.event for event in self.library().events(1)], ["added", FAILED, COMPLETED]
        )
        self.assertIn("HTTP Error 403", self.library().events(1)[1].detail["error"])

    def test_cancelling_a_download_keeps_the_entry_pending(self):
        FakeYoutubeDL.interrupt = True
        _, text = self.run_app(["1", LINK, "", "0"])
        self.assertIn("Download cancelled", text)
        self.assertEqual(self.library().get(1).last_status, PENDING)
        self.assertEqual(
            [event.event for event in self.library().events(1)], ["added", "interrupted"]
        )

    def test_browse_delete_filter_and_restore(self):
        self.run_app(["1", LINK, "", "0"])
        answers = [
            "2",  # browse
            "1",  # open entry #1
            "2",  # Delete this entry (1 is "Show the file in its folder")
            "1",  # confirm
            "0",  # back to the list
            "f",
            "6",  # show deleted entries
            "#1",
            "2",  # Restore this entry
            "3",  # Show raw detail JSON
            "",  # press Enter
            "0",
            "f",
            "1",  # back to all entries
            "s",
            "zoo",
            "c",
            "0",
            "0",
        ]
        _, text = self.run_app(answers)
        self.assertIn("Me at the zoo", text)
        self.assertIn("Deleted #1.", text)
        self.assertIn("Library - Deleted - 1 found", text)
        self.assertIn("Restored #1.", text)
        self.assertIn('"title": "Me at the zoo"', text)
        self.assertIn('titles containing "zoo" - 1 found', text)
        self.assertIn("Library: 1 entry (1 completed)", text)
        events = [event.event for event in self.library().events(1)]
        self.assertEqual(events, ["added", COMPLETED, "deleted", "restored"])
        self.assertIsNone(self.library().get(1).deleted_at)

    def test_check_setup_lists_problems_and_paths(self):
        _, text = self.run_app(["3", "", "0"], tool_checker=ffmpeg_missing)
        self.assertIn("[!!] ffmpeg: not found", text)
        self.assertIn(f"Downloads folder:  {self.archive}", text)

    def test_update_restarts_only_when_the_version_changed(self):
        with (
            mock.patch("pocket_media_downloader.tools.update_yt_dlp", return_value=0),
            mock.patch("pocket_media_downloader.tools.package_version", return_value="2026.12.12"),
            mock.patch(
                "pocket_media_downloader.tools.installed_yt_dlp_version", return_value="2026.12.12"
            ),
        ):
            code, text = self.run_app(["4", "", "0"])
        self.assertEqual(code, 0)
        self.assertIn("up to date", text)
        with (
            mock.patch("pocket_media_downloader.tools.update_yt_dlp", return_value=0),
            mock.patch("pocket_media_downloader.tools.package_version", return_value="2026.12.12"),
            mock.patch(
                "pocket_media_downloader.tools.installed_yt_dlp_version", return_value="2027.01.05"
            ),
        ):
            code, text = self.run_app(["4"])
        self.assertEqual(code, RESTART_EXIT_CODE)
        self.assertIn("2026.12.12 -> 2027.01.05", text)


if __name__ == "__main__":
    unittest.main()

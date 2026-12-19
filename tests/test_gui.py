"""The window, driven like a user would, with the offline yt-dlp stand-in."""

from __future__ import annotations

from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock

from pocket_media_downloader.library import COMPLETED, PENDING, Library

from helpers import FakeYoutubeDL, all_tools_ok, ffmpeg_missing, settings_for

try:
    import tkinter as tk

    from pocket_media_downloader import gui
except ImportError:  # Python without Tk
    tk = None

LINK = "https://youtu.be/jNQXAC9IVRw?si=shared"


@unittest.skipIf(tk is None, "tkinter is not available")
class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # One Tk interpreter for the whole class; each test gets its own top-level window.
        try:
            cls.tk = tk.Tk()
        except tk.TclError as error:
            raise unittest.SkipTest(f"no display: {error}")
        cls.tk.withdraw()

    @classmethod
    def tearDownClass(cls):
        cls.tk.destroy()

    def setUp(self):
        self.root = tk.Toplevel(self.tk)
        # Mapped but invisible: on macOS, updating a withdrawn window that holds a Text widget
        # can spin forever inside Tk's idle loop.
        self.root.attributes("-alpha", 0.0)
        self.addCleanup(self._destroy)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.settings = settings_for(Path(temporary.name))
        self.settings.library.mkdir()
        self.library = Library(self.settings.database_path)
        self.addCleanup(self.library.close)
        FakeYoutubeDL.reset()

    def _destroy(self):
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def window(self, tool_checker=all_tools_ok):
        return gui.MainWindow(
            self.root,
            self.settings,
            self.library,
            env_path=self.settings.library / ".env",
            tool_checker=tool_checker,
            ydl_class=FakeYoutubeDL,
        )

    def pump(self, until, timeout=10.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.root.update()
            if until():
                return
            time.sleep(0.01)
        self.fail("the window did not reach the expected state in time")

    def idle(self, window):
        return lambda: window.job is None and not window.waiting

    def rows(self, window):
        return [window.tree.item(item, "values") for item in window.tree.get_children()]

    def test_paste_a_link_and_download_it(self):
        window = self.window()
        window.link_var.set(LINK)
        window.submit()
        self.assertEqual(window.link_var.get(), "")
        self.pump(lambda: self.library.get(1) and self.library.get(1).last_status == COMPLETED)
        self.pump(self.idle(window))
        self.assertIn("Saved:", window.notice.cget("text"))
        self.assertEqual(self.rows(window)[0][1:2], ("completed",))
        self.assertEqual(self.rows(window)[0][3], "Me at the zoo")
        self.assertEqual(window.current_title.cget("text"), "Nothing is downloading.")
        self.assertIn("1 completed", window.count_label.cget("text"))

        window.tree.selection_set("1")
        window._on_select()
        details = window.details.get("1.0", "end")
        self.assertIn("Me at the zoo", details)
        self.assertIn("completed   yt-dlp", details)
        self.assertEqual(str(window.folder_button.cget("state")), "normal")
        self.assertEqual(str(window.download_button.cget("state")), "disabled")

    def test_several_links_at_once_with_feedback_for_each(self):
        window = self.window()
        window.link_var.set(f"{LINK}\nnot-a-link https://www.youtube.com/playlist?list=PLx")
        window.submit()
        notice = window.notice.cget("text")
        self.assertIn("Added #1.", notice)
        self.assertIn("doesn't look like a YouTube link", notice)
        self.assertIn("playlist or channel", notice)
        self.assertEqual(str(window.notice.cget("foreground")), gui.NOTICE_COLOURS[gui.ERROR])
        self.pump(self.idle(window))
        window.link_var.set(LINK)
        window.submit()
        self.assertIn("Already downloaded", window.notice.cget("text"))

    def test_cancel_a_running_download(self):
        FakeYoutubeDL.progress_steps, FakeYoutubeDL.step_delay = 1000, 0.01
        FakeYoutubeDL.started = threading.Event()
        window = self.window()
        window.link_var.set(LINK)
        window.submit()
        self.pump(lambda: FakeYoutubeDL.started.is_set() and window.job is not None)
        self.pump(lambda: "Downloading the video stream" in window.current_status.cget("text"))
        self.assertEqual(self.rows(window)[0][1], "downloading")
        # The lookup's details are saved before the download finishes.
        self.assertEqual(self.rows(window)[0][3], "Me at the zoo")
        self.assertEqual(self.library.get(1).detail["channel"], "jawed")
        window.cancel()
        self.pump(self.idle(window))
        self.assertIn("Cancelled #1", window.notice.cget("text"))
        self.assertEqual(self.library.get(1).last_status, PENDING)
        self.assertEqual(self.library.get(1).title, "Me at the zoo")
        events = [event.event for event in self.library.events(1)]
        self.assertEqual(events, ["added", "interrupted"])

    def test_dark_theme(self):
        window = self.window()
        style = gui.ttk.Style(self.root)
        self.assertEqual(style.theme_use(), "clam")
        self.assertEqual(style.lookup("Treeview", "background"), gui.theme.SURFACE)
        self.assertEqual(style.lookup("TButton", "background"), gui.theme.RAISED)
        self.assertEqual(str(window.details.cget("background")), gui.theme.SURFACE)
        self.assertEqual(str(self.root.cget("background")), gui.theme.BACKGROUND)

    def test_missing_tools_open_setup_instead_of_downloading(self):
        window = self.window(tool_checker=ffmpeg_missing)
        with mock.patch.object(window, "show_setup") as show_setup:
            window.link_var.set(LINK)
            window.submit()
        show_setup.assert_called_once_with(blocked=True)
        self.assertEqual(self.library.counts()["total"], 0)
        self.assertIn("Setup needs attention", window.status_label.cget("text"))

    def test_delete_restore_and_filters(self):
        window = self.window()
        window.link_var.set(LINK)
        window.submit()
        self.pump(self.idle(window))
        window.tree.selection_set("1")
        window._on_select()
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True):
            window.toggle_deleted()
        self.assertEqual(self.rows(window), [])
        self.assertIn("Deleted #1", window.notice.cget("text"))

        window.filter_var.set("Deleted")
        window.refresh_library()
        self.assertEqual(len(self.rows(window)), 1)
        window.tree.selection_set("1")
        window._on_select()
        self.assertEqual(window.delete_button.cget("text"), "Restore")
        window.toggle_deleted()
        self.assertIsNone(self.library.get(1).deleted_at)

        window.filter_var.set("All")
        window.search_var.set("zoo")
        window.refresh_library()
        self.assertEqual(len(self.rows(window)), 1)
        window.search_var.set("nothing like this")
        window.refresh_library()
        self.assertEqual(self.rows(window), [])

    def test_raw_record_window(self):
        window = self.window()
        window.link_var.set(LINK)
        window.submit()
        self.pump(self.idle(window))
        window.tree.selection_set("1")
        window._on_select()
        window.show_raw()
        popups = [child for child in self.root.winfo_children() if isinstance(child, tk.Toplevel)]
        self.assertEqual(len(popups), 1)
        texts = [
            w for w in popups[0].winfo_children()[0].winfo_children() if isinstance(w, tk.Text)
        ]
        content = texts[0].get("1.0", "end")
        self.assertIn('"identifier": "jNQXAC9IVRw"', content)
        self.assertIn('"event": "completed"', content)

    def test_quitting_during_a_download_asks_first(self):
        FakeYoutubeDL.progress_steps, FakeYoutubeDL.step_delay = 1000, 0.01
        window = self.window()
        window.link_var.set(LINK)
        window.submit()
        self.pump(lambda: window.job is not None)
        with mock.patch.object(gui.messagebox, "askyesno", return_value=False):
            window.close()
        self.assertTrue(self.root.winfo_exists())
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True):
            window.close()
        self.assertEqual(
            [event.event for event in self.library.events(1)], ["added", "interrupted"]
        )


if __name__ == "__main__":
    unittest.main()

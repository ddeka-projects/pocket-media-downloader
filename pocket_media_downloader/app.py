"""The window: one screen at a time, with a status bar below. The screens are in screens.py."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import traceback
from typing import Any, Callable

from . import screens, theme, tools, youtube
from .library import Library, Video
from .theme import px

NAME = "Pocket Media Downloader"
ROOT = Path(__file__).resolve().parents[1]


class App:
    def __init__(self, root: tk.Tk, folder: Path = ROOT):
        self.root = root
        self.library = Library(folder)
        self.library.empty_staging()  # whatever a crash or a forced quit left behind
        self.session: dict[str, youtube.Attempt] = {}  # by video ID, oldest first
        self.current: youtube.Attempt | None = None  # the running download
        self.version = tools.yt_dlp_version()
        self.missing: list[str] = []
        self.setup = ""
        self.update = ""  # what the status bar says about an update; downloads wait meanwhile
        self.updated = False

        root.title(NAME)
        root.geometry(f"{px(1000)}x{px(660)}")
        root.minsize(px(820), px(560))
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = self.crashed
        self.status = tk.Frame(root, bg=theme.SURFACE, padx=px(14), pady=px(5))
        self.status.pack(side="bottom", fill="x")
        self.page = tk.Frame(root, bg=theme.BACKGROUND, padx=px(20), pady=px(18))
        self.page.pack(fill="both", expand=True)
        self.check_setup()
        self.show(screens.sources)

    def show(self, screen: Callable[..., None], *args: Any) -> None:
        for widget in self.page.winfo_children():
            widget.destroy()
        screen(self, self.page, *args)
        self.show_status()

    # Setup and updates

    def check_setup(self) -> None:
        self.missing = tools.missing()
        names = " and ".join(self.missing)
        self.setup = (
            f"{names} not found. Downloads can't start until that is fixed."
            if names
            else f"Setup OK: ffmpeg, {tools.js_runtime()}"
        )

    def blocker(self) -> str:
        """Why a download can't start right now, or an empty string."""
        if self.update:
            return self.update
        self.check_setup()
        return self.setup if self.missing else ""

    def show_status(self) -> None:
        for widget in self.status.winfo_children():
            widget.destroy()
        text, color = self.setup, theme.GREEN
        action, command = "Update yt-dlp", self.update_yt_dlp
        if self.update:
            text, color = self.update, theme.TEXT
            action, command = "Restart now", self.restart
        elif self.missing:
            color = theme.RED
            fix = lambda: self.show_text("How to fix", tools.how_to_fix(self.missing))  # noqa: E731
            ttk.Button(self.status, text="How to fix", command=fix).pack(side="right")
        waiting = self.current or (self.update and not self.updated)
        ttk.Button(
            self.status, text=action, command=command, state="disabled" if waiting else "normal"
        ).pack(side="right", padx=px(8))
        theme.label(self.status, f"yt-dlp {self.version}", "small", theme.MUTED).pack(side="left")
        theme.label(self.status, text, "small", color).pack(side="left", padx=px(14))

    def update_yt_dlp(self) -> None:
        output: list[str] = []

        def done() -> None:
            self.update = ""
            newest = tools.yt_dlp_version()
            if output[0]:
                self.show_text("yt-dlp could not be updated", output[0])
            elif newest != self.version:
                # The old version is still loaded, so nothing may download until a restart.
                self.updated = True
                self.update = f"yt-dlp was updated to {newest}. Restart the app to use it."
            else:
                self.setup = "yt-dlp is already the newest version."
            self.show_status()

        self.update = "Updating yt-dlp..."
        self.show_status()
        self.in_background(lambda: output.append(tools.update_yt_dlp()), done)

    def restart(self) -> None:
        subprocess.Popen([sys.executable, "-m", __package__], cwd=ROOT)
        self.root.destroy()

    # Downloads

    def start_download(self, video_id: str) -> None:
        """Download a video that isn't green, or download a green one again."""
        if problem := self.blocker():
            self.show(screens.download, problem)
            return
        self.library.add(video_id)
        video = self.library.find(video_id)
        self.current = youtube.Attempt(video_id, video.name)
        self.remember(self.current)

        def done() -> None:
            self.current = None
            self.show(screens.download)

        self.show(screens.download)
        attempt = self.current
        self.in_background(lambda: youtube.fetch(self.library, attempt), done)

    def remember(self, attempt: youtube.Attempt) -> None:
        """Only the latest attempt at each video is kept, and only until YouTube is reopened."""
        self.session.pop(attempt.video_id, None)
        self.session[attempt.video_id] = attempt

    def in_background(self, work: Callable[[], object], done: Callable[[], None]) -> None:
        """Run work on its own thread, then done on the window's thread."""
        thread = threading.Thread(target=work, daemon=True)
        thread.start()

        def wait() -> None:
            if thread.is_alive():
                self.root.after(100, wait)
            else:
                done()

        wait()

    # Files and windows

    def show_in_folder(self, video: Video) -> None:
        file = self.library.downloads / video.path
        if file.is_file():
            reveal(file)
        else:
            messagebox.showinfo(NAME, f"The file is no longer at:\n\n{file}", parent=self.root)

    def show_text(self, title: str, text: str) -> None:
        window = tk.Toplevel(self.root, bg=theme.BACKGROUND, padx=px(14), pady=px(14))
        window.title(title)
        window.geometry(f"{px(640)}x{px(340)}")
        window.transient(self.root)
        ttk.Button(window, text="Close", command=window.destroy).pack(side="bottom", anchor="e")
        theme.text_box(window, text).pack(fill="both", expand=True, pady=(0, px(12)))
        theme.dark_title_bar(window)

    def crashed(self, kind: type, error: BaseException, trace: Any) -> None:
        """There is no console and no log, so an unexpected error is shown in full."""
        self.show_text(
            "Something went wrong", "".join(traceback.format_exception(kind, error, trace))
        )

    def close(self) -> None:
        updating = self.update and not self.updated
        if self.current or updating:
            busy = "yt-dlp is still being updated" if updating else "A download is still running"
            if not messagebox.askyesno(NAME, f"{busy}. Quit anyway?", parent=self.root):
                return
        if self.current:  # it may have finished while the question was open
            self.current.cancel.set()
        self.root.destroy()


def reveal(path: Path) -> None:
    """Open File Explorer (or Finder) at a folder, or at a file's folder with the file selected."""
    if sys.platform == "win32":
        if path.is_file():
            subprocess.Popen(f'explorer /select,"{path}"')
        else:
            os.startfile(path)
    else:
        subprocess.Popen(["open", "-R", path] if path.is_file() else ["open", path])


def run() -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # or Windows draws the window blurry
    root = tk.Tk()
    root.withdraw()
    try:
        theme.apply(root)
        App(root)
    except Exception:
        messagebox.showerror(f"{NAME} could not start", traceback.format_exc(), parent=root)
        return
    root.deiconify()
    theme.dark_title_bar(root)
    root.mainloop()

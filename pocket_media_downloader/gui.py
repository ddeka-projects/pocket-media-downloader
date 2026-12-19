"""The app window: paste links at the top, watch the current download, browse the library below.

Downloads run one at a time on a background thread. That thread only talks to yt-dlp and
posts messages to a queue; everything that touches the window or the database happens on the
window's own thread.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import tkinter.font as tkfont
import traceback
from typing import Any, Callable

from . import theme, tools, youtube
from .config import ENV_PATH, ROOT, ConfigError, Settings, load_settings, save_library
from .logging_setup import LOG_FILE
from .library import COMPLETED, FAILED, PENDING, STATUSES, UNAVAILABLE, Entry, Library
from .presentation import (
    detail_lines,
    duration_text,
    event_text,
    file_is_present,
    local_time,
    media_files,
    open_link,
    progress_text,
    reveal,
    shorten,
)
from .service import ERROR, INFO, SUCCESS, WARNING, Notice, Service

log = logging.getLogger(__name__)

APP_NAME = "Pocket Media Downloader"
FILTERS: dict[str, tuple[str | None, bool]] = {
    "All": (None, False),
    "Completed": (COMPLETED, False),
    "Failed": (FAILED, False),
    "Pending": (PENDING, False),
    "Unavailable": (UNAVAILABLE, False),
    "Deleted": (None, True),
}
STATUS_COLOURS = {
    COMPLETED: theme.GREEN,
    FAILED: theme.RED,
    PENDING: theme.BLUE,
    UNAVAILABLE: theme.GREY,
    "queued": theme.BLUE,
    "downloading": theme.PURPLE,
}
NOTICE_COLOURS = {INFO: theme.MUTED, SUCCESS: theme.GREEN, WARNING: theme.YELLOW, ERROR: theme.RED}
LIST_LIMIT = 5000
POLL_MS = 100


class ThreadReporter:
    """Forwards a download's progress from its thread to the window's message queue."""

    def __init__(self, post: Callable[[str, Any], None]):
        self.post = post

    def found(self, detail: dict[str, Any]) -> None:
        self.post("found", detail)

    def progress(self, stream, done, total, speed, eta) -> None:
        self.post("progress", (stream, done, total, speed, eta))

    def stage(self, text: str) -> None:
        self.post("stage", text)


@dataclass
class Job:
    media_id: int
    cancel: threading.Event


class MainWindow:
    def __init__(
        self,
        root: tk.Tk,
        settings: Settings,
        library: Library,
        *,
        env_path: Path = ENV_PATH,
        tool_checker: Callable[[Settings], list[tools.Check]] = tools.check_all,
        ydl_class: Callable[..., Any] | None = None,
    ):
        self.root = root
        self.settings = settings
        self.library = library
        self.service = Service(settings, library)
        self.env_path = env_path
        self.tool_checker = tool_checker
        self.ydl_class = ydl_class
        self.messages: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.waiting: deque[int] = deque()
        self.job: Job | None = None
        self.checks: list[tools.Check] | None = None
        self.selected_id: int | None = None
        self._search_after: str | None = None
        self._build()
        self.refresh_library()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(POLL_MS, self._poll)

    # Layout

    def px(self, value: float) -> int:
        """Scale a size given for a 96-DPI screen to this screen."""
        return int(value * self.root.winfo_fpixels("1i") / 96)

    def _build(self) -> None:
        root = self.root
        root.title(APP_NAME)
        root.geometry(f"{self.px(1120)}x{self.px(720)}")
        root.minsize(self.px(820), self.px(540))
        theme.apply(root, self.px)
        self.bold = tkfont.nametofont("TkDefaultFont").copy()
        self.bold.configure(weight="bold", size=self.bold.cget("size") + 1)

        outer = ttk.Frame(root, padding=self.px(12))
        outer.pack(fill="both", expand=True)

        bar = ttk.Frame(outer)
        bar.pack(fill="x")
        ttk.Label(bar, text="YouTube link:").pack(side="left")
        self.link_var = tk.StringVar()
        self.link_entry = ttk.Entry(bar, textvariable=self.link_var)
        self.link_entry.pack(side="left", fill="x", expand=True, padx=self.px(8))
        self.link_entry.bind("<Return>", lambda event: self.submit())
        ttk.Button(bar, text="Download", command=self.submit).pack(side="left")
        self.notice = ttk.Label(outer, wraplength=self.px(1000), justify="left")
        self.notice.pack(fill="x", pady=(self.px(6), self.px(8)))
        self.show_notice(Notice("Paste a YouTube video link and press Enter or Download."))

        current = ttk.LabelFrame(outer, text="Current download", padding=self.px(10))
        current.pack(fill="x")
        current.columnconfigure(0, weight=1)
        self.current_title = ttk.Label(current, font=self.bold)
        self.current_title.grid(row=0, column=0, columnspan=2, sticky="w")
        self.current_info = ttk.Label(current)
        self.current_info.grid(row=1, column=0, columnspan=2, sticky="w", pady=(self.px(2), 0))
        self.progress = ttk.Progressbar(current, mode="determinate", maximum=100)
        self.progress.grid(row=2, column=0, sticky="ew", pady=self.px(6))
        self.cancel_button = ttk.Button(current, text="Cancel", command=self.cancel)
        self.cancel_button.grid(row=2, column=1, padx=(self.px(8), 0))
        self.current_status = ttk.Label(current)
        self.current_status.grid(row=3, column=0, columnspan=2, sticky="w")
        self._show_idle()

        library = ttk.LabelFrame(outer, text="Library", padding=self.px(10))
        library.pack(fill="both", expand=True, pady=(self.px(10), 0))
        controls = ttk.Frame(library)
        controls.pack(fill="x")
        ttk.Label(controls, text="Show:").pack(side="left")
        self.filter_var = tk.StringVar(value="All")
        filters = ttk.Combobox(
            controls, textvariable=self.filter_var, values=list(FILTERS), state="readonly", width=12
        )
        filters.pack(side="left", padx=(self.px(6), self.px(16)))
        filters.bind("<<ComboboxSelected>>", lambda event: self.refresh_library())
        ttk.Label(controls, text="Search titles:").pack(side="left")
        self.search_var = tk.StringVar()
        ttk.Entry(controls, textvariable=self.search_var, width=30).pack(
            side="left", padx=self.px(6)
        )
        self.search_var.trace_add("write", lambda *args: self._search_soon())
        self.count_label = ttk.Label(controls)
        self.count_label.pack(side="right")

        panes = ttk.PanedWindow(library, orient="horizontal")
        panes.pack(fill="both", expand=True, pady=(self.px(8), 0))
        table = ttk.Frame(panes)
        columns = {
            "id": ("#", 60, "e"),
            "status": ("Status", 100, "w"),
            "added": ("Added", 130, "w"),
            "title": ("Title", 330, "w"),
            "channel": ("Channel", 150, "w"),
        }
        self.tree = ttk.Treeview(table, columns=list(columns), show="headings", selectmode="browse")
        for key, (heading, width, anchor) in columns.items():
            self.tree.heading(key, text=heading, anchor=anchor)
            self.tree.column(key, width=self.px(width), anchor=anchor, stretch=key == "title")
        for status, colour in STATUS_COLOURS.items():
            self.tree.tag_configure(status, foreground=colour)
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", lambda event: self.show_file())
        panes.add(table, weight=3)

        details = ttk.Frame(panes, padding=(self.px(10), 0, 0, 0))
        buttons = ttk.Frame(details)
        buttons.pack(side="bottom", fill="x", pady=(self.px(8), 0))
        self.folder_button = ttk.Button(buttons, text="Show in folder", command=self.show_file)
        self.link_button = ttk.Button(buttons, text="Open link", command=self.open_entry_link)
        self.download_button = ttk.Button(buttons, text="Retry", command=self.download_selected)
        self.delete_button = ttk.Button(buttons, text="Delete", command=self.toggle_deleted)
        self.raw_button = ttk.Button(buttons, text="Raw record", command=self.show_raw)
        for button in (
            self.folder_button,
            self.link_button,
            self.download_button,
            self.delete_button,
            self.raw_button,
        ):
            button.pack(side="left", padx=(0, self.px(6)))
        self.details = tk.Text(
            details,
            wrap="word",
            relief="flat",
            padx=self.px(8),
            pady=self.px(6),
            font="TkDefaultFont",
            state="disabled",
            width=40,
        )
        theme.style_text(self.details)
        self.details.tag_configure("title", font=self.bold, spacing3=self.px(4))
        self.details.tag_configure(
            "heading", font=self.bold, foreground=theme.MUTED, spacing1=self.px(8)
        )
        details_scroll = ttk.Scrollbar(details, orient="vertical", command=self.details.yview)
        self.details.configure(yscrollcommand=details_scroll.set)
        self.details.pack(side="left", fill="both", expand=True)
        details_scroll.pack(side="right", fill="y")
        panes.add(details, weight=2)

        status = ttk.Frame(outer)
        status.pack(fill="x", pady=(self.px(10), 0))
        self.status_label = ttk.Label(status)
        self.status_label.pack(side="left")
        self.update_button = ttk.Button(status, text="Update yt-dlp", command=self.update_yt_dlp)
        self.update_button.pack(side="right")
        ttk.Button(status, text="Check setup", command=lambda: self.show_setup()).pack(
            side="right", padx=self.px(6)
        )
        ttk.Button(
            status, text="Open downloads folder", command=lambda: reveal(self.settings.library)
        ).pack(side="right")

    # Messages and current download panel

    def show_notice(self, notice: Notice) -> None:
        self.notice.configure(text=notice.text, foreground=NOTICE_COLOURS[notice.level])

    def _show_idle(self) -> None:
        waiting = len(self.waiting)
        self.current_title.configure(text="Nothing is downloading.")
        self.current_info.configure(text="Paste links above; they are downloaded one at a time.")
        self.current_status.configure(text="")
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.cancel_button.configure(state="disabled")
        if waiting:
            self.current_status.configure(text=f"{waiting} waiting")

    def _waiting_text(self) -> str:
        return f"   ({len(self.waiting)} more waiting)" if self.waiting else ""

    def _set_status_line(self, text: str) -> None:
        self.current_status.configure(text=text + self._waiting_text())

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self.messages.get_nowait()
                self._handle(kind, payload)
        except queue.Empty:
            pass
        if self.job is None and self.waiting:
            self._start_next()
        self.root.after(POLL_MS, self._poll)

    def _handle(self, kind: str, payload: Any) -> None:
        if kind == "updated":
            self._updated(*payload)
            return
        if self.job is None:
            return
        if kind == "found":
            detail = payload
            self.current_title.configure(text=detail.get("title", "-"))
            parts = [
                detail.get("channel"),
                duration_text(detail.get("duration")),
                f"uploaded {detail['upload_date']}" if detail.get("upload_date") else None,
                youtube.quality_text(detail),
            ]
            self.current_info.configure(text="   |   ".join(str(part) for part in parts if part))
            self.service.looked_up(self.job.media_id, detail)
            self.refresh_library()  # the entry's row now shows its title
        elif kind == "progress":
            stream, done, total, speed, eta = payload
            if total:
                self.progress.stop()
                self.progress.configure(mode="determinate", value=100 * (done or 0) / total)
            elif str(self.progress.cget("mode")) != "indeterminate":
                self.progress.configure(mode="indeterminate")
                self.progress.start(15)
            self._set_status_line(
                f"Downloading the {stream} stream: {progress_text(done, total, speed, eta)}"
            )
        elif kind == "stage":
            if payload.startswith("Joining") or payload.startswith("Looking"):
                self.progress.configure(mode="indeterminate")
                self.progress.start(15)
            self._set_status_line(payload)
        elif kind in ("done", "cancelled", "crashed"):
            self._finish(kind, payload)

    # Downloads

    def run_checks(self) -> list[tools.Check]:
        self.checks = self.tool_checker(self.settings)
        problems = tools.blocking(self.checks)
        version = tools.package_version("yt-dlp") or "not installed"
        state = "Setup needs attention: click Check setup." if problems else "Setup OK."
        self.status_label.configure(
            text=f"Downloads folder: {self.settings.library}    |    yt-dlp {version}    |    {state}",
            foreground=NOTICE_COLOURS[ERROR] if problems else theme.MUTED,
        )
        return self.checks

    def _tools_ready(self) -> bool:
        if tools.blocking(self.checks if self.checks is not None else self.run_checks()):
            self.show_setup(blocked=True)
            return False
        return True

    def _queued(self, media_id: int) -> bool:
        return media_id in self.waiting or (self.job is not None and self.job.media_id == media_id)

    def submit(self) -> None:
        text = self.link_var.get().strip()
        if not text:
            self.show_notice(Notice("Paste a YouTube video link first.", WARNING))
            return
        if not self._tools_ready():
            return
        notices = []
        for part in text.split():  # several links pasted at once are all accepted
            entry, notice = self.service.submit_link(part)
            if entry is not None:
                if self._queued(entry.id):
                    notice = Notice(f"#{entry.id} is already in the queue.")
                else:
                    self.waiting.append(entry.id)
            notices.append(notice)
        self.link_var.set("")
        worst = max(notices, key=lambda notice: [INFO, SUCCESS, WARNING, ERROR].index(notice.level))
        self.show_notice(Notice("\n".join(notice.text for notice in notices), worst.level))
        self.refresh_library()

    def _start_next(self) -> None:
        entry = None
        while self.waiting and entry is None:
            entry = self.service.startable(self.waiting.popleft())
        if entry is None:
            self._show_idle()
            self.refresh_library()
            return
        job = Job(entry.id, threading.Event())
        self.job = job
        reporter = ThreadReporter(lambda kind, payload: self.messages.put((kind, payload)))
        settings, ydl_class = self.settings, self.ydl_class

        def work() -> None:
            try:
                outcome = youtube.download(
                    entry.url, settings, reporter, cancel=job.cancel, ydl_class=ydl_class
                )
            except youtube.Cancelled:
                self.messages.put(("cancelled", None))
            except Exception as error:  # an unexpected yt-dlp or file system problem
                self.messages.put(("crashed", (error, traceback.format_exc())))
            else:
                self.messages.put(("done", outcome))

        self.current_title.configure(text=entry.title)
        self.current_info.configure(text=entry.url)
        self.progress.configure(mode="determinate", value=0)
        self.cancel_button.configure(state="normal")
        self._set_status_line("Starting...")
        self.update_button.configure(state="disabled")
        threading.Thread(target=work, name=f"download-{entry.id}", daemon=True).start()
        self.refresh_library()

    def _finish(self, kind: str, payload: Any) -> None:
        job, self.job = self.job, None
        assert job is not None
        if kind == "done":
            outcome: youtube.Outcome = payload
            self.service.finish(job.media_id, outcome)
            level = {COMPLETED: SUCCESS, UNAVAILABLE: WARNING}.get(outcome.status, ERROR)
            self.show_notice(Notice(outcome.message, level))
        elif kind == "cancelled":
            self.service.interrupted(job.media_id)
            self.show_notice(
                Notice(
                    f"Cancelled #{job.media_id}. Downloading it again continues where it stopped.",
                    WARNING,
                )
            )
        else:
            error, details = payload
            log.error("Download of #%s crashed:\n%s", job.media_id, details)
            self.service.crashed(job.media_id, error)
            self.show_notice(
                Notice(
                    f"#{job.media_id} failed with an unexpected error: {error}. "
                    "Details are in logs/pocket-media-downloader.log.",
                    ERROR,
                )
            )
        self._show_idle()
        if not self.waiting:
            self.update_button.configure(state="normal")
        self.refresh_library()

    def cancel(self) -> None:
        if self.job is not None:
            self.job.cancel.set()
            self.cancel_button.configure(state="disabled")
            self._set_status_line("Cancelling...")

    # Library

    def _search_soon(self) -> None:
        if self._search_after is not None:
            self.root.after_cancel(self._search_after)
        self._search_after = self.root.after(300, self.refresh_library)

    def _shown_status(self, entry: Entry) -> str:
        if self.job is not None and self.job.media_id == entry.id:
            return "downloading"
        return "queued" if entry.id in self.waiting else entry.last_status

    def refresh_library(self) -> None:
        self._search_after = None
        status, deleted = FILTERS[self.filter_var.get()]
        entries, total = self.library.list_entries(
            status=status,
            deleted=deleted,
            search=self.search_var.get().strip() or None,
            limit=LIST_LIMIT,
        )
        self.tree.delete(*self.tree.get_children())
        for entry in entries:
            shown = self._shown_status(entry)
            moment = entry.deleted_at if deleted else entry.created_at
            self.tree.insert(
                "",
                "end",
                iid=str(entry.id),
                values=(
                    entry.id,
                    shown,
                    local_time(moment),
                    entry.title,
                    entry.detail.get("channel", ""),
                ),
                tags=(shown,),
            )
        shown = f"{total} shown" + (f" (newest {LIST_LIMIT})" if total > LIST_LIMIT else "")
        self.count_label.configure(text=f"{shown}    |    {self._library_summary()}")
        if self.selected_id is not None and self.tree.exists(str(self.selected_id)):
            self.tree.selection_set(str(self.selected_id))
        else:
            self.selected_id = None
        self._show_details()

    def _library_summary(self) -> str:
        counts = self.library.counts()
        parts = [f"{counts[status]} {status}" for status in STATUSES if counts[status]]
        text = f"Library: {counts['total']} {'entry' if counts['total'] == 1 else 'entries'}"
        text += f" ({', '.join(parts)})" if parts else ""
        return text + (f", {counts['deleted']} deleted" if counts["deleted"] else "")

    def _on_select(self, event: object = None) -> None:
        selection = self.tree.selection()
        self.selected_id = int(selection[0]) if selection else None
        self._show_details()

    def _selected(self) -> Entry | None:
        return self.library.get(self.selected_id) if self.selected_id is not None else None

    def _show_details(self) -> None:
        entry = self._selected()
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        buttons = (
            self.folder_button,
            self.link_button,
            self.download_button,
            self.delete_button,
            self.raw_button,
        )
        if entry is None:
            self.details.insert("end", "Select an entry to see its details and history.")
            self.details.configure(state="disabled")
            for button in buttons:
                button.configure(state="disabled")
            return
        write = lambda text, tag=None: self.details.insert("end", text + "\n", tag)  # noqa: E731
        write(entry.title, "title")
        write(f"#{entry.id}   {entry.source}   {entry.identifier}")
        write(f"Status: {self._shown_status(entry)}")
        write(f"Link: {entry.url}")
        write(f"Added: {local_time(entry.created_at, seconds=True)}")
        write(f"Updated: {local_time(entry.updated_at, seconds=True)}")
        if entry.is_deleted:
            write(f"Deleted: {local_time(entry.deleted_at, seconds=True)}")
        present = file_is_present(entry, self.settings.library)
        if entry.detail:
            write("Details", "heading")
            for line in detail_lines(entry.detail):
                write(line)
            if media_files(entry, self.settings.library) and not present:
                write("The downloaded file is no longer at this location.")
        write("History", "heading")
        for event in self.library.events(entry.id):
            write(
                f"{local_time(event.at, seconds=True)}   {event.event}   {event_text(event.detail)}"
            )
        self.details.configure(state="disabled")

        busy = self._queued(entry.id)
        label = self.service.download_label(entry)
        self.folder_button.configure(state="normal" if present else "disabled")
        self.link_button.configure(state="normal")
        self.download_button.configure(
            text=label or "Download", state="normal" if label and not busy else "disabled"
        )
        self.delete_button.configure(
            text="Restore" if entry.is_deleted else "Delete",
            state=(
                "disabled" if self.job is not None and self.job.media_id == entry.id else "normal"
            ),
        )
        self.raw_button.configure(state="normal")

    def show_file(self) -> None:
        entry = self._selected()
        if entry is not None and file_is_present(entry, self.settings.library):
            reveal(media_files(entry, self.settings.library)[0])

    def open_entry_link(self) -> None:
        entry = self._selected()
        if entry is not None:
            open_link(entry.url)

    def download_selected(self) -> None:
        entry = self._selected()
        if entry is None or self._queued(entry.id) or not self._tools_ready():
            return
        self.waiting.append(entry.id)
        self.show_notice(Notice(f"Queued #{entry.id}."))
        self.refresh_library()

    def toggle_deleted(self) -> None:
        entry = self._selected()
        if entry is None:
            return
        if not entry.is_deleted:
            if not messagebox.askyesno(
                "Delete entry",
                f"Delete #{entry.id} {shorten(entry.title, 80)}?\n\n"
                "It will be skipped from now on. Downloaded files are not touched, "
                "and you can restore it from the Deleted view.",
                parent=self.root,
            ):
                return
            if entry.id in self.waiting:
                self.waiting.remove(entry.id)
        self.show_notice(self.service.toggle_deleted(entry.id))
        self.refresh_library()

    def show_raw(self) -> None:
        entry = self._selected()
        if entry is None:
            return
        record = {
            key: getattr(entry, key)
            for key in (
                "id",
                "source",
                "identifier",
                "url",
                "last_status",
                "created_at",
                "updated_at",
                "deleted_at",
                "detail",
            )
        }
        record["events"] = [
            {"at": event.at, "event": event.event, "detail": event.detail}
            for event in self.library.events(entry.id)
        ]
        self._text_window(
            f"Raw record #{entry.id}", json.dumps(record, indent=2, ensure_ascii=False)
        )

    # Setup and updates

    def _text_window(
        self, title: str, text: str, refresh: Callable[[], str] | None = None
    ) -> tk.Toplevel:
        """A window of selectable text (so commands can be copied), optionally refreshable."""
        window = tk.Toplevel(self.root, background=theme.BACKGROUND)
        window.title(title)
        window.geometry(f"{self.px(760)}x{self.px(480)}")
        window.transient(self.root)
        frame = ttk.Frame(window, padding=self.px(10))
        frame.pack(fill="both", expand=True)
        row = ttk.Frame(frame)
        row.pack(side="bottom", fill="x", pady=(self.px(8), 0))
        box = tk.Text(frame, wrap="word", padx=self.px(8), pady=self.px(6), font="TkFixedFont")
        theme.style_text(box)

        def show(content: str) -> None:
            box.configure(state="normal")
            box.delete("1.0", "end")
            box.insert("1.0", content)
            box.configure(state="disabled")

        ttk.Button(row, text="Close", command=window.destroy).pack(side="right")
        if refresh is not None:
            ttk.Button(row, text="Check again", command=lambda: show(refresh())).pack(
                side="right", padx=(0, self.px(6))
            )
        scroll = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=scroll.set)
        box.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        show(text)
        theme.dark_title_bar(window)
        return window

    def _setup_text(self, blocked: bool) -> str:
        checks = self.run_checks()
        lines = ["Downloads can't start until the [!!] items are fixed.", ""] if blocked else []
        for check in checks:
            mark = "[ok]" if check.ok else ("[!!]" if check.required else "[--]")
            lines.append(f"{mark} {check.name}: {check.summary}")
            if check.fix:
                lines.append(f"     {check.fix}")
        lines += [
            "",
            f"Downloads folder:  {self.settings.library}",
            f"Database:          {self.settings.database_path}",
            f"Input files:       {self.settings.inputs}",
            f"Settings file:     {self.env_path}",
            f"Log file:          {LOG_FILE}",
        ]
        return "\n".join(lines)

    def show_setup(self, blocked: bool = False) -> None:
        self._text_window(
            "Check setup", self._setup_text(blocked), refresh=lambda: self._setup_text(blocked)
        )

    def update_yt_dlp(self) -> None:
        if self.job is not None or self.waiting:
            self.show_notice(Notice("Wait for the downloads to finish before updating.", WARNING))
            return
        before = tools.package_version("yt-dlp")
        self.update_button.configure(state="disabled")
        self.show_notice(Notice(f"Updating yt-dlp (installed: {before})..."))

        def work() -> None:
            succeeded, output = tools.update_yt_dlp()
            after = tools.installed_yt_dlp_version() if succeeded else None
            self.messages.put(("updated", (before, after, succeeded, output)))

        threading.Thread(target=work, name="update-yt-dlp", daemon=True).start()

    def _updated(self, before: str | None, after: str | None, succeeded: bool, output: str) -> None:
        self.update_button.configure(state="normal")
        if not succeeded:
            self.show_notice(Notice("The yt-dlp update did not finish.", ERROR))
            self._text_window("yt-dlp update failed", output)
            return
        if after == before:
            self.show_notice(Notice(f"yt-dlp is up to date ({after}).", SUCCESS))
            return
        self.show_notice(Notice(f"Updated yt-dlp {before} -> {after}.", SUCCESS))
        if messagebox.askyesno(
            "yt-dlp updated",
            f"Updated yt-dlp {before} -> {after}.\n\nRestart the app now to use it?",
            parent=self.root,
        ):
            self.restart()

    def restart(self) -> None:
        subprocess.Popen([sys.executable, "-m", "pocket_media_downloader"], cwd=str(ROOT))
        self.root.destroy()

    def close(self) -> None:
        if self.job is not None or self.waiting:
            more = f" and {len(self.waiting)} more waiting" if self.waiting else ""
            if not messagebox.askyesno(
                "Quit?",
                f"A download is still in progress{more}. Quit anyway?\n\n"
                "Unfinished downloads stay in the library and continue where they stopped "
                "when you download them again.",
                parent=self.root,
            ):
                return
            if self.job is not None:
                self.job.cancel.set()
                self.service.interrupted(self.job.media_id)
        self.root.destroy()


def _ask_for_folder(root: tk.Tk, title: str) -> Path | None:
    folder = filedialog.askdirectory(parent=root, title=title, mustexist=False)
    if not folder:
        return None
    path = Path(folder)
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_settings(root: tk.Tk, env_path: Path = ENV_PATH) -> Settings | None:
    """Load the settings, asking for the downloads folder when it is missing or unreachable."""
    while True:
        try:
            settings = load_settings(env_path)
        except ConfigError as error:
            messagebox.showerror(APP_NAME, f"{error}\n\nFix it in {env_path}.", parent=root)
            return None
        if settings is None:
            messagebox.showinfo(
                APP_NAME,
                "Welcome! Choose the folder where downloads should be saved.\n\n"
                "The library database is kept inside it. You can create a new folder in the "
                "next window.",
                parent=root,
            )
            path = _ask_for_folder(root, "Choose the downloads folder")
        elif not settings.library.is_dir():
            # Never start a new, empty library just because a drive is disconnected.
            if not messagebox.askyesno(
                APP_NAME,
                f"The downloads folder {settings.library} was not found. "
                "Is its drive connected?\n\nChoose a different folder?",
                parent=root,
            ):
                return None
            path = _ask_for_folder(root, "Choose the downloads folder")
        else:
            return settings
        if path is None:
            return None
        save_library(path, env_path)


def _make_dpi_aware() -> None:
    """Without this, Windows draws the window blurry on high-resolution screens."""
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


def run() -> int:
    _make_dpi_aware()
    root = tk.Tk()
    root.withdraw()

    def report_error(kind: type, error: BaseException, trace: object) -> None:
        log.error("Unexpected error", exc_info=(kind, error, trace))
        messagebox.showerror(
            APP_NAME,
            f"Something went wrong: {error}\n\nDetails are in logs/pocket-media-downloader.log.",
            parent=root,
        )

    root.report_callback_exception = report_error
    try:
        settings = resolve_settings(root)
        library = Library(settings.database_path) if settings is not None else None
    except Exception as error:
        log.exception("Could not start")
        messagebox.showerror(APP_NAME, f"Could not start: {error}", parent=root)
        root.destroy()
        return 1
    if settings is None or library is None:
        root.destroy()
        return 0
    try:
        window = MainWindow(root, settings, library)
        root.deiconify()
        theme.dark_title_bar(root)
        root.after(200, window.run_checks)
        root.mainloop()
    finally:
        library.close()
    return 0

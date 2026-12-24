"""The screens: Sources, YouTube, Download a video, and Library.

A screen is a function that fills the page. App.show(screen) empties the page and calls it.
To add a YouTube feature, write its screen and add a row for it in youtube_home.
"""

from __future__ import annotations

from datetime import datetime
import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING, Callable
import webbrowser

from . import theme
from .theme import BLUE, GREEN, MUTED, RED, TEXT, px
from .youtube import (
    CANCELLED,
    DOWNLOADED,
    DOWNLOADING,
    FAILED,
    SKIPPED,
    Attempt,
    LinkError,
    parse_link,
)

if TYPE_CHECKING:
    from .app import App


def header(app: App, page: tk.Frame, title: str, back: tuple[str, Callable] | None) -> tk.Frame:
    bar = theme.frame(page)
    bar.pack(fill="x", pady=(0, px(16)))
    if back:
        name, screen = back
        ttk.Button(
            bar,
            text=f"\u2039 {name}",
            command=lambda: app.show(screen),
            state="disabled" if app.current else "normal",
        ).pack(side="left", padx=(0, px(14)))
    theme.label(bar, title, "title").pack(side="left")
    return bar


def section(page: tk.Frame, title: str) -> None:
    theme.label(page, title, "small", MUTED).pack(fill="x", pady=(0, px(6)))


def date_text(timestamp: str) -> str:
    """A UTC timestamp as a local date, like 18 Dec 2026."""
    day = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone()
    return f"{day.day} {day:%b %Y}"


# Sources


def sources(app: App, page: tk.Frame) -> None:
    def open_youtube() -> None:
        app.session.clear()  # a fresh session, with no old errors
        app.show(youtube_home)

    header(app, page, "Choose a source", None)
    count = len(app.library.videos())
    tile = theme.card(page, padx=20, pady=18)
    tile.pack(anchor="w")
    theme.label(tile, "\u25b6", "title", BLUE).pack(fill="x")
    theme.label(tile, "YouTube", "title").pack(fill="x", pady=(px(8), px(2)), padx=(0, px(90)))
    theme.label(tile, f"{count} video{'' if count == 1 else 's'}", "small", MUTED).pack(fill="x")
    theme.clickable(tile, open_youtube)


# YouTube


def youtube_home(app: App, page: tk.Frame) -> None:
    def row(title: str, about: str, screen: Callable) -> None:
        card = theme.card(page)
        card.pack(fill="x", pady=(0, px(20)))
        theme.label(card, "\u203a", "title", MUTED).pack(side="right")
        theme.label(card, title, "bold").pack(fill="x")
        theme.label(card, about, "small", MUTED).pack(fill="x")
        theme.clickable(card, lambda: app.show(screen))

    header(app, page, "YouTube", ("Sources", sources))
    section(page, "WHAT YOU CAN DO")
    row("Download a video", "Paste a link to one YouTube video and keep a copy of it", download)
    section(page, "WHAT YOU HAVE")
    row("Library", counts(app), library)


def counts(app: App) -> str:
    videos = app.library.videos()
    green = sum(1 for video in videos if video.downloaded_at)
    red = len(videos) - green
    return f"{green} downloaded" + (f"  \u00b7  {red} not downloaded yet" if red else "")


def download(app: App, page: tk.Frame, problem: str = "") -> None:
    def submit() -> None:
        try:
            video_id = parse_link(link.get())
        except LinkError as error:
            complaint.configure(text=error)
            return
        video = app.library.find(video_id)
        if video and video.downloaded_at:
            app.remember(Attempt(video_id, video.name, SKIPPED))
            app.show(download)
        else:
            app.start_download(video_id)

    header(app, page, "Download a video", ("YouTube", youtube_home))
    busy = app.current is not None
    state = "disabled" if busy else "normal"
    hint = "One at a time: this opens again when the download below ends" if busy else ""
    theme.label(page, hint or "Link to a YouTube video", "small", MUTED).pack(fill="x")
    bar = theme.frame(page)
    bar.pack(fill="x", pady=px(6))
    link = ttk.Entry(bar, state=state)
    link.bind("<Return>", lambda event: submit())
    button = ttk.Button(bar, text="Download", style="Accent.TButton", command=submit, state=state)
    button.pack(side="right", padx=(px(8), 0))
    link.pack(side="left", fill="x", expand=True)
    link.focus_set()
    complaint = theme.label(page, problem, "small", RED, wrap=True)
    complaint.pack(fill="x", pady=(0, px(8)))

    section(page, "THIS SESSION")
    if not app.session:
        empty = theme.card(page, pady=26)
        empty.pack(fill="x")
        text = "Nothing yet. Paste a link to a YouTube video and press Enter."
        theme.label(empty, text, color=MUTED).pack()
        return
    area = theme.scroll_area(page)
    for attempt in reversed(app.session.values()):
        attempt_card(app, area, attempt)


def attempt_card(app: App, area: tk.Frame, attempt: Attempt) -> None:
    video = app.library.find(attempt.video_id)
    name, color, lines = {
        DOWNLOADING: ("DOWNLOADING", BLUE, []),
        DOWNLOADED: ("DOWNLOADED", GREEN, [(attempt.about, MUTED)]),
        SKIPPED: ("ALREADY DOWNLOADED", MUTED, []),
        CANCELLED: ("CANCELLED", MUTED, [("Paste the link again to start over.", MUTED)]),
        FAILED: ("FAILED", RED, [(attempt.error, RED)]),
    }[attempt.state]
    if attempt.state == SKIPPED:
        lines = [
            (f"Downloaded on {date_text(video.downloaded_at)}, so nothing was fetched.", MUTED)
        ]
    if attempt.state == FAILED:
        hint = (
            "Updating yt-dlp fixes most failures. It can't bring back a private or removed video."
        )
        lines.append((hint, MUTED))
    if attempt.state in (FAILED, CANCELLED) and video.path:
        if video.downloaded_at:
            lines.append(("The copy you already have was not touched.", MUTED))
        elif (app.library.backup / video.path).is_file():
            lines.append((f"Your earlier copy is at backup/{video.path}", MUTED))

    card = theme.card(area, pady=10)
    card.pack(fill="x", pady=(0, px(8)), padx=(0, px(8)))
    if attempt.state in (DOWNLOADED, SKIPPED):
        buttons = [("Show in folder", lambda: app.show_in_folder(video), "normal")]
        if attempt.state == SKIPPED:
            again = lambda: app.start_download(video.video_id)  # noqa: E731
            buttons.append(("Download again", again, "disabled" if app.current else "normal"))
        for text, command, state in reversed(buttons):
            ttk.Button(card, text=text, command=command, state=state).pack(
                side="right", padx=(px(8), 0)
            )
    elif attempt.state == DOWNLOADING:
        cancel = ttk.Button(card, text="Cancel", command=attempt.cancel.set)
        cancel.pack(side="right", padx=(px(16), 0))
    theme.label(card, name, "small", color).pack(fill="x")
    title = theme.label(card, attempt.title, "bold", wrap=True)
    title.pack(fill="x")
    for text, line_color in lines:
        theme.label(card, text, "small", line_color, wrap=True).pack(fill="x")
    if attempt.state != DOWNLOADING:
        return

    about = theme.label(card, "", "small", MUTED, wrap=True)
    about.pack(fill="x")
    progress = ttk.Progressbar(card, maximum=100)
    progress.pack(fill="x", pady=px(6))
    status = theme.label(card, "", "small", MUTED)
    status.pack(fill="x")

    def refresh() -> None:
        if not card.winfo_exists():
            return
        title.configure(text=attempt.title)
        about.configure(text=attempt.about)
        progress.configure(value=attempt.percent or 0)
        cancelling = attempt.cancel.is_set()
        status.configure(text="Cancelling..." if cancelling else attempt.progress)
        cancel.configure(state="disabled" if cancelling else "normal")
        card.after(100, refresh)

    refresh()


# Library


def library(app: App, page: tk.Frame) -> None:
    def open_folder() -> None:
        from .app import reveal

        folder = app.library.downloads / "YouTube"
        folder.mkdir(parents=True, exist_ok=True)
        reveal(folder)

    bar = header(app, page, "Library", ("YouTube", youtube_home))
    ttk.Button(bar, text="Open folder", command=open_folder).pack(side="right")
    theme.label(bar, counts(app), "small", MUTED).pack(side="right", padx=px(14))

    videos = {str(video.id): video for video in app.library.videos()}
    if not videos:
        empty = theme.card(page, pady=26)
        empty.pack(fill="x")
        theme.label(empty, "Nothing here yet. Videos you download appear here.", color=MUTED).pack()
        return

    details = theme.card(page, pady=14)
    details.configure(width=px(340))
    details.pack_propagate(False)
    details.pack(side="right", fill="y", padx=(px(14), 0))
    columns = {"title": ("Title", 320), "channel": ("Channel", 130), "done": ("Downloaded", 100)}
    table = ttk.Treeview(page, columns=list(columns), selectmode="browse")
    table.column("#0", width=px(44), stretch=False)
    for key, (heading, width) in columns.items():
        table.heading(key, text=heading, anchor="w")
        table.column(key, width=px(width), stretch=key == "title")
    table.dots = theme.dot(GREEN, True), theme.dot(RED, False)  # Tk needs a reference kept
    for key, video in videos.items():
        done = date_text(video.downloaded_at) if video.downloaded_at else "not yet"
        values = (video.name, video.channel or "", done)
        image = table.dots[0 if video.downloaded_at else 1]
        table.insert("", "end", iid=key, image=image, values=values)
    scroll = ttk.Scrollbar(page, command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    table.pack(side="left", fill="both", expand=True)

    def select(event: object) -> None:
        for widget in details.winfo_children():
            widget.destroy()
        video_details(app, details, videos[table.selection()[0]])

    table.bind("<<TreeviewSelect>>", select)
    first = next(iter(videos))
    table.selection_set(first)
    table.focus(first)
    table.focus_set()


def video_details(app: App, pane: tk.Frame, video) -> None:
    green = bool(video.downloaded_at)
    theme.label(pane, video.name, "bold", wrap=True).pack(fill="x", pady=(0, px(8)))
    grid = theme.frame(pane)
    grid.pack(fill="x")
    grid.columnconfigure(1, weight=1)
    facts = [
        ("Channel", video.channel or "-", TEXT),
        ("Uploaded", video.upload_date or "-", TEXT),
        (
            "Downloaded",
            date_text(video.downloaded_at) if green else "Not downloaded",
            TEXT if green else RED,
        ),
        ("File", f"downloads/{video.path}" if green else "-", MUTED),
    ]
    for row, (name, value, color) in enumerate(facts):
        theme.label(grid, name, "small", MUTED).grid(row=row, column=0, sticky="nw")
        theme.label(grid, value, "small", color, wrap=True).grid(
            row=row, column=1, sticky="ew", padx=(px(10), 0)
        )
    actions = theme.frame(pane)
    actions.pack(side="bottom", fill="x", pady=(px(12), 0))
    actions.columnconfigure((0, 1), weight=1, uniform="actions")
    folder = ttk.Button(actions, text="Show in folder", command=lambda: app.show_in_folder(video))
    folder.configure(state="normal" if green else "disabled")
    folder.grid(row=0, column=0, sticky="ew", padx=(0, px(8)))
    ttk.Button(actions, text="Open on YouTube", command=lambda: webbrowser.open(video.url)).grid(
        row=0, column=1, sticky="ew"
    )
    ttk.Button(
        actions,
        text="Download again" if green else "Download",
        command=lambda: app.start_download(video.video_id),
    ).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(px(8), 0))
    theme.label(pane, "DESCRIPTION", "small", MUTED).pack(fill="x", pady=(px(12), px(4)))
    theme.text_box(pane, video.description or "No description.").pack(fill="both", expand=True)

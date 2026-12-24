"""Everything the app asks of yt-dlp: reading a link, looking a video up, and downloading it."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import threading
import traceback
from typing import Any, Callable

from yt_dlp import YoutubeDL
from yt_dlp.extractor.youtube import YoutubeIE
from yt_dlp.utils import DownloadError

from .library import Library

DOWNLOADING, DOWNLOADED, SKIPPED = "downloading", "downloaded", "skipped"
FAILED, CANCELLED = "failed", "cancelled"

# yt-dlp needs a JavaScript runtime for YouTube. It prefers Deno and falls back to Node.js.
JS_RUNTIMES = ("deno", "node")


class LinkError(ValueError):
    """The text is not a link to a single YouTube video."""


class Cancelled(Exception):
    pass


@dataclass
class Attempt:
    """One try at one video. The download thread updates it and the window draws it."""

    video_id: str
    title: str
    state: str = DOWNLOADING
    about: str = ""
    progress: str = "Looking up the video..."
    percent: float | None = None  # None while there is nothing to measure
    error: str = ""
    cancel: threading.Event = field(default_factory=threading.Event)


def parse_link(text: str) -> str:
    """The video ID in a link, worked out without asking YouTube."""
    link = text.strip().strip("\"'<>")
    if not link:
        raise LinkError("Paste a link to a YouTube video first.")
    if len(link.split()) > 1:
        raise LinkError("Paste one link at a time.")
    if "youtu" not in link.lower():
        raise LinkError("That is not a YouTube link.")
    if "://" not in link:
        link = "https://" + link
    video_id = YoutubeIE.get_temp_id(link)
    if not video_id:
        raise LinkError(
            "That link is not to a single video. Playlists and channels don't work here."
        )
    return video_id


def fetch(library: Library, attempt: Attempt, ydl_class: Callable[..., Any] = YoutubeDL) -> None:
    """Look the video up, then download it. Runs on a background thread and never raises."""
    try:
        _fetch(library, attempt, ydl_class)
        attempt.state = DOWNLOADED
    except Cancelled:
        attempt.state = CANCELLED
    except (DownloadError, OSError) as error:
        attempt.state, attempt.error = FAILED, readable(error)
    except Exception as error:  # a bug: there is no log, so say where it happened
        frame = traceback.extract_tb(error.__traceback__)[-1]
        where = f"{Path(frame.filename).name}, line {frame.lineno}"
        attempt.error = f"Unexpected {type(error).__name__}: {error} ({where})"
        attempt.state = FAILED
    finally:
        library.empty_staging()


def _fetch(library: Library, attempt: Attempt, ydl_class: Callable[..., Any]) -> None:
    with ydl_class(_options(library, attempt)) as ydl:
        url = f"https://www.youtube.com/watch?v={attempt.video_id}"
        info = ydl.extract_info(url, download=False)
        if attempt.cancel.is_set():
            raise Cancelled
        details = _details(info)
        library.begin_download(attempt.video_id, details)
        attempt.title = details["title"] or attempt.title
        uploaded = details["upload_date"] and f"uploaded {details['upload_date']}"
        attempt.about = _join(details["channel"], uploaded, info.get("duration_string"))
        if info.get("live_status") in ("is_live", "is_upcoming", "post_live"):
            raise DownloadError("This is a live or upcoming stream. Try again once it has ended.")
        attempt.progress = "Starting the download..."
        result = ydl.process_ie_result(info, download=True)
    file = Path(result["requested_downloads"][0]["filepath"])
    library.finish_download(attempt.video_id, file)
    size = size_text(file.stat().st_size)
    attempt.about = _join(details["channel"], result.get("resolution"), size, file.suffix)


def _options(library: Library, attempt: Attempt) -> dict[str, Any]:
    def on_progress(update: dict[str, Any]) -> None:
        if attempt.cancel.is_set():
            raise Cancelled
        if update["status"] != "downloading":
            return
        done = update.get("downloaded_bytes") or 0
        total = update.get("total_bytes") or update.get("total_bytes_estimate")
        sound_only = update.get("info_dict", {}).get("vcodec") == "none"
        speed, eta = update.get("speed"), update.get("eta")
        attempt.percent = 100 * done / total if total else None
        attempt.progress = _join(
            "Sound" if sound_only else "Picture",
            f"{100 * done / total:.0f}% of {size_text(total)}" if total else size_text(done),
            speed and f"{size_text(speed)}/s",
            eta is not None and f"{int(eta) // 60}:{int(eta) % 60:02} left",
        )

    def on_joining(update: dict[str, Any]) -> None:
        if update["status"] == "started":
            if attempt.cancel.is_set():
                raise Cancelled
            attempt.percent, attempt.progress = None, "Joining picture and sound..."

    # No format is chosen, so yt-dlp takes the best picture and sound and joins them as they are.
    return {
        "logger": _Silent(),
        "noprogress": True,
        "noplaylist": True,
        "paths": {"home": str(library.downloads), "temp": str(library.staging)},
        "outtmpl": {"default": "YouTube/%(title)s [%(id)s].%(ext)s"},
        "windowsfilenames": True,
        "js_runtimes": {name: {} for name in JS_RUNTIMES},
        "progress_hooks": [on_progress],
        "postprocessor_hooks": [on_joining],
    }


class _Silent:
    """The app has no console. Errors also arrive as exceptions, which the window shows."""

    def debug(self, message: str) -> None:
        pass

    info = warning = error = debug


def _details(info: dict[str, Any]) -> dict[str, str | None]:
    day = info.get("upload_date")  # YYYYMMDD
    return {
        "title": info.get("title"),
        "channel": info.get("channel") or info.get("uploader"),
        "upload_date": f"{day[:4]}-{day[4:6]}-{day[6:]}" if day else None,
        "description": info.get("description"),
    }


def readable(error: Exception) -> str:
    """yt-dlp's own words, without colour codes and the "ERROR: [youtube] <id>:" in front."""
    message = re.sub(r"\x1b\[[0-9;]*m", "", str(error)).strip()
    return re.sub(r"^(ERROR:\s*)?(\[[\w:]+\]\s+[\w-]+:\s*)?", "", message)


def size_text(count: float) -> str:
    for unit in ("B", "KB", "MB"):
        if count < 1024:
            return f"{count:.0f} {unit}" if unit == "B" else f"{count:.1f} {unit}"
        count /= 1024
    return f"{count:.2f} GB"


def _join(*parts: object) -> str:
    return "  \u00b7  ".join(str(part) for part in parts if part)

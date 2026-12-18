"""YouTube single-video downloads through yt-dlp's Python API.

The video is saved exactly as YouTube serves it: the best video and audio streams are joined
by ffmpeg without re-encoding. Metadata (.info.json) and the thumbnail are saved next to it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any, Callable

from .config import Settings
from .console import Console, duration_text
from .library import COMPLETED, FAILED, UNAVAILABLE

SOURCE = "youtube"
OUTPUT_TEMPLATE = "youtube/%(channel,uploader|Unknown channel)s/%(title)s [%(id)s].%(ext)s"
SIDECAR_SUFFIXES = (".info.json", ".webp", ".jpg", ".jpeg", ".png")

# Messages for videos that are gone for good. Anything else is treated as worth retrying.
_UNAVAILABLE = (
    "video unavailable",
    "video is unavailable",
    "private video",
    "this video has been removed",
    "is no longer available",
    "account associated with this video has been terminated",
)
_RETRYABLE = ("try again later", "country", "sign in", "members")
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


class LinkError(ValueError):
    """The text is not a link to a single YouTube video."""


@dataclass(frozen=True)
class VideoLink:
    identifier: str
    url: str


@dataclass
class Outcome:
    status: str
    message: str
    detail: dict[str, Any] = field(default_factory=dict)
    event_detail: dict[str, Any] = field(default_factory=dict)
    path: Path | None = None


def parse_video_link(text: str) -> VideoLink:
    from yt_dlp.extractor.youtube import YoutubeIE, YoutubeTabIE

    candidate = text.strip().strip("\"'<>").strip()
    if "youtu" not in candidate.lower():
        raise LinkError("That doesn't look like a YouTube link. Paste the full link.")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", candidate, re.IGNORECASE):
        candidate = "https://" + candidate
    video_id = YoutubeIE.get_temp_id(candidate)
    if video_id:
        return VideoLink(video_id, f"https://www.youtube.com/watch?v={video_id}")
    if YoutubeTabIE.suitable(candidate):
        raise LinkError(
            "That is a playlist or channel link. Only single videos are supported for now."
        )
    raise LinkError("That doesn't look like a link to a YouTube video.")


def clean_error(error: BaseException) -> str:
    message = _ANSI.sub("", str(error)).strip()
    return message[len("ERROR:") :].strip() if message.startswith("ERROR:") else message


def classify_error(message: str) -> str:
    text = message.lower()
    if any(hint in text for hint in _RETRYABLE):
        return FAILED
    return UNAVAILABLE if any(hint in text for hint in _UNAVAILABLE) else FAILED


def failure_hint(message: str, settings: Settings) -> str:
    text = message.lower()
    if "sign in" in text or "members" in text:
        if settings.youtube_cookies.is_file():
            return "YouTube wants a signed-in account. Your cookies may have expired; see inputs/README.md."
        return "YouTube wants a signed-in account for this video. See inputs/README.md (cookies)."
    return "If YouTube downloads keep failing, choose 'Update yt-dlp' from the main menu."


def upload_date(value: object) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"\d{8}", value):
        return f"{value[:4]}-{value[4:6]}-{value[6:]}"
    return None


def describe(info: dict[str, Any]) -> dict[str, Any]:
    """The part of yt-dlp's metadata kept in the database. The full copy is the .info.json file."""
    detail = {
        "title": info.get("title"),
        "channel": info.get("channel") or info.get("uploader"),
        "channel_id": info.get("channel_id"),
        "channel_handle": info.get("uploader_id"),
        "upload_date": upload_date(info.get("upload_date")),
        "duration": info.get("duration"),
        "format": {
            key: value
            for key, value in {
                "id": info.get("format_id"),
                "resolution": info.get("resolution"),
                "fps": info.get("fps"),
                "dynamic_range": info.get("dynamic_range"),
                "video_codec": info.get("vcodec"),
                "audio_codec": info.get("acodec"),
                "container": info.get("ext"),
            }.items()
            if value not in (None, "none")
        },
    }
    return {key: value for key, value in detail.items() if value not in (None, {})}


def quality_text(detail: dict[str, Any]) -> str:
    form = detail.get("format", {})
    codecs = " + ".join(
        codec.split(".")[0] for codec in (form.get("video_codec"), form.get("audio_codec")) if codec
    )
    parts = [form.get("resolution"), form.get("dynamic_range"), codecs]
    text = ", ".join(str(part) for part in parts if part)
    return f"{text} -> .{form['container']}" if form.get("container") else text or "-"


def relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def sidecars(media: Path) -> list[Path]:
    stem = media.name[: -len(media.suffix)] if media.suffix else media.name
    if not media.parent.is_dir():
        return []
    return sorted(
        path
        for path in media.parent.iterdir()
        if path != media
        and path.name.startswith(stem + ".")
        and path.name.lower().endswith(SIDECAR_SUFFIXES)
    )


def build_params(settings: Settings, console: Console) -> dict[str, Any]:
    def finished_stream(progress: dict[str, Any]) -> None:
        if progress.get("status") == "finished":
            console.say()  # keep yt-dlp's final progress line for each stream

    def postprocessing(update: dict[str, Any]) -> None:
        if update.get("status") == "started" and update.get("postprocessor") == "Merger":
            console.say("Joining video and audio (no re-encoding)...")

    runtime = {"path": settings.js_runtime_path} if settings.js_runtime_path else {}
    params: dict[str, Any] = {
        "quiet": True,  # yt-dlp still shows its progress bar, warnings and errors
        "noplaylist": True,
        "paths": {"home": str(settings.library), "temp": str(settings.staging_dir)},
        "outtmpl": {"default": OUTPUT_TEMPLATE},
        "windowsfilenames": True,
        "writeinfojson": True,
        "writethumbnail": True,
        "js_runtimes": {settings.js_runtime: runtime},
        "progress_hooks": [finished_stream],
        "postprocessor_hooks": [postprocessing],
    }
    if settings.ffmpeg_location:
        params["ffmpeg_location"] = settings.ffmpeg_location
    if settings.youtube_cookies.is_file():
        params["cookiefile"] = str(settings.youtube_cookies)
    return params


def _default_ydl_class() -> Callable[..., Any]:
    from yt_dlp import YoutubeDL

    return YoutubeDL


def download(
    url: str,
    settings: Settings,
    console: Console,
    *,
    ydl_class: Callable[..., Any] | None = None,
) -> Outcome:
    """Fetch the video's details, show them, then download. Ctrl+C propagates to the caller."""
    from yt_dlp.utils import DownloadError
    from yt_dlp.version import __version__ as yt_dlp_version

    event: dict[str, Any] = {"yt-dlp": yt_dlp_version}
    if settings.youtube_cookies.is_file():
        event["cookies"] = True
    detail: dict[str, Any] = {}

    def failed(error: BaseException) -> Outcome:
        message = clean_error(error)
        status = classify_error(message)
        text = f"Could not download: {message}"
        if status == UNAVAILABLE:
            text += "\nThe video seems to be gone from YouTube; it is marked unavailable."
        else:
            text += "\n" + failure_hint(message, settings)
        return Outcome(status, text, detail, {**event, "error": message})

    settings.staging_dir.mkdir(parents=True, exist_ok=True)
    with (ydl_class or _default_ydl_class())(build_params(settings, console)) as ydl:
        console.say("Looking up the video...")
        try:
            info = ydl.extract_info(url, download=False)
        except DownloadError as error:
            return failed(error)
        detail = describe(info)
        console.say(f"  Title:    {detail.get('title', '-')}")
        console.say(f"  Channel:  {detail.get('channel', '-')}")
        console.say(
            f"  Length:   {duration_text(detail.get('duration'))}"
            f"    Uploaded: {detail.get('upload_date', '-')}"
        )
        console.say(f"  Quality:  {quality_text(detail)}")
        live = info.get("live_status")
        if live in ("is_live", "is_upcoming", "post_live"):
            message = "This is a live or upcoming stream. Try again after it has ended."
            return Outcome(FAILED, message, detail, {**event, "error": f"live_status={live}"})
        try:
            result = ydl.process_ie_result(info, download=True)
        except DownloadError as error:
            return failed(error)

    downloads = result.get("requested_downloads") or [{}]
    media_path = downloads[0].get("filepath")
    if not media_path:
        return Outcome(FAILED, "yt-dlp finished without reporting a file.", detail, event)
    media = Path(media_path)
    detail["media_files"] = [relative(media, settings.library)]
    detail["sidecar_files"] = [relative(path, settings.library) for path in sidecars(media)]
    return Outcome(COMPLETED, f"Saved: {media}", detail, event, media)

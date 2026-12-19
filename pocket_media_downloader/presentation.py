"""Turning stored data into text for the window, and opening files, folders and links."""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys
from typing import Any
import webbrowser

from .library import Entry


def shorten(text: str, width: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= width else text[: max(width - 3, 0)] + "..."


def local_time(timestamp: str | None, *, seconds: bool = False) -> str:
    """Show a stored UTC timestamp in the computer's local time."""
    if not timestamp:
        return "-"
    moment = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone()
    return moment.strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")


def duration_text(seconds: object) -> str:
    if not isinstance(seconds, (int, float)) or seconds < 0:
        return "-"
    minutes, second = divmod(int(round(seconds)), 60)
    hours, minute = divmod(minutes, 60)
    return f"{hours}:{minute:02}:{second:02}" if hours else f"{minute}:{second:02}"


def size_text(count: float | None) -> str:
    if count is None:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if count < 1024 or unit == "GB":
            return f"{count:.0f} {unit}" if unit == "B" else f"{count:.1f} {unit}"
        count /= 1024
    return "?"


def progress_text(done: int | None, total: int | None, speed: float | None, eta: int | None) -> str:
    parts = []
    if done is not None and total:
        parts.append(f"{100 * done / total:.0f}% of {size_text(total)}")
    elif done is not None:
        parts.append(f"{size_text(done)} so far")
    if speed:
        parts.append(f"{size_text(speed)}/s")
    if eta is not None:
        parts.append(f"{duration_text(eta)} left")
    return "  |  ".join(parts)


def detail_lines(detail: dict[str, Any]) -> list[str]:
    """Readable rendering of any source's detail. The raw JSON is one click away."""
    lines = []
    for key, value in detail.items():
        label = key.replace("_", " ").capitalize()
        if key == "duration":
            value = duration_text(value)
        if isinstance(value, list):
            lines.append(f"{label}:" + ("" if value else " none"))
            lines += [f"    {item}" for item in value]
        elif isinstance(value, dict):
            lines.append(f"{label}:")
            lines += [f"    {k.replace('_', ' ')}: {v}" for k, v in value.items()]
        else:
            lines.append(f"{label}: {value}")
    return lines


def event_text(detail: dict[str, Any]) -> str:
    """{"yt-dlp": "2026.12.12", "cookies": true, "error": "..."} -> "yt-dlp 2026.12.12, cookies - ..." """
    parts = [
        key if value is True else f"{key} {value}"
        for key, value in detail.items()
        if key != "error"
    ]
    text = ", ".join(parts)
    if "error" in detail:
        text = (text + " - " if text else "") + str(detail["error"])
    return text


def media_files(entry: Entry, library: Path) -> list[Path]:
    files = entry.detail.get("media_files")
    if not isinstance(files, list):
        return []
    return [library / Path(*name.split("/")) for name in files if isinstance(name, str)]


def file_is_present(entry: Entry, library: Path) -> bool:
    files = media_files(entry, library)
    return bool(files) and all(path.is_file() for path in files)


def reveal(path: Path) -> None:
    """Open the folder in the file manager, with the file selected when it exists."""
    if sys.platform == "win32":
        explorer = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe")
        if path.is_file():
            subprocess.Popen(f'"{explorer}" /select,"{path}"')
        else:
            subprocess.Popen([explorer, str(path)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)] if path.is_file() else ["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path if path.is_dir() else path.parent)])


def open_link(url: str) -> None:
    webbrowser.open(url)

"""Test doubles: a scripted console and an offline stand-in for yt-dlp's YoutubeDL."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from yt_dlp.utils import DownloadError

from pocket_media_downloader.config import Settings
from pocket_media_downloader.console import Console
from pocket_media_downloader.tools import Check

INFO = {
    "id": "jNQXAC9IVRw",
    "title": "Me at the zoo",
    "channel": "jawed",
    "channel_id": "UC4QobU6STFB0P71PMvOGN5A",
    "uploader_id": "@jawed",
    "upload_date": "20050424",
    "duration": 19,
    "format_id": "395+251",
    "resolution": "320x240",
    "fps": 15,
    "dynamic_range": "SDR",
    "vcodec": "av01.0.00M.08",
    "acodec": "opus",
    "ext": "webm",
    "live_status": "not_live",
}


class ScriptedConsole(Console):
    """Answers prompts from a list and records everything printed."""

    def __init__(self, answers: list[str]):
        self.answers = list(answers)
        self.lines: list[str] = []
        super().__init__(self._answer, self.lines.append)

    def _answer(self, prompt: str) -> str:
        self.lines.append(prompt)
        if not self.answers:
            raise EOFError("the test ran out of answers")
        return self.answers.pop(0)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


class FakeYoutubeDL:
    """Behaves like YoutubeDL for one video: writes small files where yt-dlp would."""

    calls: list[tuple[str, str]] = []
    extract_error: str | None = None
    download_error: str | None = None
    interrupt = False
    info: dict[str, Any] = INFO

    def __init__(self, params: dict[str, Any]):
        self.params = params

    def __enter__(self) -> FakeYoutubeDL:
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None

    @classmethod
    def reset(cls) -> None:
        cls.calls = []
        cls.extract_error = cls.download_error = None
        cls.interrupt = False
        cls.info = INFO

    def extract_info(self, url: str, download: bool) -> dict[str, Any]:
        type(self).calls.append(("extract", url))
        if self.extract_error:
            raise DownloadError(f"\x1b[0;31mERROR:\x1b[0m {self.extract_error}")
        return dict(self.info)

    def process_ie_result(self, info: dict[str, Any], download: bool) -> dict[str, Any]:
        type(self).calls.append(("download", info["id"]))
        if self.interrupt:
            raise KeyboardInterrupt
        if self.download_error:
            raise DownloadError(f"ERROR: {self.download_error}")
        folder = Path(self.params["paths"]["home"]) / "youtube" / info["channel"]
        folder.mkdir(parents=True, exist_ok=True)
        stem = f"{info['title']} [{info['id']}]"
        media = folder / f"{stem}.{info['ext']}"
        for path in (media, folder / f"{stem}.info.json", folder / f"{stem}.webp"):
            path.write_text("data", encoding="utf-8")
        (folder / "Other video [zzzzzzzzzzz].webm").write_text("unrelated", encoding="utf-8")
        for hook in self.params["postprocessor_hooks"]:
            hook({"status": "started", "postprocessor": "Merger", "info_dict": info})
        return {**info, "requested_downloads": [{"filepath": str(media)}]}


def settings_for(root: Path) -> Settings:
    return Settings(library=root / "Archive", inputs=root / "inputs")


def all_tools_ok(settings: Settings) -> list[Check]:
    return [Check("ffmpeg", True, "test"), Check("JavaScript runtime (deno)", True, "test")]


def ffmpeg_missing(settings: Settings) -> list[Check]:
    return [Check("ffmpeg", False, "not found", "Install it with: winget install Gyan.FFmpeg")]

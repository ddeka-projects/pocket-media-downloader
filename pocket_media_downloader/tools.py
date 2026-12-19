"""Checks for the programs downloads depend on, and updating yt-dlp."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from importlib import metadata
import shutil
import subprocess
import sys

from .config import Settings

INSTALL = {
    "win32": {
        "ffmpeg": "winget install Gyan.FFmpeg",
        "deno": "winget install DenoLand.Deno",
        "node": "winget install OpenJS.NodeJS.LTS",
        "bun": "winget install Oven-sh.Bun",
        "quickjs": "see https://bellard.org/quickjs/",
    },
    "darwin": {
        "ffmpeg": "brew install ffmpeg",
        "deno": "brew install deno",
        "node": "brew install node",
        "bun": "brew install oven-sh/bun/bun",
        "quickjs": "brew install quickjs",
    },
}
REOPEN = "then close and reopen Pocket Media Downloader"
STALE_AFTER_DAYS = 60


class _Silent:
    def debug(self, message: str) -> None:
        pass

    info = warning = error = debug


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    summary: str
    fix: str | None = None
    required: bool = True


def install_hint(program: str) -> str:
    command = INSTALL.get(sys.platform, {}).get(program)
    if command is None:
        return f"Install {program} with your package manager, {REOPEN}."
    if command.startswith("see "):
        return f"Install {program} ({command}), {REOPEN}."
    return f"Install it with:  {command}   ({REOPEN})"


def package_version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def release_age_days(version: str | None, today: date | None = None) -> int | None:
    """yt-dlp versions are release dates, e.g. 2026.12.12 or 2026.12.12.232812 (nightly)."""
    try:
        year, month, day = (int(part) for part in (version or "").split(".")[:3])
        return ((today or date.today()) - date(year, month, day)).days
    except ValueError:
        return None


def check_yt_dlp() -> Check:
    version = package_version("yt-dlp")
    if version is None:
        return Check(
            "yt-dlp", False, "not installed", "Start the app with its launcher to install it."
        )
    age = release_age_days(version)
    if age is not None and age > STALE_AFTER_DAYS:
        return Check(
            "yt-dlp",
            True,
            f"{version} ({age} days old)",
            "YouTube changes often. Choose 'Update yt-dlp' from the main menu.",
        )
    return Check("yt-dlp", True, version)


def check_ejs() -> Check:
    version = package_version("yt-dlp-ejs")
    if version is None:
        return Check(
            "yt-dlp-ejs",
            False,
            "not installed (YouTube may offer fewer formats)",
            "Choose 'Update yt-dlp' from the main menu to install it.",
            required=False,
        )
    return Check("yt-dlp-ejs", True, version, required=False)


def check_ffmpeg(settings: Settings) -> list[Check]:
    from yt_dlp import YoutubeDL
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor

    params = {
        "logger": _Silent(),
        "quiet": True,
        "no_warnings": True,
        "ffmpeg_location": settings.ffmpeg_location,
    }
    with YoutubeDL(params) as ydl:
        ffmpeg = FFmpegPostProcessor(ydl)
        available, executable = ffmpeg.available, ffmpeg.executable
        version = getattr(ffmpeg, "_version", None)
        probe = ffmpeg.probe_available
    where = f" (from {settings.ffmpeg_location})" if settings.ffmpeg_location else ""
    if not available:
        return [
            Check(
                "ffmpeg",
                False,
                f"not found{where}. It joins YouTube's separate video and audio streams.",
                install_hint("ffmpeg"),
            )
        ]
    return [
        Check(
            "ffmpeg",
            True,
            f"{version or 'unknown version'} - {shutil.which(executable) or executable}",
        ),
        Check(
            "ffprobe",
            probe,
            "found" if probe else "not found (optional; it is normally installed with ffmpeg)",
            required=False,
        ),
    ]


def check_js_runtime(settings: Settings) -> Check:
    import yt_dlp  # noqa: F401  (registers the supported runtimes)
    from yt_dlp.globals import supported_js_runtimes

    name = settings.js_runtime
    label = f"JavaScript runtime ({name})"
    runtime_class = supported_js_runtimes.value.get(name)
    if runtime_class is None:
        return Check(label, False, "not supported by this yt-dlp version", "Update yt-dlp.")
    info = runtime_class(path=settings.js_runtime_path).info
    if info is None:
        where = f" at {settings.js_runtime_path}" if settings.js_runtime_path else ""
        return Check(
            label,
            False,
            f"not found{where}. YouTube downloads need it.",
            install_hint(name),
        )
    if info.supported is False:
        return Check(
            label,
            False,
            f"{info.version} is too old - {info.path}",
            f"Update {name}. " + install_hint(name),
        )
    return Check(label, True, f"{info.version} - {shutil.which(info.path) or info.path}")


def check_cookies(settings: Settings) -> Check:
    path = settings.youtube_cookies
    if path.is_file():
        return Check("YouTube cookies", True, f"found - {path}", required=False)
    return Check(
        "YouTube cookies",
        True,
        "not provided (optional; only for age-restricted, members-only or private videos)",
        required=False,
    )


def check_all(settings: Settings) -> list[Check]:
    python = ".".join(str(part) for part in sys.version_info[:3])
    checks = [Check("Python", True, python), check_yt_dlp(), check_ejs()]
    if checks[1].ok:
        checks += check_ffmpeg(settings)
        checks.append(check_js_runtime(settings))
    checks.append(check_cookies(settings))
    return checks


def blocking(checks: list[Check]) -> list[Check]:
    return [check for check in checks if check.required and not check.ok]


def _run_hidden(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a helper process without flashing a console window on Windows."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    return subprocess.run(
        arguments, capture_output=True, text=True, errors="replace", creationflags=flags
    )


def installed_yt_dlp_version() -> str | None:
    """Ask a fresh Python process: this process may still have the old version loaded."""
    result = _run_hidden(
        [sys.executable, "-c", "from importlib.metadata import version; print(version('yt-dlp'))"]
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def update_yt_dlp() -> tuple[bool, str]:
    """Upgrade yt-dlp in the app's own Python environment. Returns (succeeded, pip's output)."""
    result = _run_hidden(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--upgrade",
            "--disable-pip-version-check",
            "yt-dlp[default]",
        ]
    )
    return result.returncode == 0, (result.stdout + result.stderr).strip()

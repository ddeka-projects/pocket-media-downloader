"""The programs downloads depend on, and updating yt-dlp."""

from __future__ import annotations

from importlib.metadata import version
import shutil
import subprocess
import sys

from yt_dlp.globals import supported_js_runtimes

from .youtube import JS_RUNTIMES

INSTALL = {
    "ffmpeg": ("winget install Gyan.FFmpeg", "brew install ffmpeg"),
    "Deno": ("winget install DenoLand.Deno", "brew install deno"),
}
WHY = {
    "ffmpeg": "ffmpeg joins the separate picture and sound that YouTube serves.",
    "Deno": "yt-dlp needs a JavaScript runtime for YouTube: Deno 2.3 or newer, or Node.js 22 or newer.",
}


def yt_dlp_version() -> str:
    return version("yt-dlp")


def js_runtime() -> str | None:
    """The runtime yt-dlp will use, like "Deno 2.9.9"."""
    for name in JS_RUNTIMES:
        info = supported_js_runtimes.value[name]().info
        if info and info.supported:
            return f"{name.capitalize()} {info.version}"
    return None


def missing() -> list[str]:
    found = {"ffmpeg": shutil.which("ffmpeg"), "Deno": js_runtime()}
    return [name for name, value in found.items() if not value]


def how_to_fix(names: list[str]) -> str:
    column = 0 if sys.platform == "win32" else 1
    where = "PowerShell" if sys.platform == "win32" else "a terminal"
    parts = [f"{WHY[name]}\nIn {where}, run:\n\n    {INSTALL[name][column]}\n" for name in names]
    return "\n".join(parts) + "\nThen close this app and start it again."


def update_yt_dlp() -> str:
    """Update yt-dlp in the app's own Python environment. Returns pip's output if it failed."""
    command = [sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp[default]"]
    result = subprocess.run(
        [*command, "--disable-pip-version-check"],
        capture_output=True,
        text=True,
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return "" if result.returncode == 0 else (result.stdout + result.stderr).strip()

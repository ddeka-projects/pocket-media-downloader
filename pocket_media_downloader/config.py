"""Where things live: the repository's .env, the downloads folder and the inputs folder."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from .env import load_env, set_env_value

ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / ".env"
INPUTS_DIR = ROOT / "inputs"

LIBRARY_KEY = "POCKET_MEDIA_DOWNLOADER_LIBRARY"
FFMPEG_KEY = "POCKET_MEDIA_DOWNLOADER_FFMPEG"
JS_RUNTIME_KEY = "POCKET_MEDIA_DOWNLOADER_JS_RUNTIME"

JS_RUNTIMES = ("deno", "node", "bun", "quickjs")
APP_DIR_NAME = ".pocket-media-downloader"


class ConfigError(Exception):
    """A setting is present but unusable."""


@dataclass(frozen=True)
class Settings:
    library: Path
    inputs: Path
    ffmpeg_location: str | None = None
    js_runtime: str = "deno"
    js_runtime_path: str | None = None

    @property
    def app_dir(self) -> Path:
        return self.library / APP_DIR_NAME

    @property
    def database_path(self) -> Path:
        return self.app_dir / "library.sqlite3"

    @property
    def staging_dir(self) -> Path:
        return self.app_dir / "staging"

    @property
    def youtube_cookies(self) -> Path:
        return self.inputs / "youtube" / "cookies.txt"


def clean_path_text(text: str) -> str:
    """Accept pasted paths such as "E:\\My Archive" (File Explorer's "Copy as path" adds quotes)."""
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        text = text[1:-1].strip()
    return os.path.expanduser(text)


def parse_library(text: str) -> Path:
    cleaned = clean_path_text(text)
    if not cleaned:
        raise ConfigError("Type the full path of a folder, for example E:\\Archive.")
    path = Path(cleaned)
    if not path.is_absolute():
        raise ConfigError(
            f"{cleaned!r} is not a full path. Include the drive, for example E:\\Archive."
        )
    return path


def parse_js_runtime(text: str) -> tuple[str, str | None]:
    """'deno', 'node' or 'node:C:\\path\\node.exe' -> (name, optional path)."""
    name, _, path = text.strip().partition(":")
    name = name.strip().lower() or "deno"
    if name not in JS_RUNTIMES:
        raise ConfigError(
            f"{JS_RUNTIME_KEY} must be one of {', '.join(JS_RUNTIMES)}, "
            f"optionally followed by :path-to-program (got {text!r})."
        )
    path = clean_path_text(path) if path.strip() else None
    return name, path


def load_settings(
    env_path: Path = ENV_PATH,
    *,
    environ: dict[str, str] | None = None,
    inputs: Path = INPUTS_DIR,
) -> Settings | None:
    """Return the settings, or None if no downloads folder has been chosen yet."""
    try:
        values = load_env(env_path, environ=environ)
    except ValueError as error:
        raise ConfigError(str(error)) from error
    library_text = values.get(LIBRARY_KEY, "").strip()
    if not library_text:
        return None
    runtime, runtime_path = parse_js_runtime(values.get(JS_RUNTIME_KEY, ""))
    ffmpeg = clean_path_text(values.get(FFMPEG_KEY, "")) or None
    return Settings(
        library=parse_library(library_text),
        inputs=inputs,
        ffmpeg_location=ffmpeg,
        js_runtime=runtime,
        js_runtime_path=runtime_path,
    )


def save_library(path: Path, env_path: Path = ENV_PATH) -> None:
    set_env_value(env_path, LIBRARY_KEY, str(path))

"""Literal UTF-8 .env settings; real environment variables take precedence."""

from __future__ import annotations

import os
from pathlib import Path
import re

_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _split_assignment(line: str) -> tuple[str, str, str] | None:
    """Return (key, separator, raw value) for an assignment line, or None for blanks/comments."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    if line.startswith("export "):
        line = line[7:].lstrip()
    key, separator, value = line.partition("=")
    return key.strip(), separator, value.strip()


def read_env_file(path: Path) -> dict[str, str]:
    """Read KEY=value lines. Values are literal: no variable expansion or escape sequences."""
    path = Path(path)
    if not path.exists():
        return {}
    if not path.is_file():
        raise ValueError(f"Settings must be a regular file: {path}")
    values: dict[str, str] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        parts = _split_assignment(line)
        if parts is None:
            continue
        key, separator, value = parts
        if not separator or not _KEY.fullmatch(key):
            raise ValueError(f"Invalid setting on line {number} of {path}.")
        if key in values:
            raise ValueError(f"Duplicate setting {key} on line {number} of {path}.")
        if value[:1] in ("'", '"'):
            if len(value) < 2 or value[-1] != value[0]:
                raise ValueError(f"Unclosed quoted value on line {number} of {path}.")
            value = value[1:-1]
        values[key] = value
    return values


def load_env(path: Path, *, environ: dict[str, str] | None = None) -> dict[str, str]:
    values = read_env_file(path)
    values.update(os.environ if environ is None else environ)
    return values


def set_env_value(path: Path, key: str, value: str) -> None:
    """Write KEY="value", replacing an existing assignment of KEY or appending a new line."""
    if not _KEY.fullmatch(key):
        raise ValueError(f"Invalid setting name: {key}")
    if '"' in value or "\n" in value or "\r" in value:
        raise ValueError("Setting values cannot contain double quotes or line breaks.")
    path = Path(path)
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    assignment = f'{key}="{value}"'
    output: list[str] = []
    replaced = False
    for line in lines:
        parts = _split_assignment(line)
        if parts is not None and parts[0] == key:
            if not replaced:
                output.append(assignment)
                replaced = True
            continue
        output.append(line)
    if not replaced:
        output.append(assignment)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text("\n".join(output) + "\n", encoding="utf-8")
    os.replace(temporary, path)

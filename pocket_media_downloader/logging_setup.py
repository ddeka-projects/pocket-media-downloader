"""A small rotating log file, since the window app has no console to print to."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from .config import ROOT

LOG_FILE = ROOT / "logs" / "pocket-media-downloader.log"


def setup_logging() -> None:
    LOG_FILE.parent.mkdir(exist_ok=True)
    handler = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.DEBUG, handlers=[handler], force=True)

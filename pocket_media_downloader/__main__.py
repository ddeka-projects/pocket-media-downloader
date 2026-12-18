"""Start with the launcher, or: python -m pocket_media_downloader"""

import sys

if sys.version_info < (3, 11):
    sys.exit("Pocket Media Downloader needs Python 3.11 or newer.")

from .app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())

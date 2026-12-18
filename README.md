# Pocket Media Downloader

Keep your own copies of media from sites made for streaming, at the best quality the site offers, without paste-a-link websites. Everything you download is recorded in a local library database. That record covers what you saved, when, where the file is, and what went wrong if it failed.

It runs in a terminal window with numbered menus, so there are no commands to learn. It uses [yt-dlp](https://github.com/yt-dlp/yt-dlp) for the downloading and ffmpeg to join video and audio. Files are kept exactly as the site serves them, with no re-encoding or conversion.

**Supported so far:** YouTube, one video at a time from its link. Playlists and other sites will come one at a time.

## One-time setup on Windows

Install these once, then restart the PC or at least close all terminal windows:

1. **Python 3.11 or newer** from [python.org](https://www.python.org/downloads/windows/). Tick *Add python.exe to PATH* in the installer.
2. **ffmpeg** and **Deno**. In PowerShell or Windows Terminal, run:

   ```powershell
   winget install Gyan.FFmpeg
   winget install DenoLand.Deno
   ```

   ffmpeg joins YouTube's separate video and audio streams. Deno is the JavaScript runtime that yt-dlp needs for YouTube.
3. **Get this repository** onto the PC, for example with `git clone` (Git itself is `winget install Git.Git`).

Then double-click **`Pocket Media Downloader.cmd`** in the repository folder.

The first start takes about a minute. It creates a private Python environment in `.venv` and installs yt-dlp there. Then it asks where downloads should go, e.g. `E:\Archive`; you can paste a path copied with File Explorer's *Copy as path*. That choice is saved in `.env`. Later starts open straight to the menu.

## Using it

```text
Main menu
---------
Downloads folder: E:\Archive
Library: 12 entries (11 completed, 1 failed)

   1  Download a YouTube video
   2  Browse the library
   3  Check setup
   4  Update yt-dlp (installed: 2026.12.12)
   0  Exit
Choose a number:
```

- **1 Download a YouTube video.** Paste a link and press Enter. Right-click pastes in a classic console window; Ctrl+V works in Windows Terminal. Any common link form works, including Shorts, `youtu.be` share links and links opened from a playlist. The app shows the title, channel, length and quality, then downloads. Paste the next link, or press Enter on an empty line to go back. Ctrl+C cancels a download; the partial data is reused next time.
  - **Already downloaded** links are skipped, unless the file has gone missing from disk.
  - **Failed** links are retried when pasted again.
  - **Deleted** entries are skipped until you restore them.
- **2 Browse the library.** Lists everything newest first, with filters by status, a *Deleted* view, and a title search. Type an entry's number to open it and see its details and history. From there you can:
  - show the file in File Explorer
  - retry a failed download
  - delete or restore the entry
  - view its raw `detail` JSON
- **3 Check setup.** Shows whether yt-dlp, ffmpeg and Deno are found, with the command to fix anything missing, and where the downloads, database, input files and settings are.
- **4 Update yt-dlp.** YouTube changes often and breaks yt-dlp until it is updated, so this is the first thing to try when downloads start failing. The app restarts itself after updating.

## Where things go

```text
E:\Archive\
  youtube\<channel>\<title> [<video id>].webm       the video, best quality, as served
  youtube\<channel>\<title> [<video id>].info.json  full metadata: description, tags, chapters…
  youtube\<channel>\<title> [<video id>].webp       thumbnail
  .pocket-media-downloader\
    library.sqlite3                                 the library database
    staging\                                        unfinished downloads
```

The file type depends on what YouTube serves: usually `.webm` or `.mp4`, and `.mkv` when the video and audio streams don't share a container. Keep the downloads folder on a local disk.

The database lives in the downloads folder, so re-cloning the repository never loses it. To look at it directly, open `library.sqlite3` with [DB Browser for SQLite](https://sqlitebrowser.org/). The database refuses deletions and edits to history, so nothing done there can destroy records. [docs/design.md](docs/design.md) describes the data model.

## Input files

Some downloads need files from your own accounts, such as YouTube cookies for private playlists. They go in the [`inputs/`](inputs/README.md) folder, which git ignores. That guide covers what each feature needs, where to get it and where to put it. Downloading a video from a link needs nothing.

## Updating

- **yt-dlp:** use **Update yt-dlp** in the menu.
- **The app:** `git pull` in the repository folder, then start it as usual. The launcher reinstalls packages when `requirements.txt` changed. It never moves yt-dlp back to an older version.
- **Downloads folder or tools:** edit `.env` in the repository folder. See `.env.example` for the optional ffmpeg location and JavaScript runtime settings. For example, to use Node.js 22+ instead of Deno, set `POCKET_MEDIA_DOWNLOADER_JS_RUNTIME=node`.

## Troubleshooting

| Problem | Try |
| --- | --- |
| "Python 3.11 or newer is needed" | Install Python from python.org with *Add python.exe to PATH*, then start again. |
| "Downloads can't start until this is fixed" | Run the `winget` command shown, close the window, and start again so the new PATH is picked up. |
| Downloads fail with HTTP 403, "Requested format is not available", or other odd errors | **Update yt-dlp**. Fixes usually ship within days of a YouTube change. |
| "Sign in to confirm your age" or members-only videos | Add cookies; see [inputs/README.md](inputs/README.md). |
| "Sign in to confirm you're not a bot" | YouTube is limiting this connection. Wait a while, or add cookies. |
| An unexpected error | The window stays open with the error text. Copy it and report it. |

## Development (macOS)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
brew install ffmpeg deno            # needed for real downloads, not for the tests
.venv/bin/python -m pocket_media_downloader
```

Check formatting and run the tests:

```bash
.venv/bin/python -m black --check .
.venv/bin/python -m unittest discover -s tests -v
```

The tests run offline, with a stand-in for yt-dlp. They cover:

- link parsing for every common YouTube link form
- error classification
- what is stored after a download
- the database rules: soft delete and restore, frozen identity, append-only history, JSON-only `detail`, filtering, search and paging
- `.env` handling
- the menus, driven with scripted answers: first start, download, skip, re-download, retry, cancel, delete, restore, search, setup and update

## Windows checklist

These need a real Windows PC:

- [ ] On a fresh clone, double-click the launcher. It should create `.venv`, install packages, ask for the downloads folder, and accept a quoted pasted path with spaces.
- [ ] **Check setup** finds the winget-installed ffmpeg and Deno.
- [ ] Download a normal video, a Short, and a video with non-English characters or emoji in its title. Check the files, the sidecars, and how the title shows in the console.
- [ ] Paste the same link again (skipped), delete the file in Explorer and paste again (re-downloaded), and press Ctrl+C during a download (cancelled, then resumes later).
- [ ] In the library browser, *Show the file in its folder* opens Explorer with the file selected. Also try delete, restore and the Deleted filter.
- [ ] **Update yt-dlp** restarts the app by itself when there is a newer version.

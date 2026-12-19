# Pocket Media Downloader

Keep your own copies of media from sites made for streaming, at the best quality the site offers, without paste-a-link websites. Everything you download is recorded in a local library database. That record covers what you saved, when, where the file is, and what went wrong if it failed.

It is a small dark-themed desktop window: paste a link, watch it download, browse what you have. There are no commands to learn. It uses [yt-dlp](https://github.com/yt-dlp/yt-dlp) for the downloading and ffmpeg to join video and audio. Files are kept exactly as the site serves them, with no re-encoding or conversion.

**Supported so far:** YouTube, one video at a time from its link. Playlists and other sites will come one at a time.

## One-time setup on Windows

Install these once, then restart the PC or at least close all PowerShell and terminal windows:

1. **Python 3.11 or newer** from [python.org](https://www.python.org/downloads/windows/). Tick *Add python.exe to PATH* in the installer. Keep the default *tcl/tk and IDLE* option, which the window needs.
2. **ffmpeg** and **Deno**. In PowerShell or Windows Terminal, run:

   ```powershell
   winget install Gyan.FFmpeg
   winget install DenoLand.Deno
   ```

   ffmpeg joins YouTube's separate video and audio streams. Deno is the JavaScript runtime that yt-dlp needs for YouTube.
3. **Get this repository** onto the PC, for example with `git clone` (Git itself is `winget install Git.Git`).

Then double-click **`Pocket Media Downloader.cmd`** in the repository folder.

The first start takes about a minute in a console window. It creates a private Python environment in `.venv` and installs yt-dlp there. Then the app's window opens, the console closes, and the app asks you to pick the folder where downloads should go, e.g. `E:\Archive`. That choice is saved in `.env`. Later starts open straight to the window. If the downloads folder is on a drive that isn't connected, the app says so and offers to pick another folder; it never starts an empty library on its own.

## Using it

```text
+------------------------------------------------------------------------------------+
| YouTube link: [ https://youtu.be/...                                  ] [Download] |
| Added #13.                                                                         |
| +- Current download -------------------------------------------------------------+ |
| | Me at the zoo                                                                  | |
| | jawed  |  0:19  |  uploaded 2005-04-24  |  320x240, SDR, av01 + opus -> .webm  | |
| | [##############################                ]  [Cancel]                     | |
| | Downloading the video stream: 67% of 218.5 KB  |  6.4 MB/s  |  0:01 left       | |
| +--------------------------------------------------------------------------------+ |
| +- Library ----------------------------------------------------------------------+ |
| | Show: [All v]   Search titles: [          ]    2 shown | Library: 2 entries    | |
| | #  | Status    | Added            | Title         | Me at the zoo              | |
| | 13 | completed | 2026-12-18 16:04 | Me at the zoo | #13  youtube  jNQXAC9IVRw  | |
| | 12 | failed    | 2026-12-18 15:58 | Some video    | Status: completed          | |
| |    |           |                  |               | Details / History ...      | |
| | [Show in folder] [Open link] [Download again] [Delete] [Raw record]            | |
| +--------------------------------------------------------------------------------+ |
| Downloads folder: E:\Archive  |  yt-dlp 2026.12.12  |  Setup OK.                   |
|                              [Open downloads folder] [Check setup] [Update yt-dlp] |
+------------------------------------------------------------------------------------+
```

- **Download.** Paste a link into the box at the top and press Enter or **Download**. Any common link form works, including Shorts, `youtu.be` share links and links opened from a playlist. You can paste several links at once, separated by spaces or new lines; they are downloaded one at a time, and you can keep pasting while one is running. The *Current download* panel shows the title, channel, length, quality and progress. **Cancel** stops it; the partial data is reused next time.
  - **Already downloaded** links are skipped, unless the file has gone missing from disk.
  - **Failed** links are retried when pasted again.
  - **Deleted** entries are skipped until you restore them.
- **Library.** Everything you have downloaded or tried to, newest first. *Show* filters by status or switches to the *Deleted* view, and *Search titles* narrows the list as you type. Click an entry to see its details and history on the right. Double-click it to show its file in File Explorer. The buttons under the details:
  - **Show in folder** opens File Explorer with the file selected.
  - **Open link** opens the video on YouTube in your browser.
  - **Retry**, **Download** or **Download again** queues the entry, depending on its status.
  - **Delete** and **Restore**. Deleting asks first, and never touches downloaded files.
  - **Raw record** shows the database row and its history as JSON.
- **Open downloads folder** opens the downloads folder in File Explorer.
- **Check setup.** Shows whether yt-dlp, ffmpeg and Deno are found, with the command to fix anything missing, and where the downloads, database, input files, settings and log file are. It opens by itself if a download can't start.
- **Update yt-dlp.** YouTube changes often and breaks yt-dlp until it is updated, so this is the first thing to try when downloads start failing. It is unavailable while downloads are running. After an update, the app offers to restart itself to use the new version.

Closing the window during a download asks first. Unfinished downloads stay in the library and continue where they stopped when you download them again.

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

- **yt-dlp:** click **Update yt-dlp**.
- **The app:** `git pull` in the repository folder, then start it as usual. The launcher reinstalls packages when `requirements.txt` changed. It never moves yt-dlp back to an older version.
- **Downloads folder or tools:** edit `.env` in the repository folder. See `.env.example` for the optional ffmpeg location and JavaScript runtime settings. For example, to use Node.js 22+ instead of Deno, set `POCKET_MEDIA_DOWNLOADER_JS_RUNTIME=node`.

## Troubleshooting

| Problem | Try |
| --- | --- |
| "Python 3.11 or newer is needed" | Install Python from python.org with *Add python.exe to PATH*, then start again. |
| The console says "The app could not start" | Read the error above that line. If it mentions `tkinter`, run the Python installer again, choose *Modify*, and tick *tcl/tk and IDLE*. |
| "Downloads can't start until the [!!] items are fixed" | Run the `winget` command shown, then close the app and start it again so the new PATH is picked up. |
| Downloads fail with HTTP 403, "Requested format is not available", or other odd errors | **Update yt-dlp**. Fixes usually ship within days of a YouTube change. |
| "Sign in to confirm your age" or members-only videos | Add cookies; see [inputs/README.md](inputs/README.md). |
| "Sign in to confirm you're not a bot" | YouTube is limiting this connection. Wait a while, or add cookies. |
| An unexpected error | The app shows a short message. The full details are in `logs\pocket-media-downloader.log` in the repository folder. |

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

The tests run offline, with a stand-in for yt-dlp. The window tests open briefly invisible windows, so they need a desktop session. They cover:

- link parsing for every common YouTube link form
- error classification
- what is stored after a download
- the database rules: soft delete and restore, frozen identity, append-only history, JSON-only `detail`, filtering, search and paging
- `.env` handling
- what happens to a pasted link: add, skip, re-download, retry, deleted
- the window, driven like a user would: download, several links at once, cancel, missing tools, delete, restore, filters, search, the raw record, and quitting during a download

## Windows checklist

These need a real Windows PC:

- [ ] On a fresh clone, double-click the launcher. It should create `.venv`, install packages, close its console, and open the window, which asks for the downloads folder.
- [ ] The window looks sharp on a high-resolution screen, and text and buttons aren't cut off. It is dark throughout, including the title bar, the *Show* drop-down list and the *Check setup* and *Raw record* windows. Message boxes and the folder picker keep the Windows look.
- [ ] **Check setup** finds the winget-installed ffmpeg and Deno.
- [ ] Download a normal video, a Short, and a video with non-English characters or emoji in its title. Check the files, the sidecars, and how the title shows in the library.
- [ ] Paste two links at once; both download one after the other.
- [ ] Paste the same link again (skipped), delete the file in Explorer and paste again (re-downloaded), and press **Cancel** during a download (cancelled, then resumes later).
- [ ] **Show in folder** and double-click open Explorer with the file selected. Also try delete, restore and the Deleted filter.
- [ ] Close the window during a download; it asks first, and the entry shows as interrupted in its history.
- [ ] **Update yt-dlp** offers to restart, and the app comes back by itself.
- [ ] Disconnect the downloads drive (or rename the folder) and start the app; it asks before doing anything.

# Design

What the app does today, and why. Anything not described here is not built, and is discussed before it is added.

**In scope:** YouTube, with one feature: download a video from its link. **Not in scope:** other sources, playlists and channels, subtitles, thumbnails and metadata files, cookies and private videos, settings, and choosing a quality.

## Where everything is kept

```text
<repo>/
  downloads/YouTube/<title> [<video id>].<ext>   finished videos, and nothing else
  staging/                                       the download in progress
  backup/                                        copies displaced by downloading again, laid out like downloads/
  library.sqlite3                                the record
```

Git ignores all of it. There is no setting for where things go. Deleting the repository folder, or running `git clean -x` in it, takes the downloads and the record with it.

- **One folder, no channel folders.** A folder name is a cleaned-up copy of the channel's name, a renamed channel would split across two folders, and Windows paths are limited to 260 characters.
- **File names.** The title makes a file recognisable in Explorer. The video ID keeps two videos with the same title apart and ties a file back to its record. yt-dlp replaces the characters Windows doesn't allow, so the exact title lives in the record.
- **Staging.** yt-dlp moves a file into `downloads/` only once it is complete. `staging/` is emptied after every download, however it ended, and again when the app starts. Nothing is resumed.

## The record

One SQLite database with one table per source, because sites describe their media differently. Its purpose is to answer one question: was this video downloaded at some point?

```sql
CREATE TABLE youtube (
    id            INTEGER PRIMARY KEY,
    -- what the video is
    video_id      TEXT NOT NULL UNIQUE,
    title         TEXT,           -- exactly as YouTube shows it
    channel       TEXT,           -- exactly as YouTube shows it
    upload_date   TEXT,           -- YYYY-MM-DD
    description   TEXT,
    -- what happened to my copy
    path          TEXT,           -- relative to downloads/, with forward slashes
    added_at      TEXT NOT NULL,  -- UTC, like 2026-12-23T14:30:05Z
    downloaded_at TEXT,           -- UTC; NULL = red
    CHECK (downloaded_at IS NULL OR path IS NOT NULL)
);
```

- **What is kept about a video** is only what the file itself can't tell you and you would want once its YouTube page is gone. Resolution, length and codecs are in the file. The link isn't stored because it is built from the video ID.
- **Green** means `downloaded_at` is set: the last download succeeded. **Red** means it is empty: never downloaded, or a repeat that didn't finish.
- **The record outlives the files.** Files get moved, renamed and deleted; the record doesn't change. The app never looks in `downloads/` to decide what is green.
- **Rows are never deleted.** The app has no way to do it.

## What happens to a link

1. **The link is checked** without asking YouTube. Anything that isn't one link to one YouTube video is refused with a message under the box, and nothing is recorded. A video link that also names a playlist counts as that one video.
2. **Green videos are skipped**, also without asking YouTube, whatever has happened to the file since. Nothing about the record changes, so a creator editing a title or description can't overwrite the version you kept.
3. **Otherwise the video is added** to the record, red, if it isn't there yet.
4. **YouTube is asked about the video.** If that fails, nothing else changes.
5. **The details are saved and the video turns red**, before the download starts, so a failed download still knows what it was. Any earlier copy is moved to `backup/`, replacing what was there.
6. **Live and upcoming streams are refused** until they have ended.
7. **yt-dlp downloads** the best picture and sound YouTube offers, and ffmpeg joins them without re-encoding, into `.webm`, `.mp4` or `.mkv`, whichever fits the streams.
8. **On success** the path and `downloaded_at` are saved together, and the video is green. If the download failed or was cancelled, it stays red.

**Download again** is the same path without step 2, and is only ever started by a button. Because YouTube is asked first, trying it on a video that has since been removed leaves the video green and its file in place. Step 5 is one transaction: if the earlier copy can't be moved, for example because a player has it open, nothing changes and the app says so.

yt-dlp's own download archive is not used. The record decides what to skip.

## The window

Mockups the screens were approved from: <https://claude.ai/artifact/HxkSsSSxmopMU3k658C98x>.

You walk down a small hierarchy, so the next click is always visible: **Sources** → **YouTube** → a feature.

- **Sources.** One tile per source, with its number of videos.
- **YouTube.** *What you can do* lists the features. *What you have* opens the Library.
- **Download a video.** A link box, and below it *This session*: the latest attempt at each video since the YouTube tile was opened, newest first. One download runs at a time; meanwhile the box and Back are disabled, and closing the window asks first.
- **Library.** Every video in the record, newest first, with its details and description. The buttons are Show in folder, Open on YouTube, and Download again (Download for a red video). If a file is no longer where it was put, Show in folder says so and doesn't search for it.
- **Status bar.** The yt-dlp version, whether ffmpeg and a JavaScript runtime were found, and Update yt-dlp. If something is missing, How to fix shows the command, and downloads wait until it is installed.

The app remembers nothing between runs and always opens on Sources.

**Errors are never kept.** yt-dlp and YouTube change often, so an old error says little about the next attempt. A failed attempt shows yt-dlp's own message until the video is tried again, the YouTube tile is opened again, or the app is closed. There is no log file, so a crash in the app's own code opens a window with the full error.

## How it is built

Python 3.11 or newer, Tkinter, SQLite, and yt-dlp used as a library inside the app's own process.

| File | What it does |
| --- | --- |
| `library.py` | The folders, the record, and every change to the record. |
| `youtube.py` | Everything asked of yt-dlp: checking a link, looking a video up, downloading it. |
| `tools.py` | Finding ffmpeg and the JavaScript runtime, and updating yt-dlp. |
| `app.py` | The window: switching screens, the status bar, background work. |
| `screens.py` | One function per screen. |
| `theme.py` | Colours, fonts and shared widgets. |

- **Adding a feature** is one entry on the YouTube screen and one function in `screens.py`.
- **Background work.** A download runs on its own thread and writes its progress to an `Attempt` object, which the window reads ten times a second. Only the window's thread touches Tkinter. Every use of the database opens its own connection, so either thread can use it.
- **Cancel** sets a flag that stops yt-dlp at its next progress report.
- **yt-dlp has a minimum version, not a fixed one.** YouTube breaks it regularly and fixes ship within days, so Update yt-dlp must be able to move ahead without a later `git pull` pulling it back. It is loaded once per run, so an update needs a restart, which the app offers.
- **JavaScript runtime.** yt-dlp needs one for YouTube. Deno is used if it is installed, otherwise Node.js. Deno's developers announced in October 2026 that its development ends in about a year, so Node.js may become the one to install.
- **The launcher** creates `.venv` on the first start and reinstalls packages when `requirements.txt` changes. It imports the app once with a console first, so a broken setup shows its error there; the window itself has no console.
- **The look** is built on ttk's `clam` theme, because the native themes ignore most colours. Message boxes are native and keep the system look.

## Tests

`tests/test_app.py` runs offline with a stand-in for yt-dlp. It covers which links are accepted, what each outcome does to the record and the files, and that every screen opens. Real downloads, the launcher and the updater are checked by hand on Windows.

# Design

Pocket Media Downloader keeps local copies of media from sites built for streaming. It is a single-user desktop app with one small window, built with Python's own Tkinter. It runs on a Windows PC and is developed on macOS. Daily use is all clicking and pasting; the user never types commands.

The work moves one source and one feature at a time. **Currently supported:** downloading a single YouTube video from its link, and browsing the library database.

## How a YouTube download works

1. The pasted link is reduced to the video ID. Any common form works: `watch?v=`, `youtu.be`, Shorts, `live/`, embeds, links with `&list=` or `?si=`. The entry URL is always stored in the same form: `https://www.youtube.com/watch?v=<id>`.
2. The database is checked for `("youtube", id)`:
   - **Deleted:** skipped. The user is told how to restore it.
   - **Completed, file still on disk:** skipped.
   - **Completed, file missing:** downloaded again.
   - **Pending, failed or unavailable:** retried.
   - **Not in the database:** added as `pending`.
3. The entry joins the download queue. Downloads run one at a time, in the order they were pasted.
4. yt-dlp looks up the video's details, which the window shows and saves into `detail` straight away (without a history event, since the status hasn't changed), then downloads it. An entry therefore keeps its title and channel even if the download is cancelled, cut short by closing the window, or crashes. Before any of this, the app checks that ffmpeg and the JavaScript runtime are installed. Without them, yt-dlp would quietly fall back to a low-quality file, so the app refuses to start the download and opens **Check setup** instead.
5. The result is recorded in one transaction: the new status, merged `detail`, and one history event. A cancelled download, or one cut short by closing the window, keeps its status and gets an `interrupted` event.

The app runs yt-dlp through its Python API inside the app's own process. Each app start loads the installed yt-dlp fresh, so an update takes effect on the next start. After **Update yt-dlp**, the app offers to restart itself.

## The window

- **Threads:** a download runs on a background thread that only talks to yt-dlp and posts progress messages to a queue. The window reads that queue every 100 ms. Everything that touches the window or the database happens on the window's own thread, so the database is never shared between threads.
- **Cancel:** sets a flag that yt-dlp's progress callback checks. The callback raises an exception that stops the download between chunks; the partial file stays in `staging\` for next time.
- **Layers:** `youtube.py` talks to yt-dlp and reports through a small `Reporter` interface. `service.py` decides what a pasted link means for the database (add, skip, retry) and records outcomes, without knowing about the window. `gui.py` is only the window.
- **No console:** the launcher starts the window with `pythonw.exe`, so nothing can be printed. yt-dlp's output goes through a logger, and everything is written to `logs\pocket-media-downloader.log` in the repository: 1 MB per file, last three kept. Before that, the launcher imports the app once with the console Python, so a broken setup shows its error in the console instead of failing silently.
- **Look:** a dark theme in `theme.py`, built on ttk's `clam` theme, because Tk draws that one itself and every colour can be set. The native Windows and macOS themes ignore most colours. On Windows 10 (20H1 and later) and 11, the title bar is switched to dark as well. Message boxes and the folder picker are native dialogs and keep the system look.
- **First start:** the app asks for the downloads folder with a folder picker. If the saved folder is missing, for example because its drive isn't connected, the app asks before choosing another one. It never creates an empty library in its place.

### What gets saved

- **The video:** yt-dlp's default choice, which is the best video and audio YouTube offers. ffmpeg joins the two streams **without re-encoding**. The file keeps the container its streams fit: `.webm`, `.mp4`, or `.mkv` when the two don't share one. This repository never converts anything; conversion belongs to other tools.
- **Sidecar files next to the video:**
  - `<name>.info.json`: yt-dlp's full metadata, including the description, tags and chapters.
  - The thumbnail, as YouTube serves it (usually `.webp`).
- **Not saved yet:**
  - Subtitles. In yt-dlp, a failed subtitle download fails the whole download, and YouTube rate-limits subtitle requests often. They can be added later as a separate step that is allowed to fail.
  - Comments.
  - Live streams. These are refused until they have ended.

### Files on disk

```text
<downloads folder>\
  youtube\<channel>\<title> [<video id>].webm
  youtube\<channel>\<title> [<video id>].info.json
  youtube\<channel>\<title> [<video id>].webp
  .pocket-media-downloader\
    library.sqlite3        the database
    staging\               unfinished downloads; complete files are moved out
```

- **Names:** made safe for Windows on every platform. The video ID in each name keeps it unique.
- **Staging:** unfinished downloads wait in `staging\`, so the library itself only ever holds complete files. A cancelled download resumes from its partial file next time.
- **Database location:** the database sits with the downloads rather than in the repository, so re-cloning or deleting the repository never loses it.
- **Paths:** the database stores file paths relative to the downloads folder, so the whole folder can be moved.

## Data model

SQLite, through Python's built-in `sqlite3` module.

### `media`: one row per media item

| Column | Meaning |
| --- | --- |
| `id` | Integer key, shown as `#id` in the window. |
| `source` | Where it comes from: `youtube` (later `instagram`, `tiktok`, …). |
| `identifier` | The source's own ID, e.g. the 11-character YouTube video ID. `(source, identifier)` is unique. |
| `url` | Link used to download it. |
| `last_status` | `pending` (recorded, not downloaded yet), `completed`, `failed` (worth retrying), or `unavailable` (removed or private on the source). |
| `created_at` | UTC time the row was added. Never changes. |
| `updated_at` | UTC time of the latest change to the row. Set automatically by a trigger. |
| `deleted_at` | `NULL`, or the UTC time it was soft-deleted. |
| `detail` | A JSON object with information that varies by source (below). |

Timestamps are ISO 8601 text in UTC (`2026-12-18T14:30:05Z`). The window shows them in local time.

### `media_events`: append-only history

Each row has `media_id`, `at`, `event` and a JSON `detail`. Events so far:

- `added`, with the original pasted link as `{"pasted": …}`
- `completed`, `failed` and `unavailable`, with `{"yt-dlp": version, "cookies": true?, "error": …}`. An unexpected crash during a download is recorded as `failed` with the error text; the full traceback goes to the log file only.
- `interrupted` (the user pressed **Cancel**, or closed the window during the download)
- `deleted` and `restored`

`last_status` is the current state; this table is how it got there.

### Rules enforced by the database itself

These hold even for manual edits in a database browser:

- `media` rows can't be deleted. Deleting means setting `deleted_at`.
- `source`, `identifier` and `created_at` can't change.
- `media_events` rows can't be updated or deleted.
- Both `detail` columns must be JSON objects.
- `updated_at` is bumped on any update that doesn't set it.

Statuses are validated by the app rather than by a database check. That keeps adding a status cheap, because SQLite can't alter a check constraint in place.

### Soft delete

A deleted entry no longer matters and is skipped by everything, whether it was added by accident or plans changed. It disappears from listings except the **Deleted** view, pasting its link again doesn't revive it, and deleting a queued entry takes it out of the queue. **Restore** under the entry's details is the undo. Neither action touches downloaded files.

### `detail` conventions

- `title` is the human-readable name, used for display and search across all sources.
- `media_files` lists the downloaded media and `sidecar_files` lists the metadata and thumbnail. Both hold paths relative to the downloads folder, using forward slashes. They are lists so that one post with several files, such as an Instagram carousel, stays one entry.
- `title`, `channel` and the other lookup facts are stored as soon as a lookup succeeds; `media_files` and `sidecar_files` only once a download completes. A lookup that fails (for example, a removed video) stores nothing new, so such entries show their identifier instead of a title.
- Everything else is source-specific. For YouTube that is `channel`, `channel_id`, `channel_handle`, `upload_date` (YYYY-MM-DD), `duration` (seconds) and `format` (format ID, resolution, fps, dynamic range, codecs, container). The `.info.json` file keeps the complete metadata, so the database stays small.

## Settings and dependencies

- **Settings file:** `.env` in the repository holds the downloads folder; the first start asks for it and writes it. It can optionally name an ffmpeg location and a JavaScript runtime. Real environment variables override `.env`.
- **yt-dlp is not pinned exactly:** `requirements.txt` sets only a minimum version. YouTube breaks yt-dlp regularly and fixes ship within days, so the in-app updater has to be able to move ahead, and a later `git pull` must not move it back.
- **JavaScript runtime:** yt-dlp needs one for YouTube. Deno is its default. Deno's developers announced in October 2026 that its development ends in about a year, and yt-dlp may change its default later. Switching to Node.js only takes setting `POCKET_MEDIA_DOWNLOADER_JS_RUNTIME=node`.

## Adding a source later

A source module provides:

- link parsing into `(source, identifier, url)`
- a `download(url, settings, reporter, cancel=...)` function that reports progress through the `Reporter` interface and returns an outcome with status, `detail` updates and event `detail`
- any input files it needs, documented in `inputs/README.md`

The database and the library part of the window are source-independent. The link box and `service.py` are YouTube-only for now and will need a small dispatch by link when a second source arrives.

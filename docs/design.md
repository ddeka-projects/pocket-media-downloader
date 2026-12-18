# Design

Pocket Media Downloader keeps local copies of media from sites built for streaming. It is a single-user terminal app that runs on a Windows PC and is developed on macOS. Daily use is numbered menus only; the user never types commands.

The work moves one source and one feature at a time. **Currently supported:** downloading a single YouTube video from its link, and browsing the library database.

## How a YouTube download works

1. The pasted link is reduced to the video ID. Any common form works: `watch?v=`, `youtu.be`, Shorts, `live/`, embeds, links with `&list=` or `?si=`. The entry URL is always stored in the same form: `https://www.youtube.com/watch?v=<id>`.
2. The database is checked for `("youtube", id)`:
   - **Deleted:** skipped. The user is told how to restore it.
   - **Completed, file still on disk:** skipped.
   - **Completed, file missing:** downloaded again.
   - **Pending, failed or unavailable:** retried.
   - **Not in the database:** added as `pending`.
3. yt-dlp looks up the video's details, which the app shows, then downloads it. Before any of this, the app checks that ffmpeg and the JavaScript runtime are installed. Without them, yt-dlp would quietly fall back to a low-quality file, so the app refuses to start instead.
4. The result is recorded in one transaction: the new status, merged `detail`, and one history event.

The app runs yt-dlp through its Python API inside the app's own process. Each app start loads the installed yt-dlp fresh, so an update takes effect on the next start. **Update yt-dlp** restarts the app through the launcher (exit code 3).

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
| `id` | Integer key, shown as `#id` in the menus. |
| `source` | Where it comes from: `youtube` (later `instagram`, `tiktok`, …). |
| `identifier` | The source's own ID, e.g. the 11-character YouTube video ID. `(source, identifier)` is unique. |
| `url` | Link used to download it. |
| `last_status` | `pending` (recorded, not downloaded yet), `completed`, `failed` (worth retrying), or `unavailable` (removed or private on the source). |
| `created_at` | UTC time the row was added. Never changes. |
| `updated_at` | UTC time of the latest change to the row. Set automatically by a trigger. |
| `deleted_at` | `NULL`, or the UTC time it was soft-deleted. |
| `detail` | A JSON object with information that varies by source (below). |

Timestamps are ISO 8601 text in UTC (`2026-12-18T14:30:05Z`). The menus show them in local time.

### `media_events`: append-only history

Each row has `media_id`, `at`, `event` and a JSON `detail`. Events so far:

- `added`, with the original pasted link as `{"pasted": …}`
- `completed`, `failed` and `unavailable`, with `{"yt-dlp": version, "cookies": true?, "error": …}`
- `interrupted` (the user pressed Ctrl+C)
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

A deleted entry no longer matters and is skipped by everything, whether it was added by accident or plans changed. It disappears from listings except the **Deleted** filter, and pasting its link again doesn't revive it. **Restore** in the library browser is the undo. Neither action touches downloaded files.

### `detail` conventions

- `title` is the human-readable name, used for display and search across all sources.
- `media_files` lists the downloaded media and `sidecar_files` lists the metadata and thumbnail. Both hold paths relative to the downloads folder, using forward slashes. They are lists so that one post with several files, such as an Instagram carousel, stays one entry.
- Everything else is source-specific. For YouTube that is `channel`, `channel_id`, `channel_handle`, `upload_date` (YYYY-MM-DD), `duration` (seconds) and `format` (format ID, resolution, fps, dynamic range, codecs, container). The `.info.json` file keeps the complete metadata, so the database stays small.

## Settings and dependencies

- **Settings file:** `.env` in the repository holds the downloads folder; the first start asks for it and writes it. It can optionally name an ffmpeg location and a JavaScript runtime. Real environment variables override `.env`.
- **yt-dlp is not pinned exactly:** `requirements.txt` sets only a minimum version. YouTube breaks yt-dlp regularly and fixes ship within days, so the in-app updater has to be able to move ahead, and a later `git pull` must not move it back.
- **JavaScript runtime:** yt-dlp needs one for YouTube. Deno is its default. Deno's developers announced in October 2026 that its development ends in about a year, and yt-dlp may change its default later. Switching to Node.js only takes setting `POCKET_MEDIA_DOWNLOADER_JS_RUNTIME=node`.

## Adding a source later

A source module provides:

- link parsing into `(source, identifier, url)`
- a `download(url, settings, console)` function that returns an outcome with status, `detail` updates and event `detail`
- any input files it needs, documented in `inputs/README.md`

The database, the library browser and the menus are source-independent.

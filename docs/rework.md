# Rework proposal (draft)

Status: draft for discussion. Nothing here is implemented yet, and it does not replace `docs/design.md` until agreed.

## Why

The current app does one thing, downloading a single YouTube video from its link, in about 2,300 lines of code, 830 lines of tests and 320 lines of docs. About 100 of those lines actually call yt-dlp. The rest is built for the long-term vision rather than the current step:

- **Database:** a status machine (pending, completed, failed, unavailable), an append-only event history, soft delete and restore, and triggers that block edits.
- **Window:** a library browser with filters, search, a details pane, history and a raw-record window.
- **Code structure:** separate service and presentation layers, a `Reporter` interface, and one module per site.
- **Docs:** rules that require three docs to be updated on every change.

Each new feature has to fit all of that, which makes changes slow. Also, yt-dlp already handles most of what the app is trying to build itself.

## What yt-dlp already provides

- **Every site through one interface.** Each item it downloads comes with a site name and that site's ID for the item.
- **A download archive.** It skips items already recorded, before fetching them. That works for single links and for each item in a playlist, so a playlist that grew from 20 to 30 videos downloads only the 10 new ones.
- **The archive can be a set in memory** when yt-dlp is used from Python (confirmed in yt-dlp 2026.12.12, `YoutubeDL.preload_download_archive` and `record_download_archive`). The app fills that set from its own database at start, and writes a row when a download succeeds. yt-dlp does the skipping; the database stays the single record.
- **Playlist expansion, `--break-on-existing`, and overwrite control.**

So the app is mainly a small window plus one database table on top of yt-dlp.

## The status model: red or green

From the user's point of view, the only thing that matters is whether the file was ever successfully downloaded into the downloads folder.

- **Green:** the download finished and the file landed in the downloads folder.
- **Red:** everything else. Never attempted, in progress, failed, cancelled, or a re-download that hasn't finished yet.
- **Skipping uses only green.** Red items are always tried again when they come up, whether pasted alone or as part of a playlist.
- **Re-download turns an item red first.** It stays red until the new download finishes.

There are no failed, unavailable or pending statuses, and no soft delete.

## Data model

One SQLite table, one row per item:

| Column | Meaning |
| --- | --- |
| `id` | Integer key. |
| `site` | e.g. `youtube`, as yt-dlp reports it. |
| `identifier` | The site's own ID, e.g. `jNQXAC9IVRw`. `(site, identifier)` is unique. |
| `url` | Link to the item. |
| `title`, `channel` | For display, filled in once the item has been looked up. |
| `path` | The video file, relative to the downloads folder. |
| `added_at` | When the app first saw the item (UTC). |
| `downloaded_at` | Empty = red. A date = green (UTC). |

- **Adding:** a row is created as soon as a link is added, with `downloaded_at` empty. Adding the same item again reuses the row.
- **Success:** sets `downloaded_at` and `path`.
- **Re-download:** clears `downloaded_at` at the start.
- **The archive set:** every row with `downloaded_at` set.
- **Playlist items:** get a row when yt-dlp reaches them. Items already green are skipped without being looked up.
- **What isn't stored:** errors go to the log file only.

## Re-download with backup

yt-dlp deletes an existing file before overwriting it, so the app moves the old files out of the way first:

1. Clear `downloaded_at`, so the item turns red.
2. Move the recorded video and its sidecars into `<downloads>\.backup\`, keeping the same relative path, e.g. `.backup\youtube\<channel>\<title> [id].webm`. Anything already at that spot in the backup folder is overwritten.
3. Download fresh. Success sets `downloaded_at`.

If the new download fails or is cancelled, the item stays red and the old copy remains in `.backup\`. The files moved are the ones recorded for that row, so they are found even if the video's title changed since.

## MVP scope (YouTube only)

In:

1. **Launcher:** the double-click launcher sets up `.venv` and installs packages. On first start it asks for the downloads folder.
2. **Setup check:** downloads are refused if ffmpeg or Deno is missing, and the window shows the `winget` command to fix it.
3. **Downloading:** paste one or more YouTube video links. They queue and run one at a time, with title, progress and Cancel.
4. **What is saved:** the video as YouTube serves it, joined by ffmpeg without re-encoding, plus `.info.json` and the thumbnail. Unfinished downloads wait in a staging folder.
5. **Skipping:** green items are skipped with "already downloaded on <date>".
6. **List:** all entries, newest first, shown green or red, with **Show in folder** and **Re-download** (with backup).
7. **Updates and errors:** an **Update yt-dlp** button, and a log file for errors. A failure shows a short message in the window.

Out for now, roughly in the order they would come next:

1. Playlists. Cheap once the archive works, and the main reason the database exists.
2. Cookies (`inputs/youtube/cookies.txt`) for private playlists, Watch later and Liked videos.
3. A red-items view with "Try all again", and possibly a last-error column.
4. Search in the list.
5. Other sites (Instagram, TikTok, …), and gallery-dl for image posts if yt-dlp isn't enough.

## Window sketch

```text
+--------------------------------------------------------------------------+
| Link: [ https://youtu.be/...                              ] [Download]   |
|                                                                          |
| Now: Me at the zoo  (jawed, 0:19)                                        |
| [##################################          ]  67%  6.4 MB/s  [Cancel] |
| Waiting: 2 links                                                         |
|                                                                          |
|  added            downloaded        title                  channel       |
|  2026-12-23 16:04 2026-12-23 16:04  Me at the zoo          jawed         |  (green)
|  2026-12-23 15:58 -                 Another video          someone       |  (red)
|                                                                          |
|  [Show in folder]  [Re-download]                                         |
|                                                                          |
| E:\Archive  |  yt-dlp 2026.12.12  [Open folder] [Check setup] [Update]   |
+--------------------------------------------------------------------------+
```

## Keep from the current code

- `Pocket Media Downloader.cmd` (launcher and `.venv` setup).
- The ffmpeg and JavaScript runtime checks in `tools.py`, and the yt-dlp updater.
- Staging under `<downloads>\.pocket-media-downloader\staging\`, and the database in the downloads folder.
- The output naming `youtube/<channel>/<title> [<id>].<ext>`, Windows-safe file names, and paths relative to the downloads folder.
- Running yt-dlp in-process on a background thread, with a cancel flag checked in the progress hook.

## Drop

- Statuses, the event history, soft delete and restore, and the triggers.
- The library filters, details pane, history pane and raw-record window.
- The `Service` and `presentation` layers and the per-site modules.
- Error classification by message text.
- The hand-written `.env` parser, if a simpler settings file will do.
- Most click-through window tests.

## Approach

- **Start fresh** and copy over the parts listed under "Keep", rather than trimming the current code.
- **Start with an empty database.** Confirm first that the current one holds only test data.
- **Rewrite `AGENTS.md` and `docs/design.md` first,** each about a page, describing only the MVP. Add a rule like: "Build only what is listed. Ask before adding anything not listed."
- **Ask for a plan and an estimated size before coding.** The aim is a few hundred lines.

## Open questions

- Dark theme in the MVP, or the plain built-in look first?
- Settings: keep `.env`, or switch to a small JSON file?
- Tests: which ones are worth keeping? Suggested: recording outcomes, skipping and re-download with backup.
- Anything else to refine in the MVP (to be added in the next discussion).

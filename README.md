# Pocket Media Downloader

Keep your own copies of videos at the best quality the site offers, with a lasting record of what you downloaded. It is a small window for Windows: paste a link, watch it download, browse what you have.

It uses [yt-dlp](https://github.com/yt-dlp/yt-dlp) for the downloading and ffmpeg to join picture and sound. Videos are kept exactly as the site serves them. **Supported so far:** YouTube, one video at a time from its link.

## Setup on Windows

1. Install **Python 3.11 or newer** from [python.org](https://www.python.org/downloads/windows/). Tick *Add python.exe to PATH*, and keep the *tcl/tk and IDLE* option.
2. Install **ffmpeg** and **Deno** by running this in PowerShell:

   ```powershell
   winget install Gyan.FFmpeg
   winget install DenoLand.Deno
   ```

3. Double-click **`Pocket Media Downloader.cmd`** in this folder. The first start takes about a minute in a console window while it sets itself up. Later starts open the app straight away, after a brief flash of the console.

## Using it

Choose **YouTube**, then:

- **Download a video.** Paste a link and press Enter. Shorts, `youtu.be` links and links opened from a playlist all work. Playlists and channels don't. A video you already downloaded is skipped, with a **Download again** button if you want a fresh copy.
- **Library.** Everything you have downloaded or tried to. Green means downloaded, red means not downloaded yet. Select a video to read its description, show its file, open it on YouTube, or download it again.

**Downloading again** moves the copy you have to `backup` first, replacing any older backup of that video. If the video is no longer on YouTube, your copy stays where it is.

**Moving or deleting files is fine.** The record remembers that you downloaded a video, whatever happens to the file.

**When downloads start failing,** click **Update yt-dlp** at the bottom of the window. YouTube changes often, and that fixes most failures.

## Where things are

Everything is in this folder:

| | |
| --- | --- |
| `downloads\YouTube` | Your videos. |
| `backup\YouTube` | Copies replaced by downloading again. The app never empties it, so delete what you don't need. |
| `library.sqlite3` | The record. Back it up together with `downloads`. |
| `staging` | The download in progress. Emptied automatically. |

Git ignores all of these. **Deleting this folder, or running `git clean -x` in it, deletes your videos and the record.**

## Troubleshooting

| Problem | Try |
| --- | --- |
| "Python 3.11 or newer is needed" | Install Python as above, then start again. |
| "The app could not start" | Read the error above that line. If it mentions `tkinter`, run the Python installer again, choose *Modify*, and tick *tcl/tk and IDLE*. |
| "ffmpeg not found" or "Deno not found" | Click **How to fix** and run the command it shows, then close the app and start it again. |
| "HTTP Error 403", "Requested format is not available" and similar | Click **Update yt-dlp**. |
| "Sign in to confirm you're not a bot" | YouTube is limiting your connection. Wait a while and try again. |
| Private, members-only or age-restricted videos | Not supported. |

## Development

On the Mac, keep the Python environment outside this folder, because the Windows launcher uses `.venv` here:

```bash
python3 -m venv ~/.venvs/pocket-media-downloader
source ~/.venvs/pocket-media-downloader/bin/activate
pip install -r requirements-dev.txt
python -m unittest discover -s tests
black .
```

`python -m pocket_media_downloader` opens the app. Downloads on the Mac also need `brew install ffmpeg deno`.

[docs/design.md](docs/design.md) explains how the app works and why. [AGENTS.md](AGENTS.md) is the guidance for coding agents.

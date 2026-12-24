# Pocket Media Downloader - Agent Guidance

## This application
A small desktop app (one Tkinter window) for one user, keeping local copies of media from streaming sites, with a lasting record of what was downloaded. yt-dlp does the extracting and downloading; this app is the window around it, the record, and the decision about what to fetch and what to skip. It runs on a Windows PC and is developed from a Mac. The user only clicks and pastes, and never types commands.

Read `docs/design.md` before changing behaviour. It describes what the app does and why.

## Scope
**Build only what is listed in `docs/design.md`. Ask before adding anything not listed.** That includes settings, extra files, extra columns, extra states, new layers, and preparation for later features. The app was rewritten once because it had been built for the long-term vision instead of the step in front of it.

The vision is any source yt-dlp can reach, each with the features that suit it, added one at a time. That is direction, not a backlog. YouTube is the only source in scope; don't design for, prepare for, or leave room for others.

Treat brainstorming as discussion, not permission to edit. Evaluate whether a change is worthwhile and challenge assumptions constructively.

## Rules that protect the user's data
- The record outlives the files. Never delete a row, and never mark a video as not downloaded because its file is missing.
- Never delete a finished download. Downloading again moves the old copy to `backup/`.
- Everything the app keeps is inside this folder and ignored by Git: `downloads/`, `staging/`, `backup/` and `library.sqlite3`. Never run `git clean -x` here, and never test against these; use a temporary folder.
- Save media as the source serves it. Never encode or convert.
- Errors are shown on screen and never written anywhere: not to the record, not to a log.

## Working here
- Prefer the simplest code that does the job. Fewer lines and fewer concepts beat flexibility.
- Keep tests few. They cover the rules above and that every screen opens. Add one when something breaks, not for coverage.
- Test real downloads on Windows, where ffmpeg and Deno are installed, in a temporary copy of the app rather than in this folder.
- Don't create `.venv` in this folder from the Mac. The Windows launcher owns it. `README.md` has the Mac setup.
- `Pocket Media Downloader.cmd` must keep CRLF line endings.
- Never hard-wrap Markdown: one line per paragraph or list item, however long.
- When a change affects behaviour, setup or stored data, update `docs/design.md` and `README.md` in the same task.

## Ecosystem
This repository is part of `ddeka-projects`, a personal ecosystem of independent tools: `pocket-entertainment-catalog`, `pocket-manga-editor`, `pocket-media-clip-selector`, `pocket-media-manager` and this one. They share a development philosophy, not an architecture or runtime. Look at the others for precedents when useful, but don't modify them unless asked.

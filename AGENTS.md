# Pocket Media Downloader - Agent Guidance

## Ecosystem
This repository is part of `ddeka-projects`, a personal ecosystem of independent tools:
- `pocket-entertainment-catalog`: entertainment journeys and editing-work tracking.
- `pocket-manga-editor`: manga reading, page selection, and export.
- `pocket-media-clip-selector`: video-moment bookmarking and review.
- `pocket-media-manager`: local media recommendations, playback, and feedback.
- `pocket-media-downloader`: keeping local copies of media from streaming sites.

They share a development philosophy, not a required architecture or runtime. Keep each repository independently maintainable.

## This application
A small desktop app (one Tkinter window) for one user that downloads media from streaming-first sources for preservation, with a SQLite library as the single point of reference. It is developed on macOS and runs on a Windows PC. Unlike its siblings, it has no web server or phone UI. Daily use is pasting links and clicking, started from a double-clickable launcher; the user should never need to type commands. The work moves one source and feature at a time, as the user describes them. Read `docs/design.md` before changing behaviour.

## Working principles
- Keep it a focused downloader: save media as the source serves it, and never add encoding or conversion.
- Never hard-delete database rows or rewrite history. Deleting is the soft `deleted_at`, and restore is its undo. Keep the schema triggers that enforce this.
- Input files (cookies, account exports) live in the git-ignored `inputs/` folder. Never copy their contents into the database, logs, or output.
- Prioritize simplicity, reliability, maintainability, and data safety over extra features or abstraction.
- Treat brainstorming as discussion, not permission to edit. Evaluate whether a change is worthwhile and challenge assumptions constructively.
- Verify behaviour and tests where feasible; report checks that need Windows.
- Look at sibling repositories for useful precedents when relevant and available, but do not modify them unless explicitly requested. Keep changes focused.
- Documentation is part of the change, not optional follow-up. When meaningful work changes behaviour, limitations, setup, stored data, or input files, update `README.md`, `docs/design.md` and `inputs/README.md` in the same task unless the user explicitly restricts file changes.

# Input files

Some downloads need files that only exist on your computer, like browser cookies or exports of your account data. Put them in this folder. Git ignores everything here except this guide, so nothing in this folder ever gets committed or pushed.

```text
inputs\
  README.md              (this guide, the only tracked file)
  youtube\
    cookies.txt          (optional, see below)
```

## YouTube

| What you want to download | What you need |
| --- | --- |
| A video from its link (**available now**) | Nothing. Cookies only help with age-restricted, members-only, or private videos you have access to. |
| A public or unlisted playlist (coming later) | Nothing. Anyone with the link can see it. |
| A personal playlist: private playlists, **Watch later**, **Liked videos** (coming later) | `inputs\youtube\cookies.txt` from the account that owns the playlist. |

If `inputs\youtube\cookies.txt` exists, the app uses it for every YouTube download. **Check setup** shows whether it was found. Each download's history also notes whether cookies were used.

### Getting `cookies.txt`

YouTube keeps changing the cookies of any YouTube tab you leave open, which quickly makes an exported copy useless. yt-dlp's [recommended method](https://github.com/yt-dlp/yt-dlp/wiki/Extractors#exporting-youtube-cookies) avoids that by exporting from a private window that is closed right afterwards:

1. Install a cookie exporter that saves the **Netscape cookies.txt** format:
   - Chrome or Edge: **Get cookies.txt LOCALLY**. Avoid look-alikes with similar names. An extension called "Get cookies.txt", without "LOCALLY", was removed from the Chrome store for stealing data.
   - Firefox: **cookies.txt**.
2. Allow the extension in private windows. In Chrome and Edge, go to *Manage extensions*, open the extension's *Details*, and turn on *Allow in Incognito/InPrivate*. In Firefox, go to *Manage extension* and set *Run in Private Windows* to *Allow*.
3. Open a **new private/incognito window** and sign in to YouTube with the account you want to use.
4. In that same tab, go to `https://www.youtube.com/robots.txt`. Make sure it is the only private tab open.
5. Use the extension to export cookies for **youtube.com**.
6. **Close the private window right away** so that session is never opened in a browser again.
7. Save the file as `inputs\youtube\cookies.txt` in this repository.

Things to know:

- **Treat the file like a password.** It gives access to that Google account. It never leaves this folder: the app doesn't copy it into the database or its logs.
- **It stops working eventually.** If downloads start saying "Sign in to confirm…", export a fresh copy the same way. Signing out of that private session also invalidates it, which is why you close the window instead.
- **Use a secondary account if you have one.** YouTube may flag accounts that download heavily. Normal personal use is usually fine, but a spare account keeps your main one out of it.
- **Why not read cookies straight from your browser?** On Windows, Chrome and Edge now encrypt cookies so that other programs can't read them. yt-dlp can still read Firefox's, but exporting a file is simpler and works with any browser.

### Possible later alternative: Google Takeout

[Google Takeout](https://takeout.google.com/) can export your YouTube playlists as CSV files of video IDs. Choose *YouTube and YouTube Music*, then *playlists*. That is a snapshot that needs no cookies. Some reports say it includes Liked videos, but not reliably Watch later. Any private videos in those lists would still need cookies. If you want to try it, unzip the export to `inputs\youtube\takeout\`. We'll decide how to use it when building playlist downloads.
